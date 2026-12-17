# Batch Dubbing na poziomie Dubbingu i UI bliżej ElevenLabs

> **Stan (2026-12-17): wszystkie etapy napisane**, testy automatyczne przechodzą.
> Zostało sprawdzenie ręczne w Dockerze (koniec dokumentu). Różnice względem planu:
> - język mówiony jest głosowany przed pełną transkrypcją, więc nagranie jest
>   transkrybowane raz, a nie dwa razy;
> - wariant głosu jest kopiowany do katalogu zadania zamiast trzymania `lease`,
>   bo usunięcie wariantu nie sprawdza `lease`;
> - obserwowany folder nie dostał nowych opcji (natywny helper w Ruście);
> - nazwę „Scenariusz” ustawia podmiana tekstu upstreamu (`UPSTREAM_OVERRIDES`
>   w `xelto/i18n.ts`), więc działa wszędzie bez haków na każdym ekranie.

## Context

- **Batch** ma osobny pipeline (`backend/api/routers/batch.py`) i nie dostał większości poprawek forka z Dubbingu. Krok „Dubbing” w Workflow używa tej samej kolejki, więc ma te same braki. Trzeba to naprawić przed etapem Workflow.
- **UI**: kilka funkcji znanych z ElevenLabs już istnieje, ale jest ukrytych (Zmieniacz głosu i Efekty w „Narzędziach”, izolator tylko w API, ustawienia i historia TTS poza ekranem).

Wybrany zakres: Batch „poprawki + jakość” oraz cztery zmiany UI (panel TTS, menu i nazwy, izolator głosu, szybki start).

**Poza zakresem:**
- w Batch: klonowanie każdego mówcy i oddzielanie oryginalnej mowy od tła (oryginalny głos nadal będzie słyszalny przy „Zachowaj tło”);
- generowanie muzyki;
- następny etap, do dopisania w `ROADMAP.md`: Workflowy oraz większa baza LLM i silników instalowanych z UI.

Zasady z `CLAUDE.local.md`: logika w nowych plikach `xelto/`, w kodzie upstreamu cienkie haki `XELTO:` wpisane do rejestru, teksty w `i18n/xelto/*.json`, opis w `docs/fork/CHANGES.md`. Migracji bazy nie ma.

## Etap 1. Batch: poprawki (gałąź `feat/batch-parity`)

Nowy moduł `backend/xelto/batch_dub.py`, wołany z `_run_batch_pipeline_leased`:

1. **Język mówiony.** Batch bierze jeden wynik ASR dla całego pliku.
   - Bez ręcznego wyboru: próbki rozłożone po nagraniu głosują przez `LanguageVotes` (`xelto/dub_language.py`). Gdy wygra inny język niż w pierwszym wyniku, transkrypcja idzie ponownie z tym językiem (`transcribe_request_kwargs`). Krótkie pliki pomijają próbkowanie.
   - Z ręcznym wyborem: język trafia do ASR i tłumaczenia.
   - Przed tłumaczeniem `check_source_language`. Niepewne wykrycie przy źródle równym celowi kończy zadanie czytelnym błędem zamiast złej ścieżki.
2. **Warianty językowe głosu.** W pętli po językach `variant_for(...)` z `xelto/profile_variants.py` podmienia `ref_audio`/`ref_text`, dla ścieżki wsadowej i pojedynczej. Plik wariantu trzyma ten sam `lease`.
3. **Bez ucinania fraz.** Zamiast `audio_tensor[..., :target]`:
   - najpierw przycięcie ciszy (`trim_trailing_silence`), potem wolne miejsce przed następną frazą, na końcu `_pitch_preserving_stretch` (`services/ffmpeg_utils.py`), jak domyślnie w Dubbingu;
   - przyspieszenie powyżej 1,5× dopisuje ostrzeżenie do `job["warnings"]`.
4. **Pliki audio na ekranie Batch.** `batch-page.tsx`: `accept` i filtr `addFiles` przyjmują audio. Nazwa pobieranego pliku bierze rozszerzenie z wyniku, a nie stałe `.mp4`.

**Opcje zadania:** jedno pole formularza `xelto_options` (JSON, walidowany w `batch_dub.py`) w `/batch/enqueue`, zapisane w zadaniu, w `_RECORD_FIELDS` i w `restore_interrupted_jobs`, żeby przetrwało restart. Brak pola oznacza obecne zachowanie.

**Naprawa po błędzie języka:** trasa forka `POST /batch/source-language/{job_id}` zapisuje język, a przycisk „Wybierz język i ponów” w `batch-job-failure.tsx` używa istniejącego `retry`.

## Etap 2. Batch: jakość tłumaczenia

- `TranslateRequest` w Batch dostaje z opcji `quality` (Fast / Autofit / Cinematic, bez trybu Agent), `translation_instructions`, `glossary`, `auto_glossary` i `reflect`. Backend tłumaczenia już je obsługuje.
- Nowy `xelto/batch-options.tsx` w panelu Batch: język mówiony, jakość, instrukcje, glosariusz (pary źródło → cel), przełączniki LLM. Wykorzystuje `LanguagePicker`, `translationToggleRows` i opisy z `xelto/quality-hints.tsx`. Opcje LLM widać tylko przy gotowym dostawcy.
- Te same opcje dostają `enqueue.ts` i obserwowany folder.
- Krok „Dubbing” w Workflow: język mówiony i jakość (`xelto/workflow-media-steps.tsx`, `backend/xelto/workflows/media.py`). Stare workflowy działają bez zmian.

## Etap 3. Menu i nazwy (gałąź `feat/elevenlabs-ui`)

| Grupa | Pozycje |
|---|---|
| Głos | Mowa z tekstu, Projektuj, Zapisane, Galeria |
| **Studio** (dawniej Historie) | **Scenariusz** (`/stories`), Audiobook |
| Dubbing | Dubbing, Dubbing wsadowy |
| **Audio** (nowa) | **Zmieniacz głosu** `/voice-changer`, **Izolator głosu** `/voice-isolator`, **Efekty dźwiękowe** `/sound-effects` |
| Narzędzia | Porównanie A/B, Dyrektorska AI, Dopasowanie tempa, Plik sondy |

- Nowe strony w `xelto/audio-pages.tsx` opakowują gotowe `ConvertVoice` i `SoundEffects`.
- Te dwie pozycje znikają z `tools-page.tsx`. „Plik sondy” jest ukryty w multiuser, bo tam zawsze jest zablokowany.
- Adresy `/stories` i `/tools` zostają. Nazwy przez `LABELS` w `xelto/nav-hints.ts`, także w nagłówku strony, na głównej, w palecie poleceń i w filtrze Projektów.
- Haki: `workspace-menu.tsx`, `routes/index.ts`, `command-palette-dialog.tsx`, `home-page.tsx`, `longform-page.tsx`, `projects-toolbar.tsx`.

## Etap 4. Izolator głosu

- Backend `backend/xelto/voice_isolator.py`: `GET /audio-isolation/status` i `POST /audio-isolation` (audio lub wideo, wynik WAV/MP3).
  - Używa `separate_vocals` (`services/video_voice_swap.py`) i `isolation_weights_cached` (`elevenlabs_compat.py`).
  - Jedno zadanie naraz, limit 30 minut nagrania. Pliki tymczasowe są usuwane, wynik wraca w odpowiedzi i nie trafia na dysk serwera.
  - Trasy klasy USER w `xelto/policy.py`. `/clean-audio` i `/elevenlabs/*` zostają tylko dla admina.
- Brak modelu: pobranie dopiero po kliknięciu i tylko przez admina. Pozostali widzą komunikat, że admin musi go pobrać.
- UI `xelto/voice-isolator.tsx`: wgranie, postęp, odsłuch oryginału i wyniku (`WaveformPlayer`), zapis.

## Etap 5. Panel w Mowie z tekstu

Nowy `xelto/tts-side-panel.tsx` na istniejącym `WorkspacePane`:
- **Ustawienia:** wybór silnika (`XeltoTtsEnginePicker`) i `ProductionSettings` z `action-bar.tsx`.
- **Historia:** `RecentTakes` z `voices-sidebar.tsx` (hak: `export`), z odsłuchem, ponownym użyciem, pobraniem i usuwaniem.
- Domyślnie otwarty na szerokim ekranie, stan zapamiętany. Na wąskim zamknięty, a kompozytor pokazuje obecne okienko ustawień.
- Edycja głosu, próbka i szczegóły ujęcia zastępują panel na czas otwarcia. Po zamknięciu panel wraca.
- Przycisk „Historia” w nagłówku otwiera tę zakładkę zamiast biblioteki z boku.
- Język, gotowe głosy, jakość i emocje zostają przy polu tekstu. Ekran Projektuj się nie zmienia.

## Etap 6. Szybki start na stronie głównej

- `xelto/home-quick-start.tsx` nad `home-launcher`: pole tekstu, wybór głosu (`VoicePickerButton`), „Generuj”.
- Pole pracuje na tym samym szkicu co Mowa z tekstu (`setCloneSetting('text')`), więc nic nie nadpisuje.
- „Generuj” przechodzi do `/clone` i uruchamia generowanie jednorazowym żądaniem, wzorem `xelto/add-voice-request.ts`. Brak głosu otwiera jego wybór.

## Dokumentacja

Na początku kopia planu do `docs/fork/plans/batch-and-elevenlabs-ui.md`. Po każdym etapie `CHANGES.md`, `ROADMAP.md`, rejestr haków w `CLAUDE.local.md` i `tests/fixtures/api_routes.txt` (`scripts/dump_api_routes.py`, LF).

## Weryfikacja

**Testy automatyczne**
- Nowy `tests/xelto_fork/test_batch_dub.py`: głosowanie (intro EN + reszta PL daje PL), ręczny język, blokada złego języka, wariant głosu per język, długa fraza zachowuje końcówkę, opcje po restarcie, brak opcji = stare zachowanie.
- Nowy `test_voice_isolator.py`: brak modelu, rola użytkownika, sprzątanie plików.
- Istniejące: `uv run pytest tests/xelto_fork tests/test_batch_*.py tests/test_dub_batch_*.py`.
- Testy Vitest dla nowych komponentów, menu i palety; `bun run test`, `bun run typecheck`.

**Ręcznie w Dockerze multiuser** (komenda w `CLAUDE.local.md`)
1. Batch: polskie nagranie z angielskim intro, PL→EN i PL→CS jednym głosem z wariantem czeskim. Obie ścieżki we właściwym języku, bez uciętych końcówek.
2. Batch: plik MP3 z ekranu, wynik audio z poprawnym rozszerzeniem.
3. Batch przez LLM: glosariusz i instrukcje widoczne w wyniku. Ten sam klip w kroku „Dubbing” Workflow.
4. Izolator: nagranie z muzyką jako `alice` i jako admin, także bez pobranego modelu.
5. Mowa z tekstu: panel na szerokim i wąskim oknie, odtworzenie ujęcia z Historii.
6. Główna: tekst + głos → „Generuj” daje ujęcie w `/clone`, a istniejący szkic nie ginie.
7. Menu po polsku i angielsku, panel boczny zwinięty i rozwinięty.
