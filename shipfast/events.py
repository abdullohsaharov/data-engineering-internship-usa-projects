"""T5-T6: Tracking events and delivery metrics."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .parsing import parse_datetime


def read_events(folder) -> tuple[pd.DataFrame, dict]:
    """Read JSONL tracking events and remove invalid records and duplicates."""

    event_columns = ["event_id", "shipment_id", "type", "ts"]

    valid_types = {
        "picked_up",
        "in_transit",
        "out_for_delivery",
        "failed_attempt",
        "delivered",
    }

    events = []
    seen_ids = set()

    stats = {
        "files": 0,
        "lines": 0,
        "bad_lines": 0,
        "duplicates": 0,
        "events": 0,
    }

    folder = Path(folder)

    files = sorted(folder.glob("*.jsonl"), key=lambda path: path.name)

    stats["files"] = len(files)

    required_fields = [
        "event_id",
        "shipment_id",
        "type",
        "ts",
    ]

    for file_path in files:
        with file_path.open("r", encoding="utf-8") as file:
            for line in file:

                if not line.strip():
                    continue

                stats["lines"] += 1

                try:
                    record = json.loads(line)

                except json.JSONDecodeError:
                    stats["bad_lines"] += 1
                    continue

                if not isinstance(record, dict):
                    stats["bad_lines"] += 1
                    continue

                if any(field not in record for field in required_fields):
                    stats["bad_lines"] += 1
                    continue

                if any(
                    not isinstance(record[field], str)
                    or not record[field].strip()
                    for field in required_fields
                ):
                    stats["bad_lines"] += 1
                    continue

                if record["type"] not in valid_types:
                    stats["bad_lines"] += 1
                    continue

                try:
                    timestamp = parse_datetime(record["ts"])

                    if timestamp is None:
                        raise ValueError("Empty timestamp")

                except (ValueError, TypeError, OverflowError):
                    stats["bad_lines"] += 1
                    continue

                event_id = record["event_id"]

                if event_id in seen_ids:
                    stats["duplicates"] += 1
                    continue

                seen_ids.add(event_id)

                events.append({
                    "event_id": event_id,
                    "shipment_id": record["shipment_id"],
                    "type": record["type"],
                    "ts": timestamp,
                })

    result = pd.DataFrame(events, columns=event_columns)

    if not result.empty:
        result = result.sort_values(
            ["ts", "event_id"]
        ).reset_index(drop=True)

    stats["events"] = len(result)

    return result, stats

def delivery_metrics(clean: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """Calculate delivery metrics for every clean shipment."""

    columns = [
        "shipment_id",
        "delivered_at",
        "transit_hours",
        "on_time",
    ]

    delivered_events = {}

    for event in events.itertuples(index=False):
        if event.type != "delivered":
            continue

        if pd.isna(event.ts):
            continue

        delivered_events.setdefault(event.shipment_id, []).append(event.ts)

    for timestamps in delivered_events.values():
        timestamps.sort()

    results = []

    ordered_clean = clean.sort_values("shipment_id")

    for shipment in ordered_clean.itertuples(index=False):

        shipment_id = shipment.shipment_id
        created_at = shipment.created_at
        promised_date = shipment.promised_date
        status = str(shipment.status).strip().casefold()

        delivered_at = None
        transit_hours = None
        on_time = None

        if status != "cancelled" and not pd.isna(created_at):

            timestamps = delivered_events.get(shipment_id, [])

            valid_deliveries = [
                timestamp
                for timestamp in timestamps
                if timestamp >= created_at
            ]

            if valid_deliveries:

                delivered_at = valid_deliveries[0]

                if isinstance(delivered_at, pd.Timestamp):
                    delivered_at = delivered_at.to_pydatetime()

                duration = delivered_at - created_at

                transit_hours = round(
                    duration.total_seconds() / 3600,
                    2,
                )

                if promised_date is not None and not pd.isna(promised_date):
                    on_time = delivered_at.date() <= promised_date

        results.append({
            "shipment_id": shipment_id,
            "delivered_at": delivered_at,
            "transit_hours": transit_hours,
            "on_time": on_time,
        })

    result = pd.DataFrame({
        column: pd.Series(
            [row[column] for row in results],
            dtype=object,
        )
        for column in columns
    })

    return result
