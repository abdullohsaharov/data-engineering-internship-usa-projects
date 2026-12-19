"""T1-T3: Data parsing helpers."""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, InvalidOperation


def parse_amount(value) -> Decimal | None:
    """T1. Parse money into Decimal with exactly two decimal places."""

    if value is None:
        return None

    if isinstance(value, str) and value.strip().casefold() in {
        "", "-", "n/a", "na", "null", "none"
    }:
        return None

    if isinstance(value, bool):
        raise ValueError("Invalid amount")

    if isinstance(value, int):
        amount = Decimal(value)

    elif isinstance(value, Decimal):
        if not value.is_finite() or value.as_tuple().exponent < -2:
            raise ValueError("Invalid amount")
        amount = value

    elif isinstance(value, str):
        text = "".join(char for char in value if not char.isspace())
        text = text.replace("$", "")

        text = re.sub(
            r"so'm|som|UZS|USD|KZT",
            "",
            text,
            flags=re.IGNORECASE,
        )

        sign = ""
        if text.startswith("-"):
            sign = "-"
            text = text[1:]

        if not text:
            raise ValueError("Invalid amount")

        def valid_grouping(number: str, separator: str) -> bool:
            groups = number.split(separator)

            return (
                1 <= len(groups[0]) <= 3
                and all(group.isascii() and group.isdigit() for group in groups)
                and all(len(group) == 3 for group in groups[1:])
            )

        if "." in text and "," in text:
            decimal_sep = max((".", ","), key=text.rfind)
            thousands_sep = "," if decimal_sep == "." else "."

            if text.count(decimal_sep) != 1:
                raise ValueError("Invalid amount")

            integer_part, fractional_part = text.rsplit(decimal_sep, 1)

            if (
                not fractional_part.isascii()
                or not fractional_part.isdigit()
                or len(fractional_part) not in (1, 2)
            ):
                raise ValueError("Invalid amount")

            if thousands_sep in integer_part:
                if not valid_grouping(integer_part, thousands_sep):
                    raise ValueError("Invalid amount")
                integer_part = integer_part.replace(thousands_sep, "")
            elif not integer_part.isascii() or not integer_part.isdigit():
                raise ValueError("Invalid amount")

            normalized = integer_part + "." + fractional_part

        elif "." in text or "," in text:
            separator = "." if "." in text else ","
            count = text.count(separator)

            if count == 1:
                integer_part, fractional_part = text.split(separator)

                if (
                    not integer_part.isascii()
                    or not integer_part.isdigit()
                    or not fractional_part.isascii()
                    or not fractional_part.isdigit()
                ):
                    raise ValueError("Invalid amount")

                if len(fractional_part) in (1, 2):
                    normalized = integer_part + "." + fractional_part

                elif len(fractional_part) == 3:
                    if not valid_grouping(text, separator):
                        raise ValueError("Invalid amount")
                    normalized = text.replace(separator, "")

                else:
                    raise ValueError("Invalid amount")

            else:
                if not valid_grouping(text, separator):
                    raise ValueError("Invalid amount")
                normalized = text.replace(separator, "")

        else:
            if not text.isascii() or not text.isdigit():
                raise ValueError("Invalid amount")
            normalized = text

        try:
            amount = Decimal(sign + normalized)
        except InvalidOperation:
            raise ValueError("Invalid amount") from None

    else:
        raise ValueError("Invalid amount")

    try:
        return amount.quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError("Invalid amount") from None


def parse_datetime(value) -> dt.datetime | None:
    """Parse timestamps and return naive Tashkent local time (UTC+5)."""

    if value is None:
        return None

    if not isinstance(value, str):
        raise ValueError("Invalid datetime")

    text = value.strip()

    if not text:
        return None

    tashkent_tz = dt.timezone(dt.timedelta(hours=5))

    # Unix epoch seconds (9-11 digits).
    if text.isascii() and text.isdigit() and 9 <= len(text) <= 11:
        try:
            timestamp = dt.datetime.fromtimestamp(
                int(text), tz=dt.timezone.utc
            )
            return timestamp.astimezone(tashkent_tz).replace(tzinfo=None)
        except (OverflowError, OSError, ValueError):
            raise ValueError("Invalid datetime") from None

    # Timezone-aware timestamps.
    aware_pattern = (
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}[ T]"
        r"[0-9]{2}:[0-9]{2}(?::[0-9]{2})?"
        r"(?:Z|[+-][0-9]{2}:[0-9]{2})"
    )

    if re.fullmatch(aware_pattern, text):
        try:
            normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
            parsed = dt.datetime.fromisoformat(normalized)

            return parsed.astimezone(tashkent_tz).replace(tzinfo=None)

        except ValueError:
            raise ValueError("Invalid datetime") from None

    # Local Tashkent timestamps without a timezone.
    formats = [
        (
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}[ T]"
            r"[0-9]{2}:[0-9]{2}:[0-9]{2}",
            "%Y-%m-%d %H:%M:%S",
        ),
        (
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}[ T]"
            r"[0-9]{2}:[0-9]{2}",
            "%Y-%m-%d %H:%M",
        ),
        (
            r"[0-9]{2}\.[0-9]{2}\.[0-9]{4} "
            r"[0-9]{2}:[0-9]{2}:[0-9]{2}",
            "%d.%m.%Y %H:%M:%S",
        ),
        (
            r"[0-9]{2}\.[0-9]{2}\.[0-9]{4} "
            r"[0-9]{2}:[0-9]{2}",
            "%d.%m.%Y %H:%M",
        ),
        (
            r"[0-9]{2}/[0-9]{2}/[0-9]{4} "
            r"[0-9]{2}:[0-9]{2}:[0-9]{2}",
            "%m/%d/%Y %H:%M:%S",
        ),
        (
            r"[0-9]{2}/[0-9]{2}/[0-9]{4} "
            r"[0-9]{2}:[0-9]{2}",
            "%m/%d/%Y %H:%M",
        ),
    ]

    for pattern, date_format in formats:
        if re.fullmatch(pattern, text):
            try:
                return dt.datetime.strptime(
                    text.replace("T", " "),
                    date_format,
                )
            except ValueError:
                raise ValueError("Invalid datetime") from None

    raise ValueError("Invalid datetime")


def parse_date(value) -> dt.date | None:
    """Parse YYYY-MM-DD, DD.MM.YYYY or MM/DD/YYYY."""

    if value is None:
        return None

    if not isinstance(value, str):
        raise ValueError("Invalid date")

    text = value.strip()

    if not text:
        return None

    formats = [
        (r"[0-9]{4}-[0-9]{2}-[0-9]{2}", "%Y-%m-%d"),
        (r"[0-9]{2}\.[0-9]{2}\.[0-9]{4}", "%d.%m.%Y"),
        (r"[0-9]{2}/[0-9]{2}/[0-9]{4}", "%m/%d/%Y"),
    ]

    for pattern, date_format in formats:
        if re.fullmatch(pattern, text):
            try:
                return dt.datetime.strptime(text, date_format).date()
            except ValueError:
                raise ValueError("Invalid date") from None

    raise ValueError("Invalid date")


def parse_weight(value) -> float | None:
    """Parse a weight and convert it to kilograms, rounded to 3 decimals."""

    if value is None:
        return None

    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
    elif isinstance(value, bool):
        raise ValueError("Invalid weight")
    elif isinstance(value, (int, float, Decimal)):
        text = str(value)
    else:
        raise ValueError("Invalid weight")

    pattern = r"([+-]?[0-9]+(?:[.,][0-9]+)?)\s*(kg|g)?"

    match = re.fullmatch(pattern, text, flags=re.IGNORECASE)

    if not match:
        raise ValueError("Invalid weight")

    number, unit = match.groups()

    try:
        weight = Decimal(number.replace(",", "."))

        if unit and unit.casefold() == "g":
            weight /= Decimal("1000")

        return float(weight.quantize(Decimal("0.001")))

    except InvalidOperation:
        raise ValueError("Invalid weight") from None




def normalize_phone(value) -> str | None:
    """Normalize an Uzbek phone number into +998XXXXXXXXX."""

    if value is None:
        return None

    digits = re.sub(r"[^0-9]", "", str(value))

    if len(digits) == 12 and digits.startswith("998"):
        return "+" + digits

    if len(digits) == 9:
        return "+998" + digits

    if len(digits) == 10 and digits.startswith("8"):
        return "+998" + digits[1:]

    return None
