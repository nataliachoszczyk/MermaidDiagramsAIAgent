# E2: fine-tuning LoRA – wynik przed i po na tym samym golden secie

**Projekt:** Fine-tuning modelu do generowania diagramów Mermaid z opisów procesów w języku polskim

## 1. Cel etapu

Na etapie E2 douczamy małe otwarte modele (Qwen3 4B i Qwen3 1.7B) metodą LoRA na danych syntetycznych i
porównujemy je z tymi samymi modelami bez douczania z etapu E1 (zero-shot i few-shot). Wszystkie wyniki są
na tym samym golden secie (130 rekordów: 91 flowchartów, 34 diagramy sekwencji, 5 tekstów spoza zakresu),
tym samym prompcie systemowym i tych samych metrykach co w E1 (`docs/raport_e1.md` §3).

Model po douczeniu dostaje **tylko prompt systemowy i opis**, bez przykładów (zero-shot). Ma więc pobić
few-shot z E1 bez przykładów w prompcie.

Pytania etapu:
1. Ile daje LoRA względem modelu bazowego zero-shot i few-shot?
2. Jak wynik zależy od liczby rekordów treningowych (500 / 1000 / 2000)?
3. Czy mniejszy model (1.7B) po douczeniu dogania większy?

## 2. Dane treningowe (`data/synthetic/`, szczegóły: `data/README.md`, `docs/design.md` §3)

**Skąd.** Wszystkie rekordy wygenerował otwarty model `qwen3:30b-a3b-instruct-2507-q4_K_M` (Apache-2.0,
jego wyniki wolno używać do treningu) skryptem `uv run synthesize`, na GPU Kaggle. Dla każdego rekordu
losowana jest specyfikacja (typ diagramu, trudność, dziedzina z 35, styl opisu, narrator, rozmiar), model
pisze diagram, potem opis.

**Filtry (rekord przechodzi tylko przez wszystkie):**
1. diagram renderuje się w `mmdc` i ma strukturę zgodną ze specyfikacją;
2. opis pokrywa etykiety diagramu (próg pokrycia);
3. **round trip**: ten sam duży model dostaje tylko opis i rysuje diagram od nowa; rekord zostaje, jeśli
   rysunek zgadza się z oryginałem (węzły F1 ≥ 0,7, krawędzie F1 ≥ 0,5, ten sam typ). Odpada opis, który
   zamienia nadawcę z odbiorcą, gubi gałąź albo dodaje krok;
4. przed treningiem `prepare-train` usuwa rekordy zbyt podobne do golden (identyczny diagram albo opis,
   podobieństwo `bge-m3` ≥ 0,9) oraz rekordy val zbyt podobne do train.

| Plik | Wygenerowane | Po round tripie | Flowchart | Sekwencja | Spoza zakresu |
|---|---|---|---|---|---|
| `train.jsonl` | 1538 z 1950 planowanych | 1175 | 767 | 343 | 65 |
| `train_more2.jsonl` | 1067 z 1400 planowanych | 874 | 542 | 262 | 70 |
| **train razem** | | **2049** | 1309 | 605 | 135 |
| `val.jsonl` (inny seed) | 163 z 200 | 127 | 90 | 28 | 9 |

- Żaden rekord treningowy nie jest duplikatem golden: dedup usunął 0 rekordów train, a najbliższy opis
  dzieli z opisem golden najwyżej 36 % słów.
- **Rozmiary są zagnieżdżone:** 500 ⊂ 1000 ⊂ 2000. Podzbiory to stałe losowanie (seed 0) z `train.jsonl`,
  a 2000 = całe 1175 z `train.jsonl` + 825 z `train_more2.jsonl`. Różnica między rozmiarami to tylko
  dodane rekordy, nie inne rekordy. Trening z `train_limit` większym niż liczba czystych rekordów zatrzymuje
  się z błędem (żaden przebieg nie trenuje na mniej rekordów, niż mówi jego nazwa).

## 3. Ustawienia treningu

| | Qwen3 4B | Qwen3 1.7B |
|---|---|---|
| Wagi do treningu | `Qwen/Qwen3-4B-Instruct-2507` | `Qwen/Qwen3-1.7B` |
| Model po eksporcie | GGUF q8_0 w Ollama, szablon czatu `qwen3:4b-instruct-2507-q8_0` | GGUF q8_0, szablon `qwen3:1.7b-q8_0` |
| Myślenie | brak (model instruct) | wyłączone: pusty blok `<think></think>` w szablonie treningu, `--no-think` w ocenie, jak w E1 |

Wspólne dla wszystkich przebiegów (pliki `jobs/runs/*/lora-*.toml`):
- LoRA r 16, alpha 32, dropout 0,05, na projekcjach attention i MLP; lr 2e-4, 3 epoki, efektywny batch 8,
  warmup 3 %, max długość 2048 tokenów, seed 0; loss tylko na tokenach odpowiedzi.
- PEFT na Kaggle (2× T4, model podzielony na oba GPU), fp16.
- Po każdej epoce: scalenie adaptera, eksport do GGUF q8_0 (ta sama kwantyzacja co model bazowy w E1),
  ocena na całym val; **na golden idzie tylko epoka z najlepszym `node_f1` na val**. Golden nie służy do
  wyboru epoki.
- Ocena tym samym skryptem `evaluate` co w E1: temperatura 0, `max_tokens` 1024, dopasowanie węzłów
  `bge-m3`, τ = 0,7.

## 4. Wyniki

Wszystko na golden secie (125 diagramów + 5 tekstów spoza zakresu), zero-shot dla LoRA; E1 to te same
modele bez douczania (przebiegi na GPU z joba eval-full-q4-q17). LoRA N = trening na N rekordach.

### 4.1 Ogółem: Qwen3 4B

| Miara | zero-shot (E1) | few-shot (E1) | LoRA 500 | LoRA 1000 | LoRA 2000 |
|---|---|---|---|---|---|
| typ diagramu OK | 124 z 125 | 125 z 125 | 124 z 125 | 125 z 125 | 123 z 125 |
| renderuje się | 114 z 125 | 120 z 125 | 122 z 125 | 123 z 125 | 124 z 125 |
| **węzły F1** | **0,77** | **0,90** | **0,89** | **0,93** | **0,92** |
| **krawędzie F1** | **0,63** | **0,79** | **0,70** | **0,78** | **0,79** |
| kształty OK (flowchart) | 0,77 | 0,95 | 0,98 | 0,99 | 0,99 |
| odmowa poprawna | 5 z 5 | 5 z 5 | 5 z 5 | 5 z 5 | 5 z 5 |
| ucięte odpowiedzi | 0 | 0 | 2 | 0 | 0 |

### 4.2 Ogółem: Qwen3 1.7B

| Miara | zero-shot (E1) | few-shot (E1) | LoRA 500 | LoRA 1000 | LoRA 2000 |
|---|---|---|---|---|---|
| typ diagramu OK | 89 z 125 | 109 z 125 | 124 z 125 | 120 z 125 | 123 z 125 |
| renderuje się | 50 z 125 | 115 z 125 | 125 z 125 | 124 z 125 | 124 z 125 |
| **węzły F1** | **0,23** | **0,73** | **0,89** | **0,87** | **0,90** |
| **krawędzie F1** | **0,12** | **0,54** | **0,65** | **0,67** | **0,74** |
| kształty OK (flowchart) | 0,74 | 0,90 | 0,97 | 0,98 | 1,00 |
| odmowa poprawna | 3 z 5 | 4 z 5 | 4 z 5 | 4 z 5 | 4 z 5 |
| ucięte odpowiedzi | 2 | 1 | 0 | 0 | 0 |

### 4.3 Według typu diagramu (węzły F1 / krawędzie F1)

Qwen3 4B:

| Typ | n | zero-shot (E1) | few-shot (E1) | LoRA 500 | LoRA 1000 | LoRA 2000 |
|---|---|---|---|---|---|---|
| flowchart | 91 | 0,77 / 0,66 | 0,92 / 0,84 | 0,89 / 0,72 | 0,92 / 0,80 | 0,91 / 0,80 |
| sequenceDiagram | 34 | 0,76 / 0,54 | 0,84 / 0,65 | 0,88 / 0,66 | 0,94 / 0,74 | 0,95 / 0,76 |

Qwen3 1.7B:

| Typ | n | zero-shot (E1) | few-shot (E1) | LoRA 500 | LoRA 1000 | LoRA 2000 |
|---|---|---|---|---|---|---|
| flowchart | 91 | 0,31 / 0,17 | 0,82 / 0,65 | 0,88 / 0,69 | 0,91 / 0,73 | 0,91 / 0,79 |
| sequenceDiagram | 34 | 0,00 / 0,00 | 0,48 / 0,26 | 0,92 / 0,54 | 0,77 / 0,49 | 0,88 / 0,59 |

### 4.4 Według stylu opisu (węzły F1 / krawędzie F1)

Qwen3 4B:

| Styl | n | zero-shot (E1) | few-shot (E1) | LoRA 500 | LoRA 1000 | LoRA 2000 |
|---|---|---|---|---|---|---|
| brief | 41 | 0,82 / 0,67 | 0,92 / 0,82 | 0,92 / 0,74 | 0,94 / 0,76 | 0,94 / 0,78 |
| natural | 41 | 0,65 / 0,49 | 0,84 / 0,70 | 0,87 / 0,65 | 0,91 / 0,75 | 0,88 / 0,72 |
| structured | 43 | 0,82 / 0,72 | 0,93 / 0,84 | 0,87 / 0,72 | 0,94 / 0,84 | 0,95 / 0,87 |

Qwen3 1.7B:

| Styl | n | zero-shot (E1) | few-shot (E1) | LoRA 500 | LoRA 1000 | LoRA 2000 |
|---|---|---|---|---|---|---|
| brief | 41 | 0,21 / 0,11 | 0,70 / 0,51 | 0,89 / 0,58 | 0,89 / 0,62 | 0,92 / 0,70 |
| natural | 41 | 0,15 / 0,07 | 0,72 / 0,50 | 0,86 / 0,61 | 0,81 / 0,60 | 0,88 / 0,68 |
| structured | 43 | 0,32 / 0,18 | 0,75 / 0,60 | 0,91 / 0,76 | 0,91 / 0,78 | 0,91 / 0,83 |

### 4.5 Według trudności (węzły F1 / krawędzie F1)

Qwen3 4B:

| Trudność | n | zero-shot (E1) | few-shot (E1) | LoRA 500 | LoRA 1000 | LoRA 2000 |
|---|---|---|---|---|---|---|
| easy | 12 | 0,84 / 0,72 | 0,93 / 0,82 | 0,90 / 0,82 | 0,97 / 0,87 | 0,86 / 0,76 |
| hard | 13 | 0,59 / 0,48 | 0,86 / 0,74 | 0,75 / 0,57 | 0,90 / 0,71 | 0,97 / 0,80 |
| medium | 100 | 0,78 / 0,64 | 0,90 / 0,79 | 0,90 / 0,70 | 0,93 / 0,78 | 0,92 / 0,79 |

Qwen3 1.7B:

| Trudność | n | zero-shot (E1) | few-shot (E1) | LoRA 500 | LoRA 1000 | LoRA 2000 |
|---|---|---|---|---|---|---|
| easy | 12 | 0,00 / 0,00 | 0,50 / 0,41 | 0,91 / 0,65 | 0,74 / 0,58 | 0,86 / 0,70 |
| hard | 13 | 0,34 / 0,19 | 0,67 / 0,42 | 0,90 / 0,59 | 0,85 / 0,60 | 0,86 / 0,66 |
| medium | 100 | 0,24 / 0,13 | 0,76 / 0,57 | 0,88 / 0,66 | 0,89 / 0,69 | 0,92 / 0,75 |

## 5. Analiza

**1. LoRA bez przykładów w prompcie dorównuje few-shot (4B) albo wyraźnie go przewyższa (1.7B).**

| Model | zero-shot (E1) | few-shot (E1) | najlepsza LoRA | zmiana względem zero-shot | względem few-shot |
|---|---|---|---|---|---|
| Qwen3 4B | 0,77 / 0,63 | 0,90 / 0,79 | 0,93 / 0,78 (1000), 0,92 / 0,79 (2000) | +0,15–0,16 / +0,15–0,16 | +0,02–0,03 / −0,01–0,00 |
| Qwen3 1.7B | 0,23 / 0,12 | 0,73 / 0,54 | 0,90 / 0,74 (2000) | +0,67 / +0,62 | +0,17 / +0,20 |

(węzły F1 / krawędzie F1)

- **4B:** po LoRA model bez przykładów jest na poziomie few-shot. Węzły są trochę lepsze, krawędzie takie
  same. Mniej diagramów się nie renderuje (1 przy 2000 wobec 5 w few-shot), a kształty są prawie bez błędów
  (0,99 wobec 0,95). Prompt jest za to krótszy o 3 przykłady.
- **1.7B:** największy zysk. Bez douczania model w połowie przypadków nie dawał renderującego się diagramu
  (50 z 125) i źle wybierał typ (89 z 125). Po LoRA już na 500 rekordach: 125 z 125 i 124 z 125. Douczony 1.7B
  (2000) ma węzły na poziomie 4B few-shot (0,90 wobec 0,90), krawędzie zostają niżej (0,74 wobec 0,79), a na
  flowchartach jest blisko (0,91 / 0,79 wobec 0,92 / 0,84). Model ponad dwa razy mniejszy, bez przykładów.
- **Diagramy sekwencji zyskują najwięcej:** 4B z 0,84 / 0,65 (few-shot) do 0,95 / 0,76 (2000). W few-shot 4
  z 34 diagramów sekwencji nie renderowały się przez składnię `alt`/`else` (`stopelse`, `profilend`); po LoRA
  żaden.
- **Flowcharty po LoRA mają słabsze krawędzie niż w few-shot** (4B: 0,80 wobec 0,84). Przyczyna w punkcie 3.

**2. Rozmiar danych: dla 4B wystarcza 1000 rekordów, 1.7B zyskuje jeszcze na 2000.**
- 4B: 500 → 1000: +0,04 węzłów, +0,08 krawędzi, więcej niż rozrzut między seedami (ok. 0,01 / 0,06).
  1000 → 2000: −0,01 / +0,01, czyli w granicach szumu.
- 1.7B: 500 → 1000: −0,02 / +0,02, bez poprawy; przy 1000 model 5 razy narysował diagram sekwencji jako
  flowchart (przy 500 – ani razu), co obniża węzły sekwencji (0,92 → 0,77). 1000 → 2000: +0,04 / +0,07,
  krawędzie rosną bardziej niż rozrzut między seedami. **Mniejszy model korzysta z większej liczby danych,
  4B już nie.**
- Wybór epoki na val niewiele mówi: val (syntetyczny) ma 0,97–0,996 dla prawie każdej epoki, a różnice na
  golden są większe niż na val.

**3. Główne ograniczenie to styl danych syntetycznych, nie rozmiar.** Generator prawie zawsze stawia przed
decyzją osobny krok „Sprawdź X” (`B[Sprawdź, czy e-mail został odebrany] --> C{Czy e-mail został odebrany?}`).
W golden takich miejsc jest mało, bo opis zwykle mówi tylko „sprawdzam, czy…” i referencja ma od razu romb.

| | flowcharty z krokiem „Sprawdź …” tuż przed decyzją |
|---|---|
| train (`train.jsonl` / `train_more2.jsonl`) | 581 z 767 / 395 z 542 |
| golden (referencje) | 11 z 91 |
| 4B zero-shot / few-shot | 0 / 11 z 91 |
| 4B LoRA 500 / 1000 / 2000 | 54 / 44 / 36 z 91 |
| 1.7B LoRA 500 / 1000 / 2000 | 57 / 44 / 37 z 91 |

- Model przejął ten nawyk z danych. Na flowchartach, których referencja nie ma takiego kroku, odpowiedź
  4B LoRA 2000 z dodanym krokiem ma krawędzie F1 0,65, a bez niego 0,87 (1.7B LoRA 2000: 0,69 wobec 0,82).
  Z większą liczbą danych nawyk słabnie (4B: 54 → 44 → 36), choć udział takich diagramów w danych jest ten sam.
  Dodatkowy węzeł zmienia krawędzie wokół decyzji, więc metryka traktuje je jako błędne, choć diagram jest
  logicznie poprawny. To korelacja: część tych rekordów może być po prostu trudniejsza.
- Przykład (golden-flow-0058, `structured`): referencja `B[Wyślij e-mail] --> C{Czy e-mail został odebrany?}`,
  4B LoRA 1000 `B[Wyślij e-mail] --> C[Sprawdź, czy e-mail został odebrany] --> D{Czy e-mail został odebrany?}`.
  Węzły F1 0,91, krawędzie 0,18.
- Wniosek na przyszłość: w prompcie syntezy (`prompts/synth_diagram.txt`) różnicować ten wzorzec albo go
  ograniczyć. Round trip go nie wyłapie, bo duży model rysuje tak samo.

**4. Rekord po rekordzie: 4B LoRA 2000 wobec 4B few-shot** (zmiana sumy węzłów i krawędzi F1 > 0,1):
lepiej 44 rekordy, gorzej 27, bez zmian 54.
- Lepiej: 29 flowchartów i 15 diagramów sekwencji; najwięcej to diagramy, które w few-shot się nie
  renderowały (5), i diagramy sekwencji z trafniejszymi komunikatami.
- Gorzej: 22 flowcharty i 5 diagramów sekwencji, głównie przez dodatkowy krok przed decyzją (punkt 3) albo inne
  sformułowanie etykiet niż w referencji. Najczęściej w stylu `brief` (14) i `natural` (11), rzadko w
  `structured` (2).
- 1.7B LoRA 2000 wobec 1.7B few-shot: lepiej 74 (51 flowchartów, 23 diagramy sekwencji), gorzej 19, bez
  zmian 32. Zysk to głównie poprawny typ diagramu (few-shot rysował diagramy sekwencji jako flowcharty) i
  diagramy, które się renderują.

**5. Pozostałe błędy.**
- 4B LoRA 2000: jeden diagram się nie renderuje (golden-flow-0026: nawias w etykiecie bez cudzysłowów,
  `D[Zmień plan (upgrade/downgrade)]`), dwa flowcharty narysowane jako diagram sekwencji. Odmowy 5 z 5.
- 1.7B LoRA 2000: jeden diagram sekwencji się nie renderuje (golden-seq-0004, blok `alt`/`else`), po jednym
  diagramie każdego typu narysowanym jako drugi typ. We wszystkich rozmiarach ten sam tekst spoza zakresu
  (golden-none-0004, wierszyk) model przepisuje zamiast odpowiedzieć `BRAK_PROCESU`; fałszywych odmów przy
  prawdziwych procesach nie ma.

**6. Wnioski.**
- Fine-tuning LoRA na ok. 1000 rekordach syntetycznych daje modelowi 4B jakość few-shot bez przykładów
  w prompcie (0,93 / 0,78 wobec 0,90 / 0,79), a na diagramach sekwencji wyraźnie lepszą.
- Mały model 1.7B po LoRA na 2000 rekordach przechodzi od bezużytecznego (0,23 / 0,12) do 0,90 / 0,74, czyli
  poziomu 4B few-shot na węzłach.
- Dla 4B więcej danych z tego samego generatora (2000) już nie pomaga; większy zysk dałaby różnorodność
  danych (punkt 3) niż ich ilość. 1.7B jeszcze na danych zyskuje.
- Błędy renderowania są już rzadkie (1 z 125 dla 4B); naprawę z komunikatem błędu `mmdc` sprawdzimy w E3.

## 6. Ograniczenia

- **Szum między seedami.** Ten sam trening (4B, 500 rekordów, wcześniejsza pula 880 rekordów) z seedem 0 i 1
  dał 0,925 / 0,765 i 0,915 / 0,707. Różnice krawędzi F1 mniejsze niż ok. 0,06 nie są więc rozstrzygające;
  węzły są stabilniejsze (ok. 0,01).
- **Val słabo rozróżnia epoki.** Val jest syntetyczny, z tego samego generatora co train, i prawie każda epoka
  ma na nim ok. 0,97–0,99 węzłów F1. Wybór epoki jest przez to bliski losowemu.
- **Jeden generator.** Opis i diagram pisze ta sama rodzina modeli, więc styl danych (np. krok „Sprawdź …”
  przed decyzją, §5) przechodzi do modelu. Round trip tego nie wyłapie.

## 7. Jak odtworzyć

- Dane: joby `synth-full`, `synth-verify-full`, `synth-more`, `synth-more2` (`jobs/JOBS.md`), filtr
  `uv run filter-synth`.
- Trening i ocena: `uv run kaggle-finetune --config jobs/runs/<job>/<codename>.toml` w kernelu Kaggle
  (`jobs/runs/<job>/run.py`); pliki wyników w `jobs/runs/<job>/output/<codename>/`.
