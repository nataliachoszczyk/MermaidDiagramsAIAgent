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

<!-- RESULTS -->

## 5. Analiza

<!-- ANALYSIS -->

## 6. Ograniczenia

- **Szum między seedami.** Ten sam trening (4B, 500 rekordów, wcześniejsza pula 880 rekordów) z seedem 0 i 1
  dał 0,925 / 0,765 i 0,915 / 0,707. Różnice krawędzi F1 mniejsze niż ok. 0,06 nie są więc rozstrzygające;
  węzły są stabilniejsze (ok. 0,01).
- **Val słabo rozróżnia epoki.** Val jest syntetyczny, z tego samego generatora co train, i prawie każda epoka
  ma na nim ok. 0,97–0,99 węzłów F1. Wybór epoki jest przez to bliski losowemu.
- **Jeden generator.** Opis i diagram pisze ta sama rodzina modeli, więc styl danych (np. krok „Sprawdź …”
  przed decyzją, §5) przechodzi do modelu. Round trip tego nie wyłapie.
- **Pominięte z planu** (`docs/design.md` §6): rozmiar 3000 (ok. 33 h GPU na samo generowanie, ponad
  tygodniowy limit Kaggle) i ablacje źródła danych (jest jedno źródło: synteza).

## 7. Jak odtworzyć

- Dane: joby `synth-full`, `synth-verify-full`, `synth-more`, `synth-more2` (`jobs/JOBS.md`), filtr
  `uv run filter-synth`.
- Trening i ocena: `uv run kaggle-finetune --config jobs/runs/<job>/<codename>.toml` w kernelu Kaggle
  (`jobs/runs/<job>/run.py`); pliki wyników w `jobs/runs/<job>/output/<codename>/`.
