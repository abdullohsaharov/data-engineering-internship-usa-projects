"""T4: Shipment data cleaning."""

from __future__ import annotations

import json
import pathlib

import pandas as pd

from .parsing import (
    normalize_phone,
    parse_amount,
    parse_date,
    parse_datetime,
    parse_weight,
)


CLEAN_COLUMNS = [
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


def load_reference(data_dir) -> tuple[list[dict], dict]:
    """Load carriers and cities reference data."""

    directory = pathlib.Path(data_dir)

    carriers = json.loads(
        (directory / "carriers.json").read_text(encoding="utf-8")
    )["carriers"]

    cities = json.loads(
        (directory / "cities.json").read_text(encoding="utf-8")
    )

    return carriers, cities


def read_shipments(path) -> pd.DataFrame:
    """Read shipment CSV without converting empty strings to NaN."""

    return pd.read_csv(
        path,
        dtype=str,
        keep_default_na=False,
        encoding="utf-8",
    )


def clean_shipments(
    raw: pd.DataFrame,
    carriers: list[dict],
    cities: dict,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Clean shipment records and return clean and rejected DataFrames."""

    # Build a set of valid carrier codes.
    # Inactive carriers are also valid.
    valid_carriers = {
        str(carrier.get("code", "")).strip().upper()
        for carrier in carriers
    }

    # Build a city lookup using canonical names and aliases.
    city_lookup = {}

    for canonical, aliases in cities.items():
        city_lookup[canonical.strip().casefold()] = canonical

        for alias in aliases:
            city_lookup[alias.strip().casefold()] = canonical

    clean_rows = []
    rejected_rows = []

    def reject(row_number, shipment_id, reason):
        rejected_rows.append({
            "row": row_number,
            "shipment_id": shipment_id,
            "reason": reason,
        })

    # STEP 1 and STEP 2:
    # Reject missing IDs and keep only the latest shipment version.

    latest_versions = {}

    for row_number, record in enumerate(
        raw.to_dict(orient="records"),
        start=1,
    ):
        shipment_id = str(record.get("shipment_id") or "").strip()

        if not shipment_id:
            reject(row_number, "", "MISSING_ID")
            continue

        updated_at = parse_datetime(record["updated_at"])

        previous = latest_versions.get(shipment_id)

        # >= means that the later row wins when timestamps are equal.
        if previous is None or updated_at >= previous[0]:
            latest_versions[shipment_id] = (
                updated_at,
                row_number,
                record,
            )

    valid_statuses = {
        "created",
        "in_transit",
        "delivered",
        "cancelled",
        "lost",
    }

    # STEP 3: Validate the latest version of each shipment.

    for shipment_id, (updated_at, row_number, record) in (
        latest_versions.items()
    ):

        # 1. Validate dates.
        try:
            created_at = parse_datetime(record["created_at"])

            promised_date = parse_date(record["promised_date"])

            if created_at is None:
                raise ValueError("Missing creation date")

        except (ValueError, TypeError):
            reject(row_number, shipment_id, "BAD_DATE")
            continue

        # 2. Validate weight.
        try:
            weight_kg = parse_weight(record["weight_kg"])

            if weight_kg is None or weight_kg <= 0:
                raise ValueError("Invalid weight")

        except (ValueError, TypeError):
            reject(row_number, shipment_id, "BAD_WEIGHT")
            continue

        # 3. Validate cost.
        try:
            cost = parse_amount(record["cost"])

            if cost is None or cost <= 0:
                raise ValueError("Invalid cost")

        except (ValueError, TypeError):
            reject(row_number, shipment_id, "BAD_COST")
            continue

        # 4. Validate carrier.
        carrier_code = record["carrier_code"].strip().upper()

        if carrier_code not in valid_carriers:
            reject(row_number, shipment_id, "UNKNOWN_CARRIER")
            continue

        # 5. Validate cities.
        origin_input = record["origin_city"].strip().casefold()
        dest_input = record["dest_city"].strip().casefold()

        origin_city = city_lookup.get(origin_input)
        dest_city = city_lookup.get(dest_input)

        if origin_city is None or dest_city is None:
            reject(row_number, shipment_id, "UNKNOWN_CITY")
            continue

        # 6. Validate status.
        status = (
            record["status"]
            .strip()
            .lower()
            .replace("-", "_")
            .replace(" ", "_")
        )

        if status == "canceled":
            status = "cancelled"

        if status not in valid_statuses:
            reject(row_number, shipment_id, "BAD_STATUS")
            continue

        # If everything is valid, save the cleaned shipment.
        clean_rows.append({
            "shipment_id": shipment_id,
            "customer_phone": normalize_phone(
                record["customer_phone"]
            ),
            "carrier_code": carrier_code,
            "origin_city": origin_city,
            "dest_city": dest_city,
            "created_at": created_at,
            "promised_date": promised_date,
            "weight_kg": weight_kg,
            "cost": cost,
            "currency": record["currency"].strip().upper(),
            "status": status,
            "updated_at": updated_at,
        })

    # Sort clean shipments by shipment_id.
    clean_rows.sort(key=lambda row: row["shipment_id"])

    # Sort rejected shipments by original CSV row number.
    rejected_rows.sort(key=lambda row: row["row"])

    clean = pd.DataFrame(clean_rows, columns=CLEAN_COLUMNS)

    rejects = pd.DataFrame(
        rejected_rows,
        columns=["row", "shipment_id", "reason"],
    )

    return clean, rejects
