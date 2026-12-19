"""T8: Carrier performance and revenue report."""

from __future__ import annotations

from decimal import Decimal
import pandas as pd


REPORT_COLUMNS = [
    "carrier_code",
    "carrier_name",
    "shipments",
    "delivered",
    "on_time_rate",
    "avg_transit_hours",
    "revenue_usd",
]


def carrier_report(
    clean: pd.DataFrame,
    metrics: pd.DataFrame,
    carriers: list[dict],
    get_rate,
) -> pd.DataFrame:
    """Build one performance and revenue row for every carrier."""

    def is_missing(value):
        if value is None:
            return True
        try:
            return bool(pd.isna(value))
        except (TypeError, ValueError):
            return False

    # Match delivery metrics to shipments using shipment_id.
    metrics_by_id = {
        row.shipment_id: row
        for row in metrics.itertuples(index=False)
    }

    # Group non-cancelled shipments by carrier.
    shipments_by_carrier = {}

    for shipment in clean.itertuples(index=False):
        if str(shipment.status).strip().casefold() == "cancelled":
            continue

        code = str(shipment.carrier_code).strip().upper()

        shipments_by_carrier.setdefault(code, []).append(shipment)

    report_rows = []

    for carrier in carriers:
        code = str(carrier["code"]).strip().upper()
        name = carrier["name"]

        shipments = shipments_by_carrier.get(code, [])

        shipment_count = len(shipments)
        delivered_count = 0

        valid_on_time = 0
        on_time_count = 0

        transit_times = []
        revenue = Decimal("0")

        for shipment in shipments:

            metric = metrics_by_id.get(shipment.shipment_id)

            # Delivery and on-time metrics.
            if metric is not None:

                if not is_missing(metric.delivered_at):
                    delivered_count += 1

                    if not is_missing(metric.transit_hours):
                        transit_times.append(
                            float(metric.transit_hours)
                        )

                if not is_missing(metric.on_time):
                    valid_on_time += 1

                    if bool(metric.on_time):
                        on_time_count += 1

            # Convert shipment revenue into USD.
            day = shipment.created_at.date()
            currency = str(shipment.currency).strip().upper()

            rate = Decimal(str(get_rate(day, currency)))

            if rate <= 0:
                raise ValueError(
                    f"Invalid exchange rate for {currency}: {rate}"
                )

            cost = Decimal(str(shipment.cost))
            revenue += cost / rate

        # Calculate final metrics.
        on_time_rate = (
            round(on_time_count / valid_on_time, 4)
            if valid_on_time
            else None
        )

        avg_transit_hours = (
            round(sum(transit_times) / len(transit_times), 2)
            if transit_times
            else None
        )

        revenue_usd = float(
            revenue.quantize(Decimal("0.01"))
        )

        report_rows.append({
            "carrier_code": code,
            "carrier_name": name,
            "shipments": shipment_count,
            "delivered": delivered_count,
            "on_time_rate": on_time_rate,
            "avg_transit_hours": avg_transit_hours,
            "revenue_usd": revenue_usd,
        })

    result = pd.DataFrame(report_rows, columns=REPORT_COLUMNS)

    # Preserve Python None instead of converting missing values to NaN.
    result["on_time_rate"] = pd.Series(
        [row["on_time_rate"] for row in report_rows],
        dtype=object,
    )

    result["avg_transit_hours"] = pd.Series(
        [row["avg_transit_hours"] for row in report_rows],
        dtype=object,
    )

    return result.sort_values(
        "carrier_code"
    ).reset_index(drop=True)
