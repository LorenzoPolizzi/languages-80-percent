"""Build cleaned, analysis-ready tables in data/processed/.

Reads raw datasets from data/raw/ and produces:
1. data/processed/countries.csv
   One row per ISO-2 territory with scenario weights:
   - World Population (World Bank SP.POP.TOTL, latest available)
   - Online Population (Population x World Bank IT.NET.USER.ZS, latest available)
   - Global Travelers (World Bank ST.INT.DPRT & ST.INT.ARVL, 2019 pre-COVID benchmark,
     plus a transparently flagged imputed departures column for missing countries)
   - European Tourists (Eurostat tour_occ_arnraw, 2024 foreign arrivals in EU-27 by origin)

2. data/processed/country_languages.csv
   One row per (iso2, lang) with harmonized spoken-language share (0-100%):
   - Base: Unicode CLDR supplementalData.xml (<territoryInfo>), script variants collapsed
     by base ISO 639 code using max() to avoid double-counting speakers of the same spoken
     language written in two scripts (e.g., sr / sr_Latn, zh / zh_Hant).
   - EU-27 patch: Special Eurobarometer 540 (2024, Volume A sheet D48_alllang: mother tongue
     + conversational foreign language combined) for major European languages.
   - Non-EU L2 patch: Verified conversational English L2 estimates from l2_overrides.csv.
"""

from __future__ import annotations

import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import openpyxl
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT_DIR / "data" / "raw"
PROCESSED_DIR = ROOT_DIR / "data" / "processed"

EU27_ISO2 = {
    "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR",
    "HU", "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK",
}
EU27_EUROSTAT = (EU27_ISO2 - {"GR"}) | {"EL"}

EB540_COUNTRY_MAP = {
    "BE": "BE", "BG": "BG", "CZ": "CZ", "DK": "DK", "DE": "DE", "EE": "EE",
    "IE": "IE", "EL": "GR", "ES": "ES", "FR": "FR", "HR": "HR", "IT": "IT",
    "CY": "CY", "LV": "LV", "LT": "LT", "LU": "LU", "HU": "HU", "MT": "MT",
    "NL": "NL", "AT": "AT", "PL": "PL", "PT": "PT", "RO": "RO", "SI": "SI",
    "SK": "SK", "FI": "FI", "SE": "SE",
}

EB540_LANG_MAP = {
    "English": "en",
    "French": "fr",
    "German": "de",
    "Spanish": "es",
    "Italian": "it",
    "Russian": "ru",
    "Dutch": "nl",
    "Portuguese": "pt",
}


def load_cldr_names() -> tuple[dict[str, str], dict[str, str]]:
    """Parse English display names for languages and territories from CLDR en.xml."""
    root = ET.parse(RAW_DIR / "en.xml").getroot()
    lang_names = {
        el.attrib["type"]: el.text
        for el in root.findall(".//localeDisplayNames/languages/language")
        if "alt" not in el.attrib and el.text
    }
    terr_names = {
        el.attrib["type"]: el.text
        for el in root.findall(".//localeDisplayNames/territories/territory")
        if "alt" not in el.attrib and el.text
    }
    return lang_names, terr_names


def load_cldr_languages() -> pd.DataFrame:
    """Parse CLDR <territoryInfo> and collapse script variants to base language codes."""
    root = ET.parse(RAW_DIR / "supplementalData.xml").getroot()
    rows = []
    for terr in root.find("territoryInfo").findall("territory"):
        iso2 = terr.attrib["type"]
        if len(iso2) != 2:
            continue
        for lp in terr.findall("languagePopulation"):
            raw_lang = lp.attrib["type"]
            base_lang = raw_lang.split("_")[0]
            pct = float(lp.attrib["populationPercent"])
            rows.append({"iso2": iso2, "lang": base_lang, "pct_speakers": pct})

    df = pd.DataFrame(rows)
    # Collapse script variants (e.g. sr + sr_Latn, zh + zh_Hant) via max to prevent >100% double counting
    df = (
        df.groupby(["iso2", "lang"], as_index=False)["pct_speakers"]
        .max()
        .assign(pct_speakers=lambda d: d["pct_speakers"].clip(0.0, 100.0))
    )
    df["source"] = "cldr"
    return df


def load_eb540_alllang() -> pd.DataFrame:
    """Extract L1+L2 combined speaker shares for EU-27 from Eurobarometer 540 Vol A (D48_alllang)."""
    wb = openpyxl.load_workbook(RAW_DIR / "EBs540_Vol_A.xlsx", read_only=True, data_only=True)
    ws = wb["D48_alllang"]
    rows = list(ws.iter_rows(values_only=True))
    header = rows[8]

    col_to_iso2 = {
        idx: EB540_COUNTRY_MAP[code]
        for idx, code in enumerate(header)
        if code in EB540_COUNTRY_MAP
    }

    records = []
    for r in range(11, len(rows) - 1, 2):
        en_row = rows[r + 1]
        lang_label = en_row[1]
        if lang_label not in EB540_LANG_MAP:
            continue
        lang_code = EB540_LANG_MAP[lang_label]
        for col_idx, iso2 in col_to_iso2.items():
            val = en_row[col_idx]
            pct = 0.0 if val in (None, "-", "") else round(float(val) * 100.0, 1)
            records.append({
                "iso2": iso2,
                "lang": lang_code,
                "pct_speakers": min(pct, 100.0),
                "source": "eurobarometer_540_alllang",
            })

    return pd.DataFrame(records)


def load_wb(filename: str) -> pd.DataFrame:
    """Load a World Bank JSON indicator file into a tidy DataFrame."""
    _, records = json.loads((RAW_DIR / filename).read_text(encoding="utf-8"))
    df = pd.json_normalize(records)
    return df[["country.id", "countryiso3code", "country.value", "date", "value"]].rename(
        columns={
            "country.id": "iso2",
            "countryiso3code": "iso3",
            "country.value": "country",
            "date": "year",
        }
    )


def build_countries(cldr_iso2: set[str], terr_names: dict[str, str]) -> pd.DataFrame:
    """Build the cleaned country-level weights table across all 4 scenarios."""
    wb_pop = load_wb("wb_population.json")
    wb_net = load_wb("wb_internet_pct.json")
    wb_dep = load_wb("wb_tourism_departures.json")
    wb_arr = load_wb("wb_tourism_arrivals.json")

    def latest_valid(df: pd.DataFrame, val_col: str, yr_col: str) -> pd.DataFrame:
        return (
            df[df["iso2"].isin(cldr_iso2)]
            .dropna(subset=["value"])
            .sort_values(["iso2", "year"])
            .groupby("iso2", as_index=False)
            .last()
            .rename(columns={"value": val_col, "year": yr_col})
        )

    pop = latest_valid(wb_pop, "population", "population_year")[
        ["iso2", "iso3", "country", "population", "population_year"]
    ]
    net = latest_valid(wb_net, "internet_pct", "internet_year")[
        ["iso2", "internet_pct", "internet_year"]
    ]

    # Use 2019 (pre-COVID) for World Bank tourism indicators
    dep_2019 = (
        wb_dep[(wb_dep["iso2"].isin(cldr_iso2)) & (wb_dep["year"] == "2019")]
        .dropna(subset=["value"])[["iso2", "value"]]
        .rename(columns={"value": "tourism_departures_2019"})
    )
    arr_2019 = (
        wb_arr[(wb_arr["iso2"].isin(cldr_iso2)) & (wb_arr["year"] == "2019")]
        .dropna(subset=["value"])[["iso2", "value"]]
        .rename(columns={"value": "tourism_arrivals_2019"})
    )

    # Eurostat 2024: foreign tourist arrivals across EU-27 destinations by country of residence
    df_eu = pd.read_csv(RAW_DIR / "eurostat_tour_occ_arnraw.csv")
    eu_foreign = df_eu[
        (df_eu["geo"].isin(EU27_EUROSTAT))
        & (df_eu["nace_r2"] == "I551-I553")
        & (df_eu["TIME_PERIOD"] == 2024)
        & (df_eu["c_resid"] != df_eu["geo"])
        & ((df_eu["c_resid"].str.len() == 2) | (df_eu["c_resid"] == "CH_LI"))
    ].copy()
    eu_foreign["iso2"] = eu_foreign["c_resid"].replace({"EL": "GR", "UK": "GB", "CH_LI": "CH"})
    eu_arr_2024 = (
        eu_foreign.groupby("iso2", as_index=False)["OBS_VALUE"]
        .sum()
        .rename(columns={"OBS_VALUE": "eu_foreign_arrivals_2024"})
    )

    countries = (
        pop.merge(net, on="iso2", how="left")
        .merge(dep_2019, on="iso2", how="left")
        .merge(arr_2019, on="iso2", how="left")
        .merge(eu_arr_2024, on="iso2", how="left")
    )

    # Prefer clean CLDR English territory name when available
    countries["country"] = countries["iso2"].map(terr_names).fillna(countries["country"])
    countries["is_eu27"] = countries["iso2"].isin(EU27_ISO2)

    # Online users = population * internet_pct / 100
    countries["online_users"] = countries["population"] * countries["internet_pct"] / 100.0

    # Transparent imputation for missing 2019 outbound departures:
    # 1) If 2019 arrivals exist, scale by global median (departures / arrivals) ratio.
    # 2) If both departures and arrivals are missing, fall back to the population-weighted
    #    departures per capita of non-EU countries in the same internet-penetration tier
    #    (avoiding inflation from small European cross-border countries), defaulting to
    #    the lowest tier when internet_pct is missing.
    both_valid = countries.dropna(subset=["tourism_departures_2019", "tourism_arrivals_2019"])
    median_dep_to_arr = (
        both_valid["tourism_departures_2019"] / both_valid["tourism_arrivals_2019"]
    ).median()

    valid_non_eu = countries[
        (~countries["is_eu27"])
        & countries["tourism_departures_2019"].notna()
        & countries["internet_pct"].notna()
    ].copy()
    net_bins = [0, 75, 90, 100]
    net_labels = ["low_mid", "mid_high", "high"]
    valid_non_eu["net_tier"] = pd.cut(valid_non_eu["internet_pct"], bins=net_bins, labels=net_labels)
    tier_totals = valid_non_eu.groupby("net_tier", observed=False)[
        ["tourism_departures_2019", "population"]
    ].sum()
    tier_rates = (tier_totals["tourism_departures_2019"] / tier_totals["population"]).to_dict()

    country_tiers = (
        pd.cut(countries["internet_pct"], bins=net_bins, labels=net_labels)
        .astype("object")
        .fillna("low_mid")
    )
    imputed_from_arr = countries["tourism_arrivals_2019"] * median_dep_to_arr
    imputed_from_tier = countries["population"] * country_tiers.map(tier_rates)

    countries["departures_is_imputed"] = countries["tourism_departures_2019"].isna()
    countries["tourism_departures_imputed"] = (
        countries["tourism_departures_2019"]
        .fillna(imputed_from_arr)
        .fillna(imputed_from_tier)
        .round(0)
    )

    # Fill missing EU foreign arrivals with 0 (countries not listed individually by Eurostat)
    countries["eu_foreign_arrivals_2024"] = countries["eu_foreign_arrivals_2024"].fillna(0.0)

    return countries.sort_values("population", ascending=False).reset_index(drop=True)


def build_country_languages(
    countries: pd.DataFrame, lang_names: dict[str, str]
) -> pd.DataFrame:
    """Merge CLDR base language shares with Eurobarometer 540 (EU-27) and non-EU L2 overrides."""
    cldr_df = load_cldr_languages()
    valid_iso2 = set(countries["iso2"])
    cldr_df = cldr_df[cldr_df["iso2"].isin(valid_iso2)].copy()

    # Patch 1: Special Eurobarometer 540 (L1 + L2 combined for EU-27)
    eb_df = load_eb540_alllang()

    # Patch 2: Verified non-EU English L2 overrides
    ov_raw = pd.read_csv(RAW_DIR / "l2_overrides.csv")
    ov_df = ov_raw[["iso2", "language", "l2_percent"]].rename(
        columns={"language": "lang", "l2_percent": "pct_speakers"}
    )
    ov_df["source"] = "l2_override"
    ov_df = ov_df[ov_df["iso2"].isin(valid_iso2)].copy()

    # Apply patches with priority: l2_override / eurobarometer_540_alllang > cldr
    merged = pd.concat([cldr_df, eb_df, ov_df], ignore_index=True)
    priority = {"cldr": 0, "eurobarometer_540_alllang": 1, "l2_override": 2}
    merged["_prio"] = merged["source"].map(priority)
    merged = (
        merged.sort_values("_prio")
        .drop_duplicates(subset=["iso2", "lang"], keep="last")
        .drop(columns=["_prio"])
    )

    # Drop zero-percent entries after patching
    merged = merged[merged["pct_speakers"] > 0].copy()

    country_map = dict(zip(countries["iso2"], countries["country"]))
    merged["country"] = merged["iso2"].map(country_map)
    merged["language_name"] = merged["lang"].map(lang_names).fillna(merged["lang"])

    cols = ["iso2", "country", "lang", "language_name", "pct_speakers", "source"]
    return (
        merged[cols]
        .sort_values(["iso2", "pct_speakers"], ascending=[True, False])
        .reset_index(drop=True)
    )


def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    lang_names, terr_names = load_cldr_names()
    cldr_base = load_cldr_languages()
    cldr_iso2 = set(cldr_base["iso2"].unique())

    countries = build_countries(cldr_iso2, terr_names)
    country_languages = build_country_languages(countries, lang_names)

    countries_path = PROCESSED_DIR / "countries.csv"
    langs_path = PROCESSED_DIR / "country_languages.csv"
    countries.to_csv(countries_path, index=False)
    country_languages.to_csv(langs_path, index=False)

    print(f"Saved {countries_path.name}: {countries.shape[0]} countries, {countries.shape[1]} columns")
    print(f"Saved {langs_path.name}: {country_languages.shape[0]} rows, {country_languages['lang'].nunique()} languages")
    print("\nLanguage source breakdown:")
    print(country_languages["source"].value_counts().to_string())
    print("\nMissing values in countries.csv:")
    print(countries.isna().sum()[countries.isna().sum() > 0].to_string())


if __name__ == "__main__":
    main()
