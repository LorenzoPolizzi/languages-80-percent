"""Download raw datasets for the Languages to 80% analysis.

Uses only the Python standard library so it can run before installing dependencies.
"""

from pathlib import Path
import ssl
import urllib.request

try:
    import certifi
    SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CONTEXT = ssl.create_default_context()

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"

SOURCES = {
    # Unicode CLDR: language shares per territory (inside supplementalData.xml) + English display names
    "supplementalData.xml": (
        "https://raw.githubusercontent.com/unicode-org/cldr/main/common/supplemental/supplementalData.xml"
    ),
    "en.xml": (
        "https://raw.githubusercontent.com/unicode-org/cldr/main/common/main/en.xml"
    ),
    # World Bank API (most recent 5 values per country, JSON)
    "wb_population.json": (
        "https://api.worldbank.org/v2/country/all/indicator/SP.POP.TOTL?format=json&per_page=20000&mrv=5"
    ),
    "wb_internet_pct.json": (
        "https://api.worldbank.org/v2/country/all/indicator/IT.NET.USER.ZS?format=json&per_page=20000&mrv=5"
    ),
    "wb_tourism_departures.json": (
        "https://api.worldbank.org/v2/country/all/indicator/ST.INT.DPRT?format=json&per_page=20000&mrv=5"
    ),
    "wb_tourism_arrivals.json": (
        "https://api.worldbank.org/v2/country/all/indicator/ST.INT.ARVL?format=json&per_page=20000&mrv=5"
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


def download_file(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "languages-80-percent/0.1"})
    with urllib.request.urlopen(req, timeout=120, context=SSL_CONTEXT) as resp:
        data = resp.read()
    dest.write_bytes(data)


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for filename, url in SOURCES.items():
        dest = RAW_DIR / filename
        print(f"Downloading {filename} ...", end=" ", flush=True)
        try:
            download_file(url, dest)
            size_kb = dest.stat().st_size / 1024
            print(f"OK ({size_kb:.1f} KB)")
        except Exception as exc:
            print(f"FAILED ({exc})")


if __name__ == "__main__":
    main()
