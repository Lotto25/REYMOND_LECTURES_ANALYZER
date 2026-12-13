#!/bin/bash
set -euo pipefail

cd -- "$(dirname -- "$0")/.."

if [[ $(uname -s) != Darwin ]]; then
    echo 'Ten instalator jest przeznaczony dla macOS.' >&2
    exit 1
fi
macos_version=$(/usr/bin/sw_vers -productVersion)
if (( ${macos_version%%.*} < 15 )); then
    echo 'Polski OCR wymaga macOS 15 (Sequoia) lub nowszego.' >&2
    exit 1
fi

case $(uname -m) in
    arm64)
        uv_target=aarch64-apple-darwin
        uv_sha256=fd5de59c5e2bb987ee79ecfc4176973a0ad0befa8a8833e2dbf09a17678a6c21
        ;;
    x86_64)
        uv_target=x86_64-apple-darwin
        uv_sha256=75e3ab5a3697d6dcc63c1a164d22e1737b7f3d14f81ee0a139eae6727f95def5
        ;;
    *)
        echo 'Ta wersja obsługuje Maki z procesorem Apple lub Intel x86_64.' >&2
        exit 1
        ;;
esac

runtime="$PWD/.runtime"
venv="$runtime/venv"
model="$runtime/tessdata/pol.traineddata"
ready="$runtime/gotowe-macos.txt"
if [[ -f $ready && -x $venv/bin/python && -s $model ]]; then
    exit 0
fi

mkdir -p "$runtime/tessdata"
staging=$(mktemp -d "$runtime/instalacja.XXXXXX")
trap 'rm -rf -- "$staging"' EXIT

download_checked() {
    local url=$1 path=$2 expected=$3
    /usr/bin/curl --fail --location --silent --show-error --retry 3 --output "$path" "$url"
    if ! printf '%s  %s\n' "$expected" "$path" | /usr/bin/shasum -a 256 -c --status; then
        printf 'Pobrany plik nie przeszedł kontroli SHA-256: %s\n' "${path##*/}" >&2
        return 1
    fi
}

echo '[1/4] Pobieranie prywatnego środowiska Python 3.13…'
uv_version=0.13.15
python_version=3.13.18
uv_archive="uv-$uv_target.tar.gz"
download_checked "https://github.com/astral-sh/uv/releases/download/$uv_version/$uv_archive" \
    "$staging/$uv_archive" "$uv_sha256"
/usr/bin/tar -xzf "$staging/$uv_archive" -C "$staging" "uv-$uv_target/uv"
uv="$staging/uv-$uv_target/uv"
export UV_PYTHON_INSTALL_DIR="$runtime/python"
export UV_PYTHON_BIN_DIR="$runtime/bin"
export UV_CACHE_DIR="$runtime/cache"
"$uv" --no-config python install --no-bin "$python_version"

echo '[2/4] Instalacja bibliotek w katalogu aplikacji…'
"$uv" --no-config venv --allow-existing --managed-python --python "$python_version" "$venv"
"$uv" --no-config pip install --only-binary=:all: --python "$venv/bin/python" -r requirements.txt

echo '[3/4] Pobieranie polskiego modelu OCR…'
model_url=https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/87416418657359cb625c412a48b6e1d6d41c29bd/pol.traineddata
download_checked "$model_url" "$staging/pol.traineddata" c4476cdbc0e33d898d32345122b7be1cbf85ace15f920f06c7714756e1ef79b2
mv -f "$staging/pol.traineddata" "$model"

echo '[4/4] Sprawdzanie bibliotek i modelu OCR…'
"$venv/bin/python" -I - "$runtime/tessdata" <<'PY'
import sys

import PIL.Image
import pymupdf
from tesserocr import PyTessBaseAPI

with PyTessBaseAPI(path=sys.argv[1], lang="pol"):
    pass
PY
touch "$ready"
