import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import app
import gemini
from evidence import REPORT_VERSION, PROBABLE


QUOTE = "Całą noc spędziłem nad Zbrodnią i karą."
KEY = "test-key-not-for-network"
ITEM = dict(author="Fiodor Dostojewski", title="Zbrodnia i kara", quote=QUOTE, anchor="Zbrodnią i karą",
            page=1, anchor_page=1, scope=PROBABLE, from_title=True, reason="Wspomina noc nad powieścią.")


def prepare(path):
    """Nine pages with two batches and no local candidates."""
    data = path / "output" / "zrodla" / "sample"
    data.mkdir(parents=True)
    app.write_json(data / "zrodlo.json", {"name": "Dziennik.pdf"})
    app.write_json(data / "raport.json", {"version": REPORT_VERSION, "coverage": [], "candidates": [], "evidence": []})
    file = data / "dokument.pdf"
    file.write_bytes(b"placeholder for indexed source")
    meta = {"pdf": str(file), "total": "9", "modified": str(file.stat().st_mtime_ns), "size": str(file.stat().st_size)}
    with closing(sqlite3.connect(data / "strony.sqlite")) as db, db:
        db.execute("CREATE TABLE metadata(key, value)")
        db.executemany("INSERT INTO metadata VALUES (?, ?)", meta.items())
        db.execute("CREATE TABLE pages(number, ocr, embedded, confidence, error)")
        db.executemany("INSERT INTO pages VALUES (?, ?, '', 90, NULL)",
                       [(n, QUOTE if n == 1 else f"Strona {n} czytelna.") for n in range(1, 10)])


class AnalysisTest(unittest.TestCase):
    def test_batch_boundaries_and_exact_evidence(self):
        long_text = "A" * (gemini.MAX_CHARS + 500)
        parts = list(gemini.batches({1: "x", 2: long_text, 3: ""}))
        self.assertEqual(len(parts), 3)
        self.assertEqual(parts[1][2] + parts[2][2][400:], long_text)
        batch = {"pages": {1: QUOTE}, "context": {2: "Autor Fiodor Dostojewski"}}
        row = gemini.candidate(dict(ITEM, anchor="Fiodor Dostojewski", anchor_page=2), batch, "Reymont")
        self.assertEqual(row[11], ITEM["author"])
        self.assertIn("PDF 2", row[10])
        for bad in [dict(page=2), dict(page=True), dict(author="autor nieznany"), dict(author=""),
                    dict(quote="Całą noc spędziłem nad Iliadą."), dict(anchor="Sienkiewicz"),
                    dict(anchor_page=99), dict(scope="Potwierdzone"), dict(reason=None)]:
            self.assertIsNone(gemini.candidate(dict(ITEM, **bad), batch, "Reymont"))
        report = {"evidence": [], "archive": [], "candidates": []}
        self.assertEqual(gemini.merge(report, {"rows": [row, row]}), 1)
        report["evidence"] = [[row[9], row[11], row[1], row[4], "", None, 1]]
        report["candidates"] = []
        self.assertEqual(gemini.merge(report, {"rows": [row]}), 0)

    @patch("gemini.http.client.HTTPSConnection")
    def test_google_protocol_limits_and_no_secret_in_error(self, connect):
        client = connect.return_value
        response = client.getresponse.return_value
        batch = {"pages": {1: QUOTE}, "context": {}}
        response.status = 200
        response.read.return_value = json.dumps({"candidates": [{"finishReason": "STOP", "content": {
            "parts": [{"text": json.dumps({"items": [ITEM]})}]}}]}).encode()
        self.assertEqual(gemini.request_items(KEY, "Reymont", batch), [ITEM])
        connect.assert_called_with("generativelanguage.googleapis.com", timeout=100)
        args, kwargs = client.request.call_args
        self.assertEqual(args, ("POST", "/v1beta/models/gemini-3.1-flash-lite:generateContent"))
        self.assertNotIn(KEY.encode(), kwargs["body"])
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], KEY)
        self.assertNotIn("tools", json.loads(kwargs["body"]))
        for status in (200, 400, 403, 429, 503):
            response.status = status
            response.read.return_value = KEY.encode()
            with self.assertRaises(ValueError) as error:
                gemini.request_items(KEY, "Reymont", batch)
            self.assertNotIn(KEY, str(error.exception))
        self.assertEqual(client.request.call_count, 6)

    @patch.dict(os.environ, {"GEMINI_API_KEY": ""})
    @patch("gemini.INTERVAL", 0)
    @patch("gemini.request_items")
    def test_api_opt_in_limit_resume_and_switch(self, generate):
        with tempfile.TemporaryDirectory() as temp, app.PanelServer(("127.0.0.1", 0), app.Handler) as server:
            root = Path(temp)
            prepare(root)
            server.library = app.Library(root)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            origin = f"http://127.0.0.1:{server.server_port}"
            def api(path="/api/pdf/gemini", payload=None):
                req = Request(origin + path + "?source=sample",
                              data=None if payload is None else json.dumps(payload).encode(),
                              headers={"Origin": origin, "Content-Type": "application/json"})
                with urlopen(req, timeout=4) as response:
                    return json.load(response)

            def wait():
                for _ in range(120):
                    job = api("/api/jobs")["sample"]
                    if job["status"] != "running":
                        return job
                    time.sleep(.025)
                self.fail("job did not terminate")

            try:
                plan = api()
                self.assertEqual(plan["total"], 2)
                self.assertFalse(api("/api/pdf")["gemini"]["enabled"])
                request = dict(action="run", digest=plan["digest"], consent=True, start=0, limit=1, key=KEY)
                for change in (dict(key=""), dict(consent=False), dict(limit=0), dict(digest="stale")):
                    with self.assertRaises(HTTPError) as caught:
                        api(payload={**request, **change})
                    self.assertEqual(caught.exception.code, 400)
                generate.assert_not_called()
                generate.side_effect = [[ITEM, dict(ITEM, quote="Czytałem inny tekst.")],
                                        ValueError("Limit Google"), []]
                api(payload=request)
                self.assertEqual(wait()["status"], "success")
                report = api("/api/pdf")
                self.assertEqual(report["gemini"]["rejected"], 1)
                self.assertEqual(report["candidates"][0][4], QUOTE)
                self.assertFalse(api("/api/reading-authors")["records"][0]["works"][0]["checked"])
                api(payload={"action": "local"})
                self.assertEqual(api("/api/pdf")["candidates"], [])
                api(payload={"action": "cached"})
                self.assertEqual(api("/api/pdf")["gemini"]["added"], 1)
                self.assertEqual(generate.call_count, 1)
                server.library = app.Library(root)
                self.assertEqual(api()["pending"], [{"id": 1, "first": 9, "last": 9}])
                request["start"] = 1
                api(payload=request)
                self.assertEqual(wait()["status"], "error")
                self.assertEqual(api("/api/pdf")["gemini"]["done"], 1)
                api(payload=request)
                self.assertEqual(wait()["status"], "success")
                self.assertEqual(list(generate.call_args.args[2]["pages"]), [9])
                self.assertEqual(api()["pending"], [])
                self.assertNotIn(KEY, str(api("/api/jobs")))
                for file in root.rglob("*.json"):
                    self.assertNotIn(KEY, file.read_text(encoding="utf-8"))
            finally:
                server.shutdown()
                thread.join()
