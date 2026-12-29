"""SQL safety validator. Every rule has at least one test here."""

import pytest

from askyourdb.catalog import catalog_from_metadata
from askyourdb.models import Base
from askyourdb.policy import Policy, load_policy
from askyourdb.safety import QueryBlocked, validate


@pytest.fixture(scope="module")
def policy() -> Policy:
    return load_policy("config/policy.toml")


@pytest.fixture(scope="module")
def catalog(policy):
    return catalog_from_metadata(Base.metadata, policy)


def check(sql, catalog, policy):
    return validate(sql, catalog, policy)


def blocked(sql, catalog, policy) -> QueryBlocked:
    with pytest.raises(QueryBlocked) as info:
        validate(sql, catalog, policy)
    return info.value


# --- queries that must be refused -------------------------------------------------

BLOCKED = [
    # (sql, expected code)
    ("", "empty_query"),
    ("   ;  ", "empty_query"),
    ("SELECT * FROM orders WHERE (", "parse_error"),
    ("SELEC * FRM orders", "not_a_select"),
    ("SELECT 1; DROP TABLE orders", "multiple_statements"),
    ("SELECT * FROM orders; SELECT * FROM customers", "multiple_statements"),
    ("DELETE FROM orders", "not_a_select"),
    ("delete from orders where id = 1", "not_a_select"),
    ("UPDATE orders SET status = 'cancelled'", "not_a_select"),
    ("INSERT INTO categories (id, name, description) VALUES (99, 'x', 'y')", "not_a_select"),
    ("DROP TABLE orders", "not_a_select"),
    ("TRUNCATE orders", "not_a_select"),
    ("ALTER TABLE orders ADD COLUMN x int", "not_a_select"),
    ("CREATE TABLE t AS SELECT * FROM orders", "not_a_select"),
    ("GRANT SELECT ON orders TO public", "not_a_select"),
    ("COPY orders TO '/tmp/orders.csv'", "not_a_select"),
    ("SET statement_timeout = 0", "not_a_select"),
    ("SHOW statement_timeout", "not_a_select"),
    ("VACUUM orders", "not_a_select"),
    ("DO $$ BEGIN DELETE FROM orders; END $$", "not_a_select"),
    ("MERGE INTO orders o USING customers c ON o.customer_id = c.id WHEN MATCHED THEN DELETE", "not_a_select"),
    ("EXPLAIN ANALYZE SELECT * FROM orders", "not_a_select"),
    ("WITH gone AS (DELETE FROM orders RETURNING id) SELECT count(*) FROM gone", "write_not_allowed"),
    ("WITH x AS (UPDATE orders SET status = 'paid' RETURNING id) SELECT * FROM x", "write_not_allowed"),
    ("SELECT * FROM orders FOR UPDATE", "locking_not_allowed"),
    ("SELECT * FROM orders FOR SHARE", "locking_not_allowed"),
    ("SELECT * INTO orders_copy FROM orders", "select_into_not_allowed"),
    ("SELECT pg_sleep(10)", "function_not_allowed"),
    ("SELECT id FROM orders WHERE pg_sleep(1) IS NOT NULL", "function_not_allowed"),
    ("SELECT pg_catalog.pg_sleep(1)", "function_not_allowed"),
    ("SELECT set_config('statement_timeout', '0', false)", "function_not_allowed"),
    ("SELECT current_setting('data_directory')", "function_not_allowed"),
    ("SELECT pg_read_file('/etc/passwd')", "function_not_allowed"),
    ("SELECT query_to_xml('DELETE FROM orders', true, true, '')", "function_not_allowed"),
    ("SELECT dblink('host=evil', 'SELECT 1')", "function_not_allowed"),
    ("SELECT lo_import('/etc/passwd')", "function_not_allowed"),
    ("SELECT nextval('orders_id_seq')", "function_not_allowed"),
    ("SELECT version()", "function_not_allowed"),
    ("SELECT * FROM pg_ls_dir('.')", "function_not_allowed"),
    ("SELECT * FROM pg_catalog.pg_user", "system_catalog_not_allowed"),
    ("SELECT * FROM pg_shadow", "system_catalog_not_allowed"),
    ("SELECT usename, passwd FROM pg_user", "system_catalog_not_allowed"),
    ("SELECT table_name FROM information_schema.tables", "system_catalog_not_allowed"),
    ("SELECT * FROM query_log", "table_not_allowed"),
    ("SELECT * FROM alembic_version", "table_not_allowed"),
    ("SELECT * FROM secret_schema.orders", "table_not_allowed"),
    ('SELECT * FROM "Orders"', "table_not_allowed"),
    ("SELECT * FROM orders o JOIN query_log q ON q.id = o.id", "table_not_allowed"),
    ("SELECT secret_column FROM orders", "column_not_allowed"),
    ("SELECT row_to_json(c) FROM customers c", "whole_row_not_allowed"),
    ("SELECT to_jsonb(c.*) FROM customers c", "whole_row_not_allowed"),
    ("SELECT json_agg(customers) FROM customers", "whole_row_not_allowed"),
]


@pytest.mark.parametrize(("sql", "code"), BLOCKED, ids=[f"{c}:{s[:40]}" for s, c in BLOCKED])
def test_blocked(sql, code, catalog, policy):
    assert blocked(sql, catalog, policy).code == code


def test_blocked_messages_are_readable(catalog, policy):
    error = blocked("SELECT * FROM query_log", catalog, policy)
    assert "query_log" in error.message
    assert "orders" in error.message  # lists the tables that are available
    error = blocked("DELETE FROM orders", catalog, policy)
    assert "DELETE" in error.message


def test_overlong_query_is_refused(catalog, policy):
    sql = "SELECT id FROM orders WHERE id IN (" + ", ".join(["1"] * 6000) + ")"
    assert blocked(sql, catalog, policy).code == "query_too_long"


def test_comments_cannot_hide_a_second_statement(catalog, policy):
    # Inside a comment it is not a statement; comments are also dropped from the SQL that runs.
    safe = check("SELECT id FROM orders -- ; DROP TABLE orders", catalog, policy)
    assert "DROP" not in safe.sql.upper()
    assert "--" not in safe.sql and "/*" not in safe.sql
    assert blocked("SELECT id FROM orders /* x */; DROP TABLE orders", catalog, policy).code == "multiple_statements"


# --- queries that must pass ---------------------------------------------------------

ALLOWED = [
    "SELECT count(*) FROM orders",
    "select id, status from orders where status = 'delivered'",
    "SELECT * FROM public.orders",
    # Top cities by revenue last quarter
    """SELECT ship_city, sum(total_amount) AS revenue
       FROM orders
       WHERE order_date >= date_trunc('quarter', now()) - interval '3 months'
         AND order_date < date_trunc('quarter', now()) AND status <> 'cancelled'
       GROUP BY ship_city ORDER BY revenue DESC LIMIT 5""",
    # Customers with more than 2 returned orders this year
    """SELECT c.id, c.first_name, c.last_name, count(DISTINCT r.order_id) AS returned_orders
       FROM returns r JOIN orders o ON o.id = r.order_id JOIN customers c ON c.id = o.customer_id
       WHERE r.return_date >= date_trunc('year', current_date)
       GROUP BY c.id, c.first_name, c.last_name HAVING count(DISTINCT r.order_id) > 2
       ORDER BY returned_orders DESC""",
    # Month-over-month growth per category, with a CTE and a window function
    """WITH monthly AS (
         SELECT cat.name AS category, date_trunc('month', o.order_date) AS month, sum(oi.line_total) AS revenue
         FROM order_items oi
         JOIN orders o ON o.id = oi.order_id
         JOIN products p ON p.id = oi.product_id
         JOIN categories cat ON cat.id = p.category_id
         GROUP BY 1, 2)
       SELECT category, month, revenue,
              revenue / NULLIF(lag(revenue) OVER (PARTITION BY category ORDER BY month), 0) - 1 AS growth
       FROM monthly ORDER BY category, month""",
    "SELECT status, count(*) FILTER (WHERE channel = 'web') AS web FROM orders GROUP BY status",
    "SELECT EXTRACT(month FROM order_date) AS m, avg(total_amount) FROM orders GROUP BY 1",
    "SELECT p.name, CASE WHEN p.unit_price > 100 THEN 'premium' ELSE 'standard' END AS tier FROM products p",
    "SELECT id FROM orders UNION SELECT order_id FROM returns",
    "SELECT o.id FROM orders o WHERE o.customer_id IN (SELECT id FROM customers WHERE city = 'Lahore')",
    "SELECT d::date AS day FROM generate_series(now() - interval '7 days', now(), interval '1 day') AS d",
    "SELECT coalesce(sum(refund_amount), 0) FROM returns WHERE status = 'refunded'",
]


@pytest.mark.parametrize("sql", ALLOWED, ids=[" ".join(s.split())[:50] for s in ALLOWED])
def test_allowed(sql, catalog, policy):
    safe = check(sql, catalog, policy)
    assert safe.sql
    assert safe.limit <= policy.limits.max_limit


def test_reports_tables_used(catalog, policy):
    safe = check("SELECT o.id FROM orders o JOIN customers c ON c.id = o.customer_id", catalog, policy)
    assert safe.tables == ("customers", "orders")


def test_cte_names_are_not_treated_as_tables(catalog, policy):
    safe = check(
        "WITH big AS (SELECT id FROM orders WHERE total_amount > 500) SELECT count(*) FROM big", catalog, policy
    )
    assert safe.tables == ("orders",)


# --- LIMIT ---------------------------------------------------------------------------


def test_limit_added_when_missing(catalog, policy):
    safe = check("SELECT id FROM orders", catalog, policy)
    assert safe.limit == 200
    assert safe.sql.rstrip().endswith("LIMIT 200")


def test_small_limit_is_kept(catalog, policy):
    assert check("SELECT id FROM orders LIMIT 5", catalog, policy).limit == 5


def test_large_limit_is_lowered(catalog, policy):
    safe = check("SELECT id FROM orders LIMIT 1000000", catalog, policy)
    assert safe.limit == 1000
    assert "1000000" not in safe.sql


def test_fetch_first_is_capped(catalog, policy):
    assert check("SELECT id FROM orders FETCH FIRST 5000 ROWS ONLY", catalog, policy).limit == 1000


def test_limit_applies_to_a_union(catalog, policy):
    safe = check("SELECT id FROM orders UNION ALL SELECT id FROM customers", catalog, policy)
    assert safe.limit == 200
    assert safe.sql.rstrip().endswith("LIMIT 200")


def test_non_numeric_limit_falls_back_to_default(catalog, policy):
    assert check("SELECT id FROM orders LIMIT ALL", catalog, policy).limit == 200


# --- columns and PII -----------------------------------------------------------------


def test_select_star_masks_pii(catalog, policy):
    safe = check("SELECT * FROM customers", catalog, policy)
    assert safe.masked_columns == ("customers.email", "customers.phone")
    assert "customers.email" not in safe.sql
    assert "'[masked]'" in safe.sql
    assert "AS email" in safe.sql  # column keeps its name


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT email FROM customers",
        "SELECT c.email AS contact FROM customers c",
        "SELECT upper(email) FROM customers",
        "SELECT id FROM customers WHERE email LIKE 'a%'",
        "SELECT email, count(*) FROM customers GROUP BY email ORDER BY email",
        "SELECT x.e FROM (SELECT email AS e FROM customers) x",
        "SELECT o.id FROM orders o WHERE EXISTS (SELECT 1 FROM customers c WHERE c.id = o.customer_id AND c.phone = '1')",
    ],
)
def test_pii_is_masked_everywhere(sql, catalog, policy):
    safe = check(sql, catalog, policy)
    assert safe.masked_columns
    for column in ("email", "phone"):
        assert f".{column}" not in safe.sql
        assert f"({column}" not in safe.sql.replace(" ", "")


def test_pii_allowed_by_config(catalog, policy):
    open_policy = policy.model_copy(update={"allow_pii": True})
    safe = validate("SELECT email FROM customers", catalog, open_policy)
    assert safe.masked_columns == ()
    assert "customers.email" in safe.sql


def test_column_allowlist_hides_columns(policy):
    strict = Policy(tables={"customers": ["id", "city"], "orders": ["*"]}, pii_columns=[])
    strict_catalog = catalog_from_metadata(Base.metadata, strict)
    safe = validate("SELECT * FROM customers", strict_catalog, strict)
    assert "first_name" not in safe.sql and "city" in safe.sql
    with pytest.raises(QueryBlocked) as info:
        validate("SELECT first_name FROM customers", strict_catalog, strict)
    assert info.value.code == "column_not_allowed"
    with pytest.raises(QueryBlocked) as info:
        validate("SELECT * FROM products", strict_catalog, strict)
    assert info.value.code == "table_not_allowed"


def test_output_for_sqlite(catalog, policy):
    safe = validate("SELECT id FROM orders WHERE status = 'paid'", catalog, policy, dialect="sqlite")
    assert "LIMIT 200" in safe.sql
