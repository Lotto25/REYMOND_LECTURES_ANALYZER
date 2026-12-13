# Lektury Reymonta

Aplikacja lokalnie indeksuje PDF, wyszukuje sygnały lektury i warianty tytułów oraz przygotowuje raport, w którym można wrócić do strony źródłowej. Plik PDF może zawierać rozkładówki i ucięte fragmenty stron, dlatego numer strony drukowanej wpisujemy po sprawdzeniu skanu.

## Instalacja na Windows x64

1. Pobierz [paczkę instalacyjną z GitHuba](https://github.com/Lotto25/REYMOND_LECTURES_ANALYZER/releases/latest/download/Lektury-Reymonta-Windows-x64.zip) i **rozpakuj cały ZIP** do katalogu, w którym masz prawo zapisu.
2. Skopiuj swój plik `1883-1925 listy Reymonta z edycji zbiorowych 2.pdf` do folderu `resources`, obok plików JSON.
3. Kliknij dwukrotnie **Uruchom-panel.cmd**. Za pierwszym razem instalator pobierze Pythona, biblioteki i polski model OCR do katalogu aplikacji. Wymaga wtedy internetu. Po instalacji przeglądarka otworzy panel i instrukcję HTML.
4. W widoku **Główne źródło** wybierz **Uruchom analizę**, następnie **Wznów i odśwież**. Przy pierwszym uruchomieniu wersji z GitHuba powstanie indeks OCR. Dane pojawią się w tabelach po zakończeniu.

Lokalną paczkę **z danymi** można skopiować na drugi komputer i rozpakować. Jej PDF, wyniki i indeks są już w odpowiednich folderach. Wystarczy uruchomić `Uruchom-panel.cmd`. Przy kolejnym przebiegu aplikacja sprawdza tożsamość przeniesionego PDF przed użyciem zapisanego indeksu.

## Panel w przeglądarce

[Interaktywna instrukcja obsługi (HTML)](docs/instrukcja-obslugi-reymont.html) · [Wersja PDF](output/pdf/instrukcja-obslugi-reymont.pdf)

Uruchom `Uruchom-panel.cmd` albo wykonaj poniższe polecenie w katalogu projektu. Przeglądarka otworzy dwie karty z panelem i instrukcją. Panel działa pod adresem [127.0.0.1:8765](http://127.0.0.1:8765/).

```powershell
& .\Uruchom-panel.cmd
```

- **Główne źródło** pokazuje cytaty, tropy i pokrycie PDF. Przycisk **Uruchom analizę** pozwala wznowić pracę lub przeliczyć cały dokument. W szczegółach wiersza można obejrzeć skan i dopisać sprawdzony cytat.
- **Research internetowy** umożliwia wyszukiwanie w przeglądarce, zapisywanie cytatów z dokładnymi adresami oraz zmianę statusu po sprawdzeniu dowodu. Pierwsze otwarcie pokazuje trzy zapisane źródła. Zmiany zapisują się w `output/kwerenda.json`.
- W obu widokach pole pod nagłówkiem filtruje kolumnę na bieżąco. Kliknięcie nagłówka zmienia kolejność.
- **Ukryj utwory Reymonta** działa w sprawdzonych cytatach i w researchu na podstawie kolumny **Autor**. Uwzględnia je również **Pobierz CSV**. Pozostałe filtry tekstowe działają w tabeli na ekranie. **Excel z pilotażu** otwiera wcześniej przygotowany arkusz.

Opcjonalna automatyczna kwerenda pojawi się po uruchomieniu panelu z ustawioną zmienną środowiskową `OPENAI_API_KEY`. Przycisk wysyła zapytanie do OpenAI Responses API i zapisuje wyniki z odsyłaczami jako tropy do sprawdzenia. Żądanie API może generować opłaty. Model można ustawić przez `REYMONT_RESEARCH_MODEL`. [Dokumentacja wyszukiwania OpenAI](https://developers.openai.com/api/docs/guides/tools-web-search).

## Wyniki

- `outputs/reymont/lektury-reymonta.xlsx` zawiera cytaty sprawdzone na skanach, automatyczne tropy i wykaz stron objętych OCR.
- `output/strony.sqlite` zawiera odczyt tekstu, w tym warstwę PDF i drugi OCR wykonany na wybranych stronach.
- `resources/zweryfikowane.json` zawiera ręcznie sprawdzone cytaty, ich lokalizację, zakres lektury oraz warianty tytułów używane w wyszukiwaniu. Cytaty zachowują brzmienie druku z pominięciem numerów przypisów i dzielenia wyrazów na końcu wiersza.

## Użycie w PowerShell

```powershell
& .\.venv\Scripts\python.exe main.py show 133
& .\.venv\Scripts\python.exe main.py search --pattern 'Krzyżak\w*|Lill[ęa] Wened\w*'
& .\.venv\Scripts\python.exe main.py search --pattern 'Warszawski Ira-Paine' --reviewed resources/zweryfikowane.json --output output/ira-paine.csv
```

`show` domyślnie pokazuje też sąsiednie strony. `search` zapisuje tropy w `output/tropy.csv`. Automatyczne dopasowanie wskazuje fragment do sprawdzenia. Ocena OCR pomaga wybrać strony do kontroli, a zgodność cytatu ustala się ze skanem.

### Odtworzenie indeksu i raportu

```powershell
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
New-Item -ItemType Directory -Force .venv/tessdata | Out-Null
curl.exe --fail --location https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/pol.traineddata -o .venv/tessdata/pol.traineddata

& .\.venv\Scripts\python.exe main.py index 'resources/1883-1925 listy Reymonta z edycji zbiorowych 2.pdf'
& .\.venv\Scripts\python.exe main.py retry
& .\.venv\Scripts\python.exe main.py export
& .\.venv\Scripts\python.exe -m unittest discover -s tests -v
& .\.venv\Scripts\python.exe tests/check_corpus.py
```

Wznowienie korzysta z istniejącego indeksu. Parametr `--index` pozwala wskazać osobny indeks dla innego pliku lub innych ustawień OCR.

Generator Excela wymaga modułu `@oai/artifact-tool` dostępnego dla Node.js.

```powershell
node tools/eksport.mjs output/raport.json output/pomiar-ocr.json outputs/reymont/lektury-reymonta.xlsx
& .\.venv\Scripts\python.exe tools/linki_excel.py output/raport.json outputs/reymont/lektury-reymonta.xlsx
```
