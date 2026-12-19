"""T7: Client for the ShipFast partner API."""

from __future__ import annotations

import datetime as dt
import time

import requests


class ApiError(Exception):
    """Raised when the partner API request fails."""

    def __init__(self, status, message=""):
        super().__init__(f"API error {status}: {message}")
        self.status = status


class ApiClient:
    RETRY_STATUSES = {429, 500, 502, 503, 504}

    def __init__(
        self,
        base_url,
        api_key,
        timeout=2.0,
        max_retries=4,
        backoff=0.5,
        sleep=time.sleep,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff
        self.sleep = sleep

        self._rates_cache = {}

    def get_json(self, path, params=None):
        """Send GET request with retry and exponential backoff."""

        url = f"{self.base_url}/{path.lstrip('/')}"
        headers = {"X-API-Key": self.api_key}

        for retry_number in range(self.max_retries + 1):

            try:
                response = requests.get(
                    url,
                    headers=headers,
                    params=params,
                    timeout=self.timeout,
                )

            except (requests.Timeout, requests.ConnectionError) as error:
                if retry_number >= self.max_retries:
                    raise ApiError(None, str(error)) from error

                wait_seconds = self.backoff * (2 ** retry_number)
                self.sleep(wait_seconds)
                continue

            status = response.status_code

            if status == 200:
                try:
                    return response.json()
                except ValueError as error:
                    raise ApiError(status, "Invalid JSON response") from error

            if status in self.RETRY_STATUSES:

                if retry_number >= self.max_retries:
                    raise ApiError(status, getattr(response, "text", ""))

                retry_after = response.headers.get("Retry-After")

                if retry_after is not None:
                    try:
                        wait_seconds = max(0.0, float(retry_after))
                    except (TypeError, ValueError):
                        wait_seconds = self.backoff * (2 ** retry_number)
                else:
                    wait_seconds = self.backoff * (2 ** retry_number)

                self.sleep(wait_seconds)
                continue

            # Other HTTP errors are not retried.
            raise ApiError(status, getattr(response, "text", ""))

        raise ApiError(None, "Maximum retries exceeded")

    def get_rates(self, day: dt.date) -> dict:
        """Get exchange rates, falling back up to seven days."""

        if day in self._rates_cache:
            return self._rates_cache[day]

        for offset in range(8):
            candidate_day = day - dt.timedelta(days=offset)

            if candidate_day in self._rates_cache:
                rates = self._rates_cache[candidate_day]
                self._rates_cache[day] = rates
                return rates

            try:
                response = self.get_json(
                    "/rates",
                    params={"date": candidate_day.isoformat()},
                )

            except ApiError as error:
                if error.status == 404:
                    continue

                raise

            rates = response["rates"]

            self._rates_cache[candidate_day] = rates
            self._rates_cache[day] = rates

            return rates

        raise ApiError(
            404,
            f"No exchange rates found for {day} or the previous seven days",
        )

    def get_rate(self, day: dt.date, currency: str) -> float:
        """Return units of currency per one USD."""

        currency = currency.strip().upper()

        if currency == "USD":
            return 1.0

        rates = self.get_rates(day)

        return float(rates[currency])

    def get_all_customers(self) -> list:
        """Download all customers using API pagination."""

        customers = []
        page = 1
        visited_pages = set()

        while page is not None:

            if page in visited_pages:
                raise ApiError(None, "Repeated customer page")

            visited_pages.add(page)

            response = self.get_json(
                "/customers",
                params={"page": page},
            )

            customers.extend(response["items"])

            page = response["next_page"]

        return customers  
