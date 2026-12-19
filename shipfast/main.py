"""T10: Complete ShipFast data engineering pipeline."""

from __future__ import annotations

import argparse
import json
import sys

from pathlib import Path

import pandas as pd

from .cleaning import (
    load_reference,
    read_shipments,
    clean_shipments,
)

from .events import (
    read_events,
    delivery_metrics,
)

from .api import ApiClient
from .report import carrier_report
from .load import load_shipments


def is_missing(value):
    """Check whether a value is missing."""

    if value is None:
        return True

    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def format_datetime(value):
    """Format datetime for CSV output."""

    if is_missing(value):
        return ""

    if isinstance(value, pd.Timestamp):
        value = value.to_pydatetime()

    return value.strftime("%Y-%m-%d %H:%M:%S")


def format_date(value):
    """Format date for CSV output."""

    if is_missing(value):
        return ""

    return value.strftime("%Y-%m-%d")


def write_outputs(
    out_dir: Path,
    clean: pd.DataFrame,
    rejects: pd.DataFrame,
    metrics: pd.DataFrame,
    report: pd.DataFrame,
):
    """Write the four CSV output files."""

    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Clean shipments
    clean_export = clean.copy()

    clean_export["created_at"] = clean_export["created_at"].map(
        format_datetime
    )

    clean_export["updated_at"] = clean_export["updated_at"].map(
        format_datetime
    )

    clean_export["promised_date"] = clean_export["promised_date"].map(
        format_date
    )

    clean_export["weight_kg"] = clean_export["weight_kg"].map(
        lambda x: "" if is_missing(x) else f"{float(x):.3f}"
    )

    clean_export["cost"] = clean_export["cost"].map(
        lambda x: "" if is_missing(x) else f"{x:.2f}"
    )

    clean_export.to_csv(
        out_dir / "clean_shipments.csv",
        index=False,
    )

    # 2. Rejected shipments
    rejects.to_csv(
        out_dir / "rejects.csv",
        index=False,
    )

    # 3. Delivery metrics
    metrics_export = metrics.copy()

    metrics_export["delivered_at"] = (
        metrics_export["delivered_at"].map(format_datetime)
    )

    metrics_export["transit_hours"] = (
        metrics_export["transit_hours"].map(
            lambda x: "" if is_missing(x) else f"{float(x):.2f}"
        )
    )

    metrics_export["on_time"] = (
        metrics_export["on_time"].map(
            lambda x: (
                ""
                if is_missing(x)
                else "true" if bool(x) else "false"
            )
        )
    )

    metrics_export.to_csv(
        out_dir / "delivery_metrics.csv",
        index=False,
    )

    # 4. Carrier report
    report_export = report.copy()

    report_export["on_time_rate"] = (
        report_export["on_time_rate"].map(
            lambda x: "" if is_missing(x) else f"{float(x):.4f}"
        )
    )

    report_export["avg_transit_hours"] = (
        report_export["avg_transit_hours"].map(
            lambda x: "" if is_missing(x) else f"{float(x):.2f}"
        )
    )

    report_export["revenue_usd"] = (
        report_export["revenue_usd"].map(
            lambda x: "" if is_missing(x) else f"{float(x):.2f}"
        )
    )

    report_export.to_csv(
        out_dir / "carrier_report.csv",
        index=False,
    )


def main(argv=None) -> int:

    parser = argparse.ArgumentParser(
        description="ShipFast Data Engineering Pipeline"
    )

    parser.add_argument("--data", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--api-url", required=True)
    parser.add_argument("--api-key", required=True)
    parser.add_argument("--dsn", help="Optional PostgreSQL connection")

    args = parser.parse_args(argv)

    data_dir = Path(args.data)
    out_dir = Path(args.out)

    print("Starting CargoFlow pipeline...")

    # STEP 1: Read reference data and shipments.
    print("\n[1/6] Loading shipment data...")

    carriers, cities = load_reference(data_dir)

    raw = read_shipments(
        data_dir / "shipments.csv"
    )

    clean, rejects = clean_shipments(
        raw,
        carriers,
        cities,
    )

    print("Rows read:", len(raw))
    print("Clean shipments:", len(clean))
    print("Rejected shipments:", len(rejects))

    # STEP 2: Read tracking events.
    print("\n[2/6] Reading tracking events...")

    events, event_stats = read_events(
        data_dir / "events"
    )

    print("Valid events:", len(events))
    print("Bad lines:", event_stats["bad_lines"])
    print("Duplicates:", event_stats["duplicates"])

    # STEP 3: Calculate delivery metrics.
    print("\n[3/6] Calculating delivery metrics...")

    metrics = delivery_metrics(
        clean,
        events,
    )

    print("Metric rows:", len(metrics))

    # STEP 4: Connect to API and generate carrier report.
    print("\n[4/6] Generating carrier report...")

    client = ApiClient(
        base_url=args.api_url,
        api_key=args.api_key,
    )

    report = carrier_report(
        clean,
        metrics,
        carriers,
        client.get_rate,
    )

    print("Carriers processed:", len(report))
    print("USD revenue:", round(report["revenue_usd"].sum(), 2))

    # STEP 5: Download customer data.
    print("\n[5/6] Downloading customers...")

    customers = client.get_all_customers()

    print("Customers downloaded:", len(customers))

    # Optional PostgreSQL loading.
    if args.dsn:
        print("\nLoading shipments into PostgreSQL...")

        load_shipments(
            clean,
            args.dsn,
        )

        print("PostgreSQL loading completed.")

    # STEP 6: Write output files.
    print("\n[6/6] Writing output files...")

    write_outputs(
        out_dir,
        clean,
        rejects,
        metrics,
        report,
    )

    # Rejection counts.
    rejects_by_reason = {
        str(reason): int(count)
        for reason, count in (
            rejects["reason"].value_counts().sort_index().items()
        )
    }

    # Create summary JSON.
    summary = {
        "rows_read": len(raw),
        "clean": len(clean),
        "rejected": len(rejects),
        "rejects_by_reason": rejects_by_reason,
        "events": {
            key: int(value)
            for key, value in event_stats.items()
        },
        "customers": len(customers),
    }

    with (out_dir / "summary.json").open(
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            summary,
            file,
            indent=2,
        )

    print("\n" + "=" * 45)
    print("CARGOFLOW PIPELINE COMPLETED SUCCESSFULLY")
    print("=" * 45)

    print("Output directory:", out_dir.resolve())
    print("Total output files: 5")

    return 0


if __name__ == "__main__":
    sys.exit(main())
