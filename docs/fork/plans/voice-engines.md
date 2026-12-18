# Sekcja „Głos” niezależna od silnika: TTS, Projektuj, biblioteka, głosy wielojęzyczne

## Context

Uwagi z przeglądu sekcji Głos (Klonuj, Projektuj, Galeria):
1. **Klonuj** to w praktyce ekran „Mowa z tekstu” (TTS), ale nazwa sugeruje tworzenie głosu.
2. **Projektuj** jest ubogi i nie wiadomo, czy opis zadziała w danym modelu.
3. **Galeria** nie pozwala usuwać głosów, głos ma jeden język i brakuje przycisku „Nowy głos”.

Czy aplikacja jest zrobiona pod OmniVoice? Częściowo. Projekt wyrósł z „OmniVoice Studio”.
- **Backend** ma ogólną abstrakcję silników: `TTSBackend` (`backend/services/tts_backend.py:251`), około 20 silników i flagi `supports_cloning`, `supports_voice_design`, `instruct_vocabulary` (`tags`/`freeform`), `PRESET_VOICES`, `supported_languages`, `expression_caps`. Każdy głos sklonowany z nagrania działa w każdym silniku, który klonuje.
- **Tylko pod OmniVoice** są:
  - Projektuj: zamknięty słownik 6 kategorii (`omnivoice/utils/voice_design.py:31`, parser słów kluczowych `backend/core/describe_voice.py:305`, `CATEGORIES` w `electron/src/shared/utils/constants.js:34`);
  - Archetypy i presety społeczności;
  - suwaki „Zaawansowane” (cfg, tShift, posTemp, classTemp, layerPenalty), pokazywane dla każdego silnika (`features/clone/action-bar.tsx:59-109`);
  - renderowanie próbki przy zapisie głosu design tylko dla OmniVoice (`backend/api/routers/profiles.py:192,235,302`).
- **Klonuj nie ma wyboru silnika.** Używa globalnego silnika z Ustawień → Modele, choć `/generate` przyjmuje już pole `engine`.
- **Model głosu** (`voice_profiles`, `backend/core/db.py:52`) ma jedno nagranie, jedno pole `language` (to tylko domyślny język, nie blokada) i nie zapisuje silnika.
- **Zapisane głosy** (`/personas`, `features/clone/voices-sidebar.tsx`) mają już edycję i usuwanie (`DELETE /profiles/{id}`). Galeria pokazuje jednak tylko Archetypy, Społeczność i Mój import, więc tych funkcji nie widać.

**Cel:** UI na wzór ElevenLabs, działające z każdym silnikiem, a potem nowe darmowe silniki.

**Decyzje użytkownika:**
- najpierw UI (etap 1), potem silniki (etap 2);
- Projektuj jak w ElevenLabs: opis → warianty → zapis, a próbka staje się przenośną referencją;
- głos wielojęzyczny: jedna referencja plus opcjonalne warianty per język;
- silniki NC dopuszczone, za bramką licencji jak Wilga.

**Reguły forka** (`CLAUDE.local.md`):
- nowa logika w nowych plikach (`backend/xelto/`, `electron/src/renderer/src/xelto/`);
- w kodzie upstreamu tylko cienkie haki `XELTO:`, każdy dopisany do rejestru;
- teksty przez `useXt()` i `i18n/xelto/{en,pl}.json`;
- migracje w łańcuchu forka `backend/xelto/migrations/versions/` (następna `x0009`);
- nowe tabele sklasyfikowane w `USER_TABLES`/`GLOBAL_TABLES` (`backend/xelto/db_views.py`, test `tests/xelto_fork/test_table_classification.py`);
- każdy krok to osobna gałąź `feat/*` od `dev`.

Stan: plan zatwierdzony 2026-12-15 (pozycja w `docs/fork/ROADMAP.md`). Etap 1 (V1–V4) wdrożony, w `dev`.

**Zmiany względem planu przy wdrożeniu:**
- V3: warianty nie są w tabeli, tylko w plikach obok nagrań profilu (`VOICES_DIR/{id}.variants.json` i `{id}-var-{lang}-{hex}.ext`). Łańcuch migracji forka działa tylko w multiuser, a kolumna w `voice_profiles` wymagałaby migracji upstreamu. Prefiks `{id}` daje w multiuser właściciela profilu (file guard, resolver `_profile`). Sprzątanie po usunięciu profilu: owinięcie `core.event_bus.emit` (`profiles`/`deleted`). Wariant działa w `/generate`, `/convert`, dubbingu (render i podgląd), `/v1/audio/speech` i `/ws/tts`. Audiobook i Batch na razie mówią z nagrania głównego.
- V4: nowe Projektuj ma trasę `/voice-design` (wpis „Projektuj” i karta na stronie głównej), a upstreamowy ekran cech zostaje pod `/design`, bo do niego prowadzą przywracanie szkiców, Archetypy i Społeczność.
- V2: zakładka „Moje głosy” jest domyślną strefą Galerii; `#/gallery?zone=imports` otwiera inną.

---

## Etap 1: UI i model danych

### V1. „Mowa z tekstu” zamiast „Klonuj”, wybór silnika w kompozytorze

**Nazwa.** Etykieta w nawigacji, na Launchpadzie i w tytule strony: „Mowa z tekstu” / „Text to Speech”. Trasa `/clone` zostaje.
- `xelto/i18n.ts` nie nadpisuje tekstów upstreamu („upstream text always wins”). Dlatego rozszerzamy istniejący hak `useXeltoNavHint` w `components/app-shell/workspace-menu.tsx` i `features/home/home-page.tsx` o etykietę: `useXeltoNavLabel(to) ?? t(label)`.
- Logika trafia do `xelto/nav-hints.ts`.

**Wybór silnika per ujęcie.** Nowy `xelto/tts-engine-picker.tsx` w `ActionBar` (hak w `features/clone/action-bar.tsx` obok `EngineLanguagePicker`).
- Lista silników z `useEngines()` (`hooks/use-engines.ts`): zainstalowane i dostępne, z ikonami możliwości (klonuje, presety, języki).
- Wybór wysyła `engine` w `/generate` dla tego ujęcia, bez zmiany globalnego silnika. `use-generate.ts:493-529` już przypina silnik do ujęcia. Potrzebny hak: źródło `engine` = wybór z pickera ?? aktywny silnik.
- Języki i presety w kompozytorze liczone dla wybranego silnika. `use-tts-languages.ts` i `PresetVoicePicker` dostają `engineId` przez ten sam hak.

**Suwaki „Zaawansowane”** tylko dla rodziny OmniVoice (`omnivoice`, `omnivoice-subprocess`, `omnivoice-gguf`):
- hak w `action-bar.tsx` (`VoiceControls`): `{xeltoShowsSamplerKnobs(engine) && …}`;
- pozostałe suwaki dalej sterowane flagami `supports_num_step` i `supports_guidance_scale`.

**Test:** vitest picker (lista, wysłany `engine`), ukryte suwaki dla `wilga`/`voxcpm2`, parytet locale.

### V2. Biblioteka głosów w Galerii: „Moje głosy” i „Nowy głos”

Nowa zakładka **„Moje głosy”** jako pierwsza w `features/gallery/gallery-page.tsx` (hak w liście zakładek `archetypes | community | imports`). Treść w `xelto/my-voices-view.tsx`.
- Ponowne użycie `SavedVoices` / `useDeleteProfile` / `EditProfile` z `features/clone/` (`voices-sidebar.tsx`, `edit-profile.tsx`): podgląd, edycja nazwy, usuwanie z potwierdzeniem, „Użyj w Mowie z tekstu”.
- Plakietki na karcie:
  - typ (klon / projekt / import);
  - języki wariantów (V3);
  - „działa w”: silniki, które mogą użyć głosu. Każdy klonujący, jeśli głos ma nagranie albo zablokowane ujęcie; tylko silnik projektu, jeśli głos jest czystym przepisem bez próbki.

**Przycisk „Nowy głos”** w nagłówku Galerii i „Moich głosów”, z menu:
- „Zaprojektuj z opisu” → `/design` (V4);
- „Sklonuj z nagrania” → `/clone` z otwartym „Dodaj głos”;
- „Importuj” → zakładka Mój import.

Archetypy i Społeczność zostają katalogami tylko do odczytu, bo usuwanie dotyczy głosów użytkownika. Możliwy dodatek: „Ukryj” per archetyp w `localStorage`, obok mechanizmu `favorites.ts`.

**Test:** vitest zakładki (lista, usunięcie wywołuje `DELETE /profiles/{id}`, menu „Nowy głos” nawiguje).

### V3. Głos wielojęzyczny: warianty językowe nagrania

**Backend:**
- Migracja `x0009_profile_variants`: tabela `xelto_profile_variants`:
  - `id`, `profile_id` (FK, `ON DELETE CASCADE`), `language` (ISO), `ref_audio_path`, `ref_text`, `created_at`;
  - unikalne `(profile_id, language)`;
  - wpis w `USER_TABLES`.
- `backend/xelto/profile_variants.py`, router rejestrowany przez `xelto.install(app)`:
  - `GET /profiles/{id}/variants`;
  - `POST /profiles/{id}/variants` (formularz: `language`, `ref_audio`, `ref_text`; zapis plików jak w `PUT /profiles/{id}/audio`, wzór w `profiles.py:721`);
  - `DELETE /profiles/{id}/variants/{language}`.
  - Kontrola właściciela w multiuser jak w `xelto/speaker_profile.py`.
- Hak w `_resolve_profile_conditioning` (`backend/api/routers/generation.py:519`). Po rozwiązaniu profilu: jeśli język żądania (po `_normalize_language_code`) ma wariant, podmieniamy `ref_audio_path` i `ref_text`. Zablokowane ujęcie dalej wygrywa tylko dla języka bazowego.
- Sprawdzić, czy dubbing i audiobook idą przez ten resolver. Jeśli nie, osobne haki w `dub_generate.py` / `audiobook.py`.
- Usunięcie profilu (`profiles.py:1454`): sprzątanie plików wariantów. Hak albo kaskada plus sprzątacz w `xelto/`.
- `tests/fixtures/api_routes.txt`: 3 nowe linie.

**UI:**
- `xelto/profile-variants.tsx` w `EditProfile` (hak w `features/clone/edit-profile.tsx`), sekcja „Języki tego głosu”:
  - język bazowy;
  - lista wariantów (odsłuch, usuń);
  - „Dodaj język”: nagranie, plik albo „wygeneruj z bazowego”, czyli ujęcie w danym języku z bieżącego silnika zapisane jako wariant.
- Pole `language` profilu opisane jako „domyślny język”, nie blokada.
- Gdy wybrany silnik nie obsługuje języka, działa istniejące ostrzeżenie pickera języka.

**Test:**
- `tests/xelto_fork/test_profile_variants.py`: CRUD, izolacja między użytkownikami, podmiana referencji w resolverze dla `cs`, brak podmiany dla `pl`, kaskada przy usunięciu;
- vitest sekcji.

### V4. Projektuj jak w ElevenLabs (niezależny od silnika)

Nowy widok `xelto/voice-design/voice-design-page.tsx`, podpięty pod `/design` hakiem w `routes/index.ts`. Stary `DesignPage` zostaje pod `/design/omnivoice` jako „Tryb cech OmniVoice” (link z nowego widoku), więc zmiany upstreamu w nim dalej się mergują.

**Formularz:**
- **Opis głosu** swobodnym tekstem, z przykładami.
- **Pomocnicze chipy** niezależne od silnika: płeć, wiek, wysokość, tempo, barwa (ciepła/chłodna/chropowata), charakter (spokojny, energiczny, narrator, szept), akcent.
  - Chip dopisuje frazę do opisu.
  - Dla silników `tags` mapuje się na tagi OmniVoice przez istniejące `POST /design/describe`.
- **Silnik projektujący:** lista silników z `supports_voice_design !== false`, zainstalowanych (dziś OmniVoice, VoxCPM2, Breeze/audiocpp; w etapie 2 Qwen3 VoiceDesign).
- **Wskaźnik zgodności opisu:**
  - silnik `tags`: „Rozpoznano: …” i „pominięte: …” (reuse `xelto/describe-status.ts`);
  - silnik `freeform`: „Silnik czyta opis swobodnie”.
- **Język i tekst próbki:** domyślny krótki tekst per język (i18n), z możliwością edycji. Limit długości z E1 (`xelto/design-seed.tsx`).
- **„Generuj warianty”**: 3 ujęcia z losowymi ziarnami (`/generate` z `engine`, `instruct` z `profile_instruct`-owej logiki: proza dla freeform, tagi dla tags, `design_recipe`). Karty z odsłuchem.

**Zapis:**
1. `POST /profiles` z `kind=design`, `design_recipe {description, picks, engine}`, `seed`, `language`.
2. `POST /profiles/{id}/lock` z `history_id` wybranego ujęcia (`profiles.py:1183`).

Zablokowane ujęcie wygrywa w resolverze (`generation.py:519`), więc głos staje się przenośną referencją dla każdego silnika z klonowaniem. Nie trzeba renderować próbki w `profiles.py:302` (tylko OmniVoice).

Po zapisie: toast „Użyj w Mowie z tekstu” (reuse `xelto/use-in-clone.ts`) i „Dodaj inne języki” (V3).

**Backend:** domyślne `design_engine="omnivoice"` (`profiles.py:192,235`) zamienić hakiem na silnik z formularza, jeśli podany. Dziś `engine` przychodzi, ale ginie poza `design_recipe`. Do sprawdzenia przy wdrożeniu.

**Test:** vitest (3 warianty → 3 wywołania z różnym `seed` i tym samym `engine`; zapis = create + lock), pytest: profil design z lockiem używany przez `voxcpm2`/`cosyvoice` jako referencja.

**Kolejność PR-ów:** V1 → V2 → V3 → V4, każdy osobno do `dev`. V4 korzysta z V3 tylko w toaście.

---

## Etap 2: nowe silniki (darmowe alternatywy dla ElevenLabs)

> **Zastąpione 2026-12-18** planem [`engine-catalog.md`](engine-catalog.md):
> katalog silników i LLM-ów instalowanych z UI zamiast dodawania silników po
> jednym. Qwen3-TTS nie mówi po polsku, więc wchodzi tylko jako endpoint
> `openai-http`. Poniżej pierwotna wersja.

Każdy silnik według wzoru Wilgi (`docs/fork/wilga.md`):
- `backend/engines/<id>/`, osobny venv przez `services/sidecar_install.py` (`SPECS`, :485);
- po jednej linii w `_LAZY_REGISTRY`, `_INSTALL_HINTS`, `_ENGINE_DOCS`;
- `docs/features.yaml`, `backend/config/model_licenses.json` + regeneracja `docs/licensing/model-license-data.json` + licznik w `tests/test_model_license_workflow.py`;
- `docs/fork/<id>.md`, wpisy w rejestrze haków.

Flagi deklarowane uczciwie (`supports_*`, `supported_languages`, `instruct_vocabulary`, `expression_caps`), więc UI z etapu 1 dopasuje się samo.

Przed każdym silnikiem sprawdzić aktualną wersję, licencję i listę języków (stan wiedzy: połowa 2026).

| # | Silnik | Licencja | Języki (istotne) | Co daje |
|---|---|---|---|---|
| S1 | Qwen3-TTS: VoiceDesign + CustomVoice + Base, jako sidecar z instalacją jednym kliknięciem (dziś `services/qwen_cuda.py` tylko Base, przez zmienną środowiskową) | Apache 2.0 | 10 (en, de, fr, es, it, pt, ru, zh, ja, ko) | projektowanie z opisu `freeform`, gotowe głosy, klon |
| S2 | Chatterbox Multilingual | MIT | 23, w tym **pl** | klon, kontrola ekspresji (exaggeration/cfg) |
| S3 | XTTS-v2 (utrzymywany fork coqui-tts) | CPML (NC), bramka | 17, w tym **pl i cs** | klon międzyjęzykowy, kluczowy dla głosu PL/EN/CS |
| S4 | opcjonalnie F5-TTS / OpenAudio S1-mini | NC, bramka | do sprawdzenia | jakość klonu |

**Kontrolki specyficzne dla silnika** (np. exaggeration w Chatterbox): pole `xelto_controls` w `list_backends()` (hak, schemat: nazwa, zakres, domyślna), renderowane generycznie w `VoiceControls` przez `xelto/engine-controls.tsx` i przekazywane w `extras` do `generate()`. Projekt dopracować przy S2.

---

## Pliki krytyczne (haki upstreamu)

- **Frontend:**
  - `components/app-shell/workspace-menu.tsx`, `features/home/home-page.tsx` (V1);
  - `features/clone/action-bar.tsx`, `hooks/use-generate.ts`, `hooks/use-tts-languages.ts` (V1);
  - `features/gallery/gallery-page.tsx` (V2);
  - `features/clone/edit-profile.tsx` (V3);
  - `routes/index.ts` (V4).
- **Backend:**
  - `backend/api/routers/generation.py` (`_resolve_profile_conditioning`) (V3);
  - `backend/api/routers/profiles.py` (usuwanie, `design_engine`) (V3, V4);
  - `tests/fixtures/api_routes.txt`;
  - `backend/services/tts_backend.py` (etap 2).

Wszystkie haki dopisać do rejestru w `CLAUDE.local.md`, a zmiany dla użytkownika do `docs/fork/CHANGES.md`.

## Weryfikacja

- `uv run pytest tests/xelto_fork -q` oraz dotknięte testy upstreamu (`tests/test_locale_parity.py`, trasy, licencje).
- `bun run test && bun run typecheck` oraz `locale:check` w `electron/`.
- Docker multiuser (komenda z `CLAUDE.local.md`), scenariusz ręczny:
  1. Galeria → „Nowy głos” → „Zaprojektuj z opisu”, silnik VoxCPM2, opis „ciepły męski głos narratora, średni wiek” → 3 warianty → zapis.
  2. „Moje głosy”: plakietka „działa w” obejmuje OmniVoice i CosyVoice.
  3. Mowa z tekstu: ten głos, silnik OmniVoice wybrany w kompozytorze, teksty PL, EN, CS: ten sam głos.
  4. Edycja głosu → „Dodaj język” CS (nagranie) → generowanie CS używa wariantu (log/odcisk referencji), PL bez zmian.
  5. Usunięcie głosu z „Moich głosów” znika też z listy w Mowie z tekstu. Drugi użytkownik nie widzi głosów ani wariantów pierwszego.
  6. Wilga w pickerze: brak suwaków „Zaawansowane”, języki tylko pl/en.
