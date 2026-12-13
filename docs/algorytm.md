# Jak aplikacja znajduje lektury Reymonta

[Schemat algorytmu (PNG)](schemat-algorytmu.png)

## Od skanu do tabeli

1. **Odczyt każdej strony.** Polecenie `index` renderuje stronę w skali szarości przy 240 DPI i uruchamia polski OCR Tesseract. Zapisuje w SQLite numer strony PDF, wynik OCR, tekst już osadzony w PDF oraz ocenę OCR lub błąd. Ponowne uruchomienie wznawia pracę od brakujących stron i stron zakończonych błędem.
2. **Odczyt kontrolny.** Polecenie `retry` wybiera stronę, jeśli ocena pierwszego OCR jest poniżej 85, odczyt ma mniej niż 220 znaków lub stosunek szerokości do wysokości przekracza 1,18. Drugi przebieg używa 300 DPI i zwiększa kontrast. Na szerokim skanie szuka przerwy pośrodku i może odczytać obie połówki osobno. Zachowuje obie wersje OCR.
3. **Szukanie tropów.** Aplikacja przeszukuje każdy odczyt strony osobno. Łączy wyrazy podzielone na końcu wiersza, ujednolica odstępy i dopasowuje wyrażenia regularne bez rozróżniania wielkości liter. Szuka fraz takich jak „czytałem” i „rozczytywałem się”, ogólnych słów takich jak „książka” oraz zapisanych wariantów znanych tytułów. Do trafienia dołącza do 165 znaków przed dopasowaniem i 230 po nim. Identyczny fragment dla tej samej kategorii na jednej stronie pojawia się raz, a różniące się odczyty mogą dać więcej wierszy.
4. **Sprawdzenie dowodu.** Przy weryfikacji otwiera się skan i ustala, kto czytał, czego dotyczy wzmianka oraz jaki zakres potwierdza tekst. Polecenie `show 133` pokazuje także odczyty sąsiednich stron. Ręcznie sprawdzony cytat trafia do [pliku z odczytanymi cytatami](../resources/zweryfikowane.json) razem z tytułem, statusem, numerem strony PDF oraz numerem drukowanym, gdy jest widoczny. Rozpoznane warianty tytułu można dopisać do `title_patterns` i wyszukać ich dalsze wystąpienia przy kolejnym eksporcie.
5. **Raport.** Polecenie `export` sprawdza, czy ręcznie zapisane cytaty mają wymagane pola, czy ich strony są w indeksie i czy wiersze się nie powtarzają. Excel zawiera arkusze **Sprawdzone cytaty**, **Tropy automatyczne** i **Pokrycie PDF**. Porównanie cytatu ze skanem odbywa się w kroku 4.

Kod zasad wyszukiwania i odczytu jest w [main.py](../main.py). Pełne polecenia odtworzenia tabeli są w [README](../README.md).

Panel może pominąć utwory Reymonta w sprawdzonych cytatach i wynikach internetowych na podstawie kolumny **Autor**. Filtr wpływa na widok i pobierany CSV. Cytaty i dane źródłowe zostają w zapisanym raporcie.

## Gdzie sprawdzić, czy coś umyka

| Przypadek | Jak zachowuje się obecna wersja | Co sprawdzić w PDF |
|---|---|---|
| Tytuł i informacja o czytaniu wypadają na różnych stronach | Wyszukiwanie działa w obrębie jednej strony PDF. Sąsiednie strony można otworzyć poleceniem `show`. | Cytat na końcu strony i wyjaśnienie tytułu w przypisie na następnej. |
| Wzmianka jest pośrednia albo inaczej sformułowana | Kandydat pojawi się, gdy tekst pasuje do jednej z reguł lub zapisanych odmian tytułu. | Omówienie utworu, cytat z pamięci albo nawiązanie bez czasownika „czytać”. |
| Ktoś inny czytał albo Reymont dopiero planował czytać | Słowo może wygenerować trop. Osobę i zakres lektury ustala się przy sprawdzeniu kontekstu. | Prośba „proszę przeczytać”, wypowiedź adresata, przekład lub pierwszy odcinek. |
| OCR zniekształca tytuł lub miesza kolejność kolumn | Drugi OCR daje dodatkową wersję wybranych skanów. Dopasowanie nadal zależy od rozpoznanych znaków. | Drobne przypisy, kursywa, rozkładówki i ucięte marginesy. |
| Ta sama wzmianka pojawia się kilka razy | Identyczne fragmenty na jednej stronie są usuwane w obrębie kategorii. Różnice OCR lub przedruki mogą dać kilka wierszy. | Ten sam list z dwóch wydań i kilka dopasowań w jednym akapicie. |

Przykład z arkusza. Na stronie PDF **133** są wzmianki o kilku utworach. Przy *Krzyżakach* Reymont pisze, że czytał „numer pierwszy”, więc wpis dotyczy pierwszego odcinka. Osobne wiersze dla utworów cytowanych lub ocenianych pośrednio mają odpowiednie statusy.

Żeby zmierzyć kompletność, trzeba ręcznie oznaczyć wszystkie wzmianki na próbce całych stron, a potem porównać je z tropami programu. Wtedy można policzyć, ile wzmianek program znalazł, ile pominął i ile tropów dotyczyło czegoś innego.

## Czy można uruchomić wersję 0.1?

**Tak, jako lokalną wersję pilotażową.** Przeszła cały PDF i zapisała tekst OCR dla 1 697 stron. Raport ma 44 ręcznie sprawdzone wzmianki i 3 031 automatycznych dopasowań. Zgodność OCR w próbce ośmiu fragmentów wyniosła 95,8% po pominięciu cyfr i interpunkcji. Kompletność wykrywania wszystkich lektur nie została zmierzona na niezależnie oznaczonej próbce stron.

Sprawdzenie na obecnym komputerze, w PowerShell z katalogu projektu:

```powershell
& .\.venv\Scripts\python.exe main.py show 133 --context 0
& .\.venv\Scripts\python.exe main.py search --pattern 'Krzyżak\w*' --output output/krzyzacy.csv
```

Pierwsze polecenie pokaże odczyt strony 133. Drugie zapisze dopasowania w `output/krzyzacy.csv`. Gotowy raport można otworzyć od razu z [pliku Excel](../outputs/reymont/lektury-reymonta.xlsx).

Do przekazania testerowi nadaje się raport z podanymi numerami stron. Klikalne odsyłacze wskazują obecną ścieżkę PDF na tym komputerze. Na innym komputerze można odszukać stronę po numerze albo odtworzyć indeks i raport, żeby odsyłacze wskazywały nową ścieżkę. Uruchomienie programu od zera wymaga Pythona, zależności i polskiego modelu OCR, a ponowne wygenerowanie Excela także Node.js z modułem `@oai/artifact-tool`. Instalacja na drugim komputerze pozostaje do sprawdzenia.
