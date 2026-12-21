# E3: agent z narzędziami poprawiający diagramy

**Projekt:** Fine-tuning modelu do generowania diagramów Mermaid z opisów procesów w języku polskim

## 1. Cel etapu E3

Sprawdzamy, czy agent, który po narysowaniu diagramu kontroluje go narzędziami i poprawia, daje lepszy wynik
niż sam douczony model z E2. Golden set (130 rekordów: 91 flowchartów, 34 diagramy sekwencji, 5 tekstów spoza
zakresu) i metryki są te same co w E1 i E2.

Punktem startowym jest **Qwen3 4B po LoRA na 2000 rekordach**: render 0,992, węzły F1 0,922, krawędzie F1
0,792. Do naprawy samych błędów renderowania jest mało: nie renderuje się 1 diagram ze 125.

## 2. Jak działa agent (szczegóły: `docs/design.md` §6.1)

Modele są te same co w E2, nic nie było douczane na potrzeby E3:

| Rola | Model |
|---|---|
| rysuje szkic | Qwen3 4B po LoRA (2000); w ocenie używamy zapisanych odpowiedzi z E2 |
| kontroler (wybiera narzędzia) i edytor | bazowy Qwen3 4B instruct |
| dopasowanie węzłów w metrykach | `bge-m3` |

Kroki dla jednego opisu:

1. Model z LoRA rysuje szkic. Odpowiedzi `BRAK_PROCESU` agent nie zmienia.
2. Agent sprawdza i poprawia diagram narzędziami.
3. Wynikiem jest końcowy diagram, a jeśli się nie renderuje, ostatnia wersja, która się renderowała.

| Narzędzie | Co robi | Kto wykonuje |
|---|---|---|
| `render` | sprawdza, czy diagram się renderuje (`mmdc`) | kod |
| `lint` | szuka problemów strukturalnych: decyzja z jedną gałęzią, krok bez wyjścia, węzeł nieosiągalny, krok „Sprawdź …” przed decyzją itd. | kod |
| `compare` | porównuje diagram z opisem | edytor |
| `edit(instrukcja)` | zmienia diagram | edytor |
| `finish` | kończy | – |

Dwa tryby:

- **`fixed`** (bez wyboru przez model): kod woła `render` i `lint`, a jeśli coś zgłoszą, jeden `edit`.
- **`model`**: kontroler przez natywne tool calling wybiera jedno narzędzie na turę, najwyżej 4 wywołania.

Temperatura 0, seed 0. Prompty: `prompts/agent_control.txt`, `agent_compare.txt`, `agent_edit.txt`.

## 3. Interfejs

**Strona demo** (`uv run demo`; instrukcja uruchomienia w `README.md`). Przy pierwszym starcie polecenie pobiera
do Ollamy model po LoRA z Hugging Face (`hf.co/mkan1ewski/mermaid-qwen3-4b-lora-2000:Q8_0`) i bazowy Qwen3 4B,
z postępem w terminalu, a potem samo otwiera stronę `http://127.0.0.1:8000`:

- pole na opis procesu (z przykładami) i wybór modelu rysującego spośród modeli na serwerze; model po LoRA jest
  pierwszy;
- wybór trybu: „Bez agenta”, „Agent” (`model`) albo „Stała kolejność” (`fixed`);
- wynik: diagram z powiększaniem i pobieraniem SVG, kod Mermaid z kopiowaniem, kroki agenta.

Demo używa bazowego Qwen3 4B jako kontrolera i edytora oraz ma włączoną regułę „Sprawdź …”.

**Ocena z linii poleceń:**

```
uv run evaluate --model <model> --data data/golden/golden.jsonl --replay <przebieg E2> \
  --agent fixed|model --controller qwen3:4b-instruct-2507-q8_0 [--no-check-step]
```

Plik przebiegu w `results/` zawiera dla każdego rekordu szkic, jego wynik i wszystkie wywołania narzędzi.

## 4. Wyniki pierwszej wersji agenta

Cztery przebiegi na całym golden (job `agent-full`, Kaggle). „Bez reguły” to `--no-check-step`: `lint` nie
zgłasza kroku „Sprawdź …”. „Lepiej / gorzej” liczy rekordy, w których suma węzłów i krawędzi F1 zmieniła się
o ponad 0,1, jak w E2.

| Wariant | render | węzły F1 | krawędzie F1 | lepiej / gorzej | edytowane | wywołań na rekord | mediana czasu naprawy |
|---|---|---|---|---|---|---|---|
| szkic (E2) | 0,992 | 0,922 | 0,792 | – | – | – | – |
| `fixed` | 0,992 | 0,916 | 0,773 | 12 / 17 | 39 | 2,3 | 3 s |
| `model` | 0,992 | 0,922 | 0,779 | 19 / 19 | 72 | 3,8 | 11 s |
| `fixed` bez reguły | 1,000 | 0,931 | 0,800 | 1 / 0 | 4 | 2,0 | 3 s |
| `model` bez reguły | 0,992 | 0,929 | 0,799 | 10 / 6 | 47 | 3,9 | 14 s |

Typ diagramu (0,984) i odmowy (5 z 5) są we wszystkich wariantach takie same jak w szkicu.

| Wariant (węzły / krawędzie F1) | flowchart | sekwencja |
|---|---|---|
| szkic | 0,913 / 0,805 | 0,948 / 0,757 |
| `fixed` | 0,903 / 0,780 | 0,951 / 0,757 |
| `model` | 0,909 / 0,788 | 0,957 / 0,755 |
| `fixed` bez reguły | 0,924 / 0,816 | 0,951 / 0,757 |
| `model` bez reguły | 0,918 / 0,815 | 0,957 / 0,755 |

## 5. Analiza

**1. Agent nie poprawił wyraźnie LoRA.** Najlepsze warianty zyskują ok. 0,01 na węzłach i krawędziach,
a z regułą „Sprawdź …” oba tryby są gorsze od szkicu na krawędziach.

**2. Wybór narzędzi przez model nie dał więcej niż stała kolejność.** Bez reguły `model` i `fixed` mają
praktycznie ten sam wynik, a `model` kosztuje więcej wywołań i czasu.

**3. Reguła „Sprawdź …” szkodzi.** Powstała, bo LoRA często wstawia przed decyzją osobny krok „Sprawdź X”
(E2 §5.3). Usuwa jednak też kroki, które są w referencji. Przykład: w golden-flow-0028 edytor poprawnie
usunął dwa kroki zgodnie z poleceniem z `lint`, a referencja ma oba.

**4. `compare` słabo ocenia.** W `model` bez reguły zgłosił błąd w 16 z 51 bezbłędnych szkiców, a w 20 z 74
szkiców z błędami nie zgłosił nic.

**5. Edycji nic nie weryfikuje.** Poprawka jest przyjmowana, jeśli diagram się renderuje.

**6. Przykład udanej naprawy** (golden-flow-0050, `model`): szkic miał etykietę „Załóż na czacie
z użytkownikiem”; `compare` to zgłosił, a `edit` zmienił ją na „Załóż sprawę na czacie z użytkownikiem”.
Krawędzie F1 tego rekordu wzrosły o 0,33.

**7. Błąd renderowania** (golden-flow-0026, nawias w etykiecie bez cudzysłowów): naprawił go tylko `fixed`
bez reguły.

## 6. Poprawki agenta

Po pierwszych wynikach dodaliśmy opcje (domyślnie wyłączone, żeby §4 dało się powtórzyć):

| Opcja | Działanie |
|---|---|
| `--agent code` | bez modelu: cudzysłowy w etykietach, gdy diagram się nie renderuje, i usuwanie kroków „Sprawdź …” |
| `--code-fixes` | te same naprawy przed narzędziami `fixed` / `model` |
| `--edit-gate` | odrzuca edycję, która zmienia typ, usuwa niewymienione węzły lub połączenia albo dodaje problemy `lint` |
| `--compare steps` | edytor wypisuje kroki z opisu (nie widzi diagramu), a kod dopasowuje je do etykiet |

Gotowe wyniki (job `cpu-code`, cały golden):

| Wariant | render | węzły F1 | krawędzie F1 | lepiej / gorzej (dowolna zmiana) |
|---|---|---|---|---|
| `code` | 1,000 | 0,923 | 0,779 | 16 / 20 |
| `code` bez usuwania kroków | 1,000 | 0,930 | 0,800 | 1 / 0 |

Same cudzysłowy, bez żadnego modelu, dają tyle co najlepszy wariant agenta. Usuwanie kroków kodem szkodzi tu tak
samo jak przez edytor. Na szkicach słabszego modelu (LoRA 500, seed 1, plik `…agent-code.json` w `results/`)
pomagało: krawędzie F1 0,707 → 0,745, więc efekt zależy od tego, jak często model dodaje zbędny krok.

Warianty z modelem, bez reguły „Sprawdź …” (joby `cpu-*`, połówki golden scalone w `results/`):

| Wariant | render | węzły F1 | krawędzie F1 | lepiej / gorzej niż szkic (>0,1) | edytowane |
|---|---|---|---|---|---|
| szkic (E2) | 0,992 | 0,922 | 0,792 | – | – |
| `model` bez poprawek (§4) | 0,992 | 0,929 | 0,799 | 10 / 6 | 47 |
| `model` + `--edit-gate` | 0,992 | 0,925 | 0,791 | 7 / 7 | 44 |
| `model` + `--compare steps` | 0,992 | 0,922 | 0,765 | 16 / 23 | 103 |
| `model` + wszystkie poprawki (`--code-fixes --edit-gate --compare steps`) | 1,000 | 0,934 | 0,782 | 16 / 18 | 102 |

- **Bramka** odrzuciła 10 edycji z 50, ale wynik się nie poprawił (nieco niższy niż bez niej).
- **Nowy `compare`** jest wyraźnie gorszy na krawędziach: agent edytuje 103 diagramy zamiast 47.
- **Wszystkie poprawki razem** dają najlepsze węzły F1 (0,934) i render 1,000, ale krawędzie spadają poniżej
  szkicu (0,782 wobec 0,792). Bramka odrzuciła tu 36 edycji ze 127.
- **Żaden agent z modelem nie pobił w obu miarach** samych cudzysłowów (`code` bez usuwania kroków:
  0,930 / 0,800).
- **Urwane wywołanie narzędzia:** kontroler 4B potrafi zwrócić niepełne argumenty `edit`, na co Ollama
  odpowiada błędem 500. Przerwało to jeden przebieg; teraz taka odpowiedź kończy pętlę bez zmiany diagramu.

## 7. Ograniczenia

- Regułę „Sprawdź …” znaleźliśmy, patrząc na wyniki na golden, dlatego raportujemy warianty z nią i bez niej.
- Prompty agenta nie były strojone: `val` jest za łatwy (węzły F1 modelu po LoRA 0,996).
- Kontroler i edytor to mały model bazowy (4B), więc wyniki nie mówią, co dałby agent z mocniejszym modelem.

## 8. Wnioski

- **Agent z modelem 4B nie poprawia wyraźnie LoRA**, ani w pierwszej wersji, ani po poprawkach. Zmiany węzłów
  to najwyżej +0,012, a krawędzie w większości wariantów z modelem spadają.
- Przy tak dobrym szkicu agent ma mało do naprawienia, a ocena i edycje modelu 4B często ruszają poprawne
  diagramy. Nowy `compare`, który podwoił liczbę edytowanych diagramów, obniżył krawędzie F1.
- Bezpieczna okazała się poprawka deterministyczna (cudzysłowy w etykietach): render 1,000, bez pogorszeń.
- **Jako końcową wersję proponujemy** `--agent code --no-check-step`: 0,930 / 0,800, bez dodatkowych wywołań
  modelu.
- Możliwe dalsze kroki: trudniejsze, „mówione” opisy, na których szkice będą gorsze; wybór najlepszego szkicu
  z kilku modeli LoRA; ograniczenie kroku „Sprawdź …” w prompcie syntezy.

## 9. Co zostało wykonane od E2

- Agent: narzędzia i ich schematy, pętla z natywnym tool calling, tryb `fixed` jako punkt odniesienia
  (`src/mermaiddiagramsaiagent/agent/`).
- `evaluate --agent`: szkic, ślad wywołań i podsumowanie zmian w pliku przebiegu.
- Strona demo (`uv run demo`), która sama pobiera brakujące modele.
- Poprawki z §6 z testami.
- Model po LoRA (2000) na Hugging Face: `mkan1ewski/mermaid-qwen3-4b-lora-2000`, z adapterem LoRA i gotowym
  GGUF q8_0. GGUF powstał tym samym kodem eksportu co w E2. Repozytorium zawiera też szablon czatu bazowego
  modelu z Ollamy i prompt systemowy z `prompts/system.txt` jako domyślny.
- `uv run --group export install-model`: łączy adapter z wagami bazowymi i rejestruje model w lokalnej Ollamie
  tak jak w `kaggle-finetune`, bez Kaggle i GPU.
