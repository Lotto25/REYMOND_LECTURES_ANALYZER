import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

import pymupdf

from app import Handler, Library, PanelServer


def scanned_pdf(sentence):
    with pymupdf.open() as original, pymupdf.open() as document:
        text_page = original.new_page(width=595, height=420)
        text_page.insert_text((37, 100), sentence, fontsize=22, fontname="cobo")
        scanned = document.new_page(width=595, height=420)
        scanned.insert_image(scanned.rect, pixmap=text_page.get_pixmap(dpi=144))
        assert not scanned.get_text()
        return document.tobytes(deflate=True)


class ProfileFlowTest(unittest.TestCase):
    def test_scans_and_verified_quotes_stay_with_their_author_and_source(self):
        with tempfile.TemporaryDirectory() as temporary, PanelServer(("127.0.0.1", 0), Handler) as server:
            path = Path(temporary)
            server.library = Library(path)
            origin = f"http://127.0.0.1:{server.server_port}"
            thread = threading.Thread(target=server.serve_forever)
            thread.start()

            def request(endpoint, params=None, payload=None, binary=False):
                target = origin + endpoint + ("?" + urlencode(params) if params else "")
                headers = {"Origin": origin}
                if isinstance(payload, bytes):
                    headers.update({"Content-Type": "application/pdf", "X-PDF-Name": quote("Próba.pdf")})
                elif payload is not None:
                    headers["Content-Type"] = "application/json"
                    payload = json.dumps(payload).encode()
                with urlopen(Request(target, data=payload, headers=headers), timeout=15) as response:
                    return response.read() if binary else json.load(response)

            try:
                authors = request("/api/authors")
                self.assertEqual(authors[0]["id"], "reymont")
                self.assertEqual(request("/api/sources"), [])
                mickiewicz = request("/api/authors", payload={"name": "Adam Mickiewicz"})["id"]
                subject = {"author": mickiewicz}
                self.assertEqual(request("/api/research", subject)["records"], [])
                iliad = scanned_pdf('Mickiewicz czyta "Iliade" w Lozannie.')
                faust = scanned_pdf('Mickiewicz czyta "Fausta" Goethego.')
                legend = scanned_pdf('Reymont czyta "Legende" w domu.')
                first = request("/api/sources/upload", subject, iliad)["id"]
                second = request("/api/sources/upload", subject, faust)["id"]
                reymont = request("/api/sources/upload", payload=legend)["id"]
                self.assertEqual(request("/api/sources/upload", subject, iliad)["id"], first)
                with self.assertRaises(HTTPError) as rejected:
                    request("/api/sources/download", subject, {"url": origin + "/source.pdf"})
                self.assertEqual(rejected.exception.code, 400)
                with self.assertRaises(HTTPError) as rejected:
                    request("/api/sources/upload", subject, b"this is not a PDF")
                self.assertEqual(rejected.exception.code, 400)

                stop = time.monotonic() + 100
                while time.monotonic() < stop:
                    jobs = request("/api/jobs", subject)
                    legacy_jobs = request("/api/jobs")
                    states = [jobs[first], jobs[second], legacy_jobs[reymont]]
                    if all(job["status"] == "success" for job in states) or any(job["status"] == "error" for job in states):
                        break
                    time.sleep(0.35)
                self.assertEqual([job["status"] for job in states], ["success"] * 3, states)
                self.assertEqual({source["id"] for source in request("/api/sources", subject)}, {first, second})
                self.assertEqual({source["id"] for source in request("/api/sources")}, {reymont})
                first_source = {**subject, "source": first}
                first_report = request("/api/pdf", first_source)
                self.assertEqual(first_report["evidence"], [])
                self.assertEqual(first_report["coverage"][0][3], 0)
                self.assertGreater(first_report["coverage"][0][2], 0)
                self.assertTrue(any("iliad" in row[3].casefold() and row[0] == 1 for row in first_report["candidates"]), first_report)
                second_report = request("/api/pdf", {**subject, "source": second})
                self.assertTrue(any("fausta" in row[3].casefold() for row in second_report["candidates"]))
                self.assertEqual(second_report["candidates"][0][11], "Johann Wolfgang Goethe")
                self.assertEqual(request("/api/pdf", {"source": reymont})["candidates"], [])
                self.assertEqual(request("/source.pdf", first_source, binary=True), iliad)
                self.assertTrue(request("/scan/1.png", first_source, binary=True).startswith(b"\x89PNG"))
                request("/api/pdf/evidence", first_source, {"title": "Iliada", "author": "Homer",
                        "status": "Potwierdzona lektura", "quote": "Mickiewicz czyta \"Iliade\" w Lozannie.",
                        "location": "Strona testowa", "page": 1})
                evidence = request("/download/pdf.csv", first_source, binary=True).decode("utf-8-sig")
                self.assertIn("Iliada", evidence)
                self.assertIn("Adam Mickiewicz", evidence)
                authors = request("/api/reading-authors", subject)["records"]
                self.assertEqual(authors[0]["name"], "Homer")
                self.assertEqual(len(authors[0]["works"]), 1)
                self.assertEqual(len(request("/api/reading-authors", first_source)["records"]), 1)
                self.assertNotIn("Goethe", request("/download/autorzy-lektur.csv", first_source, binary=True).decode())
                self.assertEqual(request("/api/pdf", first_source)["candidates"], [])
                self.assertEqual(authors[0]["works"][0]["page"], 1)
                self.assertEqual(authors[0]["works"][0]["title"], "Iliada")
                self.assertIn(f"source={first}", authors[0]["works"][0]["url"])
                self.assertNotIn("Homer", [row["name"] for row in request("/api/reading-authors")["records"]])
                self.assertEqual(request("/api/pdf", {**subject, "source": second})["evidence"], [])
                self.assertIn(b"Badany autor", request("/", binary=True))
                self.assertIn(b"instrukcja", request("/instrukcja.html", binary=True).lower())
                reopened = Library(path).workspace(mickiewicz)
                self.assertEqual(reopened.pdf_report(reopened.source(first))["evidence"][0][0], "Iliada")
            finally:
                server.shutdown()
                thread.join()
