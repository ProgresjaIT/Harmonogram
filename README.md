# harmonogram – serwer MCP (tylko odczyt)

Serwer [MCP](https://modelcontextprotocol.io) dla agentów AI (OpenHands), który **odczytuje** zamówienia z bazy MySQL/MariaDB aplikacji desktopowej Harmonogram. Niczego nie zapisuje.

## Narzędzia

| Narzędzie | Co robi |
|---|---|
| `get_current_orders` | Zamówienia z zakładki „Aktualne” (`archiwum = 0`, `usuniete = 0`, `blokada = 0`, domyślnie bez odroczonych), od najnowszych. Filtry: `customer` (fragment nazwy kontrahenta), `salesperson`, `status`, `shipping_status` (dokładna wartość albo `"empty"` = puste pole), `deferred` (`false` / `true` / `null` = wszystkie), `limit` (1–500, domyślnie 100), `offset`. Zwraca `total` i listę `orders`. |
| `find_orders` | Szuka po fragmencie tekstu (`text`, min. 2 znaki). `search_in`: `numbers` (domyślnie – nr zamówienia, nr zamówienia klienta, nr faktury, nr przesyłki), `customer` (kontrahent), `all`. `scope`: `current` (domyślnie), `archived`, `deleted`, `all`. Zwraca `orders`, maks. 50. |

Pola zamówienia (w nawiasie kolumna w bazie desktopu):

| Pole | Kolumna | Znaczenie |
|---|---|---|
| `id` | `idharmonogram` | id rekordu |
| `order_number` | `numerzam` | nr zamówienia |
| `date` | `datarekordu` | data zamówienia (ISO) |
| `status` | `status` | puste = w realizacji, `ZREALIZOWANO`, … |
| `customer` | `kontrahent` | kontrahent |
| `salesperson` | `handlowiec` | handlowiec |
| `due_date` | `terminrealizacji` | termin realizacji (tekst jak w desktopie) |
| `office_notes` | `uwagibiuro` | uwagi biuro |
| `customer_order_number` | `nrzamklienta` | nr zamówienia klienta |
| `invoice_number` | `nrfaktury` | nr faktury |
| `tracking_number` | `nrprzesylki` | nr przesyłki |
| `shipping_status` | `statuswysylki` | status wysyłki (`WYSŁANO`, …) |
| `deferred` | `odroczone` | 1 = odroczone |

Wartości statusów pochodzą z bazy i są po polsku.

## Jak łączy się z bazą

1. Kontem z `.env` (`MYSQL_*`) łączy się z bazą rejestru (`lexkom_dostep`) i czyta z tabeli `dostep` dane logowania do bazy `lexkom_progresja-harmonogram` (wpis `rezerwa`).
2. Łączy się z bazą zamówień. Dane logowania zostają tylko w pamięci, nie trafiają do logów ani odpowiedzi.

Połączenie jest nawiązywane przy każdym wywołaniu narzędzia.

## Tylko odczyt – zabezpieczenia w kodzie

Konta MySQL, z których korzysta serwer, **mają prawa zapisu**, więc tylko‑odczyt jest wymuszany w kodzie:

1. Każde połączenie otwiera się z `SET SESSION TRANSACTION READ ONLY`, a serwer sprawdza `@@session.tx_read_only = 1`. Jeśli sesja nie jest w trybie tylko do odczytu, przerywa. MariaDB odrzuca wtedy każdy zapis (błąd 1792).
2. Wszystkie zapytania przechodzą przez `_select()`, które przepuszcza wyłącznie `SELECT`.
3. Zapytania są stałe w kodzie, a wartości od agenta idą jako parametry (bez sklejania SQL). Nie ma narzędzia przyjmującego dowolny SQL.
4. Narzędzia mają adnotację MCP `readOnlyHint: true`.

## Konfiguracja

Zmienne środowiskowe (lub plik `.env` obok `app.py`, wzór w `.env.example`):

| Klucz | Opis |
|---|---|
| `MYSQL_HOST` | host MySQL z rejestrem `dostep` |
| `MYSQL_PORT` | port |
| `MYSQL_USER` | login konta rejestru |
| `MYSQL_PASS` | hasło konta rejestru |
| `MYSQL_DB_NAME` | baza rejestru, zwykle `lexkom_dostep` |

Wpis `rezerwa` w `dostep` wskazuje publiczny host i port, więc serwer musi mieć do niego dostęp sieciowy (z kontenera Docker również).

## Uruchomienie lokalne

```bash
python -m venv venv
venv\Scripts\pip install -r requirements.txt
venv\Scripts\python app.py        # transport stdio – serwer czeka na klienta MCP
```

Testy (`pytest` nie jest w `requirements.txt`; testy z bazą uruchamiają się tylko przy ustawionym `MYSQL_HOST`):

```bash
venv\Scripts\pip install pytest
venv\Scripts\python -m pytest -q tests
```

## Instalacja przez mcp_loader

Loader sam rozpozna projekt: szablon `python-uv` (z `requirements.txt`), komenda `python app.py`, transport `stdio`. Klucze sekretów zaproponuje z `.env.example`.

1. Wypchnij repo na GitHub (`.env` jest w `.gitignore` i nie trafia do repo).
2. W chacie z profilem `MCP_Installer` zleć instalację z `repo_url` tego repo (bez `subdir`, serwer jest w katalogu głównym).
3. W dashboardzie przy zatwierdzaniu wpisz sekrety `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASS`, `MYSQL_DB_NAME` i wybierz profil, do którego dopiąć serwer.
4. W nowym chacie z tym profilem dostępne są narzędzia `get_current_orders` i `find_orders`.

Jeśli loader nie wykryje czegoś sam, podaj ręcznie: `template: python-uv`, `run_cmd: ["python", "app.py"]`, `transport: stdio`.

## Pliki

- `app.py` – cały serwer.
- `tests/test_app.py` – testy.
- `docs/analiza.md` – analiza aplikacji desktopowej (skąd pochodzą zapytania i znaczenie pól).
- `docs/plan.md` – plan i decyzje.
