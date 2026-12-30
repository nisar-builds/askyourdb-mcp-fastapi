"""Seed a fake retail database.

Generation is a pure function of (n_orders, end_date, seed), so the same command
always produces the same data. Loading is separate so tests can check the data
without a database.

    uv run askyourdb-seed --reset            # 20,000 orders ending today
    uv run askyourdb-seed --orders 2000 --end-date 2026-12-31 --reset
"""

from __future__ import annotations

import argparse
import asyncio
import bisect
import itertools
import random
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from faker import Faker
from sqlalchemy import insert, text
from sqlalchemy.ext.asyncio import AsyncEngine

from askyourdb.models import RETAIL_TABLES, Base

CENT = Decimal("0.01")
WINDOW_DAYS = 365


def money(value: float | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


# --- Reference data ----------------------------------------------------------------

# (city, country, weight). Most customers are in Pakistan, the rest are overseas.
CITIES: list[tuple[str, str, float]] = [
    ("Karachi", "Pakistan", 24),
    ("Lahore", "Pakistan", 20),
    ("Islamabad", "Pakistan", 10),
    ("Rawalpindi", "Pakistan", 8),
    ("Faisalabad", "Pakistan", 7),
    ("Multan", "Pakistan", 5),
    ("Peshawar", "Pakistan", 5),
    ("Hyderabad", "Pakistan", 3),
    ("Quetta", "Pakistan", 3),
    ("Sialkot", "Pakistan", 3),
    ("Gujranwala", "Pakistan", 3),
    ("Dubai", "United Arab Emirates", 6),
    ("Abu Dhabi", "United Arab Emirates", 2),
    ("Riyadh", "Saudi Arabia", 4),
    ("Jeddah", "Saudi Arabia", 3),
    ("Doha", "Qatar", 2),
    ("London", "United Kingdom", 4),
    ("Manchester", "United Kingdom", 2),
    ("Toronto", "Canada", 3),
    ("New York", "United States", 2),
    ("Houston", "United States", 1.5),
    ("Sydney", "Australia", 1),
]

PHONE_FORMATS = {
    "Pakistan": "+92 3## #######",
    "United Arab Emirates": "+971 5# ### ####",
    "Saudi Arabia": "+966 5# ### ####",
    "Qatar": "+974 #### ####",
    "United Kingdom": "+44 7### ######",
    "Canada": "+1 416 ### ####",
    "United States": "+1 ### ### ####",
    "Australia": "+61 4## ### ###",
}

EMAIL_DOMAINS = ["example.com", "example.net", "example.org", "mail.test"]


@dataclass(frozen=True)
class CategorySpec:
    name: str
    description: str
    price_range: tuple[float, float]
    popularity: float
    monthly_trend: float  # demand multiplier per month; >1 grows, <1 shrinks
    return_rate: float
    brands: tuple[str, ...]
    items: tuple[str, ...]


# Brand names are made up on purpose.
CATALOG: list[CategorySpec] = [
    CategorySpec(
        "Mobile Phones",
        "Smartphones and feature phones.",
        (120, 900),
        1.4,
        1.015,
        0.04,
        ("Zuno", "Kestrel", "Orbix", "Nexa"),
        (
            "A1 64GB",
            "A2 128GB",
            "S5 128GB",
            "S5 Pro 256GB",
            "X1 Lite",
            "X1 Max 256GB",
            "Note 12",
            "Note 12 Pro",
            "Flip Mini",
            "Neo 5G",
        ),
    ),
    CategorySpec(
        "Laptops",
        "Laptops and Chromebooks.",
        (350, 1800),
        0.6,
        1.0,
        0.03,
        ("Vantro", "Lumio", "Kestrel"),
        ("Air 13", "Air 15", "Book 14 i5", "Book 14 i7", "Pro 16", "Chromebook 11", "Gamer 15 RTX", "Flex 14 2-in-1"),
    ),
    CategorySpec(
        "Accessories",
        "Chargers, audio and phone accessories.",
        (5, 80),
        1.6,
        1.02,
        0.05,
        ("Volta", "Zuno", "Snapgear"),
        (
            "USB-C Charger 25W",
            "Fast Charger 65W",
            "Wireless Earbuds",
            "Bluetooth Speaker",
            "Power Bank 10000mAh",
            "Power Bank 20000mAh",
            "Phone Case",
            "Screen Protector",
            "Smartwatch Band",
            "HDMI Cable 2m",
        ),
    ),
    CategorySpec(
        "Home Appliances",
        "Fans, heaters, coolers and large appliances.",
        (25, 700),
        0.8,
        0.995,
        0.04,
        ("Noor Home", "Breezio", "Coolmate"),
        (
            "Room Heater",
            "Pedestal Fan",
            "Air Cooler",
            "Washing Machine 8kg",
            "Microwave Oven 25L",
            "Steam Iron",
            "Vacuum Cleaner",
            "Water Dispenser",
            "Inverter AC 1.5 Ton",
        ),
    ),
    CategorySpec(
        "Kitchen",
        "Cookware, small kitchen appliances and dinnerware.",
        (8, 150),
        1.0,
        1.01,
        0.04,
        ("Noor Home", "Chef Rasoi", "Panora"),
        (
            "Non-stick Frying Pan",
            "Pressure Cooker 5L",
            "Blender 1.5L",
            "Chopper",
            "Dinner Set 32pc",
            "Electric Kettle",
            "Knife Set",
            "Roti Maker",
            "Spice Rack",
        ),
    ),
    CategorySpec(
        "Men's Fashion",
        "Clothing, shoes and accessories for men.",
        (12, 120),
        1.1,
        1.0,
        0.09,
        ("Darzi & Co", "Urban Thread", "Sarhad Wear"),
        (
            "Cotton Kurta",
            "Shalwar Kameez",
            "Polo Shirt",
            "Denim Jeans",
            "Leather Belt",
            "Peshawari Chappal",
            "Waistcoat",
            "Hoodie",
        ),
    ),
    CategorySpec(
        "Women's Fashion",
        "Clothing, shoes and bags for women.",
        (15, 160),
        1.3,
        1.035,
        0.11,
        ("Gulnaar", "Reshma Loom", "Urban Thread"),
        (
            "Lawn 3pc Suit",
            "Embroidered Kurti",
            "Chiffon Dupatta",
            "Khussa",
            "Handbag",
            "Silk Shawl",
            "Abaya",
            "Linen 2pc Suit",
        ),
    ),
    CategorySpec(
        "Beauty & Care",
        "Skin care, hair care and fragrance.",
        (4, 60),
        1.0,
        1.06,
        0.03,
        ("Gulnaar", "Aura Botanica", "Saaf"),
        (
            "Face Wash",
            "Sunscreen SPF 50",
            "Herbal Shampoo",
            "Hair Oil",
            "Lip Tint",
            "Attar 12ml",
            "Moisturiser",
            "Beard Oil",
        ),
    ),
    CategorySpec(
        "Sports & Fitness",
        "Cricket, football, gym and running gear.",
        (6, 300),
        0.7,
        1.015,
        0.05,
        ("Willowcraft", "Stride", "Fitora"),
        (
            "Cricket Bat English Willow",
            "Hard Ball",
            "Football Size 5",
            "Yoga Mat",
            "Dumbbell Set 10kg",
            "Running Shoes",
            "Badminton Racket",
            "Skipping Rope",
        ),
    ),
    CategorySpec(
        "Books & Stationery",
        "Books, school supplies and stationery.",
        (2, 40),
        0.7,
        0.98,
        0.02,
        ("Ilm Press", "Qalam", "Paperleaf"),
        (
            "A4 Notebook 5pk",
            "Gel Pen Set",
            "Urdu Novel",
            "English Grammar Guide",
            "Geometry Box",
            "School Bag",
            "Islamiat Guide",
            "Sketchbook",
        ),
    ),
]

# Calendar-month demand: 11.11 and Black Friday in November, Ramadan and Eid in
# March, Eid ul Adha in late May, Independence Day in August.
MONTH_SEASON = {1: 0.9, 2: 1.05, 3: 1.25, 4: 1.0, 5: 1.1, 6: 1.0, 7: 0.9, 8: 1.1, 9: 0.95, 10: 1.0, 11: 1.35, 12: 1.2}
WEEKDAY_FACTOR = [0.95, 0.95, 0.95, 1.0, 1.1, 1.15, 1.05]  # Mon..Sun
MONTHLY_GROWTH = 1.02

RETURN_REASONS = [
    ("damaged", 25),
    ("wrong_item", 15),
    ("not_as_described", 25),
    ("changed_mind", 25),
    ("late_delivery", 10),
]


# --- Generation --------------------------------------------------------------------


@dataclass
class SeedData:
    categories: list[dict] = field(default_factory=list)
    products: list[dict] = field(default_factory=list)
    customers: list[dict] = field(default_factory=list)
    orders: list[dict] = field(default_factory=list)
    order_items: list[dict] = field(default_factory=list)
    payments: list[dict] = field(default_factory=list)
    returns: list[dict] = field(default_factory=list)

    def tables(self) -> list[tuple[str, list[dict]]]:
        """Rows per table, in an order that satisfies foreign keys."""
        return [(name, getattr(self, name)) for name in RETAIL_TABLES]


def _pick(rng: random.Random, weighted: list[tuple]) -> tuple:
    return rng.choices(weighted, weights=[w[-1] for w in weighted])[0]


def _slug(value: str) -> str:
    return re.sub(r"[^a-z]", "", value.lower()) or "user"


def _phone(rng: random.Random, country: str) -> str:
    return "".join(str(rng.randint(0, 9)) if ch == "#" else ch for ch in PHONE_FORMATS[country])


def _list_price(rng: random.Random, low: float, high: float) -> Decimal:
    # Log-uniform so cheap items are more common than expensive ones.
    value = low * (high / low) ** rng.random()
    return money(max(round(value) - 0.01, 0.99))


def _generate_products(rng: random.Random, start: date, data: SeedData) -> list[list[dict]]:
    """Fill categories and products. Returns products grouped by category index."""
    by_category: list[list[dict]] = []
    product_id = itertools.count(1)
    for cat_id, spec in enumerate(CATALOG, start=1):
        data.categories.append({"id": cat_id, "name": spec.name, "description": spec.description})
        combos = [(b, i) for b in spec.brands for i in spec.items]
        group = []
        for brand, item in rng.sample(combos, 20):
            pid = next(product_id)
            price = _list_price(rng, *spec.price_range)
            product = {
                "id": pid,
                "sku": f"{_slug(spec.name)[:3].upper()}-{pid:04d}",
                "name": f"{brand} {item}",
                "category_id": cat_id,
                "brand": brand,
                "unit_price": price,
                "cost_price": money(price * Decimal(str(rng.uniform(0.55, 0.8)))),
                "is_active": rng.random() > 0.05,
                "created_at": start - timedelta(days=rng.randint(30, 3 * 365)),
                # Popularity weight inside the category; not stored.
                "_weight": rng.paretovariate(1.5),
            }
            data.products.append(product)
            group.append(product)
        by_category.append(group)
    return by_category


def _generate_customers(
    rng: random.Random, pk_faker: Faker, intl_faker: Faker, n: int, start: date, end: date, data: SeedData
) -> None:
    for cid in range(1, n + 1):
        city, country, _ = _pick(rng, CITIES)
        # Overseas customers are a mix of Pakistani diaspora and local names.
        faker = pk_faker if country == "Pakistan" or rng.random() < 0.6 else intl_faker
        first, last = faker.first_name(), faker.last_name()
        if rng.random() < 0.7:
            signup = start - timedelta(days=rng.randint(1, 2 * 365))
        else:
            signup = start + timedelta(days=rng.randint(0, (end - start).days - 7))
        data.customers.append(
            {
                "id": cid,
                "first_name": first,
                "last_name": last,
                "email": f"{_slug(first)}.{_slug(last)}{cid}@{rng.choice(EMAIL_DOMAINS)}",
                "phone": _phone(rng, country),
                "city": city,
                "country": country,
                "segment": rng.choices(["consumer", "business", "vip"], weights=[85, 10, 5])[0],
                "signup_date": signup,
            }
        )


def _order_status(rng: random.Random, age_days: int) -> str:
    if age_days > 14:
        return rng.choices(["delivered", "cancelled"], weights=[94, 6])[0]
    if age_days >= 4:
        return rng.choices(["delivered", "shipped", "paid", "cancelled"], weights=[55, 30, 10, 5])[0]
    return rng.choices(["pending", "paid", "shipped", "cancelled"], weights=[35, 35, 25, 5])[0]


def generate(n_orders: int = 20_000, end_date: date | None = None, seed: int = 42) -> SeedData:
    """Build the whole dataset in memory. Same arguments, same data."""
    end = end_date or datetime.now(UTC).date()
    start = end - timedelta(days=WINDOW_DAYS - 1)
    rng = random.Random(seed)
    pk_faker = Faker("en_PK")
    pk_faker.seed_instance(seed)
    intl_faker = Faker(["en_GB", "en_US"])
    intl_faker.seed_instance(seed)

    data = SeedData()
    products_by_cat = _generate_products(rng, start, data)
    product_weights = [[p["_weight"] for p in group] for group in products_by_cat]

    n_customers = max(60, n_orders // 4)
    _generate_customers(rng, pk_faker, intl_faker, n_customers, start, end, data)

    # A small group of customers who return a lot, so "who returned more than 2
    # orders" has a real answer. They also buy more often.
    n_serial = max(5, n_customers // 200)
    serial_returners = {c["id"] for c in rng.sample(data.customers, n_serial)}

    # Customers sorted by signup date, with cumulative activity weights, so an order
    # on a given day only goes to someone who had already signed up.
    customers = sorted(data.customers, key=lambda c: (c["signup_date"], c["id"]))
    signups = [c["signup_date"] for c in customers]
    cum_weights = list(
        itertools.accumulate(rng.paretovariate(2.0) * (4.0 if c["id"] in serial_returners else 1.0) for c in customers)
    )

    days = [start + timedelta(days=i) for i in range(WINDOW_DAYS)]
    day_weights = [
        MONTHLY_GROWTH ** (i / 30) * MONTH_SEASON[d.month] * WEEKDAY_FACTOR[d.weekday()] for i, d in enumerate(days)
    ]
    order_days = sorted(rng.choices(days, weights=day_weights, k=n_orders))

    hours = list(range(24))
    hour_weights = [1, 1, 1, 1, 1, 1, 2, 3, 4, 5, 6, 7, 8, 8, 7, 6, 6, 7, 8, 9, 10, 9, 6, 3]  # local time
    city_by_country: dict[str, list[str]] = {}
    for city, country, _ in CITIES:
        city_by_country.setdefault(country, []).append(city)

    item_id = itertools.count(1)
    payment_id = itertools.count(1)
    return_id = itertools.count(1)

    for order_id, day in enumerate(order_days, start=1):
        month_index = (day - start).days / 30
        idx = bisect.bisect_right(signups, day)
        if idx == 0:
            idx = 1
        r = rng.random() * cum_weights[idx - 1]
        customer = customers[min(bisect.bisect_left(cum_weights, r), idx - 1)]

        local_hour = rng.choices(hours, weights=hour_weights)[0]
        placed = datetime.combine(day, time(local_hour, rng.randint(0, 59), rng.randint(0, 59)), tzinfo=UTC)
        placed -= timedelta(hours=5)  # shop runs on Pakistan time (UTC+5); store as UTC

        country = customer["country"]
        is_pk = country == "Pakistan"
        channel = rng.choices(["web", "mobile_app", "store"], weights=[45, 40, 15 if is_pk else 0])[0]
        ship_city = customer["city"] if rng.random() < 0.92 else rng.choice(city_by_country[country])
        age_days = (end - day).days
        status = _order_status(rng, age_days)

        # Line items. Category demand drifts over the year at its own rate.
        cat_weights = [s.popularity * s.monthly_trend**month_index for s in CATALOG]
        n_lines = rng.choices([1, 2, 3, 4, 5], weights=[45, 28, 15, 8, 4])[0]
        first_cat = rng.choices(range(len(CATALOG)), weights=cat_weights)[0]
        sale_season = day.month == 11 or (day.month == 3 and day.day <= 20)
        lines: list[dict] = []
        used_products: set[int] = set()
        for n in range(n_lines):
            cat = (
                first_cat if n == 0 or rng.random() < 0.6 else rng.choices(range(len(CATALOG)), weights=cat_weights)[0]
            )
            product = rng.choices(products_by_cat[cat], weights=product_weights[cat])[0]
            if product["id"] in used_products:
                continue
            used_products.add(product["id"])
            qty_weights = [50, 30, 10, 6, 4] if customer["segment"] == "business" else [72, 19, 5, 3, 1]
            qty = rng.choices([1, 2, 3, 4, 5], weights=qty_weights)[0]
            # Older orders were sold slightly cheaper than today's list price.
            price = money(product["unit_price"] * Decimal(str(1 - 0.05 * (1 - month_index / 12) * rng.random())))
            discount = Decimal(
                rng.choices(
                    ["0.00", "0.05", "0.10", "0.15", "0.20"],
                    weights=[40, 20, 20, 12, 8] if sale_season else [70, 15, 10, 4, 1],
                )[0]
            )
            lines.append(
                {
                    "id": next(item_id),
                    "order_id": order_id,
                    "product_id": product["id"],
                    "quantity": qty,
                    "unit_price": price,
                    "discount": discount,
                    "line_total": money(qty * price * (1 - discount)),
                    "_category": cat,
                }
            )

        subtotal = sum((line["line_total"] for line in lines), Decimal("0"))
        if channel == "store":
            shipping = Decimal("0.00")
        elif is_pk:
            shipping = Decimal("0.00") if subtotal >= 50 else Decimal("2.50")
        else:
            shipping = money(rng.uniform(12, 25))
        total = subtotal + shipping

        data.orders.append(
            {
                "id": order_id,
                "customer_id": customer["id"],
                "order_date": placed,
                "status": status,
                "channel": channel,
                "ship_city": ship_city,
                "ship_country": country,
                "shipping_fee": shipping,
                "total_amount": total,
            }
        )
        data.order_items.extend(lines)

        # Payment.
        if channel == "store":
            method = rng.choices(["card", "mobile_wallet"], weights=[70, 30])[0]
        elif is_pk:
            method = rng.choices(
                ["cash_on_delivery", "card", "mobile_wallet", "bank_transfer"], weights=[45, 25, 20, 10]
            )[0]
        else:
            method = rng.choices(["card", "bank_transfer"], weights=[80, 20])[0]
        delivered_at = placed + timedelta(days=rng.randint(2, 7), hours=rng.randint(0, 10))

        if method != "cash_on_delivery" and rng.random() < 0.03:
            data.payments.append(
                {
                    "id": next(payment_id),
                    "order_id": order_id,
                    "paid_at": placed + timedelta(minutes=1),
                    "amount": total,
                    "method": method,
                    "status": "failed",
                }
            )
        if status == "cancelled":
            if method != "cash_on_delivery":
                data.payments.append(
                    {
                        "id": next(payment_id),
                        "order_id": order_id,
                        "paid_at": placed + timedelta(minutes=2),
                        "amount": total,
                        "method": method,
                        "status": "refunded",
                    }
                )
        elif method == "cash_on_delivery":
            delivered = status == "delivered"
            data.payments.append(
                {
                    "id": next(payment_id),
                    "order_id": order_id,
                    "paid_at": delivered_at if delivered else None,
                    "amount": total,
                    "method": method,
                    "status": "captured" if delivered else "pending",
                }
            )
        else:
            pending = status == "pending"
            data.payments.append(
                {
                    "id": next(payment_id),
                    "order_id": order_id,
                    "paid_at": None if pending else placed + timedelta(minutes=2),
                    "amount": total,
                    "method": method,
                    "status": "pending" if pending else "captured",
                }
            )

        # Returns, only for delivered orders.
        if status != "delivered" or not lines:
            continue
        serial = customer["id"] in serial_returners
        returned_lines = []
        for line in lines:
            rate = 0.45 if serial else CATALOG[line["_category"]].return_rate
            if rng.random() < rate:
                returned_lines.append(line)
            if serial and returned_lines:
                break
        for line in returned_lines:
            return_day = (delivered_at + timedelta(days=rng.randint(1, 14))).date()
            if return_day > end:
                continue
            recent = (end - return_day).days < 5
            ret_status = rng.choices(
                ["requested", "approved", "refunded", "rejected"],
                weights=[60, 30, 5, 5] if recent else [3, 7, 78, 12],
            )[0]
            ret_qty = rng.randint(1, line["quantity"])
            refund = (
                money(line["line_total"] / line["quantity"] * ret_qty) if ret_status == "refunded" else Decimal("0.00")
            )
            data.returns.append(
                {
                    "id": next(return_id),
                    "order_id": order_id,
                    "order_item_id": line["id"],
                    "return_date": return_day,
                    "quantity": ret_qty,
                    "reason": _pick(rng, RETURN_REASONS)[0],
                    "status": ret_status,
                    "refund_amount": refund,
                }
            )

    # Drop helper keys that are not columns.
    for row in itertools.chain(data.products, data.order_items):
        for key in [k for k in row if k.startswith("_")]:
            del row[key]
    return data


# --- Loading -----------------------------------------------------------------------


async def create_schema(engine: AsyncEngine) -> None:
    """Create all tables directly. Used for SQLite in tests; Postgres uses Alembic."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def order_count(engine: AsyncEngine) -> int:
    async with engine.connect() as conn:
        return (await conn.execute(text("SELECT count(*) FROM orders"))).scalar_one()


async def load(engine: AsyncEngine, data: SeedData, reset: bool = False, chunk_size: int = 5_000) -> dict[str, int]:
    """Insert the data. Refuses to run on a database that already has orders unless reset=True."""
    tables = Base.metadata.tables
    is_pg = engine.dialect.name == "postgresql"
    async with engine.begin() as conn:
        existing = (await conn.execute(text("SELECT count(*) FROM orders"))).scalar_one()
        if existing and not reset:
            raise SystemExit(f"orders already has {existing} rows; run with --reset to replace the data")
        if is_pg:
            await conn.execute(text(f"TRUNCATE {', '.join(RETAIL_TABLES)} RESTART IDENTITY CASCADE"))
        else:
            for name in reversed(RETAIL_TABLES):
                await conn.execute(tables[name].delete())

        counts = {}
        for name, rows in data.tables():
            for i in range(0, len(rows), chunk_size):
                await conn.execute(insert(tables[name]), rows[i : i + chunk_size])
            counts[name] = len(rows)
            if is_pg and rows:
                # Explicit ids were inserted, so move the sequence past them.
                await conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{name}', 'id'), {len(rows)})"))
        if is_pg:
            await conn.execute(text(f"ANALYZE {', '.join(RETAIL_TABLES)}"))
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the AskYourDB demo database with fake retail data.")
    parser.add_argument("--orders", type=int, default=20_000, help="number of orders (default 20000)")
    parser.add_argument(
        "--end-date", type=date.fromisoformat, default=None, help="last day of data, YYYY-MM-DD (default today)"
    )
    parser.add_argument("--seed", type=int, default=42, help="random seed (default 42)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--reset", action="store_true", help="delete existing retail data first")
    group.add_argument("--if-empty", action="store_true", help="do nothing if there are orders already")
    args = parser.parse_args()

    from askyourdb.db import app_engine

    async def run() -> None:
        engine = app_engine()
        try:
            if args.if_empty and (existing := await order_count(engine)):
                print(f"orders already has {existing:,} rows; leaving the data as it is")
                return
            data = generate(args.orders, args.end_date, args.seed)
            counts = await load(engine, data, reset=args.reset)
        finally:
            await engine.dispose()
        width = max(map(len, counts))
        for name, count in counts.items():
            print(f"{name:<{width}}  {count:>7,}")

    asyncio.run(run())


if __name__ == "__main__":
    main()
