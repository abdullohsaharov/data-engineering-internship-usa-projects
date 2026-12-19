"""T9: Idempotent loading into PostgreSQL."""

from __future__ import annotations

from decimal import Decimal

import pandas as pd
import psycopg


DDL = """
CREATE SCHEMA IF NOT EXISTS shipfast;

CREATE TABLE IF NOT EXISTS shipfast.shipments (
    shipment_id    text PRIMARY KEY,
    customer_phone text,
    carrier_code   text NOT NULL,
    origin_city    text NOT NULL,
    dest_city      text NOT NULL,
    created_at     timestamp NOT NULL,
    promised_date  date,
    weight_kg      numeric(10,3) NOT NULL,
    cost           numeric(14,2) NOT NULL,
    currency       char(3) NOT NULL,
    status         text NOT NULL,
    updated_at     timestamp NOT NULL
);
"""


INSERT_SQL = """
INSERT INTO shipfast.shipments (
    shipment_id,
    customer_phone,
    carrier_code,
    origin_city,
    dest_city,
    created_at,
    promised_date,
    weight_kg,
    cost,
    currency,
    status,
    updated_at
)
VALUES (
    %s, %s, %s, %s, %s, %s,
    %s, %s, %s, %s, %s, %s
)
ON CONFLICT (shipment_id)
DO UPDATE SET
    customer_phone = EXCLUDED.customer_phone,
    carrier_code = EXCLUDED.carrier_code,
    origin_city = EXCLUDED.origin_city,
    dest_city = EXCLUDED.dest_city,
    created_at = EXCLUDED.created_at,
    promised_date = EXCLUDED.promised_date,
    weight_kg = EXCLUDED.weight_kg,
    cost = EXCLUDED.cost,
    currency = EXCLUDED.currency,
    status = EXCLUDED.status,
    updated_at = EXCLUDED.updated_at
WHERE EXCLUDED.updated_at > shipfast.shipments.updated_at;
"""


COLUMNS = [
    "shipment_id",
    "customer_phone",
    "carrier_code",
    "origin_city",
    "dest_city",
    "created_at",
    "promised_date",
    "weight_kg",
    "cost",
    "currency",
    "status",
    "updated_at",
]


def _database_value(value):
    """Convert pandas missing values to SQL NULL."""

    if value is None:
        return None

    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass

    return value


def load_shipments(clean, dsn: str) -> None:
    """Create the table and upsert cleaned shipment records."""

    records = []

    for values in clean[COLUMNS].itertuples(
        index=False,
        name=None,
    ):
        row = dict(zip(COLUMNS, values))

        records.append((
            _database_value(row["shipment_id"]),
            _database_value(row["customer_phone"]),
            _database_value(row["carrier_code"]),
            _database_value(row["origin_city"]),
            _database_value(row["dest_city"]),
            _database_value(row["created_at"]),
            _database_value(row["promised_date"]),
            Decimal(str(row["weight_kg"])),
            Decimal(str(row["cost"])),
            _database_value(row["currency"]),
            _database_value(row["status"]),
            _database_value(row["updated_at"]),
        ))

    with psycopg.connect(dsn) as connection:

        with connection.cursor() as cursor:

            # Create the schema and table.
            for statement in DDL.split(";"):
                if statement.strip():
                    cursor.execute(statement)

            # Insert or update shipments.
            if records:
                cursor.executemany(INSERT_SQL, records)

