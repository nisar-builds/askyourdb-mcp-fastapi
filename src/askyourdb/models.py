"""Database models.

Retail tables hold the fake shop data that users ask questions about.
App tables (query_log and ask_history) belong to the app itself and are
never granted to the read-only role.

Every table and column has a comment. The comments end up in the schema summary
the model reads, so keep them short and specific.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

Money = Numeric(12, 2)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# --- Retail data ---------------------------------------------------------------


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = {"comment": "Product categories, e.g. Mobile Phones or Kitchen."}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="Category id.")
    name: Mapped[str] = mapped_column(String(80), unique=True, comment="Category name.")
    description: Mapped[str] = mapped_column(String(255), comment="Short description of the category.")


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("unit_price >= 0", name="unit_price_positive"),
        CheckConstraint("cost_price >= 0", name="cost_price_positive"),
        {"comment": "Products the shop sells. Prices are in USD."},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="Product id.")
    sku: Mapped[str] = mapped_column(String(32), unique=True, comment="Stock keeping unit, unique product code.")
    name: Mapped[str] = mapped_column(String(160), comment="Product name.")
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id"), index=True, comment="Category of the product (categories.id)."
    )
    brand: Mapped[str] = mapped_column(String(80), comment="Brand name (fictional).")
    unit_price: Mapped[Decimal] = mapped_column(Money, comment="Current list price in USD.")
    cost_price: Mapped[Decimal] = mapped_column(Money, comment="What the shop pays per unit, in USD.")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, comment="False when the product is discontinued.")
    created_at: Mapped[date] = mapped_column(Date, comment="Date the product was added to the catalogue.")


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (
        CheckConstraint("segment IN ('consumer', 'business', 'vip')", name="segment_valid"),
        {"comment": "People and businesses that have placed at least one order."},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="Customer id.")
    first_name: Mapped[str] = mapped_column(String(60), comment="First name.")
    last_name: Mapped[str] = mapped_column(String(60), comment="Last name.")
    email: Mapped[str] = mapped_column(String(160), unique=True, comment="Email address. Personal data (PII).")
    phone: Mapped[str] = mapped_column(String(32), comment="Phone number. Personal data (PII).")
    city: Mapped[str] = mapped_column(String(80), index=True, comment="Home city, e.g. Karachi or Dubai.")
    country: Mapped[str] = mapped_column(String(60), index=True, comment="Home country, e.g. Pakistan.")
    segment: Mapped[str] = mapped_column(String(16), comment="Customer segment: consumer, business or vip.")
    signup_date: Mapped[date] = mapped_column(Date, comment="Date the customer account was created.")


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'paid', 'shipped', 'delivered', 'cancelled')", name="status_valid"),
        CheckConstraint("channel IN ('web', 'mobile_app', 'store')", name="channel_valid"),
        {"comment": "Customer orders. One row per order; line items are in order_items."},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="Order id.")
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id"), index=True, comment="Customer who placed the order (customers.id)."
    )
    order_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, comment="When the order was placed (UTC)."
    )
    status: Mapped[str] = mapped_column(
        String(16), index=True, comment="Order status: pending, paid, shipped, delivered or cancelled."
    )
    channel: Mapped[str] = mapped_column(String(16), comment="Sales channel: web, mobile_app or store.")
    ship_city: Mapped[str] = mapped_column(String(80), index=True, comment="City the order was shipped to.")
    ship_country: Mapped[str] = mapped_column(String(60), comment="Country the order was shipped to.")
    shipping_fee: Mapped[Decimal] = mapped_column(Money, comment="Shipping charged to the customer, USD.")
    total_amount: Mapped[Decimal] = mapped_column(
        Money, comment="Order total in USD: sum of order_items.line_total plus shipping_fee. Revenue."
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("discount >= 0 AND discount < 1", name="discount_range"),
        {"comment": "Line items of each order: which product, how many, at what price."},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="Order item id.")
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True, comment="Order this line belongs to (orders.id)."
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id"), index=True, comment="Product sold (products.id)."
    )
    quantity: Mapped[int] = mapped_column(Integer, comment="Units sold.")
    unit_price: Mapped[Decimal] = mapped_column(Money, comment="Price per unit at the time of sale, USD.")
    discount: Mapped[Decimal] = mapped_column(Numeric(4, 2), comment="Discount as a fraction, e.g. 0.10 means 10% off.")
    line_total: Mapped[Decimal] = mapped_column(Money, comment="quantity * unit_price * (1 - discount), USD.")


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint(
            "method IN ('card', 'cash_on_delivery', 'bank_transfer', 'mobile_wallet')", name="method_valid"
        ),
        CheckConstraint("status IN ('pending', 'captured', 'failed', 'refunded')", name="status_valid"),
        {"comment": "Payments made against orders."},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="Payment id.")
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True, comment="Order paid for (orders.id)."
    )
    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="When the payment was made; null while pending."
    )
    amount: Mapped[Decimal] = mapped_column(Money, comment="Amount in USD.")
    method: Mapped[str] = mapped_column(
        String(24), comment="Payment method: card, cash_on_delivery, bank_transfer or mobile_wallet."
    )
    status: Mapped[str] = mapped_column(String(16), comment="Payment status: pending, captured, failed or refunded.")


class Return(Base):
    __tablename__ = "returns"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("status IN ('requested', 'approved', 'rejected', 'refunded')", name="status_valid"),
        {"comment": "Items customers sent back. One row per returned order line."},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="Return id.")
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True, comment="Order the item came from (orders.id)."
    )
    order_item_id: Mapped[int] = mapped_column(
        ForeignKey("order_items.id", ondelete="CASCADE"), index=True, comment="Returned line (order_items.id)."
    )
    return_date: Mapped[date] = mapped_column(Date, index=True, comment="Date the return was requested.")
    quantity: Mapped[int] = mapped_column(Integer, comment="Units returned.")
    reason: Mapped[str] = mapped_column(
        String(40), comment="Reason: damaged, wrong_item, not_as_described, changed_mind or late_delivery."
    )
    status: Mapped[str] = mapped_column(String(16), comment="Return status: requested, approved, rejected or refunded.")
    refund_amount: Mapped[Decimal] = mapped_column(Money, comment="Amount refunded in USD (0 if not refunded).")


RETAIL_TABLES: tuple[str, ...] = (
    "categories",
    "products",
    "customers",
    "orders",
    "order_items",
    "payments",
    "returns",
)


# --- App tables (owner role only) ------------------------------------------------


class QueryLog(Base):
    __tablename__ = "query_log"
    __table_args__ = (
        Index("ix_query_log_created_at", "created_at"),
        {"comment": "Every SQL query the app ran or blocked, with timing. Not visible to the reader role."},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="Log id.")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="When the query was received."
    )
    source: Mapped[str] = mapped_column(String(16), comment="Where it came from: mcp, agent or api.")
    sql_text: Mapped[str] = mapped_column(Text, comment="SQL as submitted.")
    executed_sql: Mapped[str | None] = mapped_column(Text, comment="SQL actually run after safety rewrites.")
    status: Mapped[str] = mapped_column(String(16), comment="ok, blocked, error or timeout.")
    reason: Mapped[str | None] = mapped_column(Text, comment="Why it was blocked or failed.")
    duration_ms: Mapped[int | None] = mapped_column(Integer, comment="Execution time in milliseconds.")
    row_count: Mapped[int | None] = mapped_column(Integer, comment="Rows returned.")


# JSONB on Postgres, plain JSON elsewhere (SQLite in tests).
Json = JSON().with_variant(JSONB(), "postgresql")


class AskHistory(Base):
    __tablename__ = "ask_history"
    __table_args__ = (
        Index("ix_ask_history_created_at", "created_at"),
        CheckConstraint("status IN ('ok', 'blocked', 'no_answer', 'refused', 'error')", name="status_valid"),
        CheckConstraint("mode IN ('normal', 'hard')", name="mode_valid"),
        {"comment": "Every question asked through /ask, with the answer, result and cost. Owner role only."},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="History id.")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="When the question was asked."
    )
    question: Mapped[str] = mapped_column(Text, comment="The question as typed.")
    provider: Mapped[str] = mapped_column(String(32), comment="LLM provider: anthropic or openai.")
    model: Mapped[str] = mapped_column(String(80), comment="Model that gave the final answer.")
    mode: Mapped[str] = mapped_column(String(16), comment="normal or hard.")
    status: Mapped[str] = mapped_column(String(16), comment="ok, blocked, no_answer, refused or error.")
    answer: Mapped[str] = mapped_column(Text, comment="Answer text shown to the user.")
    sql: Mapped[str | None] = mapped_column(Text, comment="Final SQL that produced the result.")
    result: Mapped[dict[str, Any]] = mapped_column(
        Json, comment="Columns, rows, chart, tool calls and any safety block, as returned by /ask."
    )
    row_count: Mapped[int] = mapped_column(Integer, default=0, comment="Rows in the final result.")
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, comment="Uncached input tokens.")
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0, comment="Input tokens written to cache.")
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0, comment="Input tokens read from cache.")
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, comment="Output tokens, reasoning included.")
    cost_usd: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 6), comment="Cost in USD from config/prices.toml; null if the model has no price."
    )
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, comment="Total time to answer in milliseconds.")
