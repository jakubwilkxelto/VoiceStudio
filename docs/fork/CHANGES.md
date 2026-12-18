# Zmiany w forku XELTO

Funkcje i poprawki dodane w forku `jakubwilkxelto/VoiceStudio` ponad upstream
`debpalash/VoiceStudio`. Najnowsze na górze. Co zostało do zrobienia:
[`ROADMAP.md`](ROADMAP.md).

## Niewydane

- Katalog silników ([plan](plans/engine-catalog.md), [opis](engine-catalog.md)):
  nowa strona Ustawienia → Katalog silników (tylko administrator). Silniki są
  opisane manifestami YAML; instalacja, naprawa i usuwanie jednym kliknięciem,
  z postępem, w osobnym venv silnika. Filtry: po polsku, użytek komercyjny,
  mieści się w GPU. Licencje niekomercyjne trzeba zaakceptować przed
  pierwszym użyciem. Administrator może zaimportować własny manifest
  (po podglądzie i potwierdzeniu). Silniki: Chatterbox Multilingual (MIT,
  23 języki z polskim, klonowanie głosu) i XTTS-v2 (polski i czeski,
  tylko niekomercyjnie).
  - Modele językowe w usłudze Ollama (nowy kontener w compose multiuser):
    Bielik 11B v3, Qwen3 14B, Gemma 3 12B. Pobieranie z postępem
    i „Użyj jako LLM aplikacji”.
  - Serwer TTS w sieci prywatnej zgodny z OpenAI (np. vLLM-Omni) jako silnik,
    tylko z adresów sieci prywatnej.
- Workflow (multiuser): praca na canvasie ([plan](plans/workflow-canvas.md)).
  - Jeden przycisk „Uruchom” uruchamia na serwerze wszystkie rodzaje kroków.
    Na każdym kroku widać stan, czas i wynik (odsłuch albo początek tekstu).
    Niezmienione kroki nie są liczone od nowa, a zmienione mają znacznik
    „Nieaktualny”. Można uruchomić jeden krok albo wszystko od wybranego
    miejsca, także w niedokończonym workflow.
  - Gdy workflow nie ma własnego tekstu ani nagrań, „Uruchom” o nie pyta
    (tekst, dokumenty albo nagrania). „Uruchom z innym wejściem” robi to samo
    bez zmieniania workflowu.
  - Równoległe gałęzie: jeden wynik może trafić do kilku kroków, np. nagranie
    → dubbing EN, CS i DE. Jeden klip ma wtedy kilka wyników. Błąd jednej
    gałęzi nie zatrzymuje pozostałych.
  - Nowe kroki: LLM (streść, przygotuj dla lektora, popraw, własna instrukcja),
    Izolator głosu i Efekt dźwiękowy (przed, po albo w tle). Tłumaczenie może
    iść przez LLM, z instrukcją stylu. Gdy serwer nie ma modelu albo dostawcy,
    krok mówi to przed uruchomieniem.
  - Pięć gotowych szablonów na górze okna „Nowy z szablonu”.
  - „Serwer i webhook” nazywa się teraz „Webhook i integracje”. Adresy
    i odpowiedzi webhooków się nie zmieniły; przy równoległych gałęziach
    dochodzi pole `outputs`.
- Menu bliżej ElevenLabs ([plan](plans/batch-and-elevenlabs-ui.md)): nowa grupa
  „Audio” (Zmieniacz głosu, Izolator głosu, Efekty dźwiękowe), a „Historie” to
  teraz „Studio” ze „Scenariuszem” i Audiobookiem. W „Narzędziach” zostają
  porównanie A/B i narzędzia techniczne; „Plik sondy” jest ukryty w trybie
  multiuser, bo tam zawsze był zablokowany.
- Izolator głosu: zostawia samą mowę z nagrania audio lub wideo (do 30 minut),
  wynik w WAV albo MP3. Nic nie zostaje na serwerze. Model do separacji
  (ten sam co w Dubbingu) pobiera się tylko po kliknięciu, w trybie multiuser
  tylko przez admina.
- Mowa z tekstu: panel „Ustawienia | Historia” po prawej stronie, z silnikiem,
  ustawieniami głosu i poprzednimi ujęciami. Na szerokim oknie jest otwarty
  i pamięta wybór, na wąskim otwiera się przyciskiem.
- Strona główna: pole „wpisz tekst”, wybór głosu i generowanie. Pracuje na
  tym samym szkicu co Mowa z tekstu.
- Dubbing wsadowy (i krok „Dubbing” w Workflow, który używa tej samej kolejki)
  dostał poprawki z Dubbingu ([plan](plans/batch-and-elevenlabs-ui.md)):
  - język mówiony jest wybierany głosowaniem po próbkach z całego nagrania
    albo ręcznie. Gdy wykrycie jest niepewne, a język jest taki sam jak
    docelowy, zadanie się zatrzymuje i prosi o wybór języka („Ustaw język
    i ponów”), zamiast oddać nieprzetłumaczoną ścieżkę;
  - głos z nagraniem w danym języku mówi w nim z tego nagrania;
  - fraza dłuższa niż jej czas nie jest ucinana: wykorzystuje przerwę po niej,
    a potem jest przyspieszana. Mocno przyspieszone linie są na liście „Linie
    do sprawdzenia” przy zadaniu;
  - ekran przyjmuje też pliki audio, a wynik ma właściwe rozszerzenie;
  - do wyboru jakość tłumaczenia (Fast / Autofit / Cinematic), instrukcje
    stylu, glosariusz i przełączniki LLM. W kroku Workflow: język mówiony
    i jakość.
- Upstream v0.6.1 w `dev` (sync ręczny). Pełna lista zmian: `CHANGELOG.md`.
  Dostosowanie forka:
  - v0.6.1 (#4749) pozwala instalować i usuwać silniki tylko z desktopu. Admin
    z Keycloaka nadal robi to z UI, teraz także dla silników tłumaczeń
    i pakietów Argos (`xelto/engine_install.py`);
  - zmiana języka interfejsu działa od razu. Wcześniej po przełączeniu teksty
    upstreamu zostawały po angielsku do odświeżenia strony, bo fork za
    wcześnie dokładał swoje klucze (`xelto/i18n.ts`);
  - upstream ma 29 nowych języków interfejsu. Teksty forka są przetłumaczone
    na czeski i słowacki, w pozostałych 27 pokazują się po angielsku
    (lista w `xelto/i18n.test.ts`);
  - tagalog w kroku Tłumaczenie i Dubbing workflowów na serwerze;
  - odcisk segmentu dubbingu łączy silnik forka (D1) z oknem czasowym nowego
    trybu dopasowania głosu „source slice”.
- Projektuj (nowy ekran, `/voice-design`): opisujesz głos swobodnym tekstem
  i opcjonalnymi cechami (płeć, wiek, wysokość, tempo, barwa, charakter,
  akcent), wybierasz silnik, który projektuje głosy (OmniVoice, VoxCPM2…),
  i dostajesz 3 warianty do odsłuchu. Pod opisem widać, czy silnik go
  zrozumie: silnik z listą cech pokazuje rozpoznane i pominięte słowa, silnik
  swobodny czyta opis tak, jak jest. Wybrany wariant zostaje próbką
  zapisanego głosu, więc głos działa w każdym silniku z klonowaniem. Stary
  ekran z cechami OmniVoice jest dalej pod „Tryb cech OmniVoice”
  ([plan V4](plans/voice-engines.md)).
- Głos wielojęzyczny: w edycji głosu sekcja „Języki tego głosu”. Do głosu
  można dodać nagranie w innym języku (np. czeskim); generowanie w tym
  języku używa go zamiast nagrania głównego, inne języki dalej mówią
  z głównego. Działa w Mowie z tekstu, dubbingu (render i podgląd segmentu),
  `/v1/audio/speech` i `/ws/tts`. Audiobook i Batch na razie używają
  nagrania głównego ([plan V3](plans/voice-engines.md)).
- Galeria: nowa, domyślna zakładka „Moje głosy” z edycją, zmianą nazwy
  i usuwaniem głosów, z plakietką, w czym głos działa, i językami jego nagrań.
  Przycisk „Nowy głos”: zaprojektuj z opisu, sklonuj z nagrania (otwiera
  wybór głosu w Mowie z tekstu) albo importuj nagranie
  ([plan V2](plans/voice-engines.md)).
- Głos: „Klonuj” nazywa się teraz „Mowa z tekstu” (nawigacja, strona główna,
  paleta poleceń, tytuł ekranu). W kompozytorze jest wybór silnika dla
  ujęcia: „Z ustawień” albo inny zainstalowany silnik, z opisem możliwości
  (klonuje, gotowe głosy, projektuje, liczba języków). Globalny silnik
  z Ustawień → Modele się nie zmienia, a wybór działa tylko na tym ekranie.
  Suwaki „Zaawansowane” specyficzne dla OmniVoice (timing, kolejność,
  zmienność, balans) pokazują się tylko przy silnikach OmniVoice
  ([plan V1](plans/voice-engines.md)).
- Workflow: „Mapa kroków” pokazuje, co który krok przyjmuje i oddaje, a canvas
  nie pozwala połączyć kroków, które do siebie nie pasują (np. Mowa →
  Audiobook), i mówi, za czym je podłączyć. Paleta w niskim oknie ma dwie
  kolumny, więc „End” jest zawsze widoczny.
- Workflow (multiuser): „Historia” z runami wszystkich workflowów (z panelu,
  webhooka i API): status, źródło, czas, przebieg kroków z czasami, błędy
  i wyniki; runy można anulować i usuwać.
- Workflow (multiuser): nowe kroki Dubbing (klip na inny język przez kolejkę
  Batch), Audiobook (tekst albo wgrane dokumenty EPUB/PDF/TXT jako MP3 lub
  M4B), Miks z tłem (wgrana muzyka pod mową) i Eksport (wynik na liście
  Eksportów w Projektach, do pobrania).
- Batch: plik audio bez obrazu (wav, mp3) kończy się dubbingiem w audio
  zamiast błędu na ostatnim etapie.
- Workflow (multiuser): krok „Narzędzie MCP” wywołuje narzędzie z własnego
  serwera MCP (lista serwerów w „Serwer i webhook”), a krok Agent działa na
  serwerze: model z umiejętności „Agent workflowu” wykonuje instrukcję i sam
  wywołuje wybrane narzędzia MCP i HTTP (limit kroków i czasu).
- Workflow (multiuser): krok „Narzędzie HTTP” wywołuje inny serwer (np. API
  albo n8n) i przekazuje jego odpowiedź dalej; klucze trzyma się jako
  zaszyfrowane sekrety. Webhook przyjmuje `callback_url` (podpisany wynik po
  zakończeniu) i `audio_url`. Połączenia są wyłączone, dopóki admin nie wpisze
  dozwolonych hostów (`OMNIVOICE_WORKFLOW_OUTBOUND_HOSTS`).
- Workflow (multiuser): „Serwer i webhook” uruchamia zapisany workflow na
  serwerze, także po zamknięciu strony, i pokazuje ostatnie runy z wynikami.
  Webhook to tajny adres, który uruchamia workflow z innej aplikacji
  (`curl`, n8n…), a wynik odczytuje się przez odpytywanie `status_url`.
- Dubbing: pod kafelkami jakości tłumaczenia opis trybu (Fast / Autofit /
  Cinematic) i liczba dodatkowych wywołań LLM; przełącznik „Automatycznie
  dopasuj długie frazy” mówi, że w trybach Lip sync i Stretch video nic nie
  zmienia.
- Dubbing: Auto glosariusz, Przebieg refleksji i Krótsze linie także w panelu
  tłumaczenia, z szacunkiem liczby wywołań LLM („Około 976 wywołań LLM, do …”).
- Dubbing: przewodnik projektu liczy „Połącz w zdania” do kroku „Tekst”, gdzie
  jest ten przełącznik, a podpowiedź kroku go wymienia.
- Mowa: typograficzne apostrofy, cudzysłowy, myślniki i wielokropek są
  zamieniane przed syntezą; przy języku „Auto” liczby są czytane słownie, gdy
  tekst jest wyraźnie w jednym języku (np. „24” → „dwadzieścia cztery”).
- Modele: instalacja silnika (np. CosyVoice) pokazuje pasek postępu pobierania
  wag z bajtami i plikami zamiast stałego 0%.
- Klonuj: sekcja „Skąd wziąć głos” (Projektuj, silniki z gotowymi głosami,
  zapis głosu z dubbingu, nagranie) i głosy z Projektuj na liście; w Obsadzie
  dubbingu przycisk zapisuje głos mówcy jako głos do Klonuj.
- Tryb multiuser: wejście na stronę w trakcie startu serwera pokazuje „VoiceStudio
  uruchamia się” (strona sama się odświeża) zamiast surowego
  `{"detail": "session expired"}`; wygasła sesja czyści ciasteczko.
- Tryb multiuser: admin instaluje silniki (sidecar, np. CosyVoice, i runtime
  audio.cpp) z Ustawienia → Modele, bez skryptu w kontenerze i bez restartu.
- Dubbing: krok „Audio” pokazuje silnik głosu i czy klonuje; silnik bez
  klonowania (Wilga, KittenTTS) daje ostrzeżenie z linkiem do Modeli przed
  błędem planu.
- Dubbing: ręcznie zmienione czasy narracji to szara informacja, a nie czerwony
  błąd; „Przywróć czasy SRT” zostaje jako opcja.
- Projektuj: każde kolejne ujęcie to nowy wariant głosu (nowe ziarno), chyba że
  włączono „Zachowaj ziarno”; przy długim tekście podpowiedź, żeby projektować
  na krótkiej próbce, a całość generować w Klonuj.
- Projektuj: pod opisem głosu widać rozpoznane cechy i nierozpoznane słowa.
- Workflow: kroki Agent i Połączenie (szkice) blokują „Uruchom” od razu,
  z wyjaśnieniem, zamiast błędu po uruchomieniu.
- Dubbing: wybór języka mówionego przy imporcie z linku; po przygotowaniu
  widać wykryty język („Auto (wykryto: polski)”), ostrzeżenie o niepewnym
  wykryciu i można go zmienić (tłumaczenia są wtedy usuwane po potwierdzeniu).
- Dubbing: blokada planu wymienia segmenty (numer, czas, powód) z „Przejdź”
  i „Przytnij do końca”.
- Dubbing: tłumacz LLM mówi, czego brakuje (umiejętność „Tłumaczenie
  dubbingu”, dostawca LLM) zamiast „Nie zainstalowano”, z linkiem do ustawień;
  instrukcje stylu tłumaczenia są dostępne dla każdego tłumaczenia LLM.
- Klonuj i Projektuj: opisy w nawigacji i na stronie głównej, „Użyj w Klonuj”
  po zapisaniu zaprojektowanego głosu.
- Panel boczny: ręcznie rozwinięty zostaje rozwinięty na innych stronach i po
  odświeżeniu (poniżej 900 px zawsze zwinięty).
- Dubbing: język mówiony wykrywany głosowaniem po wszystkich fragmentach
  (pewność × czas mowy), a nie z pierwszego fragmentu. Intro po angielsku nie
  oznacza już polskiego nagrania jako angielskiego (`xelto/dub_language.py`).
- Dubbing: generowanie zatrzymuje się, gdy język źródłowy jest równy docelowemu,
  a nagranie jest w innym języku („ścieżka English po polsku”), z komunikatem
  w UI.
- Dubbing: segment kończący się do 100 ms po końcu nagrania jest przycinany
  zamiast blokować plan narracji (`dub_cue_beyond_media`).
- Dubbing: zmiana silnika TTS oznacza segmenty jako zmienione, więc
  „Regeneruj zmienione” nie wkleja audio z poprzedniego silnika.
- Tryb multiuser: wylogowanie bez drugiego pytania Keycloaka „Czy na pewno
  chcesz się wylogować?”. Sesja trzyma zaszyfrowany `id_token`, a adres
  wylogowania niesie `id_token_hint` (migracja `x0002`).
- Workflow: przeciąganie kroków bez lagów. Upstream zapisywał całą bibliotekę
  do `localStorage` (dwukrotnie, synchronicznie) w każdej klatce ruchu;
  teraz pozycja trafia do dokumentu po upuszczeniu, a zapis jest opóźniony
  o 300 ms i wymuszany przy zamknięciu karty (`xelto/debounced-storage.ts`).
- Tryb multiuser: workflowy zapisywane na serwerze, osobno dla każdego
  użytkownika (`/api/xelto/workflows`, migracja `x0003`). Nie znikają po
  zalogowaniu innej osoby w tej samej przeglądarce i są dostępne z innych
  przeglądarek; nagrania i wyniki uruchomień zostają lokalnie.
- Nowy silnik TTS **Wilga** (lion-ai/wilga): polski i angielski, 10 gotowych
  głosów, CPU, licencja CC BY-NC 4.0 z bramką akceptacji
  (`backend/engines/wilga/`, `docs/fork/wilga.md`).
- Tryb multiuser: ukryte VoiceStudio Pro (przycisk w nagłówku, sekcja
  w Ustawienia → Wsparcie, polecenie w palecie) dla wszystkich zalogowanych
  (`xelto/pro-hidden.ts`).
- Upstream v0.6.0 w `dev` (sync ręczny, Actions w forku zablokowane).
  Dostosowanie trybu multiuser:
  - v0.6.0 (#4124) daje tylko adminowi m.in. usuwanie i gwiazdkę historii,
    usuwanie historii dubbingu, import SRT / fork / stemy w dubbingu, użycie
    archetypu i narzędzia `direction` / `rate-fit` / `normalize-speech`.
    U nas każdy ma własne dane, więc user nadal może to robić na swoich
    elementach (przejrzana lista `USER_OVER_UPSTREAM_ADMIN` w `policy.py`);
  - użycie głosu ze społeczności (`/community/items/*/use`, pobiera klip):
    tylko admin, jak upstream;
  - admin z Keycloak dostawał 403 na logach (`/system/logs`, nowa bramka
    `require_admin_diagnostics`); poprawione;
  - nowe trasy: `/audio-peaks/*` (fala na osi czasu Stories) i
    `/api/auth/whoami` dla userów, `/demo/dubbing/*` i API zgodne
    z ElevenLabs (`/elevenlabs/*`) tylko admin;
  - upstream usunął `theme-toggle.tsx` (motyw zmienia się w ustawieniach
    i palecie poleceń, oba nadal blokowane w trybie multiuser); filtr palety
    przeniesiony do `command-palette-dialog.tsx`;
  - pobieranie audiobooka w MP3 działa (upstream #4071).
- Upstream v0.5.8 w `dev` (pierwszy sync przez `xelto-upstream-sync`). Dostosowanie
  trybu multiuser:
  - v0.5.8 robi zapisy w routerach treści (profile, projekty, glosariusz,
    batch, audiobook, dubbing…) tylko dla admina; bez poprawki zwykły user nie
    utworzyłby projektu ani profilu. Brama forka przepuszcza userów na trasach
    klasy USER (`docs/fork/multiuser.md` → *Polityka tras*);
  - zapis głosu z galerii jako profil: tylko admin (jak upstream);
  - efekty dźwiękowe (`/api/sfx/*`): dla każdego zalogowanego;
  - eksport MP3 nagrania (`/audio/{id}.mp3`, nowe w v0.5.8) dawał 404 także
    właścicielowi; brama sprawdza teraz właściwy plik;
  - znany błąd v0.5.8 (cały upstream): pobranie audiobooka w MP3 daje 404,
    poprawione w upstreamie po v0.5.8 (#4071), wejdzie z kolejnym stable.
- Docker multiuser: zapisane klucze LLM i token HF przestawały działać po
  każdym odtworzeniu kontenera (np. `up --build`). Obraz ma pusty
  `/etc/machine-id`, więc klucz szyfrowania brał się z losowej nazwy hosta;
  compose forka ustala teraz `hostname: voicestudio`. Sekrety zapisane
  wcześniej trzeba wpisać raz jeszcze.
- Tryb multiuser: admin zalogowany przez Keycloak dostawał 403 („loopback
  origin required”) na GET-ach upstreamu z efektami ubocznymi
  (`require_admin_action`: lista modeli dostawcy LLM, sprawdzanie silników).
  Przeglądarka nie wysyła `Origin` przy GET do tej samej domeny, a upstream
  go wymaga; gate forka dokłada publiczny origin, gdy przeglądarka sama
  potwierdziła `Sec-Fetch-Site: same-origin` i jest znacznik CSRF.
  Obraz trzeba przebudować.
- Build obrazu z kopii roboczej: `.dockerignore` wyklucza też
  `electron/node_modules` (wcześniej `vite: not found`).
- Jeden wygląd na serwerze multiuser: domyślny ciemny motyw VoiceStudio.
  - strony logowania Keycloaka mają motyw `voicestudio`
    (`deploy/keycloak/themes/`): logo, font Inter, kolory, pola i przyciski
    jak w aplikacji; istniejący realm wymaga jednorazowego ustawienia
    (`docs/fork/multiuser.md` → *Wygląd: jeden motyw*);
  - w aplikacji nikt, także admin, nie zmieni motywu: kontrolki motywu są
    ukryte, a zmieniony motyw wraca do domyślnego ciemnego.
- Tryb wieloużytkownikowy, poprawki po pierwszym teście w Dockerze:
  - **rozdzielenie danych działa na SQLite z obrazu Dockera (3.50).**
    Wcześniej każde połączenie z bazą dla usera kończyło się błędem
    („qualified table names are not allowed … within triggers”), bo testy
    szły tylko na nowszym SQLite. Zapisy idą teraz na tabelę bazową, a cudze
    wiersze są pomijane przez strażników. Do tego test DDL i skrypt
    `scripts/xelto/test_in_image.sh`;
  - `INSERT OR REPLACE` nie przejmuje już id wiersza demo ani wiersza bez
    właściciela;
  - kreator pierwszego uruchomienia przechodzi tylko admin, raz na serwer;
    zwykły user widzi ekran czekania, dopóki serwer nie jest gotowy;
  - powiadomienia systemowe (m.in. brak tokenu HF) widzi tylko admin;
  - konto admina aplikacji w realmie to `studio-admin`, żeby nie myliło się
    z kontem konsoli Keycloaka.
- Tryb wieloużytkownikowy, faza P4 (utwardzenie):
  - pliki bez ustalonego właściciela są domyślnie odrzucane
    (`OMNIVOICE_MULTIUSER_FILES=strict`);
  - zapis bez tożsamości daje czytelny błąd i jest logowany;
  - wersja web po zmianie usera czyści też `sessionStorage` i IndexedDB;
  - lokalna nakładka do prób `deploy/keycloak/docker-compose.local.yml`;
  - katalog tłumaczeń forka dla galicyjskiego (nowy język upstreamu).

  Naprawione wycieki między userami:
  - `POST /dub/ingest-url` z cudzym `job_id` mógł usunąć katalog cudzego dubbingu;
  - eksport paczki projektu pakował cudze pliki;
  - echo ścieżki w stanie własnego projektu dawało dostęp do cudzego pliku;
  - `emo_audio` w `/ws/tts` czytał cudze pliki głosów;
  - preferencje dyktowania były wspólne i każdy mógł je zmieniać (teraz tylko admin).

  Nowe testy: pełna macierz izolacji (każda trasa per user) i E2E w trybie
  `strict` na fałszywych modelach.
- Tryb wieloużytkownikowy, faza P3: rozdzielone są pliki (`/audio`,
  `/voice_audio`, `/preview`), zadania w tle (`/tasks/*`), joby batch, paczki
  projektów, lista wznawialnych audiobooków i zdarzenia `/ws/events`. Cudze
  zasoby dają 404. Pliki bez ustalonego właściciela tryb `lenient` serwuje
  i loguje, a `OMNIVOICE_MULTIUSER_FILES=strict` je odrzuca. Poprawki P2:
  - joby batch wykonywały się jako pierwszy user, który coś zakolejkował;
  - `DELETE /dub/history/{id}` na cudzym jobie usuwał jego katalog z dysku.
- Tryb wieloużytkownikowy: dane forka (konta, sesje, własność wierszy,
  historia migracji) w osobnym pliku `xelto.db` obok `omnivoice.db`
  (`OMNIVOICE_MULTIUSER_DB` zmienia ścieżkę). `omnivoice.db` nie zawiera już
  żadnej tabeli forka; tabele z wcześniejszych wersji są przy starcie
  przenoszone automatycznie.
- Tryb wieloużytkownikowy, faza P2: rozdzielenie danych w bazie. Głosy,
  historia, dubbingi, projekty, glosariusze, eksporty i joby są widoczne tylko
  dla właściciela (widoki TEMP w SQLite, hak w `get_db`), głosy demo są wspólne
  i tylko do odczytu. Tożsamość przechodzi do wątków i kolejek zadań.
  Bootstrap właściciela istniejących danych i CLI `python -m xelto.cli`
  (`assign-unowned`, `purge-user`). **Pliki, strumienie zadań i zdarzenia
  są jeszcze wspólne** (P3).
- Tryb wieloużytkownikowy, faza P1: logowanie przez Keycloak (OIDC z PKCE,
  backend jako klient, ciasteczko sesji HttpOnly), role `voicestudio-admin` /
  `voicestudio-user`, tokeny Bearer dla API, polityka dostępu dla wszystkich
  tras, menu użytkownika i ukrywanie ustawień admina w UI web, wdrożenie
  `deploy/docker-compose.keycloak.yml` (Keycloak + Postgres + Caddy z TLS).
  **Dane użytkowników są jeszcze wspólne** (rozdzielenie w P2).
- Tryb wieloużytkownikowy, faza P0: szkielet za flagą `OMNIVOICE_MULTIUSER`
  (domyślnie wyłączony, wtedy bez zmian względem upstreamu), osobny łańcuch
  migracji forka, strażnik klasyfikacji tras i spike izolacji danych w SQLite.
  Z flagą włączoną wszystko poza `/health` jest blokowane do czasu P1.
  Szczegóły: `docs/fork/multiuser.md`.
- Reguły pracy w forku (`CLAUDE.local.md`).
