#!/usr/bin/env python3
"""Refresh MOVE BETTER Essentials' EGP reference price from the CBE dataset.

The provider-specific endpoint is pinned to the Central Bank of Egypt (CBE)
dataset, not Frankfurter's blended multi-provider feed. The returned CBE
reference rate is used as published/derived by that provider dataset. This is
a product-pricing reference only, not a payment or forex execution rate.

If the request fails, is malformed, or is older than the stored publication,
the script exits without changing rates.json.
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "rates.json"
BASE_PRICE_USD = Decimal("3.00")
SOURCE_URL = "https://api.frankfurter.dev/v2/providers/cbe/rate/USD/EGP"
SOURCE_PAGE = "https://www.cbe.org.eg/en/economic-research/statistics/cbe-exchange-rates"


def fetch_cbe_rate() -> dict:
    url = SOURCE_URL + "?" + urllib.parse.urlencode({"expand": "providers"})
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "MOVE-BETTER-Essentials-rate-updater/1.0",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError(f"Rate source returned HTTP {response.status}")
        payload = json.loads(response.read().decode("utf-8"))

    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected response: expected a single rate object")
    if payload.get("base") != "USD" or payload.get("quote") != "EGP":
        raise RuntimeError("Unexpected currency pair returned by rate source")

    rate = Decimal(str(payload.get("rate", "0")))
    rate_date = str(payload.get("date", ""))
    date.fromisoformat(rate_date)
    if rate <= 0:
        raise RuntimeError("Rate must be a positive number")

    # Provider-specific response should identify the CBE observation.
    providers = payload.get("providers")
    if not isinstance(providers, list) or not any(
        isinstance(item, dict) and str(item.get("key", "")).lower() == "cbe"
        for item in providers
    ):
        raise RuntimeError("Response did not identify CBE as its source")

    return {"rate": rate, "date": rate_date}


def main() -> int:
    try:
        result = fetch_cbe_rate()
        previous = {}
        if OUTPUT.exists():
            previous = json.loads(OUTPUT.read_text(encoding="utf-8"))

        previous_date = str(previous.get("conversion", {}).get("rate_date") or "")
        if previous_date:
            date.fromisoformat(previous_date)
            if result["date"] < previous_date:
                raise RuntimeError(
                    f"Refusing to replace newer stored rate ({previous_date}) "
                    f"with older source date ({result['date']})"
                )
            if result["date"] == previous_date:
                print(f"CBE rate is already current for {previous_date}; no update needed.")
                return 0

        egp_price = (BASE_PRICE_USD * result["rate"]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        document = {
            "product": "MOVE BETTER Essentials",
            "base_price": {"amount": "3.00", "currency": "USD"},
            "local_price": {
                "amount": format(egp_price, ".2f"),
                "currency": "EGP",
            },
            "conversion": {
                "base_currency": "USD",
                "quote_currency": "EGP",
                "rate": format(result["rate"], "f"),
                "rate_date": result["date"],
            },
            "source": {
                "name": "Central Bank of Egypt (CBE) published reference rate",
                "publisher_url": SOURCE_PAGE,
                "data_access": "CBE-specific provider dataset via Frankfurter API",
                "data_url": SOURCE_URL,
            },
            "updated_at_utc": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ).replace("+00:00", "Z"),
        }

        OUTPUT.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(
            f"Updated: $3.00 USD × {result['rate']} EGP/USD "
            f"= {egp_price} EGP (CBE publication {result['date']})"
        )
        return 0
    except (
        urllib.error.URLError,
        TimeoutError,
        ValueError,
        KeyError,
        RuntimeError,
        TypeError,
    ) as exc:
        print(f"Rate update failed safely: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
