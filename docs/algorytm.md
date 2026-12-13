# Jak aplikacja znajduje ślady lektur

[Schemat algorytmu (PNG)](schemat-algorytmu.png)

## Od skanu do tabeli

Każdy profil skupia źródła dotyczące badanego autora. Po dodaniu PDF z dysku albo pobraniu go z bezpośredniego adresu aplikacja zapisuje dokument w tym profilu i kolejkuje analizę. Każdy dokument ma własny indeks, tropy i sprawdzone cytaty. PDF pobrany z internetu zachowuje adres, pod którym go znaleziono.

1. **Odczyt każdej strony.** Polecenie `index` renderuje stronę w skali szarości przy 240 DPI i uruchamia polski OCR Tesseract. Zapisuje w SQLite numer strony PDF, wynik OCR, tekst już osadzony w PDF oraz ocenę OCR lub błąd. Ponowne uruchomienie wznawia pracę od brakujących stron i stron zakończonych błędem.
2. **Odczyt kontrolny.** Polecenie `retry` wybiera stronę, jeśli ocena pierwszego OCR jest poniżej 85, odczyt ma mniej niż 220 znaków lub stosunek szerokości do wysokości przekracza 1,18. Drugi przebieg używa 300 DPI i zwiększa kontrast. Na szerokim skanie szuka przerwy pośrodku i może odczytać obie połówki osobno. Zachowuje obie wersje OCR.
3. **Szukanie tropów.** Aplikacja przeszukuje każdy odczyt strony osobno. Łączy wyrazy podzielone na końcu wiersza i ujednolica odstępy. Szuka sygnałów takich jak „czytałem”, ogólnych słów takich jak „książka” i zapisanych wariantów znanych tytułów. W nowych PDF-ach wychwytuje także możliwe tytuły w cudzysłowie lub zaczynające się wielką literą bezpośrednio po czasowniku lektury. Pierwszeństwo mają te, przy których pojawia się nazwisko badanego autora. Identyczne fragmenty są łączone w obrębie kategorii i strony.
4. **Sprawdzenie dowodu.** Otwórz skan i ustal, kto czytał, czego dotyczy wzmianka i jaki zakres lektury potwierdza tekst. Potem zapisz tytuł, cytat, status, numer strony PDF oraz numer drukowany, gdy jest widoczny. Samo wystąpienie tytułu lub nazwiska pozostaje tropem do sprawdzenia.
5. **Raport.** Polecenie `export` sprawdza kompletność wpisanych pól, obecność stron w indeksie i powtórzenia ręcznych wpisów. Panel pokazuje trzy tabele dla konkretnego źródła. **Sprawdzone cytaty**, **Tropy automatyczne** i **Pokrycie PDF** można pobrać w CSV.

Kod zasad wyszukiwania i odczytu jest w [main.py](../main.py). Pełne polecenia odtworzenia tabeli są w [README](../README.md).

**Siła dowodu** jest oceną reguł wyrażoną w procentach. Najwyższa ocena wymaga wyraźnej deklaracji lektury w pierwszej osobie, rozpoznawalnej nazwy lub autora i zgodności z tekstem głównym dokumentu rozpoznanego jako osobiste zapiski badanego autora. Reguły obniżają ocenę m.in. dla zaprzeczeń, cytowanych wypowiedzi i deklaracji bez potwierdzenia w tekście głównym. Skan bez warstwy tekstowej daje mniej danych o rozkładzie przypisów. Ocena pomaga kolejować kontrolę i nie jest pomiarem statystycznym. Status sprawdzonego cytatu nadaje się po weryfikacji strony. [Kod reguł oceny](../evidence.py)

**Czego dotyczy** pokazuje nazwę znajdowaną przy sygnale lektury. Program wykorzystuje m.in. opis tekstu, nazwę pisma, autora i znane warianty tytułów. Zachowuje formę ze źródła, np. „Homera”, jeśli tytuł utworu pozostaje nieustalony. Przy samym sygnale lektury bez uchwytnej nazwy pole informuje, że tytuł i autor pozostają nieustaleni.

Panel może ukryć utwory badanego autora w sprawdzonych cytatach i wynikach internetowych na podstawie kolumny **Autor**. Filtr wpływa na widok i pobierany CSV.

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

## Wyniki pilotażu na listach Reymonta

Pilotaż zapisał tekst OCR dla 1 697 stron. Raport ma 44 ręcznie sprawdzone wzmianki i 3 031 automatycznych dopasowań. Zgodność OCR w próbce ośmiu fragmentów wyniosła 95,8% po pominięciu cyfr i interpunkcji. Pomiar dotyczy odczytu tekstu. Kompletność wykrywania wszystkich lektur wymaga niezależnie oznaczonej próbki stron.

Sprawdzenie na obecnym komputerze, w PowerShell z katalogu projektu:

```powershell
& .\.venv\Scripts\python.exe main.py show 133 --context 0
& .\.venv\Scripts\python.exe main.py search --pattern 'Krzyżak\w*' --output output/krzyzacy.csv
```

Pierwsze polecenie pokaże odczyt strony 133. Drugie zapisze dopasowania w `output/krzyzacy.csv`. Gotowy raport można otworzyć od razu z [pliku Excel](../outputs/reymont/lektury-reymonta.xlsx).

W panelu kliknij trop, aby przejść do odpowiedniej strony PDF. Paczkę instalacyjną i sposób przenoszenia danych opisuje [instrukcja obsługi](instrukcja-obslugi-reymont.html).
