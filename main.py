"""Indeks stron PDF i wyszukiwanie fragmentów o lekturach."""

import argparse
import csv
import hashlib
import json
import os
import re
import sqlite3
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps
from tesserocr import PSM, PyTessBaseAPI

from evidence import EvidenceRanker


READING = re.compile(
    r"\b(?:czyta\w*|czytu\w*|przeczy\w*|odczyta\w*|doczyta\w*|obczyt\w*|lektur\w*|"
    r"przegląda\w*|przejrza\w*|kartkowa\w*|zapozna\w*\s+się|"
    r"książ\w*|księg\w*|powieś\w*|nowel\w*|broszur\w*|rękopis\w*|"
    r"korekt\w*|cytowa\w*|cytuj\w*|studiowa\w*|rozczyt\w*|zaczyt\w*|"
    r"czytając|czyty\w*|połykam|pochłonąłem|zajrzałem|"
    r"lisais|lisant|j['’]ai lu|gelesen|ich las|i (?:have )?read)\b",
    re.IGNORECASE,
)
DIRECT = re.compile(
    r"\b(?:czytałem|czytałam|czytam|czytuję|czytywałem|przeczyta\w*|obczyt\w*|"
    r"lektur\w*|przejrzałem|przeglądałem|rozczyt\w*|zaczyt\w*|"
    r"połykam|pochłonąłem|zajrzałem|j['’]ai lu|gelesen|ich las|i (?:have )?read)\b",
    re.IGNORECASE,
)
READ_ACTION = re.compile(
    r"\b(?:czyta\w*|przeczyta\w*|przejrza\w*|przegląda\w*|studiowa\w*|"
    r"zapozna\w*\s+się\s+z|wraca\w*\s+do)\b", re.IGNORECASE,
)
QUOTED_TITLE = re.compile(r'[„«»“"]([^„«»“”".!?]{2,130})[”»«"]')
CAPITALIZED_TITLE = re.compile(
    r"^\s+(?:(?:właśnie|już|cał[ąye]|ponownie|sobie)\s+)*"
    r"([A-ZĄĆĘŁŃÓŚŹŻ][\w-]*(?: (?:z|i|w|o|nad|pod|oraz) [A-ZĄĆĘŁŃÓŚŹŻ][\w-]*"
    r"| [A-ZĄĆĘŁŃÓŚŹŻ][\w-]*){0,5})\b"
)


def default_tessdata():
    root = Path(__file__).resolve().parent
    packaged = root / ".runtime" / "tessdata"
    return packaged if packaged.is_dir() else root / ".venv" / "tessdata"


def file_sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def store_index_identity(db, configuration, pdf):
    previous = dict(db.execute("SELECT key, value FROM metadata"))
    if previous:
        if any(previous.get(key) != configuration[key] for key in ("size", "total", "dpi", "language")):
            raise SystemExit("Ten indeks dotyczy innego PDF lub ustawień OCR. Wybierz inny indeks albo tryb pełny.")
        changed_location = any(previous.get(key) != configuration[key] for key in ("pdf", "modified"))
        digest = previous.get("sha256")
        if changed_location and (not digest or file_sha256(pdf) != digest):
            raise SystemExit("Indeks nie pasuje do przeniesionego PDF. W panelu wybierz „Przelicz cały PDF”.")
        if not changed_location and digest:
            return
    current = {**configuration, "sha256": previous.get("sha256") or file_sha256(pdf)}
    db.executemany("INSERT OR REPLACE INTO metadata VALUES (?, ?)", current.items())
    db.commit()


def init_ocr(pdf, tessdata, dpi, language):
    global document, engine, resolution
    document = pymupdf.open(pdf)
    engine = PyTessBaseAPI(path=tessdata, lang=language, psm=PSM.AUTO)
    resolution = dpi


def ocr_page(number):
    try:
        page = document[number - 1]
        pixmap = page.get_pixmap(dpi=resolution, colorspace=pymupdf.csGRAY)
        engine.SetImage(Image.frombytes("L", (pixmap.width, pixmap.height), pixmap.samples))
        engine.SetSourceResolution(resolution)
        text = engine.GetUTF8Text().strip()
        return number, text, page.get_text(sort=True).strip(), engine.MeanTextConf(), None
    except Exception as exc:
        return number, "", "", None, str(exc)


def retry_page(number):
    page = document[number - 1]
    pixmap = page.get_pixmap(dpi=resolution, colorspace=pymupdf.csGRAY)
    original = ImageOps.autocontrast(Image.frombytes("L", (pixmap.width, pixmap.height), pixmap.samples),
                                     cutoff=0.5)
    images = [original]
    if page.rect.width / page.rect.height > 1.15:
        width, height = original.size
        middle = width // 2
        strip = original.crop((middle - width // 18, height // 8,
                               middle + width // 18, height * 7 // 8))
        ink = strip.point(lambda value: 255 if value < 160 else 0)
        projection = ink.resize((ink.width, 1), Image.Resampling.BOX)
        blank_columns = sum(value < 3 for value in projection.getdata())
        if blank_columns > projection.width // 3:
            images.append(original.crop((0, 0, middle + width // 22, height)))
            images.append(original.crop((middle - width // 22, 0, width, height)))
    texts = []
    scores = []
    for part in images[1:] or images:
        engine.SetPageSegMode(PSM.AUTO if len(images) > 1 else PSM.SPARSE_TEXT)
        engine.SetImage(part)
        engine.SetSourceResolution(resolution)
        text = engine.GetUTF8Text().strip()
        if text:
            texts.append(text)
            scores.append(engine.MeanTextConf())
    return number, "\n\n".join(texts), min(scores, default=0)


def index_pages(args):
    pdf = args.pdf.resolve(strict=True)
    tessdata = args.tessdata.resolve(strict=True)
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    with pymupdf.open(pdf) as doc:
        total = doc.page_count
    last = args.last or total
    if not 1 <= args.first <= last <= total:
        raise SystemExit(f"Zakres musi mieścić się w stronach 1–{total}.")
    stat = pdf.stat()
    configuration = {
        "pdf": str(pdf),
        "size": str(stat.st_size),
        "modified": str(stat.st_mtime_ns),
        "total": str(total),
        "dpi": str(args.dpi),
        "language": args.language,
    }
    args.index.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(args.index) as db:
        db.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS pages (
                number INTEGER PRIMARY KEY, ocr TEXT, embedded TEXT,
                confidence INTEGER, error TEXT
            )
        """)
        store_index_identity(db, configuration, pdf)
        existing = {row[0] for row in db.execute("SELECT number FROM pages WHERE error IS NULL")}
        pending = [number for number in range(args.first, last + 1) if number not in existing]
        print(f"Strony do przetworzenia: {len(pending)} z {total}.", flush=True)
        errors = 0
        if pending:
            with ProcessPoolExecutor(
                max_workers=args.workers,
                initializer=init_ocr,
                initargs=(str(pdf), str(tessdata), args.dpi, args.language),
            ) as pool:
                for position, row in enumerate(pool.map(ocr_page, pending), start=1):
                    db.execute("INSERT OR REPLACE INTO pages VALUES (?, ?, ?, ?, ?)", row)
                    db.commit()
                    if row[-1] is not None:
                        errors += 1
                        print(f"Błąd strony {row[0]}: {row[-1]}", flush=True)
                    if position % 50 == 0 or position == len(pending):
                        print(f"Zapisano {position}/{len(pending)} stron.", flush=True)
        if errors:
            raise SystemExit(f"Strony zakończone błędem: {errors}. Ponów polecenie, aby je przetworzyć.")


def normalized(text):
    text = re.sub(r"(?<=\w)[-\u00ad][ \t]*(?:\r?\n[ \t]*)+(?=\w)", "", text)
    return " ".join(text.split())


def read_index(index):
    with sqlite3.connect(index.resolve(strict=True).as_uri() + "?mode=ro", uri=True) as db:
        metadata = dict(db.execute("SELECT key, value FROM metadata"))
        has_variants = db.execute("SELECT 1 FROM sqlite_master WHERE name = 'variants'").fetchone()
        if has_variants:
            pages = list(db.execute("""
                SELECT p.number, p.ocr, p.embedded, p.confidence, p.error, v.ocr, v.confidence
                FROM pages p LEFT JOIN variants v ON p.number = v.number ORDER BY p.number
            """))
        else:
            pages = list(db.execute("""
                SELECT number, ocr, embedded, confidence, error, NULL, NULL FROM pages ORDER BY number
            """))
    return Path(metadata["pdf"]), int(metadata["total"]), pages


def retry(args):
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    with sqlite3.connect(args.index.resolve(strict=True)) as db:
        metadata = dict(db.execute("SELECT key, value FROM metadata"))
        source = Path(metadata["pdf"])
        stat = source.stat()
        if (str(stat.st_size), str(stat.st_mtime_ns)) != (metadata["size"], metadata["modified"]):
            raise SystemExit("Plik źródłowy zmienił się od utworzenia indeksu.")
        data = args.tessdata.resolve(strict=True)
        db.execute("""
            CREATE TABLE IF NOT EXISTS variants (number INTEGER PRIMARY KEY, ocr TEXT, confidence INTEGER)
        """)
        db.commit()
        existing = {row[0] for row in db.execute("SELECT number FROM variants")}
        pending = []
        with pymupdf.open(source) as doc:
            for number, length, confidence in db.execute(
                "SELECT number, length(ocr), confidence FROM pages WHERE error IS NULL ORDER BY number"
            ):
                rect = doc[number - 1].rect
                if number not in existing and (confidence < 85 or length < 220 or rect.width / rect.height > 1.18):
                    pending.append(number)
        print(f"Strony do dodatkowego odczytu: {len(pending)}.", flush=True)
        if pending:
            with ProcessPoolExecutor(
                max_workers=args.workers, initializer=init_ocr,
                initargs=(str(source), str(data), 300, metadata["language"]),
            ) as pool:
                for position, row in enumerate(pool.map(retry_page, pending), start=1):
                    db.execute("INSERT INTO variants VALUES (?, ?, ?)", row)
                    db.commit()
                    if position % 50 == 0 or position == len(pending):
                        print(f"Zapisano drugi odczyt {position}/{len(pending)}.", flush=True)


def possible_titles(text):
    for action in READ_ACTION.finditer(text):
        after = re.split(r"(?<=[.!?;])\s", text[action.end():action.end() + 180], maxsplit=1)[0]
        quoted = list(QUOTED_TITLE.finditer(after))
        if quoted and quoted[0].start() < 65:
            for title in quoted:
                yield title.group(1).strip(), action.start(), action.end() + title.end()
        else:
            title = CAPITALIZED_TITLE.match(after)
            if title:
                yield title.group(1), action.start(), action.end() + title.end()


def matches(source, pages, patterns, reviewed=None, author=""):
    surname = re.findall(r"[^\W\d_]+", author)[-1] if author else ""
    subject = re.compile(rf"\b{re.escape(surname)}(?:a|owi|em|u|ie)?\b", re.IGNORECASE) if surname else None
    for number, ocr, embedded, confidence, error, alternate, alternate_confidence in pages:
        if error is not None:
            continue
        seen = set()
        layers = (("OCR", ocr, confidence), ("Warstwa PDF", embedded, None),
                  ("OCR kontrolny", alternate or "", alternate_confidence))
        if reviewed:
            layers += tuple(("Sprawdzony cytat", quote, None) for quote in reviewed.get(number, ()))
        for layer, text, score in layers:
            text = normalized(text)
            if author:
                for title, start, end in possible_titles(text):
                    snippet = text[max(0, start - 110):end + 150].strip()
                    key = ("Tytuł", title.casefold(), snippet.casefold())
                    if key in seen:
                        continue
                    seen.add(key)
                    category = "Możliwy tytuł · nazwisko w pobliżu" if subject and subject.search(snippet) else "Możliwy tytuł"
                    yield (number, category, layer, title, snippet, f"{source.as_uri()}#page={number}", score)
            for label, pattern in patterns:
                for match in pattern.finditer(text):
                    snippet = text[max(0, match.start() - 165):match.end() + 230].strip()
                    key = (label, snippet.casefold())
                    if key in seen:
                        continue
                    seen.add(key)
                    category = "Sygnał lektury" if label == "Tekst" and DIRECT.fullmatch(match.group()) else label
                    yield (
                        number, category, layer, match.group(), snippet,
                        f"{source.as_uri()}#page={number}", score,
                    )


def search(args):
    source, _, pages = read_index(args.index)
    pattern = re.compile(args.pattern, re.IGNORECASE) if args.pattern else READING
    reviewed = {}
    if args.reviewed:
        for row in read_review(args.reviewed, source)["evidence"]:
            quotes = reviewed.setdefault(row["page"], [])
            if row["quote"] not in quotes:
                quotes.append(row["quote"])
    rows = list(matches(source, pages, [("Tekst", pattern)], reviewed))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(["Strona PDF", "Sygnał", "Odczyt", "Dopasowanie", "Kontekst do sprawdzenia",
                         "Strona źródłowa", "Ocena OCR"])
        for row in rows:
            writer.writerow(
                "'" + value if isinstance(value, str) and value.startswith(("=", "+", "-", "@"))
                else value
                for value in row
            )
    print(f"Zapisano {len(rows)} dopasowań na {len({row[0] for row in rows})} stronach.")


def read_review(path, source):
    with path.open(encoding="utf-8-sig") as stream:
        review = json.load(stream)
    if review.get("source") != source.name:
        raise SystemExit("Sprawdzone cytaty odnoszą się do innego PDF.")
    return review


def export(args):
    source, total, pages = read_index(args.index)
    review = read_review(args.reviewed, source)
    recorded = {row[0]: row[1:] for row in pages}
    evidence = []
    seen = set()
    for row in review["evidence"]:
        number = row["page"]
        if number not in recorded or recorded[number][3] is not None:
            raise SystemExit(f"Brak odczytu strony PDF {number} wskazanej w tabeli dowodów.")
        if not row["title"] or not row["quote"] or not row["location"] or not row["status"]:
            raise SystemExit(f"Niekompletny dowód na stronie PDF {number}.")
        key = (number, row["title"], row["quote"])
        if key in seen:
            raise SystemExit(f"Powtórzony dowód na stronie PDF {number}: {row['title']}.")
        seen.add(key)
        evidence.append([
            row["title"], row.get("author"), row["status"], row["quote"], row["location"],
            row.get("printed"), number, f"{source.as_uri()}#page={number}", row.get("note"),
        ])
    evidence.sort(key=lambda row: row[6])
    patterns = [("Tekst", READING)]
    known_titles = None
    if review.get("title_patterns"):
        titles = "|".join(f"(?:{pattern})" for pattern in review["title_patterns"])
        known_titles = re.compile(titles, re.IGNORECASE)
        patterns.append(("Wariant tytułu", known_titles))
    title_subject = "" if args.known_titles_only else args.author
    candidates = list(matches(source, pages, patterns, author=title_subject))
    if args.author:
        document = pymupdf.open(source) if source.is_file() else nullcontext(None)
        with document as pdf:
            ranker = EvidenceRanker(pdf, pages, args.author, known_titles)
            candidates = [(*row, *ranker.assess(row)) for row in candidates]
    priority = {"Możliwy tytuł · nazwisko w pobliżu": 0, "Możliwy tytuł": 1,
                "Sygnał lektury": 2, "Wariant tytułu": 3}
    candidates.sort(key=lambda row: (-(row[7] if args.author else 0), priority.get(row[1], 4), row[0]))
    coverage = []
    for number in range(1, total + 1):
        ocr, embedded, confidence, error, alternate, alternate_confidence = recorded.get(
            number, ("", "", None, "Oczekuje na OCR", None, None)
        )
        status = error or ("Brak tekstu OCR" if not ocr else
                           "Sprawdź odczyt" if confidence < 80 else "Tekst zapisany")
        coverage.append([number, status, len(ocr), len(embedded), confidence,
                         len(alternate) if alternate is not None else None, alternate_confidence,
                         f"{source.as_uri()}#page={number}"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as stream:
        json.dump({"source": source.name, "evidence": evidence, "candidates": candidates,
                   "coverage": coverage}, stream, ensure_ascii=False)
    print(f"Dowody: {len(evidence)}, dopasowania: {len(candidates)}, "
          f"strony z zapisanym odczytem: {len(recorded)}/{total}.")


def show(args):
    source, total, pages = read_index(args.index)
    if not 1 <= args.number <= total or args.context < 0:
        raise SystemExit(f"Podaj stronę 1–{total} oraz nieujemny kontekst.")
    for number, ocr, embedded, confidence, error, alternate, alternate_confidence in pages:
        if abs(number - args.number) <= args.context:
            print(f"\nStrona PDF {number} · {source.as_uri()}#page={number}")
            if error is not None:
                print(error)
                continue
            print(f"\nOCR ({confidence})\n{ocr}")
            if alternate:
                print(f"\nOCR kontrolny ({alternate_confidence})\n{alternate}")
            if embedded:
                print(f"\nWarstwa PDF\n{embedded}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    index = commands.add_parser("index", help="OCR i zapis stron do SQLite")
    index.add_argument("pdf", type=Path)
    index.add_argument("--index", type=Path, default=Path("output/strony.sqlite"))
    index.add_argument("--tessdata", type=Path, default=default_tessdata())
    index.add_argument("--language", default="pol")
    index.add_argument("--dpi", type=int, default=240)
    index.add_argument("--workers", type=int, default=min(10, os.cpu_count() or 1))
    index.add_argument("--first", type=int, default=1)
    index.add_argument("--last", type=int)
    index.set_defaults(run=index_pages)
    rerun = commands.add_parser("retry", help="Dodatkowy OCR rozkładówek i stron o słabym odczycie")
    rerun.add_argument("--index", type=Path, default=Path("output/strony.sqlite"))
    rerun.add_argument("--tessdata", type=Path, default=default_tessdata())
    rerun.add_argument("--workers", type=int, default=min(10, os.cpu_count() or 1))
    rerun.set_defaults(run=retry)
    find = commands.add_parser("search", help="Eksport dopasowań wymagających weryfikacji")
    find.add_argument("--index", type=Path, default=Path("output/strony.sqlite"))
    find.add_argument("--output", type=Path, default=Path("output/tropy.csv"))
    find.add_argument("--pattern", help="Własne wyrażenie regularne")
    find.add_argument("--reviewed", type=Path, help="Uwzględnij ręcznie sprawdzone cytaty")
    find.set_defaults(run=search)
    report = commands.add_parser("export", help="Raport z odczytu, wzmianek i ręcznie sprawdzonych cytatów")
    report.add_argument("--index", type=Path, default=Path("output/strony.sqlite"))
    report.add_argument("--reviewed", type=Path, default=Path("resources/zweryfikowane.json"))
    report.add_argument("--output", type=Path, default=Path("output/raport.json"))
    report.add_argument("--author", default="", help="Nazwisko badanego autora do wyróżnienia dopasowań")
    report.add_argument("--known-titles-only", action="store_true", help="Użyj zapisanych wariantów tytułów bez nowych propozycji")
    report.set_defaults(run=export)
    view = commands.add_parser("show", help="Odczyt wskazanej strony i jej sąsiadów")
    view.add_argument("number", type=int)
    view.add_argument("--context", type=int, default=1)
    view.add_argument("--index", type=Path, default=Path("output/strony.sqlite"))
    view.set_defaults(run=show)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
