"""Buduje instalacyjną paczkę Windows lub lokalną kopię z danymi."""

import argparse
import hashlib
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BUNDLE_ROOT = Path("Lektury-Reymonta")
RELEASE_FILES = (
    "Uruchom-panel.cmd", "app.py", "main.py", "research.py", "requirements.txt", "README.md",
    "tools/setup-windows.ps1", "tools/eksport.mjs", "tools/linki_excel.py",
    "resources/zweryfikowane.json", "resources/research-start.json",
    "ui/index.html", "ui/app.js", "ui/style.css",
    "docs/instrukcja-obslugi-reymont.html", "docs/algorytm.md", "docs/schemat-algorytmu.png",
    "output/pdf/instrukcja-obslugi-reymont.pdf",
)


def add_local_data(archive, temporary):
    source_index = ROOT / "output" / "strony.sqlite"
    snapshot = temporary / source_index.name
    with closing(sqlite3.connect(source_index.resolve(strict=True).as_uri() + "?mode=ro", uri=True)) as original:
        identity = dict(original.execute("SELECT key, value FROM metadata"))
        with closing(sqlite3.connect(snapshot)) as copy:
            original.backup(copy)
            source = Path(identity["pdf"]).resolve(strict=True)
            stat = source.stat()
            if source.parent != ROOT / "resources" or source.suffix.lower() != ".pdf":
                raise ValueError("Indeks powinien wskazywać PDF z folderu resources.")
            if (str(stat.st_size), str(stat.st_mtime_ns)) != (identity["size"], identity["modified"]):
                raise ValueError("Najpierw odśwież indeks PDF, którego dane chcesz spakować.")
            with source.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if identity.get("sha256", digest) != digest:
                raise ValueError("Zawartość PDF różni się od pliku zapisanego w indeksie.")
            copy.execute("INSERT OR REPLACE INTO metadata VALUES ('sha256', ?)", (digest,))
            copy.commit()
    archive.write(source, (BUNDLE_ROOT / source.relative_to(ROOT)).as_posix(), compress_type=zipfile.ZIP_STORED)
    archive.write(snapshot, (BUNDLE_ROOT / "output/strony.sqlite").as_posix())
    report_path = "output/raport.json"
    archive.write(ROOT / report_path, (BUNDLE_ROOT / report_path).as_posix())
    web_path = "output/kwerenda.json"
    if (ROOT / web_path).is_file():
        archive.write(ROOT / web_path, (BUNDLE_ROOT / web_path).as_posix())


def build_package(destination, with_data):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        temporary = Path(temp)
        written = temporary / destination.name
        with zipfile.ZipFile(written, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as archive:
            for name in RELEASE_FILES:
                archive.write(ROOT / name, (BUNDLE_ROOT / name).as_posix())
            if with_data:
                add_local_data(archive, temporary)
        written.replace(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-data", action="store_true", help="Dołącz pliki źródłowe i prywatne wyniki")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    suffix = "-z-danymi" if args.with_data else ""
    destination = args.output or ROOT / "dist" / f"Lektury-Reymonta-Windows-x64{suffix}.zip"
    build_package(destination, args.with_data)
    print(destination.resolve())


if __name__ == "__main__":
    main()
