"""Buduje paczkę instalacyjną Windows lub macOS, opcjonalnie z lokalnymi danymi."""

import argparse
import hashlib
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BUNDLE_ROOT = Path("Lektury-Reymonta")
COMMON_FILES = (
    "app.py", "main.py", "gemini.py", "research.py", "evidence.py", "pdf_download.py", "requirements.txt", "README.md",
    "tools/eksport.mjs", "tools/linki_excel.py",
    "resources/zweryfikowane.json", "resources/research-start.json",
    "ui/index.html", "ui/app.js", "ui/style.css",
    "docs/instrukcja-obslugi-reymont.html", "docs/algorytm.md", "docs/schemat-algorytmu.png",
    "output/pdf/instrukcja-obslugi-reymont.pdf",
)
PLATFORMS = {
    "windows": ("Windows-x64", ("Uruchom-panel.cmd", "tools/setup-windows.ps1")),
    "macos": ("macOS", ("Uruchom-panel.command", "tools/setup-macos.sh")),
}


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
    for data_path in ("output/kwerenda.json", "output/gemini.json"):
        if (ROOT / data_path).is_file():
            archive.write(ROOT / data_path, (BUNDLE_ROOT / data_path).as_posix())
    workbook = ROOT / "outputs/reymont/lektury-reymonta.xlsx"
    if workbook.is_file():
        archive.write(workbook, (BUNDLE_ROOT / workbook.relative_to(ROOT)).as_posix())
    for path in (ROOT / "resources").iterdir():
        if path != source and path.is_file() and path.suffix.lower() == ".pdf":
            archive.write(path, (BUNDLE_ROOT / path.relative_to(ROOT)).as_posix(), compress_type=zipfile.ZIP_STORED)
    output = ROOT / "output"
    authors = list((output / "autorzy").glob("*/autor.json"))
    for profile in authors:
        for path in (profile, profile.parent / "kwerenda.json"):
            if path.is_file():
                archive.write(path, (BUNDLE_ROOT / path.relative_to(ROOT)).as_posix())
    for folder in (output / "zrodla", *(profile.parent / "zrodla" for profile in authors)):
        for document in sorted(folder.glob("*/")):
            for name in ("dokument.pdf", "zrodlo.json", "cytaty.json", "raport.json", "strony.sqlite", "gemini.json"):
                path = document / name
                if not path.is_file():
                    continue
                member = (BUNDLE_ROOT / path.relative_to(ROOT)).as_posix()
                if path.suffix == ".sqlite":
                    with closing(sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True)) as original:
                        with closing(sqlite3.connect(temporary / "przenoszony.sqlite")) as copy:
                            original.backup(copy)
                    archive.write(temporary / "przenoszony.sqlite", member)
                elif path.suffix == ".pdf":
                    archive.write(path, member, compress_type=zipfile.ZIP_STORED)
                else:
                    archive.write(path, member)


def build_package(destination, with_data, platform):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        temporary = Path(temp)
        written = temporary / destination.name
        with zipfile.ZipFile(written, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as archive:
            for name in COMMON_FILES + PLATFORMS[platform][1]:
                source = ROOT / name
                member = (BUNDLE_ROOT / name).as_posix()
                if source.suffix in {".command", ".sh"}:
                    info = zipfile.ZipInfo.from_file(source, member)
                    info.create_system = 3
                    info.external_attr = 0o100755 << 16
                    script = source.read_bytes().replace(b"\r\n", b"\n")
                    archive.writestr(info, script, compress_type=zipfile.ZIP_DEFLATED)
                else:
                    archive.write(source, member)
            if with_data:
                add_local_data(archive, temporary)
        written.replace(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-data", action="store_true", help="Dołącz pliki źródłowe i prywatne wyniki")
    parser.add_argument("--platform", choices=PLATFORMS, default="windows")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    suffix = "-z-danymi" if args.with_data else ""
    platform_name = PLATFORMS[args.platform][0]
    destination = args.output or ROOT / "dist" / f"Lektury-Reymonta-{platform_name}{suffix}.zip"
    build_package(destination, args.with_data, args.platform)
    print(destination.resolve())


if __name__ == "__main__":
    main()
