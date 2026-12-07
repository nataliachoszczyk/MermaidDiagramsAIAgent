# E2: fine-tuning LoRA – wynik przed i po na tym samym golden secie

**Projekt:** Fine-tuning modelu do generowania diagramów Mermaid z opisów procesów w języku polskim

## 1. Cel etapu E2

Douczamy małe otwarte modele (Qwen3 4B i Qwen3 1.7B) metodą LoRA na danych syntetycznych i porównujemy je
z tymi samymi modelami bez douczania z E1 (zero-shot i few-shot). Golden set (130 rekordów: 91 flowchartów,
34 diagramy sekwencji, 5 tekstów spoza zakresu), prompt systemowy i metryki są te same co w E1
(`docs/raport_e1.md` §3).

Douczony model dostaje **tylko prompt systemowy i opis**, bez przykładów (zero-shot), więc ma pobić few-shot
z E1 bez przykładów w prompcie. Punktem odniesienia jest też **Gemini 3 Flash** z E1
(`google/gemini-3-flash-preview`, tylko prompting; wyniki z przebiegów E1).

## 2. Dane treningowe (`data/synthetic/`, szczegóły: `data/README.md`, `docs/design.md` §3)

| Zbiór | Razem | Flowchart | Sekwencja | Spoza zakresu |
|---|---|---|---|---|
| train | 2049 | 1309 | 605 | 135 |
| val | 127 | 90 | 28 | 9 |

Rekord to opis procesu po polsku i diagram Mermaid (dla tekstu spoza zakresu: `BRAK_PROCESU`). Do treningu
bierzemy 500, 1000 albo 2000 rekordów train; mniejsze zbiory są zawarte w większych (500 ⊂ 1000 ⊂ 2000).

**Generowanie.** Otwarty model `qwen3:30b-a3b-instruct-2507-q4_K_M` (`uv run synthesize`, GPU Kaggle)
dostaje losową specyfikację (typ diagramu, trudność, dziedzina z 35, styl opisu, narrator, rozmiar), rysuje
diagram, a potem pisze do niego opis. Val ma inny seed niż train.

**Filtry** (rekord zostaje tylko po przejściu wszystkich):
1. diagram renderuje się w `mmdc` i ma strukturę zgodną ze specyfikacją;
2. opis zawiera etykiety diagramu oraz każdy warunek i powtórzenie;
3. **round trip**: ten sam model rysuje diagram od nowa z samego opisu; rekord zostaje, jeśli rysunek zgadza
   się z oryginałem (węzły F1 ≥ 0,7, krawędzie F1 ≥ 0,5, ten sam typ);
4. `prepare-train` usuwa rekordy zbyt podobne do golden (identyczny diagram albo opis, podobieństwo `bge-m3`
   ≥ 0,9) oraz rekordy val zbyt podobne do train. Najbliższy opis treningowy dzieli z opisem golden najwyżej
   36 % słów.

## 3. Ustawienia treningu

| | Qwen3 4B | Qwen3 1.7B |
|---|---|---|
| Wagi do treningu | `Qwen/Qwen3-4B-Instruct-2507` | `Qwen/Qwen3-1.7B` |
| Model po eksporcie | GGUF q8_0 w Ollama, szablon czatu `qwen3:4b-instruct-2507-q8_0` | GGUF q8_0, szablon `qwen3:1.7b-q8_0` |
| Myślenie | brak (model instruct) | wyłączone: pusty blok `<think></think>` w szablonie treningu, `--no-think` w ocenie, jak w E1 |

- LoRA r 16, alpha 32, dropout 0,05, na projekcjach attention i MLP; lr 2e-4, 3 epoki, efektywny batch 8,
  warmup 3 %, max 2048 tokenów, seed 0; loss tylko na tokenach odpowiedzi. PEFT na Kaggle (2× T4), fp16.
- Po każdej epoce: scalenie adaptera, eksport do GGUF q8_0 (ta sama kwantyzacja co w E1) i ocena na val.
  **Na golden idzie tylko epoka z najlepszym `node_f1` na val**; golden nie służy do wyboru epoki.
- Ocena tym samym skryptem `evaluate` co w E1: temperatura 0, `max_tokens` 1024, dopasowanie węzłów
  `bge-m3`, τ = 0,7.

## 4. Wyniki

Golden set (125 diagramów + 5 tekstów spoza zakresu), LoRA zero-shot; LoRA N = trening na N rekordach.
E1 to te same modele bez douczania (job eval-full-q4-q17), Gemini to joby eval-gemini-zs i eval-gemini-fs.
Wykresy rysuje `uv run --group report e2-charts` z tych samych plików wyników.

![Węzły F1 i krawędzie F1: zero-shot i few-shot z E1 oraz LoRA 2000 z E2, dla Qwen3 1.7B, Qwen3 4B i Gemini 3 Flash](img/e2/przed_po.png)

*Rys. 1. Skrót wyników: przed i po douczeniu. LoRA = 2000 rekordów, bez przykładów w prompcie; Gemini 3 Flash
to model odniesienia bez douczania (szczegóły w §4.1).*

### 4.1 Wszystkie douczone modele i Gemini 3 Flash

Gemini z E1: ten sam golden set, prompt, few-shot (3 przykłady), temperatura 0, myślenie wyłączone; działa
przez Kaggle Model Proxy, Qwen3 lokalnie w Ollama.

Wszystkie douczone modele obok Gemini. Pogrubione: wiersz „ogółem” i kolumny głównego porównania z rys. 1
(Gemini few-shot jako najsilniejszy punkt odniesienia, LoRA 2000 obu modeli). Wyniki Qwen3 bez douczania (E1)
są w §4.2–4.6.

| Miara | Gemini zero-shot | **Gemini few-shot** | 4B LoRA 500 | 4B LoRA 1000 | **4B LoRA 2000** | 1.7B LoRA 500 | 1.7B LoRA 1000 | **1.7B LoRA 2000** |
|---|---|---|---|---|---|---|---|---|
| typ diagramu OK | 125 z 125 | 124 z 125 | 124 z 125 | 125 z 125 | 123 z 125 | 124 z 125 | 120 z 125 | 123 z 125 |
| renderuje się | 125 z 125 | 125 z 125 | 122 z 125 | 123 z 125 | 124 z 125 | 125 z 125 | 124 z 125 | 124 z 125 |
| **węzły F1** | **0,88** | **0,96** | **0,89** | **0,93** | **0,92** | **0,89** | **0,87** | **0,90** |
| **krawędzie F1** | **0,78** | **0,88** | **0,70** | **0,78** | **0,79** | **0,65** | **0,67** | **0,74** |
| kształty OK (flowchart) | 0,87 | 0,99 | 0,98 | 0,99 | 0,99 | 0,97 | 0,98 | 1,00 |
| odmowa poprawna | 5 z 5 | 5 z 5 | 5 z 5 | 5 z 5 | 5 z 5 | 4 z 5 | 4 z 5 | 4 z 5 |
| przykłady w prompcie | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 |

Ogółem oraz według typu, stylu i trudności (węzły F1 / krawędzie F1):

| Grupa | n | Gemini zero-shot | **Gemini few-shot** | 4B LoRA 500 | 4B LoRA 1000 | **4B LoRA 2000** | 1.7B LoRA 500 | 1.7B LoRA 1000 | **1.7B LoRA 2000** |
|---|---|---|---|---|---|---|---|---|---|
| **ogółem** | **125** | **0,88 / 0,78** | **0,96 / 0,88** | **0,89 / 0,70** | **0,93 / 0,78** | **0,92 / 0,79** | **0,89 / 0,65** | **0,87 / 0,67** | **0,90 / 0,74** |
| flowchart | 91 | 0,85 / 0,77 | 0,95 / 0,89 | 0,89 / 0,72 | 0,92 / 0,80 | 0,91 / 0,80 | 0,88 / 0,69 | 0,91 / 0,73 | 0,91 / 0,79 |
| sequenceDiagram | 34 | 0,97 / 0,81 | 0,99 / 0,85 | 0,88 / 0,66 | 0,94 / 0,74 | 0,95 / 0,76 | 0,92 / 0,54 | 0,77 / 0,49 | 0,88 / 0,59 |
| brief | 41 | 0,89 / 0,80 | 0,96 / 0,88 | 0,92 / 0,74 | 0,94 / 0,76 | 0,94 / 0,78 | 0,89 / 0,58 | 0,89 / 0,62 | 0,92 / 0,70 |
| natural | 41 | 0,85 / 0,69 | 0,96 / 0,84 | 0,87 / 0,65 | 0,91 / 0,75 | 0,88 / 0,72 | 0,86 / 0,61 | 0,81 / 0,60 | 0,88 / 0,68 |
| structured | 43 | 0,91 / 0,83 | 0,98 / 0,91 | 0,87 / 0,72 | 0,94 / 0,84 | 0,95 / 0,87 | 0,91 / 0,76 | 0,91 / 0,78 | 0,91 / 0,83 |
| easy | 12 | 0,85 / 0,71 | 0,96 / 0,85 | 0,90 / 0,82 | 0,97 / 0,87 | 0,86 / 0,76 | 0,91 / 0,65 | 0,74 / 0,58 | 0,86 / 0,70 |
| medium | 100 | 0,88 / 0,78 | 0,96 / 0,88 | 0,90 / 0,70 | 0,93 / 0,78 | 0,92 / 0,79 | 0,88 / 0,66 | 0,89 / 0,69 | 0,92 / 0,75 |
| hard | 13 | 0,96 / 0,85 | 0,99 / 0,89 | 0,75 / 0,57 | 0,90 / 0,71 | 0,97 / 0,80 | 0,90 / 0,59 | 0,85 / 0,60 | 0,86 / 0,66 |

![Mapa ciepła: węzły F1 i krawędzie F1 dla każdego modelu i ustawienia, ogółem oraz według typu diagramu, stylu opisu i trudności](img/e2/mapa_wynikow.png)

*Rys. 2. Wszystkie wyniki z §4.1–4.6 na jednej mapie; ciemniejsze pole = wyższe F1. Grupy easy
i hard mają tylko 12 i 13 diagramów.*

### 4.2 Ogółem: Qwen3 4B

| Miara | zero-shot (E1) | few-shot (E1) | LoRA 500 | LoRA 1000 | LoRA 2000 |
|---|---|---|---|---|---|
| typ diagramu OK | 124 z 125 | 125 z 125 | 124 z 125 | 125 z 125 | 123 z 125 |
| renderuje się | 114 z 125 | 120 z 125 | 122 z 125 | 123 z 125 | 124 z 125 |
| **węzły F1** | **0,77** | **0,90** | **0,89** | **0,93** | **0,92** |
| **krawędzie F1** | **0,63** | **0,79** | **0,70** | **0,78** | **0,79** |
| kształty OK (flowchart) | 0,77 | 0,95 | 0,98 | 0,99 | 0,99 |
| odmowa poprawna | 5 z 5 | 5 z 5 | 5 z 5 | 5 z 5 | 5 z 5 |
| ucięte odpowiedzi | 0 | 0 | 2 | 0 | 0 |

### 4.3 Ogółem: Qwen3 1.7B

| Miara | zero-shot (E1) | few-shot (E1) | LoRA 500 | LoRA 1000 | LoRA 2000 |
|---|---|---|---|---|---|
| typ diagramu OK | 89 z 125 | 109 z 125 | 124 z 125 | 120 z 125 | 123 z 125 |
| renderuje się | 50 z 125 | 115 z 125 | 125 z 125 | 124 z 125 | 124 z 125 |
| **węzły F1** | **0,23** | **0,73** | **0,89** | **0,87** | **0,90** |
| **krawędzie F1** | **0,12** | **0,54** | **0,65** | **0,67** | **0,74** |
| kształty OK (flowchart) | 0,74 | 0,90 | 0,97 | 0,98 | 1,00 |
| odmowa poprawna | 3 z 5 | 4 z 5 | 4 z 5 | 4 z 5 | 4 z 5 |
| ucięte odpowiedzi | 2 | 1 | 0 | 0 | 0 |

### 4.4 Według typu diagramu (węzły F1 / krawędzie F1)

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

![Węzły F1 i krawędzie F1 według typu diagramu: zero-shot, few-shot i LoRA 2000 dla Qwen3 1.7B, Qwen3 4B i Gemini 3 Flash](img/e2/typ_diagramu.png)

*Rys. 3. Wyniki według typu diagramu. Qwen3 1.7B zero-shot rysował każdy diagram sekwencji jako flowchart
(0,00).*

### 4.5 Według stylu opisu (węzły F1 / krawędzie F1)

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

### 4.6 Według trudności (węzły F1 / krawędzie F1)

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

- **4B:** bez przykładów jest na poziomie few-shot, a mniej diagramów się nie renderuje (1 wobec 5)
  i kształty są prawie bezbłędne (0,99 wobec 0,95).
- **1.7B:** największy zysk. Bez douczania renderowało się 50 z 125 diagramów, a typ był dobry w 89 z 125;
  już po 500 rekordach: 125 z 125 i 124 z 125. Po 2000 ma węzły jak 4B few-shot (0,90), krawędzie niżej
  (0,74 wobec 0,79).
- **Diagramy sekwencji zyskują najwięcej:** 4B z 0,84 / 0,65 (few-shot) do 0,95 / 0,76. Błędy składni
  `alt`/`else`, przez które w few-shot nie renderowały się 4 z 34 diagramów sekwencji, u 4B po LoRA znikają.
- **Flowcharty po LoRA mają słabsze krawędzie niż w few-shot** (4B: 0,80 wobec 0,84); przyczyna w punkcie 3.

**2. Rozmiar danych: dla 4B wystarcza 1000 rekordów, 1.7B zyskuje jeszcze na 2000.**
- Rozrzut między seedami zmierzyliśmy, powtarzając trening 4B na 500 rekordach (wcześniejsza wersja danych) z seedem 1: ok. 0,01 na
  węzłach i 0,06 na krawędziach. Mniejsze różnice nie są rozstrzygające.
- 4B: 500 → 1000: +0,04 / +0,08, ponad szumem; 1000 → 2000: −0,01 / +0,01, w granicach szumu.
- 1.7B: 500 → 1000 bez poprawy (przy 1000 pięć diagramów sekwencji narysowanych jako flowchart);
  1000 → 2000: +0,04 / +0,07.
- Val (syntetyczny) ma 0,96–1,00 węzłów F1 po prawie każdej epoce, więc słabo rozróżnia checkpointy.

![Węzły F1 i krawędzie F1 w zależności od liczby rekordów treningowych (500, 1000, 2000) dla Qwen3 4B i 1.7B po LoRA, z liniami Gemini 3 Flash zero-shot i few-shot](img/e2/rozmiar_danych.png)

*Rys. 4. Wynik na golden w zależności od liczby rekordów treningowych; linie przerywane: Gemini 3 Flash.
Oś pionowa zaczyna się od 0,6.*

![Loss treningu po krokach i węzły F1 na val po każdej epoce, dla Qwen3 1.7B i 4B przy 500, 1000 i 2000 rekordach](img/e2/trening.png)

*Rys. 5. Góra: loss treningu (skala log.) spada najmocniej na początku pierwszej epoki i w trzeciej się
spłaszcza. Dół: węzły F1 na val po każdej epoce; kółko = epoka oceniona na golden.*

**3. Główne ograniczenie to styl danych syntetycznych, nie rozmiar.** Generator prawie zawsze stawia przed
decyzją osobny krok „Sprawdź X” (`B[Sprawdź, czy e-mail został odebrany] --> C{Czy e-mail został odebrany?}`),
a referencje golden zwykle mają od razu romb. Liczymy krok z etykietą zaczynającą się od „Sprawdź”, z którego
krawędź prowadzi prosto do rombu (`report/patterns.py`).

| | flowcharty z krokiem „Sprawdź …” tuż przed decyzją |
|---|---|
| train | 1004 z 1309 |
| golden (referencje) | 11 z 91 |
| 4B zero-shot / few-shot | 0 / 11 z 91 |
| Gemini zero-shot / few-shot | 0 / 11 z 91 |
| 4B LoRA 500 / 1000 / 2000 | 56 / 44 / 38 z 91 |
| 1.7B LoRA 500 / 1000 / 2000 | 57 / 44 / 37 z 91 |

- Model przejął ten nawyk z danych. Na flowchartach bez takiego kroku w referencji 4B LoRA 2000 ma krawędzie
  F1 0,66, gdy go doda, a 0,87, gdy nie (1.7B: 0,69 wobec 0,82). Diagram jest logicznie poprawny, ale
  dodatkowy węzeł zmienia krawędzie wokół decyzji.
- Przykład (golden-flow-0058): referencja `B[Wyślij e-mail] --> C{Czy e-mail został odebrany?}`, 4B LoRA 1000
  wstawia między nie `C[Sprawdź, czy e-mail został odebrany]`; węzły F1 0,91, krawędzie 0,18.
- Z większą liczbą danych nawyk słabnie (4B: 56 → 44 → 38). Round trip go nie wyłapie, bo duży model rysuje
  tak samo; trzeba go ograniczyć w prompcie syntezy (`prompts/synth_diagram.txt`).

**4. Douczony 4B przegania Gemini 3 Flash bez przykładów, ale nie Gemini z przykładami** (§4.1, rys. 1, 2 i 4).
- **Wobec Gemini zero-shot:** 4B LoRA 2000 ma lepsze węzły (0,92 wobec 0,88) i takie same krawędzie
  (0,79 wobec 0,78); na flowchartach jest lepszy w obu miarach (0,91 / 0,80 wobec 0,85 / 0,77).
- **Wobec Gemini few-shot zostaje luka** 0,04 / 0,09 (0,92 / 0,79 wobec 0,96 / 0,88), największa na
  krawędziach flowchartów (0,80 wobec 0,89; Gemini dodaje krok „Sprawdź …” 11 razy, 4B LoRA 38), krawędziach
  diagramów sekwencji (0,76 wobec 0,85) i w stylu `natural` (0,88 / 0,72 wobec 0,96 / 0,84).
- Gemini renderuje 125 z 125 diagramów, 4B LoRA 2000 124 z 125; oba odmawiają poprawnie 5 z 5.

**5. Rekord po rekordzie** (zmiana sumy węzłów i krawędzi F1 > 0,1):
- 4B LoRA 2000 wobec 4B few-shot: lepiej 44 (m.in. 5 diagramów, które w few-shot się nie renderowały),
  gorzej 27 (głównie krok przed decyzją albo inne sformułowanie etykiet), bez zmian 54.
- 1.7B LoRA 2000 wobec 1.7B few-shot: lepiej 74, gorzej 19, bez zmian 32; zysk to głównie poprawny typ
  diagramu i diagramy, które się renderują.

**6. Pozostałe błędy.**
- 4B LoRA 2000: 1 diagram się nie renderuje (golden-flow-0026, nawias w etykiecie bez cudzysłowów), 2
  flowcharty narysowane jako diagram sekwencji.
- 1.7B LoRA 2000: 1 diagram sekwencji się nie renderuje (golden-seq-0004, blok `alt`/`else`), 2 diagramy
  złego typu; tekst spoza zakresu golden-none-0004 (wierszyk) model przepisuje zamiast odpowiedzieć
  `BRAK_PROCESU`. Fałszywych odmów nie ma.

**7. Wnioski.**
- LoRA na ok. 1000 rekordach daje 4B jakość few-shot bez przykładów w prompcie, a na diagramach sekwencji
  wyraźnie lepszą.
- 1.7B po LoRA na 2000 rekordach przechodzi z 0,23 / 0,12 do 0,90 / 0,74.
- Dla 4B więcej danych z tego samego generatora już nie pomaga; większy zysk dałaby różnorodność danych.
- Douczony 4B jest lepszy od Gemini zero-shot, ale słabszy od Gemini few-shot.
- Błędy renderowania są rzadkie (1 z 125 dla 4B); naprawę po błędzie `mmdc` sprawdzimy w E3.

## 6. Podsumowanie: co zostało wykonane od E1

- **Synteza danych:** `uv run synthesize` z modelem `qwen3:30b-a3b-instruct-2507-q4_K_M` na Kaggle (T4):
  losowa specyfikacja → diagram → opis; 2049 rekordów train i 127 val.
- **Filtry danych:** render i struktura w `mmdc`, pokrycie etykiet, warunków i powtórzeń, round trip
  (`kaggle-verify`, `filter-synth`: węzły F1 ≥ 0,7, krawędzie F1 ≥ 0,5), deduplikacja względem golden
  (`prepare-train`, `bge-m3` ≥ 0,9).
- **Trening:** LoRA w PEFT (`kaggle-finetune`), r 16, alpha 32, lr 2e-4, 3 epoki, 2× T4; Qwen3 1.7B z pustym
  blokiem `<think></think>` (myślenie wyłączone).
- **Eksport i wybór epoki:** scalenie adaptera → GGUF q8_0 → Ollama po każdej epoce; na golden idzie epoka
  z najlepszym `node_f1` na val.
- **Modele:** 6 przebiegów, Qwen3 4B i Qwen3 1.7B × 500 / 1000 / 2000 rekordów (zagnieżdżone podzbiory),
  oraz powtórka 4B na 500 rekordach z innym seedem do pomiaru szumu.
- **Ocena:** ten sam golden set (130), prompt systemowy, metryki i `evaluate` co w E1, temperatura 0,
  zero-shot; porównanie z E1 (zero-shot, few-shot) i Gemini 3 Flash.
- **Raport:** tabele wyników, analiza błędów i 5 wykresów (`uv run --group report e2-charts`).
