"""Serwer MCP tylko do odczytu: zamówienia z bazy aplikacji desktopowej Harmonogram (MySQL/MariaDB)."""

from __future__ import annotations

import os
from typing import Literal

import pymysql
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

load_dotenv()

ORDERS_DB = "lexkom_progresja-harmonogram"
# Kolumny bazy desktopu (polskie nazwy) mapowane na angielskie pola odpowiedzi.
ORDER_FIELDS = """idharmonogram AS id, numerzam AS order_number,
    DATE_FORMAT(STR_TO_DATE(datarekordu, '%%d.%%m.%%Y'), '%%Y-%%m-%%d') AS date,
    status, kontrahent AS customer, handlowiec AS salesperson, terminrealizacji AS due_date,
    uwagibiuro AS office_notes, nrzamklienta AS customer_order_number, nrfaktury AS invoice_number,
    nrprzesylki AS tracking_number, statuswysylki AS shipping_status, odroczone AS deferred"""
SCOPES = {
    "current": "archiwum = 0 AND usuniete = 0 AND blokada = 0",  # jak zakładka „Aktualne” w desktopie
    "archived": "archiwum = 1 AND usuniete = 0",
    "deleted": "usuniete = 1",
    "all": "1 = 1",
}
NUMBER_COLUMNS = ["numerzam", "nrzamklienta", "nrfaktury", "nrprzesylki"]
READ_ONLY_SESSION = "SET SESSION TRANSACTION READ ONLY"
READ_ONLY_TOOL = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
EMPTY = "empty"  # wartość filtra oznaczająca puste pole (NULL)

mcp = MCPServer(
    "harmonogram",
    instructions="Odczyt zamówień z programu Harmonogram (tylko odczyt). Pusty status = zamówienie w realizacji.",
)


def _connect(host: str, port: str | int, user: str, password: str, database: str) -> pymysql.Connection:
    conn = pymysql.connect(host=host, port=int(port), user=user, password=password, database=database,
                           charset="utf8mb4", init_command=READ_ONLY_SESSION, connect_timeout=10, read_timeout=30,
                           cursorclass=pymysql.cursors.DictCursor)
    with conn.cursor() as cur:  # nie ufamy samemu init_command – sprawdzamy, że sesja naprawdę jest READ ONLY
        cur.execute("SELECT @@session.tx_read_only AS ro")
        if cur.fetchone()["ro"] != 1:
            conn.close()
            raise RuntimeError("Sesja MySQL nie jest w trybie tylko do odczytu – przerywam.")
    return conn


def _orders_db() -> pymysql.Connection:
    """Dane logowania do bazy zamówień czytane z rejestru `dostep` (konto z .env), trzymane tylko w pamięci."""
    env = os.environ
    with (_connect(env["MYSQL_HOST"], env["MYSQL_PORT"], env["MYSQL_USER"], env["MYSQL_PASS"],
                   env["MYSQL_DB_NAME"]) as registry, registry.cursor() as cur):
        cur.execute("SELECT ipserwer, port, login, haslo FROM dostep WHERE baza = %s AND typ = 'rezerwa'",
                    (ORDERS_DB,))
        access = cur.fetchone()
    if not access:
        raise RuntimeError(f"Brak wpisu '{ORDERS_DB}' (rezerwa) w tabeli dostep.")
    return _connect(access["ipserwer"], access["port"], access["login"], access["haslo"], ORDERS_DB)


def _select(sql: str, params: list) -> list[dict]:
    if not sql.lstrip().upper().startswith("SELECT"):
        raise ValueError("Dozwolone są wyłącznie zapytania SELECT.")
    with _orders_db() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())


def _add_filter(column: str, value: str | None, conditions: list[str], params: list) -> None:
    if value is None:
        return
    if value.strip().lower() == EMPTY:
        conditions.append(f"{column} IS NULL")
    else:
        conditions.append(f"{column} = %s")
        params.append(value)


def _current_orders_query(customer, salesperson, status, shipping_status, deferred, limit, offset):
    conditions, params = [SCOPES["current"]], []
    if customer:
        conditions.append("kontrahent LIKE %s")
        params.append(f"%{customer}%")
    _add_filter("handlowiec", salesperson, conditions, params)
    _add_filter("status", status, conditions, params)
    _add_filter("statuswysylki", shipping_status, conditions, params)
    if deferred is not None:
        conditions.append("odroczone = %s")
        params.append(int(deferred))
    where = " AND ".join(conditions)
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))
    sql = (f"SELECT {ORDER_FIELDS} FROM harmonogram WHERE {where} "
           f"ORDER BY STR_TO_DATE(datarekordu, '%%d.%%m.%%Y') DESC, idharmonogram DESC LIMIT {limit} OFFSET {offset}")
    return sql, f"SELECT COUNT(*) AS total FROM harmonogram WHERE {where}", params


def _find_query(text: str, search_in: str, scope: str) -> tuple[str, list]:
    columns = {"numbers": NUMBER_COLUMNS, "customer": ["kontrahent"], "all": [*NUMBER_COLUMNS, "kontrahent"]}[search_in]
    condition = " OR ".join(f"{col} LIKE %s" for col in columns)
    sql = (f"SELECT {ORDER_FIELDS} FROM harmonogram WHERE {SCOPES[scope]} AND ({condition}) "
           "ORDER BY idharmonogram DESC LIMIT 50")
    return sql, [f"%{text}%"] * len(columns)


@mcp.tool(annotations=READ_ONLY_TOOL)
def get_current_orders(
    customer: str | None = None,
    salesperson: str | None = None,
    status: str | None = None,
    shipping_status: str | None = None,
    deferred: bool | None = False,
    limit: int = 100,
    offset: int = 0,
) -> dict:
    """Zamówienia z zakładki „Aktualne” programu Harmonogram, od najnowszych.

    Pola odpowiedzi: id, order_number (nr zamówienia), date, status, customer (kontrahent),
    salesperson (handlowiec), due_date (termin realizacji), office_notes (uwagi biuro),
    customer_order_number (nr zamówienia klienta), invoice_number (nr faktury),
    tracking_number (nr przesyłki), shipping_status (status wysyłki), deferred (odroczone).
    customer – fragment nazwy kontrahenta. salesperson, status, shipping_status – dokładna wartość
    albo "empty" (puste pole; pusty status = w realizacji). Wartości statusów są po polsku, np. ZREALIZOWANO, WYSŁANO.
    deferred: false (domyślnie, jak w desktopie), true (tylko odroczone), null (wszystkie).
    limit 1–500, offset do stronicowania.
    """
    sql, count_sql, params = _current_orders_query(customer, salesperson, status, shipping_status, deferred,
                                                   limit, offset)
    return {"total": _select(count_sql, params)[0]["total"], "orders": _select(sql, params)}


@mcp.tool(annotations=READ_ONLY_TOOL)
def find_orders(
    text: str,
    search_in: Literal["numbers", "customer", "all"] = "numbers",
    scope: Literal["current", "archived", "deleted", "all"] = "current",
) -> dict:
    """Szuka zamówień po fragmencie tekstu (min. 2 znaki).

    search_in: numbers (domyślnie – nr zamówienia, nr zamówienia klienta, nr faktury, nr przesyłki),
    customer (nazwa kontrahenta), all (numery i kontrahent).
    scope: current (zakładka „Aktualne”, domyślnie), archived, deleted, all.
    Zwraca maks. 50 zamówień, od najnowszych, z tymi samymi polami co get_current_orders.
    """
    text = text.strip()
    if len(text) < 2:
        raise ValueError("Podaj co najmniej 2 znaki.")
    sql, params = _find_query(text, search_in, scope)
    return {"orders": _select(sql, params)}


if __name__ == "__main__":
    mcp.run()
