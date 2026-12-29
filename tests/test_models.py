from askyourdb.models import RETAIL_TABLES, Base

APP_TABLES = {"query_log", "ask_history"}


def test_retail_and_app_tables_are_separate():
    assert set(Base.metadata.tables) == set(RETAIL_TABLES) | APP_TABLES
    assert not set(RETAIL_TABLES) & APP_TABLES


def test_every_table_and_column_has_a_comment():
    # The model reads these comments to understand the schema.
    missing = [
        f"{table.name}.{column.name}"
        for table in Base.metadata.tables.values()
        for column in table.columns
        if not column.comment
    ]
    missing += [table.name for table in Base.metadata.tables.values() if not table.comment]
    assert missing == []


def test_pii_columns_are_labelled():
    customers = Base.metadata.tables["customers"]
    assert "PII" in customers.c.email.comment
    assert "PII" in customers.c.phone.comment
