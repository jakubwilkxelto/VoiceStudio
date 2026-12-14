# Plan: Workflow — mapa kroków, kontrola połączeń, historia uruchomień (fork G5)

Status: **wdrożone** (grudzień 2026). Różnice względem planu: tabela typów jest skopiowana do `xelto/workflow-types.ts` (bundle nie importuje plików z `backend/`), a test vitest pilnuje, że kopia równa się JSON-owi. Historia nie ma nowego haka na „Otwórz workflow”: przełącza `activeId` przez `setLibrary` przekazane z nagłówka. Następca G4 z [`app-ui-fixes.md`](app-ui-fixes.md) i [`workflow-media-steps.md`](workflow-media-steps.md).

## Kontekst
Po G4, w teście ręcznym:
- **Nie wiadomo, co z czym łączyć.** Np. Mowa → Audiobook (Audiobook chce tekstu, Mowa daje audio) da się narysować, a błąd wychodzi dopiero przy uruchomieniu.
- **Brak historii uruchomień jak w n8n.** API Activity to dziennik żądań HTTP, a nie runów. Dziś jest tylko lista „Ostatnie runy” jednego workflowu w panelu „Serwer i webhook”.
- **Paleta ma 18 ikon** i na niskim oknie „End” wypada poza widok.

Ustalenia z użytkownikiem:
- historia obejmuje **tylko runy serwera** (panel, webhook, API);
- historia jest **panelem na stronie Workflow**, bez nowej trasy.

Nowy plik planu `docs/fork/plans/workflow-usability.md` (punkty G5.1–G5.3), odnośnik w `app-ui-fixes.md`. Gałąź jak dotąd (`feat/workflow-media-steps`), bez commitów (commity robi użytkownik). Reguły `CLAUDE.local.md`: logika w nowych plikach, w upstreamie haki `XELTO:` dopisane do rejestru, teksty w `i18n/xelto` (22 języki, parytet), pliki LF (Python: `write_bytes`, nie `write_text`).

## G5.1 Jedno źródło prawdy o typach kroków
- `backend/xelto/workflows/step_types.json` dla każdego rodzaju kroku zapisuje:
  - `accepts`: typy wejścia (`text`, `audio`, `speech`, `book`);
  - `output`: typ wyjścia albo `"same"`;
  - `where`: `both` / `server`.
  Przykłady: `speak` {text → speech}, `audiobook` {text → book, server}, `mix` {audio|speech → same, server}, `export` {* → same, server}, `end` {*}.
- `tests/xelto_fork/test_step_types.py`: dla każdego rodzaju i każdego typu wejścia buduje minimalny graf (wejście, konwertery do żądanego typu, krok, end) i sprawdza, że `compile_workflow` przyjmuje go albo odrzuca (`unsupported`) zgodnie z tabelą. Tabela nie może się rozjechać z kompilatorem. `compile.py` bez zmian.
- `electron/src/renderer/src/xelto/workflow-types.ts` importuje ten JSON (jak `languages.json` w parity teście) i daje:
  - `stepTypes(kind)`;
  - `typeReaching(document, stepId)`: przejście od Startu po krawędziach według tabeli, `null` gdy nieznany;
  - `connectionProblem(document, source, target)` → `{ produced, accepts } | null` (gdy typ nieznany, połączenie dozwolone).

## G5.2 Kontrola połączeń i mapa kroków
- **Kontrola przy rysowaniu:**
  - `useXeltoConnectionRules(document, xt)` (`xelto/workflow-connection-rules.tsx`) zwraca `{ isValidConnection, onConnectEnd }` dla React Flow 12;
  - złe połączenie podświetla się jako niedozwolone i się nie tworzy;
  - po puszczeniu toast z powodem, np. „Audiobook przyjmuje tekst, a Mowa daje mowę (audio). Połącz go za Startem, Tłumaczem albo Transkrypcją.”;
  - hak w `features/workflows/workflows-page.tsx`: jedna linia `{...xeltoRules}` na `<ReactFlow>` + wywołanie hooka.
- **Podpowiedź w palecie:** `XeltoPaletteHint` (już renderowany w tooltipie każdego kafla) dostaje linię „tekst → mowa” z tabeli. Bez nowego haka.
- **Mapa kroków:** przycisk „Mapa kroków” w nagłówku strony Workflow otwiera dialog (`xelto/workflow-step-map.tsx`) z:
  - tabelą (krok, przyjmuje, oddaje, gdzie działa) z ikonami z `STEP_ICONS`;
  - legendą typów (tekst, audio = nagranie wgrane, mowa = wygenerowana, plik książki);
  - 3–4 gotowymi przykładami łańcuchów (dubbing klipu, audiobook z dokumentu, tłumaczenie tekstu na mowę, transkrypcja z tłumaczeniem).
  Hak w nagłówku `workflows-page.tsx`: `<XeltoWorkflowHeaderActions />` obok „Połączenia” (mapa zawsze, historia tylko w multiuser).
- **Paleta mieści się w oknie:** fork CSS (`xelto/workflows-fork.css`, import z `xelto/workflow-http-step.tsx`, ładowanego już przez paletę). Przy `max-height: 760px` okna `.workflow-step-palette` jest siatką 2 kolumn 30 px, a separatory zajmują cały wiersz. „End” zawsze widoczny.

## G5.3 Historia uruchomień (serwer, multiuser)
- **Backend:**
  - migracja `x0008`: kolumny `trigger` (`editor` | `api` | `webhook`) i `workflow_name` w `xelto_workflow_run`;
  - `RunStore.create(..., trigger, workflow_name)`; `Run.public()` zwraca też `trigger` i `workflow_name`;
  - `endpoints._start` ustala `trigger`: hook → `webhook`, ciasteczko → `editor`, bearer → `api`;
  - `service.prepare` zapisuje nazwę workflowu z dokumentu.
- **Przebieg kroków:** `executor.execute` dopisuje do klipu `trace: [{step, kind, started, ms, state}]` (start i koniec każdego kroku, stan `done`/`failed`/`cancelled`) oraz `started`/`finished` klipu. Zapis w istniejącym JSON `items`, bez nowej tabeli.
- **Nowe trasy** (`_OWNER_ROUTES`):
  - `GET /api/xelto/runs?status=&workflow=&before=&limit=` — wszystkie runy użytkownika, najnowsze pierwsze, paginacja kursorem `created_at`, limit ≤ 100;
  - `DELETE /api/xelto/runs/{id}` — tylko zakończone; usuwa wiersz i pliki.
  `GET runs/{id}` zostaje (szczegóły z `trace`).
- **UI** (`xelto/workflow-history.tsx`):
  - przycisk „Historia” w `XeltoWorkflowHeaderActions` otwiera szeroki panel (Dialog jak „Serwer i webhook”);
  - lewa kolumna: lista runów (data, workflow, źródło, status, czas trwania, liczba klipów), filtry statusu i workflowu, „Więcej”;
  - prawa kolumna: szczegóły runu (klipy, oś kroków z czasami i błędem przy kroku, odsłuch i pobranie wyników, tekst), „Anuluj” dla trwających, „Usuń” dla zakończonych, „Otwórz workflow” (przełącza `activeId` przez `useXeltoWorkflowServer`/bibliotekę);
  - odświeżanie co 2 s, gdy coś trwa (`POLL_MS`).
  Reużyć: typy `ServerRun`/`ServerRunItem`, `RunError` z `workflow-server-run.tsx` (wyeksportować), `apiJson`/`apiPath`.

## Dokumentacja i rejestr
- `docs/fork/plans/workflow-usability.md` (ten plan, potem status „wdrożone”).
- `app-ui-fixes.md`: punkt G5 z odnośnikiem.
- `docs/fork/multiuser.md`: historia, nowe trasy, `trigger`, `trace`, `x0008`.
- `docs/fork/CHANGES.md`: wpis o zmianach.
- `CLAUDE.local.md`, rejestr: `workflows-page.tsx` (reguły połączeń, akcje nagłówka).

## Weryfikacja
- **Backend:**
  - `test_step_types.py` (tabela = kompilator);
  - `test_workflow_runs.py` + nowe w `test_workflow_history.py`: lista z filtrami i paginacją, izolacja użytkowników, `trigger` dla cookie/bearer/hook, `trace` z czasami i stanem błędu, DELETE trwającego = 409, zakończonego = 204 i pliki usunięte;
  - `test_migrations.py`: HEAD `x0008`.
- **Frontend:**
  - `workflow-types.test.ts`: `typeReaching` i `connectionProblem` (Mowa → Audiobook źle, Start → Audiobook dobrze, nieznany typ dozwolony);
  - `workflow-history.test.tsx`: render listy i szczegółów z fałszywym API;
  - `i18n.test.ts`.
- **Komendy:**
  ```sh
  uv run pytest tests/xelto_fork -q
  cd electron && bunx vitest run src/renderer/src/xelto && bun run typecheck && bun run locale:check
  ```
- **Ręcznie (Docker multiuser):**
  - przeciągnięcie Mowa → Audiobook pokazuje toast i nie tworzy krawędzi;
  - „Mapa kroków” się otwiera;
  - w niskim oknie paleta ma 2 kolumny z widocznym „End”;
  - runy z panelu, webhooka (`curl`) i API pojawiają się w „Historii” z właściwym źródłem;
  - szczegóły pokazują czas każdego kroku i błąd przy kroku;
  - drugi użytkownik nie widzi cudzych runów.
