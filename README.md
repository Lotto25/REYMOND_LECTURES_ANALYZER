# Lektury Reymonta

Aplikacja porządkuje świadectwa lektur według badanego autora. Każdy autor ma własne dokumenty PDF, wyniki i źródła internetowe. Analiza wykonuje OCR i automatycznie wskazuje fragmenty do sprawdzenia na stronie źródłowej. Plik PDF może zawierać rozkładówki i ucięte fragmenty stron, dlatego numer strony drukowanej wpisujemy po sprawdzeniu skanu.

## Instalacja na Windows x64

1. Pobierz [paczkę instalacyjną z GitHuba](https://github.com/Lotto25/REYMOND_LECTURES_ANALYZER/releases/latest/download/Lektury-Reymonta-Windows-x64.zip) i **rozpakuj cały ZIP** do katalogu, w którym masz prawo zapisu.
2. Kliknij dwukrotnie **Uruchom-panel.cmd**. Za pierwszym razem instalator pobierze Pythona, biblioteki i polski model OCR do katalogu aplikacji. Wymaga wtedy internetu. Po instalacji przeglądarka otworzy panel i instrukcję HTML.

## Instalacja na macOS 15 lub nowszym

1. Pobierz [paczkę macOS z GitHuba](https://github.com/Lotto25/REYMOND_LECTURES_ANALYZER/releases/latest/download/Lektury-Reymonta-macOS.zip) i rozpakuj cały ZIP. Paczka obsługuje Apple Silicon i Intel x64.
2. Otwórz folder **Lektury-Reymonta** i kliknij dwukrotnie **Uruchom-panel.command**. Pierwszy start wymaga internetu. Instalator zapisze Pythona i OCR w katalogu aplikacji. Panel i instrukcja otworzą się w przeglądarce.
3. Jeśli przy pierwszym otwarciu paczki pobranej z tego repozytorium Mac wyświetli informację, że Apple nie może zweryfikować skryptu, kliknij **Gotowe**. Otwórz **Ustawienia systemowe → Prywatność i ochrona** i przewiń do **Zabezpieczenia**. Przy `Uruchom-panel.command` kliknij **Otwórz mimo to**, a potem potwierdź otwarcie. [Instrukcja Apple](https://support.apple.com/pl-pl/102445)

Lokalna paczka **z danymi** zawiera PDF, wyniki i indeks. Wybierz paczkę dla systemu drugiego komputera. Po rozpakowaniu i uruchomieniu gotowe wyniki zobaczysz w profilu Reymonta. Paczka z GitHuba pozwala dodać własne dokumenty już po otwarciu panelu.

## Panel w przeglądarce

[Interaktywna instrukcja obsługi (HTML)](docs/instrukcja-obslugi-reymont.html) · [Wersja PDF](output/pdf/instrukcja-obslugi-reymont.pdf)

Na Windows uruchom `Uruchom-panel.cmd`, a na macOS `Uruchom-panel.command`. Przeglądarka otworzy dwie karty z panelem i instrukcją. Panel działa pod adresem [127.0.0.1:8765](http://127.0.0.1:8765/).

```powershell
& .\Uruchom-panel.cmd
```

- W bocznym panelu wybierz **Badanego autora** albo kliknij **Dodaj autora**. Każdy profil ma osobną listę PDF-ów i własne wyniki.
- Kliknij **Dodaj PDF** i wybierz dokumenty z komputera. Są automatycznie analizowane po kolei, także gdy zawierają same skany. Kliknij nazwę źródła z boku, aby zobaczyć jego cytaty, tropy i pokrycie stron. **Ponów analizę** pozwala wznowić pracę lub przeliczyć dany dokument.
- Log pod nagłówkiem śledzi najnowszy wpis. Przytrzymaj pasek przewijania, aby przejrzeć starsze linie. Po puszczeniu log wróci do najnowszego wpisu. Po zakończeniu w **Pokryciu PDF** można odfiltrować strony z oceną pierwszego OCR poniżej 80, wpisując **Sprawdź odczyt** pod kolumną **Status odczytu**.
- **Research internetowy** przygotowuje wyszukiwanie dla wybranego autora. Po znalezieniu bezpośredniego adresu wybierz **Pobierz PDF z adresu**. Aplikacja zapisze dokument i jego adres, doda go do listy źródeł i automatycznie wykona analizę. Przy adresie do katalogu lub serwisie wymagającym zalogowania pobierz plik w przeglądarce i użyj **Dodaj PDF**.
- W obu widokach pole pod nagłówkiem filtruje kolumnę na bieżąco. Kliknięcie nagłówka zmienia kolejność.
- Ekran startowy **Autorzy lektur** grupuje świadectwa według autora czytanego tekstu. Z menu **Źródło** wybierz konkretny PDF albo wszystkie PDF-y i internet. Kliknij nazwisko, aby otworzyć cytaty i odsyłacze. Identyczny fragment listu przytoczony w opracowaniu może mieć dwa odsyłacze przy jednym świadectwie.
- **Zakres** opisuje treść dowodu. Deklaracja lektury może dotyczyć autora bez ustalonego tytułu. Oddzielne etykiety wskazują fragment, lekturę w toku, wniosek pośredni oraz znajomość fragmentu z cytatu. **Kontrola cytatów** mówi, czy człowiek sprawdził zapis.
- Przy każdym PDF-ie znajdziesz **Sprawdzone cytaty**, **Do sprawdzenia** i **Pokrycie PDF**. W **Archiwum cytatów** pozostają dawne ręczne wpisy bez rozpoznanego autora oraz m.in. świadectwa otrzymania książki. Przy pierwszym otwarciu nowej wersji panel odświeża starsze raporty na podstawie dostępnych PDF-ów i indeksów.
- Przełącznik **Ukryj utwory badanego autora** obejmuje wyświetlane wyniki oraz CSV. Własne utwory są domyślnie widoczne. Pola tekstowe filtrują tabelę na ekranie. Po wyborze źródła w zestawieniu autorów CSV obejmuje ten plik.
- [Zasady analizy i ograniczenia](docs/algorytm.md) opisują, kiedy automat dopuszcza świadectwo. Skuteczność zależy od jakości skanu, sposobu zapisu lektury, rozpoznania czytelnika i dostępnych informacji o autorze tekstu.

Opcjonalna automatyczna kwerenda pojawi się po uruchomieniu panelu z ustawioną zmienną środowiskową `OPENAI_API_KEY`. Przycisk wysyła zapytanie do OpenAI Responses API i porównuje słowa cytatu z treścią strony lub wskazaną stroną PDF (także przez OCR). Sprawdź tożsamość mówiącego i zakres w źródle. Do zbiorczego widoku autorów trafiają sprawdzone wpisy internetowe. Żądanie API może generować opłaty. Model można ustawić przez `REYMONT_RESEARCH_MODEL`. [Dokumentacja wyszukiwania OpenAI](https://developers.openai.com/api/docs/guides/tools-web-search).

## Gemini do analizy PDF

1. Dodaj PDF i poczekaj na lokalny OCR. Kliknij jego nazwę z lewej, a pod nagłówkiem wybierz **Lokalnie + Gemini**. Otwarcie okna oblicza liczbę zapytań lokalnie.
2. Sprawdź [plan projektu](https://aistudio.google.com/projects) i [limity](https://aistudio.google.com/rate-limit). Model [Gemini 3.1 Flash-Lite](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite) ma bezpłatny limit. Aplikacja nie widzi planu powiązanego z kluczem. W projekcie rozliczanym przez Google każde zapytanie może być płatne. Przy udostępnianiu aplikacji użytkownikom w EOG [warunki Google](https://ai.google.dev/gemini-api/terms) wymagają płatnej usługi.
3. Utwórz [własny klucz w AI Studio](https://aistudio.google.com/apikey). Wklej go w oknie analizy na czas jednego uruchomienia albo ustaw zmienną środowiskową `GEMINI_API_KEY` przed otwarciem panelu. Nie wpisuj go w kodzie ani w plikach projektu.
4. Wybierz partię początkową i limit zapytań. Domyślna jedna partia to jedno zapytanie obejmujące do 8 stron, czasem część jednej długiej strony. Po zaznaczeniu zgody i kliknięciu **Uruchom Gemini** do Google trafi nazwisko badanego, informacja o rodzaju dokumentu, tekst wybranych partii z numerami stron i fragmenty sąsiednich stron. Nie wysyłaj danych poufnych. Plik PDF pozostaje lokalnie.
5. W **Do sprawdzenia** filtruj kolumnę **Metoda** po słowie Gemini. Sprawdź cytat na skanie i przypisanie autora. Zmiana trybu na **Lokalnie** ukrywa automatyczne propozycje Gemini. Włączenie zapisanych wyników jest bezpłatne i odbywa się lokalnie. Sprawdzone cytaty pozostają w obu trybach.

**Wstrzymaj** zatrzymuje kolejne zapytania. Po wyczerpaniu limitu Google użyj **Wznów Gemini**, gdy limit się odnowi. Po błędzie pierwszej partii otwórz ponownie **Lokalnie + Gemini**. Postęp jest zapisywany po każdej ukończonej partii w pliku `gemini.json` obok raportu tego dokumentu. Zmiana odczytu po nowym OCR unieważnia stary wynik. [Instrukcja z ćwiczeniem](docs/instrukcja-obslugi-reymont.html#gemini).

## Wyniki

- `outputs/reymont/lektury-reymonta.xlsx` to archiwalny arkusz pilotażowy. Bieżące świadectwa pobierzesz w CSV z panelu.
- `output/strony.sqlite` zawiera odczyt tekstu, w tym warstwę PDF i drugi OCR wykonany na wybranych stronach.
- `resources/zweryfikowane.json` zawiera ręcznie sprawdzone cytaty, ich lokalizację, zakres lektury oraz warianty tytułów z pilotażu. Cytaty zachowują brzmienie druku z pominięciem numerów przypisów i dzielenia wyrazów na końcu wiersza.
- Nowe profile, ich pliki PDF, indeksy i wyniki są w `output/autorzy`; dodatkowe pliki w profilu Reymonta są w `output/zrodla`. Zachowaj te foldery przy przenoszeniu pracy.

## Użycie w PowerShell

```powershell
& .\.venv\Scripts\python.exe main.py show 133
& .\.venv\Scripts\python.exe main.py search --pattern 'Krzyżak\w*|Lill[ęa] Wened\w*'
& .\.venv\Scripts\python.exe main.py search --pattern 'Warszawski Ira-Paine' --reviewed resources/zweryfikowane.json --output output/ira-paine.csv
```

`show` domyślnie pokazuje też sąsiednie strony. `search` zapisuje tropy w `output/tropy.csv`. To diagnostyczna lista surowych trafień słów, dostępna z wiersza poleceń. Ocena OCR pomaga wybrać strony do kontroli, a zgodność cytatu ustala się ze skanem.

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
