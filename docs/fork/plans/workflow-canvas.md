# Workflowy: praca na canvasie, równoległe gałęzie, nowe kroki (fork G6)

> **Stan (2026-12-17): wszystkie etapy napisane**, testy automatyczne przechodzą.
> Zostało sprawdzenie ręczne w Dockerze (koniec dokumentu). Różnice względem planu:
> - wyniki do ponownego użycia są szukane w ostatnich 20 uruchomieniach
>   workflowu, a nie tylko w jednym; `base_run` wskazuje tylko wejście;
> - API właściciela też przyjmuje tryby (domyślnie `all`), webhook nigdy;
> - uruchomienia jednego kroku mają osobny limit (10 na workflow), żeby próby na
>   canvasie nie wypychały pełnych wyników;
> - krok niegotowy na serwerze blokuje też uruchomienie z webhooka i API (422
>   `unready_…`), poza Agentem, który jak dotąd zgłasza to w trakcie;
> - „Uruchom stąd” wymaga kompletnego workflowu, „Uruchom ten krok” nie.

## Context

Batch i UI w stylu ElevenLabs są już w `dev`. Następny etap z roadmapy to Workflowy. Porównanie z ElevenLabs Flows i przegląd kodu pokazały trzy braki:

- **Dwa sposoby uruchamiania.** „Uruchom” działa w przeglądarce i odrzuca kroki Dubbing, Audiobook, Miks, Eksport, Agent, HTTP i MCP. Działają one tylko przez „Serwer i webhook”.
- **Canvas nic nie pokazuje.** Nie ma postępu ani wyników pośrednich, nie da się uruchomić jednego kroku, a każda poprawka powtarza całość.
- **Jeden krok = jedno wyjście.** PL → EN, CS i DE wymaga trzech workflowów.

Wybrany zakres: praca na canvasie, równoległe gałęzie, nowe kroki, po jednym szablonie na zastosowanie.

**Poza zakresem:** harmonogram, asystent układający workflow, formularze dla innych użytkowników, muzyka, obraz i wideo. Większa baza LLM i silników to osobny, następny etap.

Zmiany dotyczą trybu multiuser, bo tylko tam są uruchomienia na serwerze. Desktop zostaje przy wersji upstreamu. Gałąź: `feat/workflow-canvas` od `dev`, jeden commit na etap. Zasady z `CLAUDE.local.md` bez zmian.

## G6.1 Serwer: wyniki kroków i uruchomienie częściowe

Pliki: `backend/xelto/workflows/{executor,service,store,endpoints,compile}.py`, nowy `values.py`, migracja `x0009`.

- **Wynik każdego kroku** trafia do katalogu uruchomienia. W `items[n].steps[step_id]` są: stan, czas, błąd, początek tekstu (do 2000 znaków) albo nazwa pliku. Dotychczasowe `trace` zostaje.
- **Ponowne użycie wyników.** Klucz = ustawienia kroku + skrót wejścia + aktywny silnik + wersja głosu. Niezmieniony krok bierze zapisany wynik, zmieniony i wszystko po nim liczy się od nowa. HTTP, MCP, Agent i Eksport przy uruchomieniu całości wykonują się zawsze, bo mają skutki na zewnątrz.
- **Tryby** w `POST /api/xelto/workflows/{id}/run`:

| Tryb | Działanie |
|---|---|
| `changed` | całość, niezmienione kroki z poprzedniego uruchomienia (domyślny w edytorze) |
| `all` | wszystko od nowa (zawsze dla webhooka i API, jak dziś) |
| `step` | tylko wskazany krok; brakujące wcześniejsze są doliczane |
| `from` | wskazany krok i wszystkie po nim |

- Tryb `step` sprawdza tylko drogę od wejścia do kroku, więc działa na niedokończonym workflow.
- `base_run` wskazuje poprzednie uruchomienie, żeby nie wysyłać ponownie tych samych nagrań.
- Uruchomienia pojedynczych kroków mają osobną kolejkę, żeby długi dubbing innej osoby ich nie blokował. Kartą graficzną dalej zarządza wspólna pula.
- Migracja `x0009` dodaje do `xelto_workflow_run` kopię workflowu z chwili uruchomienia, tryb i krok docelowy.
- Nowa trasa właściciela: `GET runs/{id}/items/{n}/steps/{step_id}`. Odpowiedzi webhooka nie zawierają wyników pośrednich.
- **Miejsce na dysku:** wyniki pośrednie zostają dla 5 ostatnich uruchomień workflowu i do 2 GB na użytkownika. Wyniki końcowe jak dotąd, 50 uruchomień.

## G6.2 Canvas

Nowe pliki w `electron/src/renderer/src/xelto/`: `workflow-canvas-run.tsx` (stan, odpytywanie, akcje) i `workflow-node-result.tsx`.

- **Jeden przycisk „Uruchom”** uruchamia na serwerze wszystkie rodzaje kroków. Obok menu: „Wszystko od nowa” i „Z innym wejściem”. Podczas pracy zmienia się w „Zatrzymaj”.
- **Brak danych w kroku wejściowym** nie blokuje uruchomienia: otwiera się okno z polem na tekst, dokument albo nagrania. Nagrania dodane w kroku „Audio” są wysyłane same.
- **Na każdym kroku:** stan (czeka, trwa, gotowe, błąd z powodem) i zwarty wynik: odtwarzanie audio albo pierwsza linia tekstu. Krok zmieniony od ostatniego uruchomienia ma znacznik „nieaktualny” (porównanie z zapisaną kopią workflowu).
- **Akcje na kroku:** „Uruchom ten krok” i „Uruchom stąd”. W panelu po prawej pełny wynik z odsłuchem, kopiowaniem i pobraniem.
- **Kilka plików naraz:** przełącznik, którego klipu wyniki pokazuje canvas.
- Po otwarciu strony widać wyniki ostatniego uruchomienia. Edycja w trakcie jest dozwolona, bo serwer pracuje na kopii.
- „Serwer i webhook” zmienia nazwę na „Webhook i integracje”. Uruchamianie przenosi się na canvas, zostają webhook, sekrety i serwery MCP.
- Haki: `workflows-page.tsx` (provider, `onRun`, `blockedStep`), `workflow-title-bar.tsx`, `workflow-step-node.tsx`, `workflow-inspector.tsx`.

## G6.3 Równoległe gałęzie

- `compile.py`: krok może mieć kilka wyjść (`plan.next` jako lista). Każda gałąź dostaje ten sam wynik. Wykonanie zostaje po kolei.
- Gałęzie równoległe mogą się spotkać tylko w „End”. Spotkanie w innym kroku daje błąd `join` z wyjaśnieniem, już przy rysowaniu połączenia. Gałęzie „Warunku” łączą się jak dotąd.
- Klip może mieć kilka wyników: nowe `outputs` z nazwą kroku. Pole `output` i adres `/items/{n}/audio` zostają i wskazują pierwszy, więc obecne webhooki działają. Reszta pod `/items/{n}/outputs/{k}`.
- Błąd jednej gałęzi nie przerywa pozostałych gałęzi tego klipu. Klip kończy się błędem, gotowe wyniki zostają, a kolejne klipy nie ruszają, jak dziś.
- UI: dodanie kroku po kroku, który ma już wyjście, tworzy nową gałąź (hak w `freeOutput` w `workflow-model.ts`). Historia i panel pokazują wszystkie wyniki.
- Wspólne przypadki w `fixtures/workflow_compile.json` z `browser_error: graph`.

## G6.4 Nowe kroki

| Krok | Wejście → wyjście | Działanie |
|---|---|---|
| **LLM** | tekst → tekst | Streść, przygotuj do czytania przez lektora, popraw albo własna instrukcja. Używa `run_agent` bez narzędzi i tej samej umiejętności „Agent workflowu”. Limit wejścia 100 000 znaków. |
| **Izolator głosu** | audio/mowa → ten sam typ | `POST /audio-isolation` |
| **Efekt dźwiękowy** | audio/mowa → ten sam typ | Tworzy efekt z opisu i wstawia go przed, po albo w tle nagrania. `POST /api/sfx/generate` + ffmpeg, jak krok Miks. |
| **Tłumaczenie** (istniejące) | bez zmian | Dochodzi dostawca „LLM” z instrukcją stylu |

- Wzorzec jak przy krokach G4: `step_types.json` i `workflow-types.ts`, walidacja w `compile.py`, gałąź w `_run_step`, pola w module `xelto/workflow-*-step.tsx`, kafel w palecie.
- Niegotowa funkcja (brak dostawcy LLM, modelu izolatora, silnika efektów albo karty NVIDIA) jest opisana na kroku i blokuje start, zamiast kończyć się błędem w połowie.

## G6.5 Szablony

Nowa grupa na górze okna szablonów (`xelto/workflow-templates.ts`, hak w `workflow-template-picker.tsx`), tylko multiuser:

1. **Dubbing na kilka języków:** Audio → Dubbing EN, CS i DE → End
2. **Lektor ze streszczenia:** Tekst lub dokument → LLM (streść) → Mowa → Normalizacja → End
3. **Audiobook z dokumentu:** Dokument → Audiobook → Eksport → End
4. **Z innej aplikacji:** Tekst z webhooka → Tłumaczenie LLM → Mowa → End; po utworzeniu otwiera „Webhook i integracje”
5. **Czyste nagranie i transkrypcja:** Audio → Izolator → Transkrypcja → End

## Dokumentacja

- Kopia planu: `docs/fork/plans/workflow-canvas.md`.
- `CHANGES.md`, `multiuser.md` (tryby, trasy, limity, `x0009`), rejestr haków w `CLAUDE.local.md`.
- `ROADMAP.md`: Batch i UI oznaczone jako zmergowane, ten etap dopisany.
- Nowe teksty w 24 językach forka.

## Weryfikacja

**Testy automatyczne**
- Backend (`tests/xelto_fork/`): nowe `test_workflow_values.py` (ponowne użycie, zmiana ustawienia, głosu i silnika, kroki zewnętrzne, limity dysku), `test_workflow_partial.py` (`step` na niedokończonym grafie, `from`, `base_run`), `test_workflow_parallel.py` (kilka wyników, błąd jednej gałęzi, `join`), `test_workflow_steps_g64.py`. Do tego izolacja użytkowników, brak wyników pośrednich w webhooku, migracja `x0009` w obie strony.
- Istniejące testy webhooka i historii muszą przejść bez zmian w oczekiwanych odpowiedziach.
- Frontend: testy Vitest nowych modułów, parytet kompilatora, `bun run test`, `bun run typecheck`. Przegląd ekranów w przeglądarce na danych testowych.

**Ręcznie**, po przebudowie lokalnego Dockera (poprzedni obraz zachowany pod tagiem)
1. Dubbing 2 nagrań na EN, CS i DE: sześć wyników, postęp widoczny na krokach.
2. Zmiana głosu w jednej gałęzi i „Uruchom”: liczy się tylko ta gałąź.
3. „Uruchom ten krok” na niedokończonym workflow.
4. Dokument → streszczenie → lektor, z odsłuchem i tekstem na canvasie.
5. Efekt dźwiękowy przed mową i izolator na nagraniu z muzyką.
6. Webhook sprzed zmian zwraca odpowiedź w tym samym formacie.
7. Drugi użytkownik nie otworzy cudzych wyników pośrednich.
