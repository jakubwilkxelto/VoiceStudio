# Tryb wieloużytkownikowy (fork XELTO)

Konta przez Keycloak i rozdzielenie danych użytkowników na jednym serwerze
Docker. Pełny plan: `PLAN-26-10-2026.md`.

## Stan

**Faza P4: tryb gotowy produkcyjnie dla ~10 userów.** Logowanie i role
działają. Każdy widzi tylko swoje głosy, historię, dubbingi, projekty,
glosariusze, eksporty i joby (patrz [Izolacja danych](#izolacja-danych-p2)),
a także swoje pliki, zadania w tle, joby batch, paczki projektów i zdarzenia
`/ws/events` (patrz [Pliki, pamięć i zdarzenia](#pliki-pamięć-i-zdarzenia-p3)).
Domyślny jest tryb `strict`: plik, którego właściciela nie da się ustalić,
nie jest serwowany nikomu (patrz [Utwardzenie](#utwardzenie-p4)). Dostęp
programowy per user (MCP, back-channel logout) to P5.

| Flaga | Zachowanie |
|---|---|
| `OMNIVOICE_MULTIUSER` nieustawiona | identycznie jak upstream; `xelto.install()` nic nie robi |
| `OMNIVOICE_MULTIUSER=1` | logowanie przez Keycloak, role admin/user, trasy według polityki; serwer nie wystartuje z niebezpieczną konfiguracją |

## Wdrożenie (Docker)

1. Dwie nazwy DNS wskazujące na serwer: aplikacja (`studio.example.com`)
   i Keycloak (`auth.example.com`). Porty 80 i 443 otwarte (Caddy pobiera
   certyfikaty TLS).
2. `cp deploy/keycloak/.env.example deploy/keycloak/.env` i uzupełnij.
   Sekrety generuj przez `openssl rand -hex 32`.
3. Start:

   ```sh
   docker compose --env-file deploy/keycloak/.env \
     -f deploy/docker-compose.keycloak.yml up -d --build
   ```

4. Realm `voicestudio` importuje się przy pierwszym starcie Keycloaka
   (`deploy/keycloak/realm-voicestudio.json`). Później zmiany wprowadza się
   w konsoli `https://auth.example.com/admin`, bo ponowny import pomija
   istniejący realm.
5. Konta startowe `studio-admin`, `alice` i `bob` mają hasło
   `VOICESTUDIO_INITIAL_PASSWORD`, zmieniane przy pierwszym logowaniu.
   **Na produkcji usuń `alice` i `bob`.** Nowym osobom nadaj w Keycloaku rolę
   klienta `voicestudio` → `voicestudio-user` (albo `voicestudio-admin`).
   Konto bez żadnej z tych ról nie wejdzie („not enrolled”).

   Są dwa różne konta administracyjne, każde z własnym hasłem:

   | Konto | Do czego | Hasło |
   |---|---|---|
   | `studio-admin` (realm `voicestudio`) | logowanie do VoiceStudio z rolą admina | `VOICESTUDIO_INITIAL_PASSWORD`, zmieniane przy pierwszym logowaniu |
   | `KEYCLOAK_ADMIN_USER` (domyślnie `admin`, realm `master`) | konsola Keycloaka `https://auth…/admin` | `KEYCLOAK_ADMIN_PASSWORD` |

6. **Pierwszą konfigurację robi `studio-admin`**: po zalogowaniu przechodzi
   kreator (sprawdzenie systemu, pakiety modeli, prywatność) raz dla całego
   serwera. Zwykli użytkownicy kreatora nie widzą; dopóki admin go nie
   skończy (modele zainstalowane, decyzja o analityce zapisana), widzą ekran
   „Serwer jest konfigurowany”, który sam przechodzi dalej. Token Hugging
   Face jest jeden dla całego serwera: ustawia go admin w Ustawienia →
   Poświadczenia albo `HF_TOKEN` w pliku `.env` wdrożenia.

Uwagi:

- Obraz można budować z kopii roboczej dewelopera: fork dopisał do
  `.dockerignore` `**/node_modules/`, więc `electron/node_modules` hosta
  nie trafia do obrazu (wcześniej psuło build: `vite: not found`).
- Compose jest samodzielny, a nie nakładką na `deploy/docker-compose.yml`.
  Plik upstreamu wymaga `OMNIVOICE_API_KEY`, którego tryb multiuser nie przyjmuje.
- Obraz budowany jest z tego repo (`build: ..`): obraz upstreamu nie zawiera forka.
- Kontener aplikacji ma stały `hostname: voicestudio`. Obraz ma pusty
  `/etc/machine-id`, więc upstream szyfruje zapisane sekrety (klucze LLM,
  token HF) kluczem z nazwy hosta i użytkownika. Domyślna nazwa hosta (ID
  kontenera) zmienia się przy każdym odtworzeniu kontenera i wcześniej
  zapisane sekrety przestawały się odszyfrowywać. Zmiana tej wartości ma ten
  sam skutek: sekrety trzeba wtedy wpisać ponownie.
- Port 3900 nie jest publikowany. Nie wystawiaj go: cały ruch idzie przez Caddy.
- Backend rozmawia z Keycloakiem wewnątrz sieci Compose
  (`OIDC_DISCOVERY_URL`, `KC_HOSTNAME_BACKCHANNEL_DYNAMIC=true`), a tokeny
  noszą publiczny issuer `https://auth…/realms/voicestudio`.
- Konsola admina Keycloaka (`/admin`) jest dostępna z internetu. Jeśli to
  niepożądane, ogranicz ją w Caddyfile (np. `@admin path /admin*` + lista IP).
- Usługa `ollama` (modele LLM z katalogu silników) nie publikuje portu i jest
  w osobnej sieci `llm`, do której należy tylko aplikacja: Ollama nie ma
  logowania. Modele leżą w wolumenie `ollama-models`. Bez GPU usuń blok
  `deploy` z tej usługi. Szczegóły: [`engine-catalog.md`](engine-catalog.md).
- Kopia zapasowa: wolumen `voicestudio-data` (`omnivoice.db`, `xelto.db`
  i pliki) oraz baza Keycloaka (`keycloak-db`). Obie bazy SQLite kopiuj
  razem: `xelto.db` mówi, czyje są wiersze w `omnivoice.db`.

### Zmienne środowiskowe backendu

| Zmienna | Znaczenie |
|---|---|
| `OMNIVOICE_MULTIUSER=1` | włącza tryb |
| `OMNIVOICE_PUBLIC_URL` | publiczny origin aplikacji (https) |
| `OMNIVOICE_ALLOWED_ORIGINS` | musi zawierać `OMNIVOICE_PUBLIC_URL` (CORS, CSRF i kontrola `Host`) |
| `OMNIVOICE_MULTIUSER_SECRET` | ≥ 32 znaki; szyfruje ciasteczka i refresh tokeny |
| `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | klient Keycloaka |
| `OIDC_DISCOVERY_URL` | opcjonalnie: wewnętrzny adres metadanych OIDC |
| `OIDC_API_AUDIENCE` | opcjonalnie: wymagany `aud` tokenów Bearer (domyślnie client id) |
| `OMNIVOICE_SERVER_MODE=1` | wymagane (obraz Dockera ustawia je sam) |
| `OMNIVOICE_MULTIUSER_ALLOW_MASTER_KEY=1` | awaryjnie: `OMNIVOICE_API_KEY` jako Bearer admina |
| `OMNIVOICE_MULTIUSER_INSECURE_HTTP=1` | tylko testy lokalne: zezwala na `http://` |
| `OMNIVOICE_MULTIUSER_BOOTSTRAP_OWNER` | username albo `sub`; przy jego pierwszym logowaniu dostaje wszystkie istniejące dane bez właściciela |
| `OMNIVOICE_MULTIUSER_DB` | opcjonalnie: ścieżka bazy forka (domyślnie `xelto.db` obok `omnivoice.db`) |
| `OMNIVOICE_MULTIUSER_AUDIT=1` | loguje stos każdego połączenia z bazą otwartego bez tożsamości |
| `OMNIVOICE_MULTIUSER_FILES` | `strict` (domyślnie): plik bez ustalonego właściciela daje 404; `lenient`: serwowany każdemu zalogowanemu i logowany (tylko do diagnozy, ostrzeżenie przy starcie) |
| `OMNIVOICE_WORKFLOW_OUTBOUND_HOSTS` | hosty publiczne, z którymi workflowy mogą się łączyć (krok HTTP, callback, audio z URL), po przecinku; `*.example.com` = subdomeny. Puste (domyślnie): żadne wywołanie nie wychodzi |
| `OMNIVOICE_WORKFLOW_OUTBOUND_PRIVATE_HOSTS` | usługi w sieci wewnętrznej (np. `n8n`), każda jako jawny wyjątek od blokady adresów prywatnych |
| `XELTO_OLLAMA_URL` | adres usługi Ollama, którą katalog silników może zarządzać (pobieranie i usuwanie modeli); w compose `http://ollama:11434`. Bez niej zarządzanie jest wyłączone |
| `OLLAMA_BASE_URL` | dostawca Ollama upstreamu (tłumaczenia, workflowy, agent); w compose `http://ollama:11434/v1` |

Serwer **nie wystartuje**, gdy brakuje którejś z wymaganych zmiennych, gdy
ustawiono `OMNIVOICE_TRUSTED_NETWORKS` lub `OMNIVOICE_TRUST_HOST_LOOPBACK`,
gdy ustawiono `OMNIVOICE_API_KEY` bez zgody na klucz master, oraz gdy
publiczny URL nie jest https albo nie ma go w `OMNIVOICE_ALLOWED_ORIGINS`.

Uwaga dla deweloperów: `backend/main.py` wczytuje plik `.env` znaleziony
w katalogach nadrzędnych (`dotenv.find_dotenv()` + `core/env_startup.py`,
bez nadpisywania już ustawionych zmiennych). Jeśli jest w nim
`OMNIVOICE_API_KEY`, tryb multiuser odmówi startu.

### Lokalny test (bez TLS)

Do próby na jednej maszynie służy nakładka `deploy/keycloak/docker-compose.local.yml`:
`http://studio.localhost` i `http://auth.localhost` (przeglądarki rozwiązują
`*.localhost` na tę maszynę), bez certyfikatów, z
`OMNIVOICE_MULTIUSER_INSECURE_HTTP=1`. **Nie do produkcji.**

```sh
cp deploy/keycloak/.env.local.example deploy/keycloak/.env.local   # uzupełnij
docker compose --env-file deploy/keycloak/.env.local \
  -f deploy/docker-compose.keycloak.yml \
  -f deploy/keycloak/docker-compose.local.yml up -d --build
```

Dwa konta naraz najłatwiej sprawdzić w dwóch profilach przeglądarki (albo
w oknie zwykłym i incognito): ciasteczko sesji jest per profil.

Nakładka wyłącza też cache motywów Keycloaka: zmiany w
`deploy/keycloak/themes/` widać po odświeżeniu strony, bez restartu.

### Wygląd: jeden motyw

Na serwerze multiuser wszystko ma domyślny ciemny motyw VoiceStudio
(paleta `default`, tryb `dark`):

- **Strony logowania Keycloaka** (logowanie, błędy, reset i zmiana hasła,
  wylogowanie) używają motywu `voicestudio` z
  `deploy/keycloak/themes/voicestudio/login/`. To `keycloak.v2` z jednym
  arkuszem CSS (`resources/css/voicestudio.css`), bez szablonów `.ftl`, więc
  aktualizacje Keycloaka go nie psują. Kolory są przepisane z bloku dark
  w `electron/src/renderer/src/styles/t3-theme.css`: zmiana tam wymaga zmiany
  tu. Font Inter i logo są w motywie, więc strona nie pobiera nic z zewnątrz.
- **Aplikacja**: nikt, także admin, nie zmieni motywu. Przełącznik
  słońce/księżyc, wybór trybu i palet w Ustawieniach → Wygląd oraz polecenie
  w palecie poleceń są ukryte, a `xelto/theme-lock.tsx` przywraca motyw, gdy
  coś go zmieni (np. przycisk „Resetuj”). Desktop i serwer bez multiuser
  zostają jak w upstreamie.

Realm importuje się tylko przy pierwszym starcie Keycloaka. Na serwerze
uruchomionym wcześniej:

1. Odtwórz kontener z wolumenem motywu: `docker compose … up -d keycloak`.
2. Ustaw motyw: konsola admina → realm `voicestudio` → Realm settings →
   Themes → Login theme = `voicestudio`, albo (pyta o hasło admina konsoli):

   ```sh
   docker exec -it voicestudio-keycloak /opt/keycloak/bin/kcadm.sh config credentials      --server http://localhost:8080 --realm master --user admin
   docker exec voicestudio-keycloak /opt/keycloak/bin/kcadm.sh update realms/voicestudio      -s loginTheme=voicestudio
   ```

## Jak to jest zbudowane

### Backend (`backend/xelto/`)

- **Logowanie (BFF)**: backend jest klientem OIDC (`bff.py`, `oidc.py`).
  Przeglądarka dostaje wyłącznie ciasteczko sesji HttpOnly, nigdy tokena
  Keycloaka. Endpointy `/api/auth/oidc/{login,callback,logout,me}` obsługuje
  sama brama, więc snapshot tras upstreamu się nie zmienia. Przepływ: code +
  PKCE S256, `state` i `nonce` w zaszyfrowanym ciasteczku transakcji (10 min),
  `next` tylko jako ścieżka w tej samej domenie.
- **Wylogowanie** (`POST /api/auth/oidc/logout`): usuwa sesję i zwraca adres
  `end_session_endpoint` Keycloaka z `id_token_hint`. Dzięki podpowiedzi
  Keycloak kończy swoją sesję od razu i wraca na `OMNIVOICE_PUBLIC_URL/`, bez
  pytania „Czy na pewno chcesz się wylogować?”. Sesje sprzed migracji `x0002`
  nie mają `id_token`, więc przy nich Keycloak zapyta ten jeden raz.
- **Sesje** (`sessions.py`, tabela `xelto_sessions`): w bazie tylko hash
  tokenu; refresh token i `id_token` (do wylogowania) zaszyfrowane Fernetem,
  `id_token` odświeżany razem z rolami. Bezczynność 2 h, maksimum 12 h.
  Co 5 min role są sprawdzane w Keycloaku: wyłączony użytkownik albo odebrana
  rola zaczynają obowiązywać najpóźniej po 5 minutach. Gdy Keycloak nie
  odpowiada, sesja działa dalej na ostatnich znanych rolach.
- **Workflowy użytkownika** (`user_data.py`, `workflow_store.py`, tabela
  `xelto_workflow_library`): `GET` / `PUT /api/xelto/workflows`, jedna
  biblioteka definicji na użytkownika. Obsługuje je sama brama, po
  uwierzytelnieniu, jak endpointy logowania. `PUT` niesie `base_revision`;
  zapis z nieaktualnej karty dostaje 409 z aktualną kopią, zamiast ją
  nadpisać. Limit 1 MB. Klucz master nie ma własnej biblioteki (403).
  Nagrania źródłowe i wyniki uruchomień zostają w IndexedDB przeglądarki:
  w innej przeglądarce workflow się otworzy, ale nagranie wejściowe trzeba
  wskazać ponownie.
- **Workflowy na serwerze i webhook** (fork G2, `backend/xelto/workflows/`,
  tabele `xelto_workflow_run` i `xelto_workflow_hook`, migracja `x0004`):
  zapisany workflow można uruchomić na serwerze (`POST
  /api/xelto/workflows/{id}/run`) albo z innej aplikacji przez webhook (`POST
  /api/xelto/hooks/{token}`). Wejście: `{"text": "..."}` (zastępuje teksty
  kroku Start, fragmenty oddzielone linią `---`) albo formularz multipart
  z plikami `audio` (workflow z krokiem Audio). Odpowiedź 202 z `run_id`
  (webhook: także `status_url`); stan i wyniki: `GET /api/xelto/runs/{run}`
  albo `GET /api/xelto/hooks/{token}/runs/{run}`, audio wyniku pod
  `…/items/{n}/audio`. Pozostałe: `GET …/workflows/{id}/runs` (ostatnie 20),
  `POST /api/xelto/runs/{run}/cancel`, `GET`/`POST`/`DELETE
  …/workflows/{id}/hook` (stan / nowy token, stary przestaje działać /
  wyłączenie).
  - Walidacja to port `compileWorkflow` z edytora (`compile.py`); parytet
    pilnują wspólne przypadki `tests/xelto_fork/fixtures/workflow_compile.json`
    (pytest i vitest). Nazwy języków kroku „Tłumacz” mapuje
    `languages.json`, generowany z tabel edytora (test wykrywa rozjazd).
  - Kroki wywołują te same trasy co edytor (`/generate`,
    `/tools/normalize-speech`, `/transcribe`, `/convert`, `/dub/translate`)
    w procesie, przez `dispatch_as(identity)` bramy: ta sama polityka tras,
    kontrola własności i przypisanie plików co przy żądaniu użytkownika. Nic
    nie woła serwisów upstreamu bezpośrednio.
  - Własna kolejka (jedno zadanie naraz), nie `task_manager`, żeby długi
    workflow nie blokował dubbingu. GPU dzielą i tak trasy (pula GPU); 503
    „zajęte” jest ponawiane. Po restarcie niedokończone runy są oznaczane jako
    `failed`.
  - Webhook: w bazie tylko SHA-256 tokenu; run działa jako właściciel, zawsze
    z rolą zwykłego użytkownika (także gdy token utworzył admin). Zły albo
    odwołany token i cudzy run dają 404. Limity: 10 żądań na minutę na token,
    5 oczekujących runów na użytkownika (429), body 1 MiB (JSON) / 50 MiB
    (audio). Klucz master nie uruchamia workflowów (403). Uwaga: wyłączenie
    konta w Keycloaku nie wyłącza jego webhooków. Trzeba je odwołać
    (`DELETE …/hook`) albo usunąć workflow.
  - Wyniki: pliki w `workflow_runs/<run>/` obok `xelto.db`; trzymane jest 50
    ostatnich runów na workflow, starsze są usuwane razem z plikami.
  - Kroki MCP i Agent: patrz niżej (G2.3).
- **Wywołania wychodzące workflowów** (fork G2.2, `workflows/outbound.py`,
  `secrets.py`, migracja `x0005`): krok „Narzędzie HTTP”, `callback_url`
  i audio z URL idą przez jedną bramkę.
  - Domyślnie nic nie wychodzi: host musi być na
    `OMNIVOICE_WORKFLOW_OUTBOUND_HOSTS` (publiczne) albo
    `OMNIVOICE_WORKFLOW_OUTBOUND_PRIVATE_HOSTS` (wyjątki w sieci wewnętrznej).
    Tylko http(s), bez danych logowania w URL-u, bez przekierowań (3xx to
    błąd), 30 s, odpowiedź do 1 MiB (audio do 50 MiB).
  - Hosty publiczne idą przez `PublicDownloadTransport` upstreamu: każde
    żądanie jest przypięte do sprawdzonego publicznego adresu z zachowaniem
    TLS, więc nazwa z listy, która rozwiązuje się (albo zostanie przepięta)
    na adres prywatny, jest odrzucana. Hosty z listy prywatnej łączą się
    zwykłym klientem: admin ręczy za tę nazwę, także za jej DNS. Uwaga:
    `OMNIVOICE_ALLOW_PRIVATE_URL_IMPORTS=1` (upstream) wyłącza blokadę adresów
    prywatnych także tutaj.
  - Krok HTTP (`step.http`: metoda, URL, nagłówki, body, `extract`) dostaje
    tekst i oddaje tekst: odpowiedź albo wartość spod ścieżki JSON
    (`data.items[0].text`). Zmienne: `{{input}}` (w URL-u kodowane
    procentowo), `{{input_json}}` (literał JSON), `{{item.name}}`,
    `{{secret.NAME}}`. Edytor w przeglądarce kroku nie wykonuje
    (`unsupported`); jest tylko w palecie trybu multiuser.
  - Sekrety: `GET /api/xelto/secrets` (tylko nazwy), `PUT`/`DELETE
    /api/xelto/secrets/{NAME}`; wartości zaszyfrowane Fernetem z kluczem
    z `OMNIVOICE_MULTIUSER_SECRET` (zmiana tego sekretu unieważnia zapisane
    wartości), odszyfrowywane tylko na czas runu. Maks. 50 na użytkownika,
    4 KiB każda.
  - Błędy mają tylko kod (`workflowRun.outbound_*`); URL może nieść sekret,
    więc nie trafia do runu ani do logu.
  - `callback_url` (pole JSON albo formularza przy `/run` i webhooku):
    sprawdzany przy przyjęciu (422), po zakończeniu runu dostaje `POST`
    z widokiem runu; audio wyniku jest pod `{status_url}/items/{n}/audio`.
    Przy webhooku nagłówek `X-Xelto-Signature: sha256=<HMAC-SHA256 treści>`
    z kluczem `signing_secret` zwracanym raz przy tworzeniu adresu (klucz
    wyliczany z sekretu wdrożenia i tokenu, nigdzie nie zapisany). Do 3
    ponowień (1, 5, 25 s); wynik w polu `callback` runu (`sent`/`failed`).
  - Audio z URL: `audio_url` albo `audio_urls` (maks. 50) dla workflowu
    z krokiem Audio; host sprawdzany przy przyjęciu, plik pobierany na
    początku danego elementu.
  - `GET /api/xelto/outbound` mówi, czy połączenia są włączone (admin widzi
    też listy hostów) i czy umiejętność Agenta jest gotowa (`agent`).
- **Krok „Narzędzie MCP” i Agent** (fork G2.3, `workflows/mcp_client.py`,
  `mcp_store.py`, `agent.py`, migracja `x0006`):
  - Serwery MCP ma każdy użytkownik u siebie: `GET /api/xelto/mcp-servers`,
    `PUT`/`DELETE …/mcp-servers/{id}` (`{name, url, headers}`; URL musi
    przejść bramkę, inaczej 422), `GET …/mcp-servers/{id}/tools` (lista
    narzędzi na żywo). Wartości nagłówków mogą używać `{{secret.NAME}}`,
    wypełnianych dopiero przy połączeniu. Tylko transport streamable HTTP;
    serwerów stdio nie ma (to uruchamianie procesów na serwerze). Klient MCP
    (pakiet `mcp`) dostaje klienta HTTP z bramki: ta sama lista hostów,
    przypięcie adresów i brak przekierowań co w kroku HTTP. 30 s na
    wywołanie, wynik do 64 KiB.
  - Krok MCP (`step.mcp = {server, tool, arguments}`): `arguments` to
    szablon JSON (np. `{"text": {{input_json}}}`) wypełniany zmiennymi jak
    w kroku HTTP; tekst narzędzia przechodzi do następnego kroku.
  - Agent (istniejący rodzaj `agent`, w trybie multiuser już nie szkic):
    instrukcja z pola kroku, model z umiejętności LLM „Agent workflowu”
    (`workflow_agent`, rejestrowanej przez `xelto.install` tylko w trybie
    multiuser; włączanie i dostawca w Ustawienia → LLM Umiejętności).
    Narzędzia: wszystkie narzędzia wybranych serwerów MCP i żądania HTTP
    zdefiniowane w kroku (model podaje `input`); bez narzędzi to zwykłe
    „przetwórz tekst instrukcją”. Limity: `max_steps` tur (1–10, domyślnie
    6), 180 s na krok, wynik narzędzia do 16 KiB. Błąd narzędzia wraca do
    modelu jako kod, żeby mógł zareagować. W runie zostaje tylko liczba tur
    (`agent_steps`), nigdy treść rozmowy ani argumenty.
  - Edytor w przeglądarce obu kroków nie wykonuje (`unsupported`); na
    desktopie Agent zostaje szkicem jak w upstreamie.
- **Kroki Dubbing, Audiobook, Miks z tłem i Eksport** (fork G4,
  `workflows/media.py`, `assets.py`, migracja `x0007`). Tylko serwer; edytor
  w przeglądarce ich nie wykonuje (`unsupported`), kafle w palecie są tylko
  w multiuser. Wartość między krokami to tekst, audio albo `book` (plik
  audiobooka, przyjmują go tylko Eksport i Koniec).
  - Dubbing (`step.dub = {language, voiceId?, preserveBackground?,
    provider?}`, audio → mowa): klip idzie do kolejki Batch
    (`/batch/enqueue`: ASR, tłumaczenie, głos, miks), krok odpytuje
    `/batch/jobs/{id}` co 2 s, pobiera ścieżkę i usuwa zadanie; anulowanie
    runu anuluje zadanie. `preserveBackground` domyślnie wyłączone, bo Batch
    podkłada pod dubbing cały oryginał (z mową), a nie samo tło; podkład
    dokłada krok Miks. Batch dostał przy tym poprawkę (`xelto/batch_audio.py`,
    haki w `batch.py`): plik bez strumienia wideo kończy się plikiem
    `output_{lang}.wav` zamiast błędu ffmpeg na `-map 0:v`.
  - Audiobook (`step.book = {format: mp3|m4b, language?, voiceId?}`, tekst →
    `book`): `POST /audiobook` (SSE do zdarzenia `done`), potem
    `GET /audio/{output}`. Błąd albo niepuste `failed_chapters` kończy klip
    błędem. Workflow z audiobookiem przyjmuje klipy do 2 000 000 znaków
    zamiast 20 000.
  - Wejście z dokumentów: `/run` i webhook (multipart) przyjmują pola
    `document` (TXT, MD, EPUB, PDF, do 50 plików, łącznie 50 MB) dla workflowu
    startującego od tekstu, zamiast `text`. Każdy plik to klip, którego tekst
    daje `/audiobook/import` (rozdziały z EPUB/PDF). Błędne wejście → 422
    `invalid_document`.
  - Miks z tłem (`step.mix = {assetId, name, gainDb, loop}`, audio → audio):
    podkład z magazynu użytkownika, ffmpeg z `bed_mix_filter` upstreamu;
    długość = mowa, podkład zapętlony albo dopełniony ciszą, poziom
    `gainDb` (−40…0 dB, domyślnie −18). Podkłady: `GET/POST
    /api/xelto/workflow-assets` (multipart `file`, audio sprawdzone przez
    ffmpeg, do 50 MB, 20 plików i 500 MB na użytkownika),
    `DELETE …/workflow-assets/{id}`. Brak podkładu przy starcie → 422
    `invalid_mix`.
  - Eksport (`step.export = {name?}`, dowolna wartość, przechodzi dalej bez
    zmian): wpis na liście Eksportów w Projektach (`/export/record`,
    `destination_path` = `workflow://<plik>`) i kopia w
    `workflow_exports/` obok `xelto.db`. `GET /api/xelto/exports/{id}` ją
    pobiera (tylko właściciel). Limit 500 plików albo 5 GB na użytkownika:
    najstarsze kopie i ich wiersze w Eksportach znikają.
  - Wyniki runu mają rozszerzenie z zawartości (`01.wav`, `01.m4b`…)
    i odpowiedni typ MIME.
- **Wyniki kroków i uruchomienie częściowe** (fork G6.1, `workflows/values.py`,
  migracja `x0009`: kolumny `document`, `mode`, `target`):
  - Wynik każdego kroku (i wejście) jest plikiem w
    `workflow_runs/<run>/steps/` i wpisem `items[n].steps[<id kroku>]` (stan,
    czas, błąd, do 2000 znaków tekstu). Widzi je tylko właściciel, w `GET
    /api/xelto/runs/{id}`; plik daje `GET
    …/runs/{id}/items/{n}/steps/{krok}`. Listy, webhook i callback ich nie
    zawierają.
  - Klucz wyniku to skrót z ustawień kroku, wejścia, aktywnego silnika
    i wersji głosu. `POST …/workflows/{id}/run` przyjmuje `mode`: `all`
    (domyślnie: wszystko od nowa), `changed` (niezmienione kroki
    z wcześniejszych uruchomień), `step` i `from` (z polem `step`: jeden krok
    albo ten krok i wszystkie po nim). HTTP, MCP, Agent i Eksport wykonują się
    przy każdym `changed`. `base_run` bierze wejście z wcześniejszego
    uruchomienia; gdy już go nie ma, 409 `base_run`.
  - `step` wymaga poprawnej tylko drogi od wejścia do kroku i idzie osobną
    kolejką, więc nie czeka za cudzym długim uruchomieniem.
  - Retencja wyników pośrednich: 5 ostatnich uruchomień na workflow i 2 GB na
    użytkownika. Uruchomień jednego kroku zostaje 10 na workflow.
- **Równoległe gałęzie** (fork G6.3): krok może mieć kilka wyjść. Gałęzie mogą
  się spotkać tylko w „End” (inaczej 422 `join`); gałęzie Warunku jak dotąd.
  Klip z kilkoma wynikami ma `outputs` (`step`, `title`, `kind`, tekst albo
  adres `…/items/{n}/outputs/{k}`), a `output` i `…/items/{n}/audio` to
  pierwszy z nich.
- **Kroki LLM, Izolator i Efekt dźwiękowy** (fork G6.4, `workflows/llm_step.py`,
  `sound.py`): LLM używa umiejętności „Agent workflowu” bez narzędzi i czyta do
  100 000 znaków; Izolator woła `/audio-isolation`, Efekt `/api/sfx/generate`.
  Tłumaczenie ma dostawcę `openai` (LLM, umiejętność „Tłumaczenie dubbingu”).
  `GET /api/xelto/step-readiness` mówi, czego serwer nie ma, a uruchomienie
  z takim krokiem dostaje 422 `unready_…`, zanim trafi do kolejki.
- **Historia uruchomień** (fork G5.3, migracja `x0008`): run zapisuje źródło
  (`trigger`: `editor` dla strony z ciasteczkiem, `api` dla tokena bearer,
  `webhook`) i nazwę workflowu z chwili startu (`workflow_name`). Każdy klip
  ma `started`/`finished` i `trace`: lista kroków z `started`, `ms` i stanem
  (`done`, `failed`, `cancelled`), zapisana w JSON klipu. Trasy:
  `GET /api/xelto/runs?status=&workflow=&before=&limit=` (wszystkie runy
  użytkownika, najnowsze pierwsze, do 100 na stronę, `next` to kursor
  `created_at`), `DELETE /api/xelto/runs/{id}` (zakończony run i jego pliki;
  trwający → 409). Retencja bez zmian: 50 zakończonych runów na workflow.
  Runy z przycisku „Uruchom” w przeglądarce nie trafiają na serwer, więc nie
  ma ich w historii.
- **Bearer JWT** (`authn.py`): dla skryptów i API zgodnego z OpenAI. Token
  z Keycloaka (np. konto serwisowe `voicestudio-cli`, grant `client_credentials`),
  `aud` = `voicestudio`, role z `resource_access.voicestudio.roles`.
- **Brama** (`middleware.py`) siedzi tuż wewnątrz `CORSMiddleware`, dzięki
  czemu jej odmowy zachowują nagłówki CORS i marker `x-omnivoice-backend`
  (#1385). Dla każdego żądania:
  1. ustala tożsamość (JWT albo ciasteczko); poświadczenia upstreamu
     (klucz master, `ov_session`, PIN, `?api_key=`) są ignorowane;
  2. stosuje politykę trasy, a dla ciasteczek także CSRF (nagłówek
     `x-voicestudio-csrf` + Origin) i sprawdzenie Origin dla WebSocketów;
  3. dołącza upstreamowi gotowy principal i **syntetyczny adres klienta**:
     user to `192.0.2.10` z syntetycznej sieci zaufanej
     (`OMNIVOICE_TRUSTED_NETWORKS` ustawia sam `install()`), czyli uprawnienia
     konsumenta jak klient LAN; admin to `192.0.2.20` z principalem
     `ADMIN_SESSION`. Reverse proxy ani wywołanie z loopbacka nie dostaną więc
     uprawnień „lokalnej maszyny”;
  4. sprawdza właściciela tego, co wskazuje ścieżka (job dubbingu, zadanie,
     job batch, paczka, profil, plik) oraz id, które kilka tras bierze z ciała
     JSON (`policy.BODY_OWNERS`), i odpowiada 404, gdy nie należy do
     wołającego (P3, P4);
  5. uruchamia żądanie w kontekście tożsamości (`ContextVar`).
- **Polityka tras** (`policy.py`) obejmuje wszystkie 360 tras. Klasy:

  | Klasa | Przykłady |
  |---|---|
  | PUBLIC | `/health`, `/startup/progress`, SPA, `/demo_audio` |
  | USER | profile, generowanie, historia, dubbing, projekty, batch, `/v1/*`, `/ws/*` |
  | USER-odczyt / ADMIN-zapis | `/pronunciation`, recepty licencji modeli |
  | ADMIN | silniki i modele (zapis), `/setup` (zapis), `/system`, `/api/settings`, `/media-tools`, `/calls`, MCP |
  | DISABLED | udostępnianie LAN/Tailscale, cloud sync, `/system/set-env`, trasy tylko desktopowe |

  Klasa to górna granica: bramki upstreamu działają dalej i mogą odmówić więcej.
  Wyjątek od v0.5.8: routery treści (`profiles`, `projects`, `glossary`, `batch`,
  `audiobook`, `dub_*`, `sfx`…) mają bramkę `require_consumer_reads_admin_writes`
  (konsument czyta i generuje, zapisy tylko admin). Upstream ma jedną wspólną
  instalację, a u nas każdy user ma własne dane, więc `install()` podmienia tę
  bramkę (`app.dependency_overrides`): na trasach klasy USER user przechodzi jako
  konsument, na pozostałych działa oryginał upstreamu. Zapis głosu z galerii
  jako profil (`/gallery/voices/*/to-profile`, `save-as-profile`) jest od v0.5.8
  ADMIN, jak w upstreamie; `/api/sfx/*` to USER.
  Wyjątek od v0.6.0 (#4124): część tras treści dostała zwykłe `require_admin`
  (usuwanie i gwiazdka historii, usuwanie historii dubbingu, import SRT, fork,
  stemy i porządkowanie segmentów dubbingu, `archetypes/*/use`, narzędzia
  `direction`, `rate-fit`, `normalize-speech`, `video-context`). Te, które
  zostają USER, są wymienione w `policy.USER_OVER_UPSTREAM_ADMIN`; tylko dla
  nich podmieniony `require_admin` przepuszcza usera jako konsumenta, każda
  inna trasa z `require_admin` działa jak w upstreamie. `community/items/*/use`
  (pobiera klip na serwer) jest ADMIN. Upstreamowe `require_admin_diagnostics`
  (logi, ostatnie błędy) nie widzi principala z bramki, więc `install()`
  wpuszcza na nie zalogowanego admina. Instalacja silników z UI
  (`/engines/sidecar/*/install`, `/engines/audiocpp/runtime/install`, a od
  v0.6.1 także `/engines/translation/*` z pakietami Argos: instalacja
  i usuwanie) jest ADMIN: upstreamowe `require_desktop` (tylko loopback)
  przepuszcza na tych trasach zalogowanego admina, a trasy statusu zwracają mu
  `install_allowed: true` (`xelto/engine_install.py`, fork D3). Każda inna trasa
  z `require_desktop` działa jak w upstreamie, a dubbing SoniTranslate zostaje
  DISABLED. Instalacja ustawia środowisko silnika sama, bez restartu kontenera.
  Nawigacja HTML, która nie trafia w żadną trasę (start serwera, zanim upstream
  podepnie SPA), dostaje stronę „VoiceStudio uruchamia się” (503, sama się
  odświeża) zamiast 401 w JSON, a odmowa z powodu wygasłej sesji czyści
  ciasteczko (`xelto/navigation.py`, fork F1). Nowe w v0.6.0: `/audio-peaks/*` USER
  (z kontrolą właściciela pliku), `/api/auth/whoami` USER, `/demo/dubbing/*`
  ADMIN, API zgodne z ElevenLabs (`/elevenlabs/*`) ADMIN do czasu przeglądu.
- **Strażnicy merge'y**:
  - `test_policy_completeness.py`: każda nowa trasa upstreamu musi zostać sklasyfikowana;
  - `test_policy_vs_upstream_gates.py`: czyta z AST bramki upstreamu
    (`require_admin`, `require_desktop`…) i pada, gdy polityka byłaby
    luźniejsza niż upstream, poza przejrzaną listą odczytów dla userów i
    `USER_OVER_UPSTREAM_ADMIN`.
- **Tożsamość** (`identity.py`): `ContextVar`. `None` oznacza brak
  tożsamości (fail-closed), `SYSTEM` to start aplikacji i migracje.
  `asyncio.to_thread` przenosi ją sam; resztę załatwia `propagation.py` (P2).
- **Osobna baza forka** (`store.py`): wszystkie tabele `xelto_*` (konta,
  sesje, własność wierszy, metadane, historia migracji) są w pliku `xelto.db`
  obok `omnivoice.db` (albo w `OMNIVOICE_MULTIUSER_DB`). W `omnivoice.db` nie
  ma żadnej tabeli forka, więc wyłączenie trybu albo porzucenie forka zostawia
  ją dokładnie taką, jaką zrobił upstream. Połączenia, które potrzebują obu
  (widoki, bootstrap, CLI), dołączają `xelto.db` przez `ATTACH … AS xelto`.
  Transakcja obejmująca oba pliki w trybie WAL nie jest atomowa między nimi:
  po awarii w pół zapisu wiersz może zostać bez właściciela (czyli
  niewidoczny, fail-closed) albo wpis własności bez wiersza (bez skutków).
- **Migracje forka** (`migrations/`, tabela wersji `xelto_alembic_version`):
  osobny łańcuch na `xelto.db`, więc nie tworzy drugiego heada w łańcuchu
  upstreamu. Uruchamia je opakowanie `core.db.init_db`. Przy starcie tabele
  forka, które wcześniejsze wersje założyły w `omnivoice.db`, są przenoszone
  do `xelto.db` i usuwane z `omnivoice.db` (jedna transakcja, jednorazowo).

### Izolacja danych (P2)

- **Tabele per user** (`db_views.USER_TABLES`): `voice_profiles`,
  `generation_history`, `dub_history`, `studio_projects`, `export_history`,
  `glossary_terms`, `jobs`. Pozostałe są wspólne (`db_scope.GLOBAL_TABLES`:
  ustawienia, wymowa, galeria, telefonia, zdalne workery, cloud sync,
  `job_events`, dostępne tylko przez swój job).
- **Własność** w tabeli `xelto_row_owner(tbl, row_id, owner)` w `xelto.db`;
  tabele upstreamu są nietknięte. Głosy demo (`is_demo=1`) nie mają właściciela: widzą je
  wszyscy, nikt nie może ich zmienić (brama odpowiada 403).
- **Hak w `core/db.py` `get_db`** (`db_scope.py`): połączenie otwarte dla usera
  to `XeltoConnection`, w którym każda tabela per user jest do odczytu
  przesłonięta widokiem TEMP filtrowanym po właścicielu. Każdy zapis
  (`INSERT`, `REPLACE`, `UPDATE`, `DELETE`) kursor kieruje na `main.<tabela>`
  (`db_scope.rewrite`), gdzie pilnują go triggery na tabeli bazowej:
  - nowy wiersz dostaje właściciela;
  - cudzy wiersz jest przy `UPDATE`/`DELETE` pomijany (`RAISE(IGNORE)`),
    czyli zachowuje się jak niewidoczny;
  - zapis do wiersza wspólnego (demo) albo przejęcie cudzego id przez
    `INSERT OR REPLACE` jest odrzucane.

  `cursor.rowcount` liczy tylko wiersze wołającego. `executescript` (DDL
  z `ensure_schema`) idzie osobnym połączeniem systemowym.
- **Zgodność z SQLite.** Triggery nie mają `INSTEAD OF` ani celu zapisu
  z nazwą schematu: SQLite przed 3.51 (obraz Dockera ma 3.50.3) odrzuca oba
  („qualified table names are not allowed … within triggers”). Do wersji z
  2026-10-28 rozdzielenie danych nie działało przez to w ogóle w Dockerze, bo
  testy szły tylko na Windows z SQLite 3.53. Pilnuje tego test DDL w
  `test_db_scope.py`, a pełne testy forka na SQLite z obrazu uruchamia
  `sh scripts/xelto/test_in_image.sh` (po zmianach w `backend/xelto/` i po
  merge'ach upstreamu ruszających bazę).
- **Fail-closed**: połączenie bez tożsamości widzi puste tabele per user,
  a zapis do nich się nie udaje. `SYSTEM` (lifespan, `init_db`, CLI) dostaje
  zwykłe połączenie i widzi wszystko.
- **Admin też widzi tylko swoje dane.** Operacje między userami robi CLI.
  Klucz master (`ALLOW_MASTER_KEY`) działa jako osobny pseudo-user `__master_key__`.
- **Tożsamość w pracy w tle** (`propagation.py`, `hooks.py`):
  `ThreadPoolExecutor.submit`, `threading.Thread.start` i `JobQueue.submit`
  przenoszą kontekst zgłaszającego. `TaskManager` zapamiętuje go w
  `add_task` i wchodzi w niego w `worker` (hak w `core/tasks.py`).
- **Cache jobów dubbingu**: `dub_pipeline.get_job` sprawdza właściciela przed
  odczytem `_dub_jobs` (hak). Właściciel nowych jobów pochodzi z opakowanych
  `put_job`/`put_and_save_job`, a zapisanych z `xelto_row_owner`.
- **Bootstrap**: przy pierwszym logowaniu `OMNIVOICE_MULTIUSER_BOOTSTRAP_OWNER`
  dostaje wszystkie wiersze bez właściciela (raz na bazę, znacznik w `xelto_meta`).
- **CLI** (z `backend/`, najlepiej przy zatrzymanym serwerze):

  ```sh
  python -m xelto.cli assign-unowned --to <user>   # przypisz dane bez właściciela
  python -m xelto.cli purge-user <user>            # usuń wiersze usera (pliki zostają)
  python -m xelto.cli --db /ścieżka/omnivoice.db ...  # xelto.db obok niej
  ```

  `<user>` to username albo `sub` kogoś, kto choć raz się zalogował.
- **Strażnicy merge'y**:
  - `test_table_classification.py`: każde `CREATE TABLE` upstreamu musi być w USER_TABLES albo GLOBAL_TABLES;
  - `test_sql_lint.py`: nowe `RETURNING`, UPSERT, `lastrowid`, `CREATE VIRTUAL TABLE` na tabelach per user
    albo `executescript` gdziekolwiek wymagają przeglądu i wpisu na allowlistę.

### Pliki, pamięć i zdarzenia (P3)

Bez nowych haków w upstreamie: wszystko robi brama i podmiana atrybutów modułów.

- **Kontrola właściciela po parametrach ścieżki** (`resolvers.py`,
  `policy.PATH_OWNERS`). Każda trasa USER z parametrem ma przypisany sposób
  sprawdzenia, a test kompletności pada przy nowej trasie upstreamu:
  - `db-view`: handler czyta przez widoki z P2 (profile, historia, projekty…);
  - `dub`: właściciel joba dubbingu. Obejmuje też `DELETE /dub/history/{id}`,
    który upstream wykonuje (razem z usunięciem katalogu joba) nawet wtedy,
    gdy wiersz jest niewidoczny;
  - `task`: `/tasks/stream|cancel/{id}` — tożsamość zapamiętana w
    `task_manager` albo właściciel wiersza `jobs`;
  - `job`: `/audiobook/resume/{id}`;
  - `batch`, `bundle`, `file` (niżej);
  - `shared`: katalogi wspólne (galeria, archetypy, community, modele).

  Odmowa to zawsze 404, żeby nie zdradzać, że zasób istnieje.
- **Pliki** (`file_guard.py`) — dotyczy `/audio/*`, `/voice_audio/*`,
  `/audio/{id}.mp3|.ogg|.opus|/quality` i `/preview/{plik}`. Trasy kodowania
  (`.mp3|.ogg|.opus`) dla 8-znakowego id hex sprawdzają właściciela `<id>.wav`,
  a dla każdej innej nazwy (np. `audiobook_<job>.mp3`) samego pliku.
  Plik jest serwowany, gdy:
  1. leży we wspólnym poddrzewie `/audio` (`voice_gallery/`,
     `archetype_previews/`, `marketplace/`);
  2. należy do wołającego według rejestru `xelto_file_owner`:
     - wpisy powstają z odpowiedzi tras (`resources.ResponseTap`): nagłówki
       `X-Audio-Path` / `X-Audio-Id` oraz adresy `/audio|voice_audio|preview/…`
       i pole `"output"` w JSON i SSE;
     - rejestrowane są tylko istniejące pliki, pierwszy właściciel wygrywa;
  3. baza wiąże go z wołającym:
     - `generation_history.audio_path`;
     - job longform (`audiobook_<id>…`, `story_<id>…`);
     - plik głosu (ścieżka w profilu albo nazwa zaczynająca się od id profilu).
       Głosy demo są wspólne.

  Cudzy plik to 404. O pliku, którego nic nie wyjaśnia, decyduje
  `OMNIVOICE_MULTIUSER_FILES`. Log `xelto file guard (lenient): serving unowned …`
  pokazuje, czego jeszcze brakuje przed P4.
- **Joby batch** (trzymane tylko w pamięci upstreamu):
  - `batch._jobs` zastępuje `resources.BatchJobs`, który zapamiętuje twórcę każdego joba;
  - opakowane `_run_batch_pipeline` wykonuje job jako jego twórca, a job bez właściciela kończy się błędem.

  To naprawia błąd z P2: worker startuje przy pierwszym enqueue i bez tego
  wykonywał każdy job jako tamten pierwszy user.
- **Paczki projektów** (`outputs/project_handoff/<uuid>`): opakowane
  `project_bundles._directory` zapisuje `bundle/<uuid>` dla wołającego, gdy
  katalog jeszcze nie istnieje (eksport i import zawsze tworzą nowy).
- **Listy spoza bazy** brama przycina do elementów wołającego:
  - `GET /batch/jobs`;
  - `GET /project-bundles`;
  - `GET /audiobook/jobs` (skan dysku).

  Nieoczekiwany kształt odpowiedzi daje pustą listę (fail-closed).
- **Zdarzenia** (`events.py`): kolejka każdego słuchacza `/ws/events` staje się `ScopedQueue`.
  - Zdarzenia o danych usera (`profiles`, `generation_history`, `dub_history`,
    `export_history`, `projects`, `glossary`) trafiają tylko do słuchaczy
    zalogowanych jako emitujący. Tożsamość emitującego jest dostępna, bo
    `emit` planuje rozgłoszenie z kopią jego kontekstu.
  - Zdarzenie o danych usera wyemitowane bez usera (SYSTEM) nie trafia do nikogo.
  - Pozostałe (`model_status`, `system_error`) trafiają do wszystkich.
- Patche routerów zakłada opakowany `init_db` (faza B startu). Przy odroczonym
  starcie routery importują się dopiero po `install()`.
- `purge-user` usuwa też wpisy usera z `xelto_file_owner`. Pliki zostają na dysku.

### Utwardzenie (P4)

Bez nowych haków w upstreamie: brama, patche atrybutów modułów i triggery widoków.

- **`strict` domyślnie.** Plik, którego nie wiąże z wołającym ani baza, ani
  rejestr, daje 404. `lenient` zostaje jako przełącznik awaryjny do diagnozy.
- **Brak tożsamości.** Zapis do tabeli usera bez tożsamości kończy się
  błędem `xelto: no identity for a write to a per-user table` (trigger
  `BEFORE INSERT`). Wcześniej też się nie udawał, ale z nieczytelnym
  `NOT NULL constraint failed`. Brama zamienia go na 500 z logiem.
  Każde połączenie bez tożsamości jest logowane (WARN), a
  `OMNIVOICE_MULTIUSER_AUDIT=1` dodaje stos wywołań. Budowanie aplikacji przy
  imporcie `main` (`_phase_a_build`, odczyt ustawień) działa w zakresie
  SYSTEM, więc zwykły start nie loguje niczego.
- **Id w ciele żądania** (`policy.BODY_OWNERS`): `POST /dub/ingest-url`
  i `/dub/translate` przyjmują `job_id` od klienta. Brama czyta JSON (do
  1 MB), a cudze id daje 404. Nowe id, którego nikt nie ma (brak
  właściciela i katalogu), przechodzi. Naprawia to wyciek z P3: bob mógł
  podać `job_id` alice, a upstream przy nieudanym pobraniu usuwał cały
  katalog jej dubbingu. Pozostałe pola `*_id` tras USER są czytane przez
  widoki (`policy.BODY_IDS_VIA_VIEWS`). Strażnik w `test_real_app.py`
  czyta schemat OpenAPI i pada na każdym nowym polu `*_id`.
- **Profile** (resolver `profile`): `/profiles/{id}*`, `/personas/export/{id}`,
  `/marketplace/export/{id}`. Upstream czyta i zapisuje pliki nazwane id
  profilu (portret, audio referencyjne) także wtedy, gdy wiersz jest
  niewidoczny. Cudzy profil, albo pliki po nim bez wiersza, dają 404.
- **Rejestr plików odporny na echo.** Baza decyduje przed rejestrem,
  a `ResponseTap` rejestruje tylko pliki zapisane w trakcie żądania (mtime) i
  nigdy pliki głosów. Wcześniej bob mógł zapisać ścieżkę pliku alice w stanie
  swojego projektu, odczytać projekt i zostać właścicielem jej pliku.
- **Pliki wskazane przez klienta**:
  - eksport paczki projektu (`project_bundles._asset`): obcy plik jest
    pomijany jak brakujący (pole dokumentu) albo eksport kończy się 400
    (zasoby `handoff`);
  - `emo_audio` w `/ws/tts` (`tts_stream.resolve_emotion_clip`) przyjmuje
    tylko pliki wołającego.

  Oba sprawdza `file_guard.path_allowed`.
- **Preferencje dyktowania** (`/dictation/prefs`) są w globalnym `prefs.json`,
  więc zapis jest dla admina, a odczyt dla wszystkich.
- **Powiadomienia systemowe** (`/system/notifications`: brak tokenu HF, brak
  ffmpeg, mało miejsca, GPU, crash poprzedniej sesji) dotyczą serwera, więc
  widzi je tylko admin. Zwykły user dostaje pustą listę (filtr w bramie).
- **Kreator pierwszego uruchomienia** (`xelto/setup.tsx`, hak w
  `components/setup-gate.tsx`): o tym, czy konfiguracja jest skończona,
  decyduje serwer (`/setup/status` → `models_ready` i odpowiedź na pytanie
  o analitykę), nie localStorage przeglądarki. Admin przechodzi kreator raz,
  a user go nie widzi. Dopóki serwer nie jest gotowy, user widzi ekran
  czekania sprawdzany co 30 s. Gdy serwer nie odpowiada, user jest
  wpuszczany, a admin wraca do zachowania upstreamu.
- **Przeglądarka.** Przy zmianie usera, poza `localStorage`, czyszczone są
  też `sessionStorage` i bazy IndexedDB. Upstream trzyma w
  `voicestudio.workflow-runs` przebiegi workflow razem z audio.
- **Ryzyka przyjęte świadomie**:
  - `/dub/upload` z `job_id` istniejącego joba daje 409, więc zdradza, że
    takie id istnieje. Id to 8 znaków hex, a odpowiedź nie daje dostępu;
  - `sweep_retired_voice_files` sprawdza „czy plik jest jeszcze używany”
    tylko w profilach wołającego. Pliki głosów mają prefiks id profilu, więc
    wspólny plik praktycznie nie występuje;
  - okładki audiobooków (`outputs/audiobook_covers/<12 hex>`) nie są
    serwowane przez `/audio`. Ich ścieżkę zna tylko autor, a nazwa jest losowa;
  - joby batch i ich właściciele są tylko w pamięci, tak jak w upstreamie,
    więc restart serwera je kończy.

### Frontend (`electron/src/renderer/src/xelto/`, tylko build web)

- `oidc-gate.tsx`: pyta `/api/auth/oidc/me`. 404 (brak trybu multiuser)
  oznacza zachowanie jak upstream. Bez sesji przekierowuje do logowania
  (z powrotem na tę samą stronę). Po 401 (sesja wygasła) loguje ponownie.
  Przy zmianie użytkownika w tej samej przeglądarce, zanim wyrenderuje
  aplikację, czyści `localStorage` poprzedniego (klucze `xelto_*` zostają),
  `sessionStorage` i bazy IndexedDB.
- `theme-lock.tsx`: jeden motyw w trybie multiuser (domyślny ciemny), patrz
  *Wygląd: jeden motyw*.
- `user-menu.tsx`: nazwa, odznaka admina, „Wyloguj” (kończy też sesję w Keycloaku).
- `workflow-sync.tsx`: `XeltoWorkflowsGate` przed otwarciem edytora workflowów
  wczytuje kopię użytkownika z serwera do `localStorage` (edytor upstreamu
  czyta ją bez zmian), a `useXeltoWorkflowSync` odsyła zmiany 800 ms po
  ostatniej edycji oraz od razu przy zamknięciu karty (`keepalive`, do
  64 KB). Pusta biblioteka na serwerze dostaje jednorazowo lokalną. Gdy
  serwer nie odpowiada, edycja idzie lokalnie z komunikatem. Udostępnia też
  otwarty workflow i `flush()` panelowi uruchomień.
- `workflow-canvas-run.tsx`, `workflow-canvas-model.ts`, `workflow-node-result.tsx`:
  „Uruchom”, stan i wyniki na canvasie (fork G6.2). Nakłada ostatnie uruchomienia
  jednego kroku na ostatnie pełne i porównuje zapisany workflow z obecnym.
- `workflow-ai-steps.tsx`, `workflow-templates.ts`: kroki G6.4 i szablony G6.5.
- `workflow-server-run.tsx`: „Webhook i integracje”: webhook, sekrety i serwery MCP.
- `workflow-http-step.tsx`: krok „Narzędzie HTTP” (pola w inspektorze,
  walidacja jak na serwerze, podsumowanie na kafelku, kafel w palecie tylko
  w multiuser, ostrzeżenie, gdy admin nie włączył połączeń).
- `workflow-tool-steps.tsx`: krok „Narzędzie MCP” (serwer, narzędzie
  z listy, szablon argumentów), pola Agenta (serwery MCP, narzędzia HTTP,
  limit kroków, ostrzeżenie o niegotowej umiejętności) i sekcja „Serwery MCP”
  w panelu „Webhook i integracje”. Flagę trybu serwera ustawia
  `XeltoWorkflowsGate`; bez niej Agent jest szkicem.
- `workflow-media-steps.tsx`: kroki Dubbing, Audiobook, Miks z tłem
  i Eksport (pola w inspektorze przez `XeltoToolStepFields`, walidacja jak na
  serwerze, podkłady do miksu z wgrywaniem i usuwaniem) oraz przycisk
  „Pobierz” zamiast „Pokaż w folderze” dla eksportów z workflowu
  w Projektach. Dokumenty przyjmuje okno wejścia na canvasie, dla workflowów
  tekstowych.
- `workflow-types.ts` (+ `backend/xelto/workflows/step_types.json`): co każdy
  krok przyjmuje i oddaje. `tests/xelto_fork/test_step_types.py` sprawdza
  tabelę z kompilatorem serwera, `workflow-types.test.ts` kopię w TS z tabelą.
- `workflow-connection-rules.tsx`: canvas nie tworzy połączenia, którego
  wartości następny krok nie przyjmie, i mówi dlaczego (toast z podpowiedzią,
  za jakim krokiem go podłączyć). Tooltip w palecie pokazuje „przyjmuje →
  oddaje”; `workflows-fork.css` układa paletę w 2 kolumny w niskim oknie.
- `workflow-step-map.tsx`, `workflow-history.tsx`,
  `workflow-header-actions.tsx`: przyciski „Mapa kroków” (tabela typów,
  legenda, przykłady łańcuchów) i „Historia” (tylko multiuser: lista runów
  z filtrami, szczegóły z osią kroków, odsłuch, pobranie, anulowanie,
  usuwanie, „Otwórz workflow”) w nagłówku strony Workflow.
- `debounced-storage.ts`: zapis biblioteki workflowów do `localStorage`
  z opóźnieniem 300 ms zamiast przy każdej zmianie (upstream zapisywał
  w każdej klatce przeciągania kroku, co powodowało lagi).
- `admin-visibility.ts`: zwykły user widzi w Ustawieniach tylko białą listę
  (Ogólne, Wygląd, Wymowa, Wsparcie); nowe strony upstreamu są domyślnie ukryte.
- `pro-hidden.ts`: VoiceStudio Pro (płatna wersja autora upstreamu) jest ukryte
  dla wszystkich, admina też: przycisk „Pro” w nagłówku (gwiazdka GitHub
  zostaje), sekcja Pro w Ustawienia → Wsparcie i polecenie `pro` w palecie.
  Trasa `/pro` zostaje (bez wejść do niej; to statyczna strona). Konto
  VoiceStudio Cloud nie wymaga ukrywania: build web nie ma mostka Electrona,
  więc menu konta i Ustawienia → Konto się nie pokazują.
- Tłumaczenia: `electron/src/renderer/src/i18n/xelto/*.json` (21 języków,
  przestrzeń nazw i18next `xelto`), wywoływane przez `xt('…')`, a nie `t('…')`,
  bo `locale:check` sprawdza każde `t('…')` w katalogu upstreamu. Parytet
  pilnuje `xelto/i18n.test.ts`.

### Testy

- `tests/xelto_fork/`: fałszywy Keycloak (`fake_idp.py`, prawdziwe tokeny
  RS256), przepływ logowania, brama, konfiguracja, strażnicy polityki,
  sonda na prawdziwej `main.app` w podprocesie (`real_app_probe.py`).
- P2: `test_db_scope.py` (scoping na prawdziwych ścieżkach upstreamu:
  rowcount, UPSERT, `ensure_schema`, fail-closed), `test_propagation.py`,
  `test_ownership.py`, strażnicy oraz macierz izolacji na prawdziwej
  `main.app` (`isolation_probe.py`): bob nie listuje, nie czyta, nie zmienia
  i nie usuwa danych alice w żadnej z 7 tabel.
- P3:
  - `test_file_guard.py`, `test_gate_files.py` (rejestr z odpowiedzi, lenient/strict);
  - `test_event_scope.py`, `test_router_owners.py` (worker batch, paczki, filtry list);
  - test kompletności `PATH_OWNERS`;
  - sonda `isolation_runtime_probe.py` na prawdziwej `main.app`: bob dostaje 404
    na pliki, zadania, joby batch, paczki i dubbing alice, jego listy są puste,
    a na `/ws/events` nie słyszy jej zdarzeń.
- P4:
  - `isolation_matrix_probe.py` (`test_isolation_matrix.py`): bob woła
    **każdą** trasę USER z parametrem (65 za resolverami, 15 za widokami)
    z id alice. Trasy za resolverami dają 404, żadna odpowiedź nie zawiera
    danych alice, a jej wiersze i pliki są potem identyczne. Do tego id
    w ciele, eksport paczek (zawartość zipa), echo ścieżek, `/dictation/prefs`,
    `/v1/audio/speech` z jej głosem, `emo_audio` i każdy rodzaj zdarzenia
    o danych usera;
  - `e2e_probe.py` (`test_e2e_strict.py`), tryb `strict` + audyt, fałszywe
    modele z testów upstreamu (silnik, ASR, demucs, licencje):
    generowanie, klonowanie, dubbing (upload → przygotowanie → transkrypcja
    → generowanie → pobranie), batch i audiobook. Alice dostaje swoje pliki,
    bob 404, a log nie zawiera żadnego wpisu o braku tożsamości ani pliku
    bez właściciela (kolektor ma test własny);
  - wycieki, które naprawia P4, sprawdzone na kodzie z P3: sonda macierzy
    pada tam na `ingest-url`, eksporcie paczek, echu ścieżek, preferencjach
    dyktowania i `emo_audio`.
- `electron/src/renderer/src/xelto/*.test.ts(x)`: stany bramki, zmiana
  użytkownika (`localStorage`, `sessionStorage`, IndexedDB), filtr admina,
  parytet tłumaczeń.
- Smoke test 2026-10-27 na prawdziwym Keycloaku 26.4 z importem realmu:
  logowanie z wymuszoną zmianą hasła, role, CSRF, wylogowanie, konto
  serwisowe `voicestudio-cli` (Bearer). Wszystko zgodnie z oczekiwaniami.
  Wniosek: użytkownicy w imporcie muszą mieć e-mail i imię/nazwisko, inaczej
  Keycloak 26 wymusza krok VERIFY_PROFILE.

## Spike: izolacja danych przez widoki TEMP (P0)

Prototyp: `backend/xelto/db_views.py`. Testy semantyki:
`tests/xelto_fork/test_db_view_spike.py` (na prawdziwym `_BASE_SCHEMA`).

| Założenie | Wynik |
|---|---|
| SELECT przez widok widzi tylko wiersze właściciela + demo | ✅ |
| INSERT przez widok odtwarza DEFAULT-y upstreamu i stempluje właściciela | ✅ |
| `INSERT OR REPLACE` na własnym wierszu | ✅ zastępuje |
| `INSERT OR REPLACE` na cudzym id | ✅ odrzucone (`IntegrityError`) |
| UPDATE/DELETE cudzego wiersza | ✅ przez widok: 0 zmian; przez `main.t`: odrzucone; wiersze demo tylko do odczytu |
| `cursor.rowcount` przez widok | ⚠ zawsze 0; `total_changes` zawyża (liczy też księgowanie własności). **Korekta: licznik wierszy z triggerów (`xelto_count()`)**, a nie delta `total_changes` |
| UPSERT na widoku | ✅ błąd zgodnie z oczekiwaniem; przepisanie na `main.t` działa i jest strzeżone |
| `RETURNING` na widoku | ⚠ **nie rzuca błędu**, ale zwraca wartości sprzed DEFAULT-ów (np. `language=None` zamiast `'Auto'`). Cicha rozbieżność: `job_events` zostaje tabelą bazową, a lint SQL z P2 musi wykrywać `RETURNING` na tabelach usera |
| `CREATE INDEX` / `ALTER TABLE` na połączeniu z widokami | ✅ błąd; na połączeniu SYSTEM przechodzi |
| Nowa kolumna upstreamu | ✅ `PRAGMA main.schema_version` się zmienia (klucz cache); po przebudowie triggery ją obejmują |

### Koszt per połączenie

`uv run python scripts/xelto/bench_db_views.py` (Windows 11, SQLite 3.53.1,
Python 3.11, 1000 połączeń, mediana):

| Wariant | Mediana |
|---|---|
| zwykłe połączenie jak `get_db` (WAL + FK) | 2,3–2,5 ms |
| widoki dla 7 tabel, DDL wykonywany instrukcja po instrukcji (prototyp) | 7,7 ms (+5,2 ms) |
| DDL z cache i jednym `executescript` | 5,6 ms (+3,3 ms) |

Cel z planu (< 3 ms narzutu) **nie jest osiągnięty**; najlepszy wariant daje +3,3 ms.

### Decyzja po spike'u

**Widoki TEMP (2026-10-27).** Semantyka działa. Narzut ~3 ms na połączenie
jest pomijalny przy operacjach GPU trwających sekundy, więc próg 3 ms z planu
uznajemy za nieistotny. Jawne filtry `owner_id` dałyby ~146 punktów konfliktu
z upstreamem. W P2:

- DDL cache'owany po `PRAGMA main.schema_version` i wykonywany jednym `executescript`;
- korekta `rowcount` przez licznik z triggerów (`xelto_count()`), nie przez `total_changes`;
- lint SQL wyłapuje `RETURNING` na tabelach usera.
