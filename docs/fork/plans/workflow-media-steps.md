# Plan: G4 — nowe kroki Workflow (dubbing, audiobook, miks z tłem, eksport)

Status: **wdrożone** (grudzień 2026). Rozwija punkt G4 z [`app-ui-fixes.md`](app-ui-fixes.md). Opis działania: `docs/fork/multiuser.md` (kroki Dubbing, Audiobook, Miks z tłem i Eksport).

## Różnice względem planu (z implementacji)

- **Dubbing bez osobnej trasy forka.** Hak w `download_batch_output` podaje nazwę i typ MIME z pliku, więc krok pobiera audio zwykłym `/batch/download/{job_id}/{lang}`. Trasa `/batch/xelto-audio/…` i wpis w `api_routes.txt` okazały się zbędne.
- **Błąd Batch potwierdzony.** Test `test_batch_audio_only.py` padał przed hakiem na `-map 0:v`. Sondę wideo `has_video_stream` uzupełnia `ffmpeg -i`, gdy nie ma ffprobe.
- **`preserveBackground` domyślnie wyłączone.** Batch podkłada pod dubbing cały oryginał (z mową), nie samo tło. Tło dokłada krok Miks.
- **Miks bez ściszania pod mową.** Podkład ma stały poziom `gainDb`. Jest zapętlony albo dopełniony ciszą (`apad`), a mix kończy się z mową (`duration=shortest`). `duration=first` w `bed_mix_filter` liczy się od podkładu, więc przy pętli ffmpeg wisiał do limitu.
- **Indeks klipu w krokach media.** `_run_step` dostaje `index`, potrzebny do nazwy pliku eksportu (jak `outputName` w edytorze).

## Kontekst
G4: workflowy nie łączą głównych funkcji aplikacji.
Ustalenia:
- kroki działają **tylko na serwerze** (multiuser: „Uruchom na serwerze” i webhook), jak HTTP/MCP/Agent; w przeglądarce „Uruchom” je odrzuca;
- kroki: **Dubbing** (zwraca audio), **Audiobook**, **Miks z tłem**, **Eksport** („zapis do projektu” = plik na liście Eksportów w Projektach);
- pętla po plikach już działa (start „Audio”, do 50 plików / `audio_urls`, każdy plik osobno przez graf), więc nie jest krokiem; dochodzi tylko wejście z dokumentów dla audiobooka.

Gałąź `feat/workflow-media-steps` od `dev`, merge `--no-ff`. Każdy etap to osobny commit z testami. Reguły `CLAUDE.local.md`: logika w `backend/xelto/` i `electron/.../xelto/`, w upstreamie tylko haki `XELTO:` dopisane do rejestru, teksty w `i18n/xelto` (en/pl).

## Wspólne (G4.0)
- **Typy wartości w kompilatorze serwera** (`backend/xelto/workflows/compile.py`): obecne `text | audio | speech` + nowy `book` (mp3/m4b audiobooka). Reguły:
  - `dub`: `audio|speech → speech`, wymaga `dub.language` ≠ Auto (kod `dub`);
  - `audiobook`: `text → book` (kod `audiobook`);
  - `mix`: `audio|speech → ten sam typ`, wymaga `mix.assetId` (kod `mix`);
  - `export`: dowolny typ → ten sam (krok przepuszcza wartość, skutek uboczny);
  - `book` przyjmują tylko `export` i `end`.
- **Rozszerzenie wyniku**: `save_audio` w `service.py` rozpoznaje format po nagłówku (RIFF → wav, ID3/ramka MPEG → mp3, `ftyp` → m4b) i zapisuje `01.mp3` itd. Trasa `runs/{id}/items/{n}/audio` (także wersja z webhooka) podaje typ MIME z rozszerzenia.
- `executor.py` `_run_step` i protokół `Operations`: 4 nowe gałęzie. `ServerOperations` dostaje metody `dub`, `audiobook`, `mix`, `export` w nowym `backend/xelto/workflows/media.py`, żeby `operations.py` nie puchł.
- **UI** (moduł forka `electron/src/renderer/src/xelto/workflow-media-steps.tsx`), haki rozszerzają istniejące wiersze G2.3 w tych samych plikach:
  - `workflow-model.ts`: `'dub' | 'audiobook' | 'mix' | 'export'` w `StepKind`/`STEP_KINDS`, pola `dub? book? mix? export?` przez `xeltoParseMediaStep`, `case` w `stepSetupIssue` → `xeltoMediaIssue`;
  - `workflow-step-node.tsx`: ikony i podsumowania;
  - `workflow-step-palette.tsx`: kafle w grupach; `useXeltoStepAvailable` i `XeltoPaletteHint` obejmują nowe rodzaje (tylko multiuser, podpis „tylko serwer”);
  - inspektor: `XeltoToolStepFields` deleguje nowe rodzaje do modułu media, bez nowego haka w `workflow-inspector.tsx`.
  - Wybór głosu i języka: te same komponenty co kroki „Mów”/„Tłumacz” i `xelto/dub-link-language.tsx`.
- Parytet: wspólne fikstury `tests/xelto_fork/fixtures/workflow_compile` dostają przypadki nowych kroków (serwer akceptuje, przeglądarka daje `unsupported`, jak HTTP).

## G4.1 Dubbing
Opakowuje gotową kolejkę batch (`backend/api/routers/batch.py`: ekstrakcja → ASR → tłumaczenie → TTS → miks), wywoływaną przez `dispatch_as` jak inne kroki.
- Ustawienia kroku `dub: { language, voiceId?, preserveBackground (domyślnie true), provider? }`.
- `media.dub`:
  1. `POST /batch/enqueue` (multipart `video`=klip, `langs`=`language_code(language)`, `voice_id`, `preserve_bg`, `translation_provider`);
  2. odpytywanie `GET /batch/jobs/{id}` co 2 s; `failed` → `StepFailed(job.error)`;
  3. po `done` pobranie audio, potem `DELETE /batch/jobs/{id}` (sprzątanie plików);
  4. przy anulowaniu run → `POST /batch/jobs/{id}/cancel` w `finally`.
- **Błąd upstreamu do naprawy:** miks batcha robi `-map 0:v`, więc wejście bez wideo (wav/mp3) najpewniej pada na etapie `mix`. Najpierw test, który to potwierdzi (fail-before), potem hak w `_mix`: `backend/xelto/batch_audio.py` `audio_only_output(...)`. Dla wejścia bez strumienia wideo zapisuje `output_{lang}.wav`: przy `preserve_bg` przez `bed_mix_filter` z `-vn`, bez tła jako kopię ścieżki. Drugi hak w `download_batch_output`: typ MIME i nazwa pliku z rozszerzenia. Poprawka działa też w desktopowym Batch.
- Pobranie audio: trasa forka `GET /batch/xelto-audio/{job_id}/{lang}` (rejestruje `xelto.install`, jak `speaker_profile.py`). Wzorzec `/batch/*` w `policy.py` daje sprawdzenie właściciela `Owner.BATCH`. Wpis w `tests/fixtures/api_routes.txt`.

## G4.2 Audiobook
- Ustawienia kroku `book: { voiceId?, language, format: 'mp3'|'m4b' }`.
- `media.audiobook`:
  1. `POST /audiobook` (JSON `text`, `default_voice`, `language`, `format`);
  2. czytanie SSE do `{"type":"done"}`; `error` → `StepFailed`, niepuste `failed_chapters` → `INCOMPLETE`;
  3. pobranie `GET /audio/{output}`.
  - Ryzyko do sprawdzenia: `httpx.ASGITransport` buforuje strumień. Anulowanie run musi przerwać render (zadanie jest w tym samym tasku, więc test z anulowaniem).
- **Wejście z dokumentów** („audiobook z pliku”):
  - `/run` i webhook (multipart) przyjmują pola `document` (txt/md/epub/pdf, ≤ `MAX_SCRIPTS`, łącznie ≤ 50 MB) dla workflowu startującego od tekstu;
  - każdy plik idzie przez `POST /audiobook/import` → tekst klipu (nazwa = nazwa pliku), bez dzielenia po `---`;
  - limit znaków klipu z dokumentu albo w grafie z audiobookiem: 2 000 000 zamiast 20 000 (`compile.py`/`service.py`, tylko serwer).
- Panel „Serwer i webhook” (`xelto/workflow-server-run.tsx`): pole „Dokumenty” obok audio/tekstu i przykład `curl -F document=@book.epub`.

## G4.3 Miks z tłem
- **Magazyn podkładów użytkownika** (`backend/xelto/workflows/assets.py`):
  - tabela `xelto_workflow_asset` w migracji `x0007` (z tabelą eksportów z G4.4);
  - pliki w `DATA_DIR/xelto/workflow-assets/<owner>/<id>`;
  - endpointy `GET/POST /api/xelto/workflow-assets`, `DELETE …/{id}` (w `_OWNER_ROUTES`);
  - limity: plik ≤ 50 MB, ≤ 20 plików i ≤ 500 MB na użytkownika;
  - walidacja `validate_media_source` + `require_audio_stream`.
- Ustawienia kroku `mix: { assetId, name, gainDb (domyślnie -18), loop (domyślnie true) }`. Inspektor: wybór z listy podkładów + „Wgraj”.
- `media.mix`: ffmpeg w wątku (`find_ffmpeg`, `local_inputs_only`, `bed_mix_filter` z `services/ffmpeg_utils.py`). Długość = mowa, tło zapętlone (`-stream_loop -1`) i ściszone pod mową, wynik wav. Brak podkładu przy starcie run → `WorkflowValidationError("mix")` w `service.py` przed kolejką.

## G4.4 Eksport
- Ustawienia kroku `export: { name? }` (domyślnie nazwa workflowu i klipu, `outputName` jak w przeglądarce).
- `media.export`:
  1. `POST /export/record` (`filename`, `destination_path` = `workflow://<export_id>/<plik>` do wyświetlenia, `mode` `audio`/`file`);
  2. kopia wartości do `DATA_DIR/xelto/exports/<owner>/<export_id>.<ext>` (tekst → `.txt`) i wiersz `xelto_workflow_export`;
  3. zwraca wartość bez zmian.
- Wiersz `export_history` jest już przypisany do użytkownika (`db_views.py`). Limit na użytkownika (500 plików / 5 GB): najstarszy plik usuwany razem z wierszem historii (bezpośrednio w bazie jako właściciel, bo trasa DELETE jest loopback).
- `GET /api/xelto/exports/{export_id}`: pobranie z kontrolą właściciela.
- Hak w `features/projects/project-actions.ts` (`reveal`): rekord z `workflow://` → pobranie przez `xelto/workflow-exports.ts` zamiast „Pokaż w folderze” (wyłączonego w multiuser). Sprawdzić, że `_recorded_destination` przepuszcza prefiks.

## Dokumentacja i rejestr
- `docs/fork/multiuser.md`: kroki, pole `document`, limity podkładów i eksportów, migracja `x0007`.
- `docs/fork/plans/app-ui-fixes.md`: G4 „Wdrożone”.
- `docs/fork/CHANGES.md`: wpis o zmianach.
- `CLAUDE.local.md`, rejestr punktów zaczepienia: `batch.py` (2 haki), `project-actions.ts`, `tests/fixtures/api_routes.txt`, rozszerzone wiersze G2.3 w `workflow-model.ts`, `workflow-step-node.tsx` i `workflow-step-palette.tsx`.

## Weryfikacja
- **Testy backendu:**
  - `tests/xelto_fork/test_workflow_media.py`: reguły kompilatora, dub (odpytywanie, błąd, anulowanie → cancel), audiobook (SSE, `failed_chapters`, anulowanie), miks (prawdziwy ffmpeg, pomijany, gdy go brak), eksport (limit, izolacja właścicieli, pobranie), wejście `document`, rozszerzenia wyników;
  - `test_batch_audio_only.py`: wejście wav w batch daje wynik (fail-before);
  - `test_workflow_compile.py`: nowe fikstury.
- **Testy frontendu:** `workflow-media-steps.test.tsx` (parser, problemy, paleta tylko w multiuser), `workflow-server-parity.test.ts`, test haka eksportu w Projektach.
- **Komendy:**
  ```sh
  uv run pytest tests/xelto_fork -q
  uv run pytest tests -k "batch or workflow or api_routes" -q
  bun run test && bun run typecheck && bun run locale:check
  ```
- **Ręcznie w Dockerze multiuser:**
  - Audio (2 pliki) → Dubbing EN → Miks (muzyka) → Eksport → End, uruchomione webhookiem (`curl -F audio=@a.wav -F audio=@b.mp3`): dwa pliki EN z tłem na liście Eksportów, pobierają się;
  - Tekst (`-F document=@book.epub`) → Audiobook mp3 → Eksport;
  - drugi użytkownik nie widzi tych eksportów ani podkładów;
  - „Uruchom” w przeglądarce z tymi krokami jest zablokowane z wyjaśnieniem.
