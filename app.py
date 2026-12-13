"""Lokalny panel do analizy PDF i kwerendy internetowej."""

import argparse
import csv
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unicodedata
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen
from uuid import uuid4

import pymupdf

import research


ROOT = Path(__file__).resolve().parent
APP_ID = "reymont-reads-finder"
PDF_NAME = "1883-1925 listy Reymonta z edycji zbiorowych 2.pdf"
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
LOCAL_STATUSES = (
    "Potwierdzona lektura", "Potwierdzony fragment", "Potwierdzona lektura w toku",
    "Potwierdzona lektura prasowa", "Lektura własnego utworu", "Lektura według przypisu edytorskiego",
    "Szczegółowa ocena utworu", "Cytat — zakres lektury nieustalony", "Wzmianka — zakres nieustalony",
)
REYMONT_SURNAMES = {"reymont", "rejmont", "reyment", "rejment"}
REYMONT_NAMES = {"w", "wl", "wlad", "wladyslaw", "s", "st", "stan", "stanislaw"}


def reymont_author(author):
    if not isinstance(author, str):
        return False
    text = unicodedata.normalize("NFKD", author.casefold().replace("ł", "l"))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"\([^)]*\)|\[[^]]*\]", "", text)
    for label in re.split(r"\s+(?:i|oraz|and)\s+|[;/&+]", text):
        names = re.findall(r"[a-z]+", label)
        if 1 <= len(names) <= 3 and sum(name in REYMONT_SURNAMES for name in names) == 1 and all(
            name in REYMONT_SURNAMES or name in REYMONT_NAMES for name in names
        ):
            return True
    return False


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        staged = Path(temp) / path.name
        staged.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        staged.replace(path)


def csv_data(headers, rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, delimiter=";")
    writer.writerow(headers)
    for row in rows:
        writer.writerow(
            "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@"))
            else value for value in row
        )
    return stream.getvalue().encode("utf-8-sig")


class Workspace:
    def __init__(self, path):
        self.path = path
        self.output = path / "output"
        self.source = path / "resources" / PDF_NAME
        self.manifest = path / "resources" / "zweryfikowane.json"
        self.report = self.output / "raport.json"
        self.index = self.output / "strony.sqlite"
        self.research_store = self.output / "kwerenda.json"
        self.workbook = path / "outputs" / "reymont" / "lektury-reymonta.xlsx"
        self.guard = threading.RLock()
        self.jobs = {name: {"status": "idle", "stage": "", "log": [], "revision": ""}
                     for name in ("pdf", "research")}

    def pdf_report(self):
        with self.guard:
            data = read_json(self.report) if self.report.exists() else {
                "source": self.source.name, "evidence": [], "candidates": [], "coverage": [],
            }
            data["source_available"] = self.source.is_file()
            data["workbook_available"] = self.workbook.is_file()
            data["updated"] = datetime.fromtimestamp(self.report.stat().st_mtime).isoformat() if self.report.exists() else ""
            data["review_statuses"] = LOCAL_STATUSES
            data["reymont_rows"] = [index for index, row in enumerate(data["evidence"]) if reymont_author(row[1])]
            for key, page_column, link_column in (("evidence", 6, 7), ("candidates", 0, 5), ("coverage", 0, 7)):
                for row in data[key]:
                    row[link_column] = f"{self.source.as_uri()}#page={row[page_column]}"
            return data

    def research_records(self):
        with self.guard:
            records = read_json(self.research_store) if self.research_store.exists() else read_json(
                ROOT / "resources" / "research-start.json"
            )
            return {"records": records, "configured": bool(os.environ.get("OPENAI_API_KEY")),
                    "reymont_rows": [index for index, row in enumerate(records) if reymont_author(row["author"])]}

    def start_job(self, name, target, *args):
        with self.guard:
            if self.jobs[name]["status"] == "running":
                raise ValueError("To zadanie już trwa.")
            self.jobs[name] = {"status": "running", "stage": "Przygotowanie", "log": [],
                               "revision": uuid4().hex}
            threading.Thread(target=self.run_job, args=(name, target, args), daemon=True).start()

    def run_job(self, name, target, args):
        try:
            stage = target(*args)
            status = "success"
        except Exception as exc:
            stage = str(exc) if isinstance(exc, (ValueError, OSError)) else "Nie udało się dokończyć zadania."
            self.add_log(name, stage)
            status = "error"
        with self.guard:
            self.jobs[name].update(status=status, stage=stage)

    def add_log(self, name, line):
        with self.guard:
            log = self.jobs[name]["log"]
            log.append(line[:400])
            del log[:-25]

    def execute(self, args, name=None):
        environment = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        command = [sys.executable, "-u", str(ROOT / "main.py"), *map(str, args)]
        with subprocess.Popen(
            command, cwd=self.path, env=environment, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        ) as process:
            last_line = ""
            for line in process.stdout:
                last_line = line.strip() or last_line
                if name and line.strip():
                    self.add_log(name, line.strip())
            if process.wait():
                raise ValueError(last_line or "Polecenie analizy zakończyło się błędem.")

    def run_pdf(self, mode):
        self.output.mkdir(parents=True, exist_ok=True)
        if not self.source.is_file():
            raise ValueError(f"W folderze resources brakuje pliku {PDF_NAME}.")
        with tempfile.TemporaryDirectory(prefix="analiza-", dir=self.output) as temp:
            staging = Path(temp)
            index = staging / self.index.name if mode == "full" else self.index
            staged_report = staging / self.report.name
            steps = [
                ("1/3 · OCR głównego źródła", ["index", self.source, "--index", index]),
                ("2/3 · OCR kontrolny", ["retry", "--index", index]),
                ("3/3 · Szukanie wzmianek i zapis tabeli",
                 ["export", "--index", index, "--reviewed", self.manifest, "--output", staged_report]),
            ]
            for label, args in steps:
                with self.guard:
                    self.jobs["pdf"]["stage"] = label
                self.execute(args, name="pdf")
            with self.guard:
                if mode == "full":
                    index.replace(self.index)
                staged_report.replace(self.report)
        return "Analiza zakończona. Tabela została odświeżona."

    def save_pdf_evidence(self, data):
        record = {}
        for field in ("title", "author", "status", "quote", "location", "note"):
            value = data.get(field, "")
            if not isinstance(value, str) or len(value) > 4000:
                raise ValueError("Sprawdź długość pól formularza.")
            record[field] = value.strip()
        if not all(record[field] for field in ("title", "quote", "location")):
            raise ValueError("Podaj tytuł, cytat i lokalizację w źródle.")
        if record["status"] not in LOCAL_STATUSES:
            raise ValueError("Wybierz prawidłowy status wzmianki.")
        for field in ("page", "printed"):
            value = data.get(field)
            if field == "printed" and value is None:
                record[field] = None
                continue
            if type(value) is not int or value < 1:
                raise ValueError("Numery stron powinny być dodatnimi liczbami całkowitymi.")
            record[field] = value
        with self.guard:
            if self.jobs["pdf"]["status"] == "running":
                raise ValueError("Zaczekaj na zakończenie analizy PDF.")
            if not self.index.is_file():
                raise ValueError("Najpierw uruchom analizę PDF.")
            manifest = read_json(self.manifest)
            manifest["evidence"].append(record)
            with tempfile.TemporaryDirectory(dir=self.output) as temp:
                staged_manifest = Path(temp) / self.manifest.name
                staged_report = Path(temp) / self.report.name
                write_json(staged_manifest, manifest)
                self.execute(["export", "--index", self.index, "--reviewed", staged_manifest, "--output", staged_report])
                staged_manifest.replace(self.manifest)
                staged_report.replace(self.report)

    def add_web_records(self, records):
        with self.guard:
            stored = self.research_records()["records"]
            keys = {(record["title"].casefold(), record["url"], record["quote"]) for record in stored}
            count = 0
            for record in records:
                key = (record["title"].casefold(), record["url"], record["quote"])
                if key in keys:
                    continue
                stored.append({**record, "id": uuid4().hex})
                keys.add(key)
                count += 1
            if count:
                write_json(self.research_store, stored)
            return count

    def update_web_status(self, identifier, status):
        if status not in research.STATUSES:
            raise ValueError("Wybierz prawidłowy status wzmianki.")
        with self.guard:
            records = self.research_records()["records"]
            for record in records:
                if record["id"] == identifier:
                    record["status"] = status
                    write_json(self.research_store, records)
                    return
        raise ValueError("Nie znaleziono tej wzmianki.")

    def run_research(self, query, key):
        with self.guard:
            self.jobs["research"]["stage"] = "Przeszukiwanie i sprawdzanie źródeł"
        records = research.run_web_search(query, key)
        count = self.add_web_records(records)
        return f"Kwerenda zakończona. Dodano {count} nowych tropów z odsyłaczami."


class Handler(BaseHTTPRequestHandler):
    def allowed_host(self):
        port = self.server.server_port
        return self.headers.get("Host", "") in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def send_data(self, status, content, content_type, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, data, status=200):
        self.send_data(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def send_csv(self, filename, headers, rows):
        self.send_data(200, csv_data(headers, rows), "text/csv; charset=utf-8",
                       {"Content-Disposition": f'attachment; filename="{filename}"'})

    def send_pdf(self, file):
        size = file.stat().st_size
        first, last = 0, size - 1
        requested = self.headers.get("Range")
        if requested:
            match = re.fullmatch(r"bytes=(\d{0,16})-(\d{0,16})", requested)
            if match and match[1]:
                first = int(match[1])
                last = min(last, int(match[2])) if match[2] else last
            elif match and match[2] and int(match[2]):
                first = max(0, size - int(match[2]))
            else:
                first = size
            if not 0 <= first <= last < size:
                self.send_data(416, b"", "application/pdf", {"Content-Range": f"bytes */{size}"})
                return
        self.send_response(206 if requested else 200)
        self.send_header("Content-Type", "application/pdf")
        self.send_header("Content-Length", str(last - first + 1))
        self.send_header("Accept-Ranges", "bytes")
        if requested:
            self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
        self.end_headers()
        with file.open("rb") as stream:
            stream.seek(first)
            remaining = last - first + 1
            while remaining:
                data = stream.read(min(remaining, 1024 * 1024))
                if not data:
                    break
                self.wfile.write(data)
                remaining -= len(data)

    def do_GET(self):
        if not self.allowed_host():
            self.send_json({"error": "Panel jest dostępny lokalnie."}, 403)
            return
        request = urlsplit(self.path)
        path = request.path
        hide_reymont = parse_qs(request.query).get("hide_reymont") == ["1"]
        workspace = self.server.workspace
        try:
            if path in STATIC:
                file, content_type = STATIC[path]
                self.send_data(200, (ROOT / "ui" / file).read_bytes(), content_type, {
                    "Content-Security-Policy": "default-src 'self'; base-uri 'none'; frame-ancestors 'none'",
                })
            elif path == "/api/health":
                self.send_json({"app": APP_ID})
            elif path == "/api/pdf":
                self.send_json(workspace.pdf_report())
            elif path == "/api/research":
                self.send_json(workspace.research_records())
            elif path == "/api/jobs":
                with workspace.guard:
                    self.send_json(workspace.jobs)
            elif path == "/source.pdf" and workspace.source.is_file():
                self.send_pdf(workspace.source)
            elif re.fullmatch(r"/scan/[0-9]{1,6}\.png", path) and workspace.source.is_file():
                number = int(Path(path).stem)
                with pymupdf.open(workspace.source) as doc:
                    if not 1 <= number <= doc.page_count:
                        self.send_json({"error": "Brak takiej strony PDF."}, 404)
                        return
                    png = doc[number - 1].get_pixmap(dpi=120, alpha=False).tobytes("png")
                self.send_data(200, png, "image/png")
            elif path == "/download/pdf.csv":
                report = workspace.pdf_report()
                excluded = set(report["reymont_rows"]) if hide_reymont else set()
                self.send_csv("lektury-reymonta-pdf.csv",
                              ["Tytuł", "Autor", "Status", "Cytat", "List / okoliczność",
                               "Strona drukowana", "Strona PDF", "Odsyłacz", "Uwagi"],
                              (row for index, row in enumerate(report["evidence"]) if index not in excluded))
            elif path == "/download/tropy.csv":
                self.send_csv("tropy-reymonta.csv",
                              ["Strona PDF", "Typ", "Odczyt", "Dopasowanie", "Kontekst", "Odsyłacz", "Ocena"],
                              workspace.pdf_report()["candidates"])
            elif path == "/download/pokrycie.csv":
                self.send_csv("pokrycie-reymonta.csv",
                              ["Strona PDF", "Status", "Znaki OCR", "Znaki PDF", "Ocena OCR",
                               "Znaki kontroli", "Ocena kontroli", "Odsyłacz"],
                              workspace.pdf_report()["coverage"])
            elif path == "/download/research.csv":
                result = workspace.research_records()
                excluded = set(result["reymont_rows"]) if hide_reymont else set()
                headers = ["Tytuł", "Autor", "Cytat", "Źródło", "Lokalizacja", "URL", "Uwagi", "Status"]
                labels = {"candidate": "Do sprawdzenia", "verified": "Sprawdzone", "rejected": "Odrzucone"}
                self.send_csv("lektury-reymonta-internet.csv", headers, [
                    [record[field] for field in research.FIELDS] + [labels[record["status"]]]
                    for index, record in enumerate(result["records"]) if index not in excluded
                ])
            elif path == "/download/pilot.xlsx" and workspace.workbook.is_file():
                self.send_data(200, workspace.workbook.read_bytes(),
                               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                               {"Content-Disposition": 'attachment; filename="lektury-reymonta-pilot.xlsx"'})
            elif path == "/algorytm.png":
                self.send_data(200, (ROOT / "docs" / "schemat-algorytmu.png").read_bytes(), "image/png")
            elif path == "/instrukcja.html":
                self.send_data(200, (ROOT / "docs" / "instrukcja-obslugi-reymont.html").read_bytes(),
                               "text/html; charset=utf-8", {
                                   "Content-Security-Policy": "default-src 'none'; img-src data:; "
                                   "script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                   "base-uri 'none'; frame-ancestors 'none'",
                               })
            else:
                self.send_json({"error": "Nie znaleziono zasobu."}, 404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (OSError, ValueError):
            self.send_json({"error": "Nie udało się odczytać danych panelu."}, 500)

    def do_POST(self):
        if not self.allowed_host() or self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
            self.send_json({"error": "Żądanie spoza lokalnego panelu."}, 403)
            return
        workspace = self.server.workspace
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 65536 or self.headers.get_content_type() != "application/json":
                raise ValueError("Nieprawidłowy formularz.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Nieprawidłowy formularz.")
            path = urlsplit(self.path).path
            if path == "/api/pdf/run":
                mode = data.get("mode", "resume")
                if mode not in {"resume", "full"}:
                    raise ValueError("Nieznany tryb uruchomienia.")
                workspace.start_job("pdf", workspace.run_pdf, mode)
            elif path == "/api/pdf/evidence":
                workspace.save_pdf_evidence(data)
            elif path == "/api/research/evidence":
                record = research.clean_record(data)
                status = data.get("status", "candidate")
                if status not in {"verified", "candidate"}:
                    raise ValueError("Nieprawidłowy status wzmianki.")
                if not workspace.add_web_records([{**record, "status": status}]):
                    raise ValueError("Ten cytat i źródło są już zapisane.")
            elif path == "/api/research/status":
                workspace.update_web_status(data.get("id"), data.get("status"))
            elif path == "/api/research/run":
                query = data.get("query", "")
                if not isinstance(query, str) or not query.strip() or len(query) > 500:
                    raise ValueError("Wpisz zapytanie do 500 znaków.")
                key = os.environ.get("OPENAI_API_KEY")
                if not key:
                    raise ValueError("Automatyczna kwerenda wymaga OPENAI_API_KEY.")
                workspace.start_job("research", workspace.run_research, query.strip(), key)
            else:
                self.send_json({"error": "Nie znaleziono zasobu."}, 404)
                return
            self.send_json({"ok": True})
        except (ValueError, TypeError) as exc:
            self.send_json({"error": str(exc)}, 400)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except OSError:
            self.send_json({"error": "Nie udało się zapisać danych panelu."}, 500)


class PanelServer(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def open_panel_and_guide(url):
    webbrowser.open_new_tab(url)
    webbrowser.open_new_tab(f"{url}instrukcja.html")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--workspace", type=Path, default=ROOT)
    parser.add_argument("--open", action="store_true", help="Otwórz panel i instrukcję w przeglądarce")
    args = parser.parse_args()
    try:
        server = PanelServer(("127.0.0.1", args.port), Handler)
    except OSError:
        url = f"http://127.0.0.1:{args.port}/"
        if args.open:
            try:
                with urlopen(f"{url}api/health", timeout=2) as response:
                    same_app = json.load(response).get("app") == APP_ID
            except (URLError, TimeoutError, ValueError, AttributeError):
                same_app = False
            if same_app:
                open_panel_and_guide(url)
                return
        raise SystemExit(f"Nie można uruchomić panelu na porcie {args.port}. Wybierz inny port przez --port.")
    with server:
        server.workspace = Workspace(args.workspace.resolve())
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Panel Lektury Reymonta: {url}", flush=True)
        if args.open:
            open_panel_and_guide(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
