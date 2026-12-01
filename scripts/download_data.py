"""Download raw datasets for the Languages to 80% analysis.

Downloads automated sources into data/raw/ and validates payload integrity.
Manual/curated files also kept in data/raw/ (tracked in git):
- l2_overrides.csv (27 non-EU EN L2 overrides + 4 L1 census fixes: MX, ID, BR, HK)
- ntto_us_arrivals_2024.csv (U.S. Dept. of Commerce NTTO 2024 top-14 inbound markets)
- eurobarometer_540_l2.csv (reference L2-only extract from EBs540_Vol_A.xlsx)
"""

from __future__ import annotations

import json
from pathlib import Path
import ssl
import sys
import urllib.request

try:
    import certifi
    SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CONTEXT = ssl.create_default_context()

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"

SOURCES = {
    # Unicode CLDR (pinned to release-46 for reproducibility)
    "supplementalData.xml": (
        "https://raw.githubusercontent.com/unicode-org/cldr/release-46/common/supplemental/supplementalData.xml"
    ),
    "en.xml": (
        "https://raw.githubusercontent.com/unicode-org/cldr/release-46/common/main/en.xml"
    ),
    # World Bank API (pinned date ranges for reproducibility)
    "wb_population.json": (
        "https://api.worldbank.org/v2/country/all/indicator/SP.POP.TOTL?format=json&per_page=20000&date=2021:2025"
    ),
    "wb_internet_pct.json": (
        "https://api.worldbank.org/v2/country/all/indicator/IT.NET.USER.ZS?format=json&per_page=20000&date=2021:2025"
    ),
    "wb_tourism_departures.json": (
        "https://api.worldbank.org/v2/country/all/indicator/ST.INT.DPRT?format=json&per_page=20000&date=2016:2020"
    ),
    "wb_tourism_arrivals.json": (
        "https://api.worldbank.org/v2/country/all/indicator/ST.INT.ARVL?format=json&per_page=20000&date=2016:2020"
    ),
    # Eurostat API: Arrivals at tourist accommodation establishments by country of residence (SDMX-CSV, 2019+)
    "eurostat_tour_occ_arnraw.csv": (
        "https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data/tour_occ_arnraw?format=SDMX-CSV&startPeriod=2019"
    ),
    # Special Eurobarometer 540 (2024, "Europeans and their languages") - Official Volume A (Countries/EU)
    "EBs540_Vol_A.xlsx": (
        "https://webgate.ec.europa.eu/ebsm/api/public/odp/download?key=C0F4E0EA4294DFB52DAFD0474E957CD4"
    ),
}


def validate_payload(filename: str, data: bytes) -> None:
    """Basic format checks so HTML error pages are never silently saved as data."""
    if len(data) < 100:
        raise ValueError(f"Payload too small ({len(data)} bytes)")
    if filename.endswith(".xml"):
        head = data[:200].lstrip()
        if not (head.startswith(b"<?xml") or head.startswith(b"<")):
            raise ValueError("Not valid XML")
    elif filename.endswith(".json"):
        parsed = json.loads(data.decode("utf-8"))
        if isinstance(parsed, list) and len(parsed) == 2 and isinstance(parsed[0], dict):
            pages = parsed[0].get("pages", 1)
            if pages != 1:
                raise ValueError(f"World Bank response paginated ({pages} pages); increase per_page")
    elif filename.endswith(".csv"):
        first_line = data.splitlines()[0].decode("utf-8", errors="replace")
        if "DATAFLOW" not in first_line and "," not in first_line:
            raise ValueError("Unexpected CSV header")
    elif filename.endswith(".xlsx"):
        if not data.startswith(b"PK"):
            raise ValueError("Not a valid XLSX (ZIP) archive")


def download_file(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "languages-80-percent/0.2"})
    with urllib.request.urlopen(req, timeout=120, context=SSL_CONTEXT) as resp:
        data = resp.read()
    validate_payload(dest.name, data)
    dest.write_bytes(data)


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []
    for filename, url in SOURCES.items():
        dest = RAW_DIR / filename
        print(f"Downloading {filename} ...", end=" ", flush=True)
        try:
            download_file(url, dest)
            size_kb = dest.stat().st_size / 1024
            print(f"OK ({size_kb:.1f} KB)")
        except Exception as exc:
            print(f"FAILED ({exc})")
            failures.append(filename)

    if failures:
        print(f"\nERROR: {len(failures)} download(s) failed: {failures}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
