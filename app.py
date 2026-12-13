"""Lokalny panel do analizy PDF i kwerendy internetowej."""

import argparse
import csv
import hashlib
import http.client
import io
import json
import os
import queue
import re
import socket
import subprocess
import sys
import tempfile
import threading
import unicodedata
import webbrowser
from datetime import datetime
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, quote, unquote, urlencode, urljoin, urlsplit
from urllib.request import urlopen
from uuid import uuid4

import pymupdf

import gemini
import research
from evidence import (REPORT_VERSION, PROBABLE, SCOPES, UNKNOWN_TITLE,
                      canonical_name, named_author, reviewed_scope, same_passage, words)
from pdf_download import download_pdf


ROOT = Path(__file__).resolve().parent
APP_ID = "reymont-reads-finder"
PDF_NAME = "1883-1925 listy Reymonta z edycji zbiorowych 2.pdf"
DEFAULT_AUTHOR = "Władysław Stanisław Reymont"
MAX_PDF_SIZE = 2 * 1024**3
PDF_ACCESS = research.PDF_ACCESS
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
LOCAL_STATUSES = (
    "Potwierdzona lektura", "Potwierdzony fragment", "Potwierdzona lektura w toku",
    "Potwierdzona lektura prasowa", "Lektura własnego utworu", "Lektura według przypisu edytorskiego",
    "Szczegółowa ocena utworu", "Cytat — zakres lektury nieustalony", *SCOPES,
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


def author_key(name):
    folded = unicodedata.normalize("NFKD", name.casefold().replace("ł", "l"))
    return " ".join(re.findall(r"[^\W\d_]+", "".join(c for c in folded if not unicodedata.combining(c))))


def subject_author(author, subject):
    if subject == DEFAULT_AUTHOR:
        return reymont_author(author)
    if not isinstance(author, str):
        return False
    name = author_key(subject).split()
    return any(author_key(part).split() in (name, name[-1:], [name[-1], *name[:-1]])
               for part in re.split(r"\s+(?:i|oraz|and)\s+|[;/&+]", author, flags=re.IGNORECASE))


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


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    file: Path
    output: Path
    manifest: Path
    url: str = ""

    @property
    def report(self):
        return self.output / "raport.json"

    @property
    def index(self):
        return self.output / "strony.sqlite"

    @property
    def gemini_cache(self):
        return self.output / "gemini.json"

    def report_options(self, author):
        return ["--author", author]

class Library:
    def __init__(self, path):
        self.path = path
        self.guard = threading.RLock()
        self.profiles = path / "output" / "autorzy"
        self.tasks = queue.Queue()
        self.workspaces = {"reymont": Workspace(path, "reymont", DEFAULT_AUTHOR, self.tasks)}
        for profile in sorted(self.profiles.glob("*/autor.json")):
            data = read_json(profile)
            self.workspaces[profile.parent.name] = Workspace(path, profile.parent.name, data["name"], self.tasks)
        threading.Thread(target=self.process_sources, daemon=True).start()
        for workspace in self.workspaces.values():
            workspace.list_sources()

    def process_sources(self):
        while True:
            workspace, source, mode = self.tasks.get()
            try:
                with workspace.guard:
                    workspace.jobs[source.id].update(status="running", stage="Przygotowanie")
                workspace.run_job(source.id, workspace.run_pdf, (source, mode))
            finally:
                self.tasks.task_done()

    def list_authors(self):
        with self.guard:
            return [{"id": key, "name": value.author} for key, value in self.workspaces.items()]

    def workspace(self, author):
        with self.guard:
            if author not in self.workspaces:
                raise ValueError("Nie znaleziono tego autora.")
            return self.workspaces[author]

    def add_author(self, name):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120 or not author_key(name):
            raise ValueError("Podaj imię i nazwisko lub nazwisko autora.")
        name = " ".join(name.split())
        key = author_key(name)
        with self.guard:
            for identifier, workspace in self.workspaces.items():
                if key == author_key(workspace.author) or (identifier == "reymont" and reymont_author(name)):
                    return {"id": identifier, "name": workspace.author}
            identifier = uuid4().hex
            write_json(self.profiles / identifier / "autor.json", {"name": name})
            self.workspaces[identifier] = Workspace(self.path, identifier, name, self.tasks)
            return {"id": identifier, "name": name}


class Workspace:
    def __init__(self, path, identifier, author, tasks):
        self.path = path
        self.id = identifier
        self.author = author
        self.tasks = tasks
        self.output = path / "output" if identifier == "reymont" else path / "output" / "autorzy" / identifier
        self.legacy = Source("pdf", PDF_NAME, path / "resources" / PDF_NAME, self.output,
                             path / "resources" / "zweryfikowane.json")
        self.sources_dir = self.output / "zrodla"
        self.research_store = self.output / "kwerenda.json"
        self.workbook = path / "outputs" / "reymont" / "lektury-reymonta.xlsx"
        self.guard = threading.RLock()
        self.checked_versions = set()
        self.gemini_stops = {}
        self.jobs = {"research": {"status": "idle", "stage": "", "log": [], "revision": ""}}

    def sources(self):
        sources = {}
        if self.id == "reymont":
            if self.legacy.file.is_file() or self.legacy.report.is_file():
                sources[self.legacy.id] = self.legacy
            resources = self.path / "resources"
            for path in sorted(resources.glob("*")):
                if path == self.legacy.file or path.suffix.lower() != ".pdf" or not path.is_file():
                    continue
                identifier = "plik-" + hashlib.sha256(unicodedata.normalize("NFC", path.name).encode()).hexdigest()
                output = self.sources_dir / identifier
                sources[identifier] = Source(identifier, path.name, path, output, output / "cytaty.json")
        for metadata in sorted(self.sources_dir.glob("*/zrodlo.json")):
            data = read_json(metadata)
            output = metadata.parent
            identifier = output.name
            sources[identifier] = Source(identifier, data["name"], output / "dokument.pdf", output,
                                         output / "cytaty.json", data.get("url", ""))
        return sources

    def source(self, identifier):
        if identifier == "pdf" and self.id == "reymont":
            return self.legacy
        try:
            return self.sources()[identifier]
        except KeyError:
            raise ValueError("Nie znaleziono tego źródła PDF.") from None

    def list_sources(self):
        with self.guard:
            result = []
            for source in self.sources().values():
                has_file = source.file.is_file()
                has_report = source.report.is_file()
                if has_file and source.id not in self.jobs and source.id not in self.checked_versions:
                    if not has_report or read_json(source.report).get("version") != REPORT_VERSION:
                        self.start_pdf(source, "resume")
                    else:
                        self.checked_versions.add(source.id)
                status = self.jobs.get(source.id, {}).get("status", "success" if has_report else "idle")
                result.append({"id": source.id, "name": source.name, "status": status, "available": has_file})
            return result

    def import_pdf(self, stream, length, name, url=""):
        self.output.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="import-", dir=self.output) as temp:
            staged = Path(temp) / "dokument.pdf"
            digest = hashlib.sha256()
            size = 0
            with staged.open("wb") as file:
                while length is None or size < length:
                    chunk = stream.read(min(1024**2, length - size) if length is not None else 1024**2)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > MAX_PDF_SIZE:
                        raise ValueError("Ten PDF przekracza limit 2 GB.")
                    digest.update(chunk)
                    file.write(chunk)
            if length is not None and size != length:
                raise ValueError("Transfer PDF przerwano. Spróbuj ponownie.")
            with staged.open("rb") as file:
                if b"%PDF-" not in file.read(1024):
                    raise ValueError("Adres lub plik nie prowadzi bezpośrednio do PDF. Pobierz PDF i użyj „Dodaj PDF”.")
            try:
                with PDF_ACCESS, pymupdf.open(staged) as document:
                    if not document.is_pdf or document.needs_pass or not document.page_count:
                        raise ValueError("Wybierz PDF ze stronami, który można otworzyć bez hasła.")
            except pymupdf.FileDataError as exc:
                raise ValueError("PDF jest uszkodzony lub niekompletny.") from exc
            identifier = digest.hexdigest()
            name = unicodedata.normalize("NFC", name.replace("\\", "/").split("/")[-1]).strip()[:240]
            if not name or not name.lower().endswith(".pdf"):
                name = "Dokument z internetu.pdf" if url else "Dokument.pdf"
            with self.guard:
                if self.id == "reymont" and name == PDF_NAME:
                    if not self.legacy.file.is_file():
                        self.legacy.file.parent.mkdir(parents=True, exist_ok=True)
                        staged.replace(self.legacy.file)
                        if not self.legacy.report.is_file():
                            self.start_pdf(self.legacy, "resume")
                        return self.legacy.id
                    with self.legacy.file.open("rb") as file:
                        if hashlib.file_digest(file, "sha256").hexdigest() == identifier:
                            return self.legacy.id
                output = self.sources_dir / identifier
                metadata = output / "zrodlo.json"
                document = output / "dokument.pdf"
                if not document.is_file():
                    output.mkdir(parents=True, exist_ok=True)
                    staged.replace(document)
                if not metadata.is_file():
                    write_json(metadata, {"name": name, "url": url})
                elif url:
                    saved = read_json(metadata)
                    if not saved.get("url"):
                        write_json(metadata, {**saved, "url": url})
                source = self.source(identifier)
                if not source.report.is_file() and self.jobs.get(identifier, {}).get("status") not in {"queued", "running"}:
                    self.start_pdf(source, "resume")
                return identifier

    def pdf_report(self, source):
        with self.guard:
            data = read_json(source.report) if source.report.exists() else {
                "evidence": [], "candidates": [], "coverage": [],
            }
            data["archive"] = []
            evidence = []
            for row in data["evidence"]:
                scope = reviewed_scope(row[1], row[2])
                if scope:
                    evidence.append([*row, scope])
                else:
                    data["archive"].append(row)
            data["evidence"] = evidence
            if data.get("version") != REPORT_VERSION:
                data["candidates"] = []
            cache = self.gemini_state(source)
            added = gemini.merge(data, cache) if cache["enabled"] else 0
            data["gemini"] = {"enabled": cache["enabled"], "done": len(cache["done"]),
                              "total": cache["total"], "added": added, "rejected": cache["rejected"],
                              "ready": source.index.is_file() and source.report.is_file() and source.file.is_file()}
            data["source"] = source.name
            data["source_url"] = source.url
            data["source_available"] = source.file.is_file()
            data["workbook_available"] = self.id == "reymont" and source.id == "pdf" and self.workbook.is_file()
            data["updated"] = datetime.fromtimestamp(source.report.stat().st_mtime).isoformat() if source.report.exists() else ""
            data["review_statuses"] = LOCAL_STATUSES
            data["reymont_rows"] = [index for index, row in enumerate(data["evidence"]) if subject_author(row[1], self.author)]
            data["own_candidate_rows"] = [index for index, row in enumerate(data["candidates"])
                                          if len(row) > 11 and subject_author(row[11], self.author)]
            for key, page_column, link_column in (("evidence", 6, 7), ("archive", 6, 7), ("candidates", 0, 5), ("coverage", 0, 7)):
                for row in data[key]:
                    row[link_column] = f"{source.file.as_uri()}#page={row[page_column]}"
            return data

    def research_records(self, include_archive=False):
        with self.guard:
            records = []
            if self.research_store.exists():
                records = read_json(self.research_store)
            elif self.id == "reymont":
                records = read_json(ROOT / "resources" / "research-start.json")
            if not include_archive:
                records = [row for row in records if named_author(row.get("author"))]
            return {"records": records, "scopes": SCOPES, "configured": bool(os.environ.get("OPENAI_API_KEY")),
                    "reymont_rows": [index for index, row in enumerate(records) if subject_author(row["author"], self.author)]}

    def reading_authors(self, selected=""):
        authors = {}

        def add(name, title, quote_text, scope, checked, reason, source, location, page, url):
            if not named_author(name) or scope not in SCOPES or not quote_text:
                return
            name = self.author if subject_author(name, self.author) else canonical_name(name)
            group = authors.setdefault(author_key(name), {"name": name, "works": []})
            reference = {"source": source, "location": location, "page": page, "url": url}
            entry = {**reference, "title": title or UNKNOWN_TITLE, "quote": quote_text, "status": scope,
                     "checked": checked, "reason": reason, "references": [reference]}
            for work in group["works"]:
                if words(work["title"]) != words(entry["title"]):
                    continue
                if work["url"] != url and min(len(words(quote_text).split()), len(words(work["quote"]).split())) < 7:
                    continue
                if not same_passage(work["quote"], quote_text):
                    continue
                refs = work["references"]
                if reference not in refs:
                    refs.append(reference)
                if checked and not work["checked"]:
                    work.update(entry, references=refs)
                return
            group["works"].append(entry)

        with self.guard:
            sources = [self.source(selected)] if selected else self.sources().values()
            for source in sources:
                if not source.report.is_file():
                    continue
                report = self.pdf_report(source)
                query = urlencode({"author": self.id, "source": source.id})
                path = f"/source.pdf?{query}" if source.file.is_file() else ""
                for title, name, status, excerpt, location, printed, page, _, note, scope in report["evidence"]:
                    if printed:
                        location += f" · strona drukowana {printed}"
                    reason = " · ".join(filter(None, (status if status != scope else "", note)))
                    add(name, title, excerpt, scope, True, reason, source.name,
                        location, page, f"{path}#page={page}" if path else "")
                for row in report["candidates"]:
                    page = row[0]
                    add(row[11], row[9], row[4], row[1], False, row[8], source.name, row[10], page,
                        f"{path}#page={page}" if path else "")
            if not selected:
                for record in self.research_records()["records"]:
                    if record["status"] == "verified":
                        add(record["author"], record["title"], record["quote"], record.get("scope", PROBABLE),
                            True, record["note"], record["source"], record["location"], None, record["url"])

        result = list(authors.values())
        for author in result:
            works = author["works"]
            works.sort(key=lambda row: (SCOPES.index(row["status"]), not row["checked"]))
            author["checked"] = sum(row["checked"] for row in works)
            author["status"] = works[0]["status"]
        result.sort(key=lambda row: (SCOPES.index(row["status"]), -row["checked"], author_key(row["name"])))
        own_rows = [index for index, row in enumerate(result) if subject_author(row["name"], self.author)]
        return {"records": result, "reymont_rows": own_rows}

    def start_pdf(self, source, mode):
        with self.guard:
            if not source.file.is_file():
                raise ValueError("Brakuje wybranego PDF.")
            if self.jobs.get(source.id, {}).get("status") in {"queued", "running"}:
                raise ValueError("Analiza tego źródła już trwa lub jest w kolejce.")
            self.jobs[source.id] = {"status": "queued", "stage": "W kolejce do analizy", "log": [],
                                    "revision": uuid4().hex}
            self.tasks.put((self, source, mode))

    def start_job(self, name, target, *args):
        with self.guard:
            if self.jobs.get(name, {}).get("status") in {"queued", "running"}:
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
        command = [sys.executable, "-X", "utf8", "-u", str(ROOT / "main.py"), *map(str, args)]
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

    def run_pdf(self, source, mode):
        source.output.mkdir(parents=True, exist_ok=True)
        if not source.file.is_file():
            raise ValueError(f"Brakuje pliku {source.name}.")
        if not source.manifest.is_file():
            write_json(source.manifest, {"source": source.file.name, "evidence": []})
        with tempfile.TemporaryDirectory(prefix="analiza-", dir=source.output) as temp:
            staging = Path(temp)
            index = staging / source.index.name if mode == "full" else source.index
            staged_report = staging / source.report.name
            steps = [
                ("1/3 · OCR stron PDF", ["index", source.file, "--index", index]),
                ("2/3 · OCR kontrolny", ["retry", "--index", index]),
                ("3/3 · Szukanie wzmianek i zapis tabeli",
                 ["export", "--index", index, "--reviewed", source.manifest, "--output", staged_report,
                  *source.report_options(self.author)]),
            ]
            for label, args in steps:
                with self.guard:
                    self.jobs[source.id]["stage"] = label
                self.execute(args, name=source.id)
            with self.guard:
                if mode == "full":
                    index.replace(source.index)
                staged_report.replace(source.report)
                if source.gemini_cache.exists():
                    # Invalidate results if the page text changed during OCR.
                    try:
                        digest, _, _ = gemini.plan(source, self.author)
                    except ValueError:
                        digest = ""
                    if self.gemini_state(source).get("digest") != digest:
                        write_json(source.gemini_cache, {})
        return "Analiza zakończona. Tabela została odświeżona."

    def gemini_state(self, source, digest=None):
        cache = read_json(source.gemini_cache) if source.gemini_cache.is_file() else {}
        if (cache.get("version") != gemini.VERSION or cache.get("reader") != self.author
                or cache.get("model") != gemini.MODEL or (digest and cache.get("digest") != digest)):
            cache = {"version": gemini.VERSION, "reader": self.author, "model": gemini.MODEL,
                     "digest": digest, "enabled": False, "done": [], "total": 0, "rows": [], "rejected": 0}
        return cache

    def gemini_plan(self, source):
        with self.guard:
            if self.jobs.get(source.id, {}).get("status") in {"running", "queued"}:
                raise ValueError("Poczekaj na zakończenie bieżącej analizy PDF.")
            digest, series, skipped = gemini.plan(source, self.author)
            cache = self.gemini_state(source, digest)
            cache["total"] = len(series)
            pending = [i for i in range(len(series)) if i not in cache["done"]]
            return cache, series, skipped, pending

    def gemini_preview(self, source):
        cache, series, skipped, pending = self.gemini_plan(source)
        ranges = [{"id": i, "first": min(series[i]["pages"]), "last": max(series[i]["pages"])}
                  for i in pending]
        return {"model": gemini.MODEL, "digest": cache["digest"], "total": len(series), "skipped": skipped,
                "pending": ranges, "configured": bool(os.environ.get("GEMINI_API_KEY"))}

    def gemini_action(self, source, data):
        action = data.get("action")
        with self.guard:
            if action == "pause":
                stop = self.gemini_stops.get(source.id)
                if not stop:
                    raise ValueError("Brak trwającej analizy Gemini.")
                stop.set()
                return
            if self.jobs.get(source.id, {}).get("status") in {"running", "queued"}:
                raise ValueError("Trwa już analiza tego PDF.")
            if action in ("local", "cached"):
                cache = self.gemini_state(source)
                if not cache["done"]:
                    raise ValueError("Brak zapisanych wyników Gemini.")
                cache["enabled"] = action == "cached"
                write_json(source.gemini_cache, cache)
                self.jobs[source.id] = {"revision": uuid4().hex, "status": "success", "log": [],
                                        "stage": "Zmieniono tryb. Nie wysłano danych."}
                return
            if action != "run" or data.get("consent") is not True:
                raise ValueError("Potwierdź wysłanie tekstu wybranego źródła do Google.")
            key = data.get("key") or os.environ.get("GEMINI_API_KEY", "")
            if not isinstance(key, str) or not re.fullmatch(r"[!-~]{8,512}", key.strip()):
                raise ValueError("Wprowadź poprawny klucz Gemini API z Google AI Studio.")
            cache, series, _, pending = self.gemini_plan(source)
            start, limit = data.get("start"), data.get("limit")
            if (data.get("digest") != cache["digest"] or type(start) is not int or start not in pending
                    or type(limit) is not int or not 1 <= limit <= len(series)):
                raise ValueError("Odśwież plan analizy i sprawdź liczbę zapytań.")
            selected = pending[pending.index(start):][:limit]
            stop = self.gemini_stops[source.id] = threading.Event()
            self.start_job(source.id, self.run_gemini, source, cache, series, selected, stop, key.strip())
            self.jobs[source.id]["gemini"] = True

    def run_gemini(self, source, cache, series, selected, stop, key):
        try:
            for step, i in enumerate(selected):
                if stop.is_set() or (step and stop.wait(gemini.INTERVAL)):
                    break
                batch = series[i]
                span = f'PDF {min(batch["pages"])}–{max(batch["pages"])}'
                with self.guard:
                    self.jobs[source.id]["stage"] = f"Gemini · {step + 1}/{len(selected)} · {span}"
                items = gemini.request_items(key, self.author, batch)
                rows = [r for item in items if (r := gemini.candidate(item, batch, self.author))]
                cache["enabled"] = True
                cache["done"].append(i)
                cache["rows"].extend(rows)
                cache["rejected"] += len(items) - len(rows)
                with self.guard:
                    write_json(source.gemini_cache, cache)
                    self.jobs[source.id]["completed_batches"] = len(cache["done"])
                    self.add_log(source.id, f"{span} · zgodne z tekstem {len(rows)}, odrzucone {len(items)-len(rows)}.")
            label = "Wstrzymano" if stop.is_set() else "Zakończono zlecenie"
            return f"{label} · Gemini · zapisano {len(cache['done'])}/{len(series)} partii dokumentu."
        finally:
            with self.guard:
                self.gemini_stops.pop(source.id, None)

    def save_pdf_evidence(self, source, data):
        record = {}
        for field in ("title", "author", "status", "quote", "location", "note"):
            value = data.get(field, "")
            if not isinstance(value, str) or len(value) > 4000:
                raise ValueError("Sprawdź długość pól formularza.")
            record[field] = value.strip()
        if not named_author(record["author"]) or not record["quote"] or not record["location"]:
            raise ValueError("Podaj autora tekstu, cytat i lokalizację w źródle.")
        record["title"] = record["title"] or UNKNOWN_TITLE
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
            if self.jobs.get(source.id, {}).get("status") in {"queued", "running"}:
                raise ValueError("Zaczekaj na zakończenie analizy PDF.")
            if not source.index.is_file() or not source.report.is_file():
                raise ValueError("Najpierw uruchom analizę PDF.")
            manifest = read_json(source.manifest)
            manifest["evidence"].append(record)
            with tempfile.TemporaryDirectory(dir=source.output) as temp:
                staged_manifest = Path(temp) / source.manifest.name
                staged_report = Path(temp) / source.report.name
                write_json(staged_manifest, manifest)
                self.execute(["export", "--index", source.index, "--reviewed", staged_manifest,
                              "--output", staged_report, *source.report_options(self.author)])
                staged_manifest.replace(source.manifest)
                staged_report.replace(source.report)

    def add_web_records(self, records):
        with self.guard:
            stored = self.research_records(include_archive=True)["records"]
            def key_for(record):
                return (author_key(record.get("author") or ""), record["title"].casefold(), record["url"], record["quote"])

            keys = {key_for(record) for record in stored}
            count = 0
            for record in records:
                key = key_for(record)
                if key in keys:
                    continue
                stored.append({**record, "id": uuid4().hex})
                keys.add(key)
                count += 1
            if count:
                write_json(self.research_store, stored)
            return count

    def update_web_status(self, identifier, status, scope=None):
        if status not in research.STATUSES:
            raise ValueError("Wybierz prawidłowy status wzmianki.")
        with self.guard:
            records = self.research_records(include_archive=True)["records"]
            for record in records:
                if record["id"] == identifier:
                    if status == "verified":
                        if not named_author(record.get("author")) or scope not in SCOPES:
                            raise ValueError("Potwierdź autora tekstu i zakres świadectwa.")
                        record["scope"] = scope
                    record["status"] = status
                    write_json(self.research_store, records)
                    return
        raise ValueError("Nie znaleziono tej wzmianki.")

    def run_research(self, query, key):
        with self.guard:
            self.jobs["research"]["stage"] = "Przeszukiwanie i sprawdzanie źródeł"
        records = research.run_web_search(query, key, self.author)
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

    def send_pdf(self, file, name):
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
        self.send_header("Content-Disposition", f"inline; filename*=UTF-8''{quote(name, safe='')}")
        self.send_header("X-Content-Type-Options", "nosniff")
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
        params = parse_qs(request.query)
        hide_reymont = params.get("hide_reymont") == ["1"]
        library = self.server.library
        try:
            workspace = library.workspace(params.get("author", ["reymont"])[0])
            source_id = params.get("source", ["pdf"])[0]
            if path in STATIC:
                file, content_type = STATIC[path]
                self.send_data(200, (ROOT / "ui" / file).read_bytes(), content_type, {
                    "Content-Security-Policy": "default-src 'self'; base-uri 'none'; frame-ancestors 'none'",
                })
            elif path == "/api/health":
                self.send_json({"app": APP_ID})
            elif path == "/api/authors":
                self.send_json(library.list_authors())
            elif path == "/api/sources":
                self.send_json(workspace.list_sources())
            elif path == "/api/pdf":
                self.send_json(workspace.pdf_report(workspace.source(source_id)))
            elif path == "/api/pdf/gemini":
                self.send_json(workspace.gemini_preview(workspace.source(source_id)))
            elif path == "/api/research":
                self.send_json(workspace.research_records())
            elif path == "/api/reading-authors":
                self.send_json(workspace.reading_authors(params.get("source", [""])[0]))
            elif path == "/api/jobs":
                with workspace.guard:
                    self.send_json(workspace.jobs)
            elif path == "/source.pdf":
                source = workspace.source(source_id)
                if not source.file.is_file():
                    self.send_json({"error": "Brak pliku PDF."}, 404)
                    return
                self.send_pdf(source.file, source.name)
            elif re.fullmatch(r"/scan/[0-9]{1,6}\.png", path):
                source = workspace.source(source_id)
                number = int(Path(path).stem)
                with PDF_ACCESS, pymupdf.open(source.file) as doc:
                    if not 1 <= number <= doc.page_count:
                        self.send_json({"error": "Brak takiej strony PDF."}, 404)
                        return
                    png = doc[number - 1].get_pixmap(dpi=120, alpha=False).tobytes("png")
                self.send_data(200, png, "image/png")
            elif path == "/download/pdf.csv":
                source = workspace.source(source_id)
                report = workspace.pdf_report(source)
                excluded = set(report["reymont_rows"]) if hide_reymont else set()
                self.send_csv("lektury-reymonta-pdf.csv",
                              ["Tytuł", "Autor tekstu", "Status", "Cytat", "List / okoliczność",
                               "Strona drukowana", "Strona PDF", "Odsyłacz", "Uwagi", "Zakres", "Źródło PDF", "Adres pobrania", "Badany autor"],
                              ([*row, source.name, source.url, workspace.author]
                               for index, row in enumerate(report["evidence"]) if index not in excluded))
            elif path == "/download/tropy.csv":
                source = workspace.source(source_id)
                report = workspace.pdf_report(source)
                excluded = set(report["own_candidate_rows"]) if hide_reymont else set()
                self.send_csv("tropy-reymonta.csv",
                              ["Autor tekstu", "Tytuł", "Zakres", "Cytat", "Uzasadnienie", "Lokalizacja",
                               "Strona PDF", "Odsyłacz", "Odczyt", "Ocena OCR", "Źródło PDF", "Adres pobrania", "Badany autor"],
                              ([row[11], row[9], row[1], row[4], row[8], row[10], row[0], row[5], row[2],
                                row[6], source.name, source.url, workspace.author]
                               for index, row in enumerate(report["candidates"]) if index not in excluded))
            elif path == "/download/autorzy-lektur.csv":
                report = workspace.reading_authors(params.get("source", [""])[0])
                excluded = set(report["reymont_rows"]) if hide_reymont else set()
                origin = f"http://{self.headers.get('Host')}"
                self.send_csv("autorzy-lektur.csv",
                              ["Badany autor", "Autor tekstu", "Tekst", "Zakres", "Weryfikacja", "Cytat",
                               "Uzasadnienie", "Źródło", "Lokalizacja", "Strona PDF", "Odsyłacze"],
                              ([workspace.author, author["name"], row["title"], row["status"],
                                "Sprawdzone" if row["checked"] else "Do sprawdzenia", row["quote"], row["reason"],
                                row["source"], row["location"], row["page"],
                                " | ".join(urljoin(origin, ref["url"]) for ref in row["references"] if ref["url"])]
                               for index, author in enumerate(report["records"]) if index not in excluded
                               for row in author["works"]))
            elif path == "/download/pokrycie.csv":
                self.send_csv("pokrycie-reymonta.csv",
                              ["Strona PDF", "Status", "Znaki OCR", "Znaki PDF", "Ocena OCR",
                               "Znaki kontroli", "Ocena kontroli", "Odsyłacz"],
                              workspace.pdf_report(workspace.source(source_id))["coverage"])
            elif path == "/download/research.csv":
                result = workspace.research_records()
                excluded = set(result["reymont_rows"]) if hide_reymont else set()
                headers = ["Tytuł", "Autor tekstu", "Cytat", "Źródło", "Lokalizacja", "URL", "Uwagi", "Status", "Zakres", "Kontrola cytatu"]
                labels = {"candidate": "Do sprawdzenia", "verified": "Sprawdzone", "rejected": "Odrzucone"}
                self.send_csv("lektury-reymonta-internet.csv", headers, [
                    [record[field] for field in research.FIELDS] + [labels[record["status"]], record.get("scope", PROBABLE), record.get("quote_check", "")]
                    for index, record in enumerate(result["records"]) if index not in excluded and record["status"] != "rejected"
                ])
            elif path == "/download/pilot.xlsx" and workspace.id == "reymont" and workspace.workbook.is_file():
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
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
        except (OSError, pymupdf.FileDataError):
            self.send_json({"error": "Nie udało się odczytać danych panelu."}, 500)

    def do_POST(self):
        if not self.allowed_host() or self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
            self.send_json({"error": "Żądanie spoza lokalnego panelu."}, 403)
            return
        request = urlsplit(self.path)
        path = request.path
        params = parse_qs(request.query)
        library = self.server.library
        try:
            workspace = library.workspace(params.get("author", ["reymont"])[0])
            source_id = params.get("source", ["pdf"])[0]
            length = int(self.headers.get("Content-Length", 0))
            if path == "/api/sources/upload":
                if not 0 < length <= MAX_PDF_SIZE or self.headers.get_content_type() != "application/pdf":
                    raise ValueError("Wybierz plik PDF o wielkości do 2 GB.")
                self.connection.settimeout(45)
                identifier = workspace.import_pdf(self.rfile, length, unquote(self.headers.get("X-PDF-Name", "")))
                self.send_json({"id": identifier}, 201)
                return
            if not 0 < length <= 65536 or self.headers.get_content_type() != "application/json":
                raise ValueError("Nieprawidłowy formularz.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Nieprawidłowy formularz.")
            if path == "/api/authors":
                self.send_json(library.add_author(data.get("name")), 201)
                return
            if path == "/api/sources/download":
                url = data.get("url")
                if not isinstance(url, str) or not 1 <= len(url) <= 4000:
                    raise ValueError("Wklej bezpośredni adres PDF.")
                try:
                    with download_pdf(url.strip(), MAX_PDF_SIZE) as incoming:
                        identifier = workspace.import_pdf(*incoming)
                except (OSError, http.client.HTTPException, UnicodeError) as exc:
                    raise ValueError("Nie udało się pobrać PDF. Otwórz adres w przeglądarce i dodaj pobrany plik.") from exc
                self.send_json({"id": identifier}, 201)
                return
            if path == "/api/pdf/run":
                mode = data.get("mode", "resume")
                if mode not in {"resume", "full"}:
                    raise ValueError("Nieznany tryb uruchomienia.")
                workspace.start_pdf(workspace.source(source_id), mode)
            elif path == "/api/pdf/gemini":
                workspace.gemini_action(workspace.source(source_id), data)
            elif path == "/api/pdf/evidence":
                workspace.save_pdf_evidence(workspace.source(source_id), data)
            elif path == "/api/research/evidence":
                record = research.clean_record(data)
                status = data.get("status", "candidate")
                if status not in {"verified", "candidate"}:
                    raise ValueError("Nieprawidłowy status wzmianki.")
                if not workspace.add_web_records([{**record, "status": status}]):
                    raise ValueError("Ten cytat i źródło są już zapisane.")
            elif path == "/api/research/status":
                workspace.update_web_status(data.get("id"), data.get("status"), data.get("scope"))
            elif path == "/api/research/run":
                key = os.environ.get("OPENAI_API_KEY")
                if not key:
                    raise ValueError("Automatyczna kwerenda wymaga OPENAI_API_KEY.")
                query = f"Jakie teksty czytał {workspace.author}? Listy, wspomnienia, wywiady i inne świadectwa lektur."
                workspace.start_job("research", workspace.run_research, query, key)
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
        server.library = Library(args.workspace.resolve())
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
