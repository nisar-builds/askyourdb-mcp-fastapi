"""Checks on the generated dataset itself (no database needed)."""

from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal

from askyourdb.seed import CATALOG, EMAIL_DOMAINS, WINDOW_DAYS, generate, money
from tests.conftest import END_DATE, N_ORDERS


def test_row_counts(seed_data):
    assert len(seed_data.categories) == len(CATALOG) == 10
    assert len(seed_data.products) == 200
    assert len(seed_data.customers) == N_ORDERS // 4
    assert len(seed_data.orders) == N_ORDERS
    assert len(seed_data.order_items) >= N_ORDERS
    assert seed_data.payments and seed_data.returns


def test_same_seed_gives_same_data(seed_data):
    again = generate(N_ORDERS, END_DATE, seed=7)
    assert again.orders == seed_data.orders
    assert again.customers == seed_data.customers
    assert again.returns == seed_data.returns


def test_different_seed_gives_different_data(seed_data):
    other = generate(200, END_DATE, seed=8)
    assert other.orders[:20] != seed_data.orders[:20]


def test_rows_only_have_real_columns(seed_data):
    assert not any(k.startswith("_") for row in seed_data.products + seed_data.order_items for k in row)


def test_order_totals_add_up(seed_data):
    lines = defaultdict(Decimal)
    for item in seed_data.order_items:
        assert item["line_total"] == money(item["quantity"] * item["unit_price"] * (1 - item["discount"]))
        lines[item["order_id"]] += item["line_total"]
    for order in seed_data.orders:
        assert order["total_amount"] == lines[order["id"]] + order["shipping_fee"]
        assert order["total_amount"].as_tuple().exponent == -2


def test_dates_cover_twelve_months(seed_data):
    start = END_DATE - timedelta(days=WINDOW_DAYS - 1)
    dates = [o["order_date"].date() for o in seed_data.orders]
    # Orders are stored in UTC and the shop runs on UTC+5, so allow one day of slack.
    assert min(dates) >= start - timedelta(days=1)
    assert max(dates) <= END_DATE
    assert len({(d.year, d.month) for d in dates}) >= 12


def test_orders_come_after_signup(seed_data):
    signup = {c["id"]: c["signup_date"] for c in seed_data.customers}
    late = [o for o in seed_data.orders if o["order_date"].date() + timedelta(days=1) < signup[o["customer_id"]]]
    assert late == []


def test_foreign_keys_hold(seed_data):
    customer_ids = {c["id"] for c in seed_data.customers}
    product_ids = {p["id"] for p in seed_data.products}
    category_ids = {c["id"] for c in seed_data.categories}
    order_ids = {o["id"] for o in seed_data.orders}
    items = {i["id"]: i for i in seed_data.order_items}

    assert {p["category_id"] for p in seed_data.products} <= category_ids
    assert {o["customer_id"] for o in seed_data.orders} <= customer_ids
    assert {i["order_id"] for i in seed_data.order_items} <= order_ids
    assert {i["product_id"] for i in seed_data.order_items} <= product_ids
    assert {p["order_id"] for p in seed_data.payments} <= order_ids
    for ret in seed_data.returns:
        assert items[ret["order_item_id"]]["order_id"] == ret["order_id"]


def test_returns_are_consistent(seed_data):
    orders = {o["id"]: o for o in seed_data.orders}
    items = {i["id"]: i for i in seed_data.order_items}
    for ret in seed_data.returns:
        item = items[ret["order_item_id"]]
        assert orders[ret["order_id"]]["status"] == "delivered"
        assert 1 <= ret["quantity"] <= item["quantity"]
        assert ret["return_date"] <= END_DATE
        assert ret["return_date"] > orders[ret["order_id"]]["order_date"].date()
        if ret["status"] == "refunded":
            assert Decimal("0") < ret["refund_amount"] <= item["line_total"]
        else:
            assert ret["refund_amount"] == 0


def test_payments_match_order_status(seed_data):
    by_order = defaultdict(list)
    for p in seed_data.payments:
        by_order[p["order_id"]].append(p)
    for order in seed_data.orders:
        statuses = [p["status"] for p in by_order[order["id"]]]
        if order["status"] == "cancelled":
            assert "captured" not in statuses
        if order["status"] == "delivered":
            captured = [p for p in by_order[order["id"]] if p["status"] == "captured"]
            assert len(captured) == 1 and captured[0]["amount"] == order["total_amount"]
    for p in seed_data.payments:
        assert (p["paid_at"] is None) == (p["status"] == "pending")


def test_customers_mostly_in_pakistan_with_some_abroad(seed_data):
    countries = Counter(c["country"] for c in seed_data.customers)
    share_pk = countries["Pakistan"] / len(seed_data.customers)
    assert 0.6 < share_pk < 0.9
    assert len(countries) >= 6


def test_contact_details_are_fake(seed_data):
    emails = [c["email"] for c in seed_data.customers]
    assert len(set(emails)) == len(emails)
    assert all(e.split("@")[1] in EMAIL_DOMAINS for e in emails)
    pk_phones = [c["phone"] for c in seed_data.customers if c["country"] == "Pakistan"]
    assert all(p.startswith("+92 3") for p in pk_phones)


def test_some_customers_return_more_than_two_orders(seed_data):
    orders = {o["id"]: o for o in seed_data.orders}
    returned = defaultdict(set)
    for ret in seed_data.returns:
        returned[orders[ret["order_id"]]["customer_id"]].add(ret["order_id"])
    assert sum(1 for s in returned.values() if len(s) > 2) >= 3


def test_categories_grow_at_different_rates(seed_data):
    """Beauty & Care is set up to grow fastest and Books to shrink, so trend questions have an answer."""
    orders = {o["id"]: o for o in seed_data.orders}
    category_of = {p["id"]: p["category_id"] for p in seed_data.products}
    name_of = {c["id"]: c["name"] for c in seed_data.categories}
    first_q, last_q = defaultdict(Decimal), defaultdict(Decimal)
    for item in seed_data.order_items:
        day = orders[item["order_id"]]["order_date"].date()
        name = name_of[category_of[item["product_id"]]]
        if day < END_DATE - timedelta(days=WINDOW_DAYS - 90):
            first_q[name] += item["line_total"]
        elif day > END_DATE - timedelta(days=90):
            last_q[name] += item["line_total"]
    growth = {name: last_q[name] / first_q[name] for name in first_q}
    assert max(growth, key=growth.get) == "Beauty & Care"
    assert growth["Books & Stationery"] < growth["Beauty & Care"] / 2
