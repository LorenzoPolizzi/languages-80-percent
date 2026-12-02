"""Build cleaned, analysis-ready tables in data/processed/.

Reads raw datasets from data/raw/ and produces:
1. data/processed/countries.csv
   One row per ISO-2 territory with scenario weights:
   - World Population (World Bank SP.POP.TOTL, latest available, 2025)
   - Online Population (Population x World Bank IT.NET.USER.ZS, latest available)
   - Global Travelers (World Bank ST.INT.DPRT & ST.INT.ARVL, 2019 pre-COVID benchmark,
     plus a capped, transparently flagged imputed departures column for missing countries)
   - Tourists in EU-27 (Eurostat tour_occ_arnraw, 2024 foreign arrivals in EU-27 by origin)
   - Tourists in U.S. (NTTO 2024 top-14 inbound markets covering ~80.6% of 72.39M total)

2. data/processed/country_languages.csv
   One row per (iso2, lang) with harmonized spoken-language share (0-100%) and explicit
   construct tag (`definition`):
   - Base: Unicode CLDR supplementalData.xml (<territoryInfo>), script variants collapsed
     by base ISO 639 code using max() to avoid double-counting speakers of the same spoken
     language written in two scripts (e.g., sr / sr_Latn, zh / zh_Hant, pa / pa_Arab).
   - EU-27 patch: Special Eurobarometer 540 (2024, Volume A sheet D48_alllang: mother tongue
     + conversational foreign language combined) for 25 European languages (24 EU official + Russian).
   - Curated overrides: Verified non-EU conversational English L2 estimates + L1 census
     corrections (MX Spanish, ID Indonesian, BR Portuguese, HK Mandarin) from l2_overrides.csv.

3. data/processed/interactive_model.json
   Compact client-side model for index.html (top 80 global languages + all 24 EU official
   languages + top scenario languages, with normalized country weights).
"""

from __future__ import annotations

import json
from pathlib import Path
import xml.etree.ElementTree as ET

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

# All 24 official EU languages (ensuring none are dropped from interactive_model.json)
EU24_OFFICIAL_LANGS = {
    "bg", "hr", "cs", "da", "nl", "en", "et", "fi", "fr", "de", "el", "hu",
    "ga", "it", "lv", "lt", "mt", "pl", "pt", "ro", "sk", "sl", "es", "sv",
}

# Internet penetration tiers for non-EU departures fallback
NET_TIER_BINS = [0, 75, 90, 100]
NET_TIER_LABELS = ["low_mid", "mid_high", "high"]
MAX_IMPUTED_DEP_PER_CAPITA = 1.5

EB540_COUNTRY_MAP = {
    "BE": "BE", "BG": "BG", "CZ": "CZ", "DK": "DK", "DE": "DE", "EE": "EE",
    "IE": "IE", "EL": "GR", "ES": "ES", "FR": "FR", "HR": "HR", "IT": "IT",
    "CY": "CY", "LV": "LV", "LT": "LT", "LU": "LU", "HU": "HU", "MT": "MT",
    "NL": "NL", "AT": "AT", "PL": "PL", "PT": "PT", "RO": "RO", "SI": "SI",
    "SK": "SK", "FI": "FI", "SE": "SE",
}

# All standard ISO-639 languages present in EBs540_Vol_A.xlsx (D48_alllang)
EB540_LANG_MAP = {
    "Bulgarian": "bg",
    "Croatian": "hr",
    "Czech": "cs",
    "Danish": "da",
    "Dutch": "nl",
    "English": "en",
    "Estonian": "et",
    "Finnish": "fi",
    "French": "fr",
    "German": "de",
    "Greek": "el",
    "Hungarian": "hu",
    "Irish/Gaelic": "ga",
    "Italian": "it",
    "Latvian": "lv",
    "Lithuanian": "lt",
    "Maltese": "mt",
    "Polish": "pl",
    "Portuguese": "pt",
    "Romanian": "ro",
    "Russian": "ru",
    "Slovak": "sk",
    "Slovenian": "sl",
    "Spanish": "es",
    "Swedish": "sv",
}

# Reader-friendly display names + ISO 639-3 fallback names missing from CLDR en.xml
DISPLAY_NAME_OVERRIDES = {
    "bn": "Bengali",
    "zh": "Mandarin Chinese",
    "nb": "Norwegian (Bokmål)",
    "nn": "Norwegian (Nynorsk)",
    "apc": "Levantine Arabic",
    "apd": "Sudanese Arabic",
    "skr": "Saraiki",
    "rkt": "Rangpuri",
    "tts": "Isan (Northeastern Thai)",
    "hne": "Chhattisgarhi",
    "fuv": "Nigerian Fulfulde",
    "dcc": "Deccan",
    "bjj": "Kanauji",
    "yua": "Yucatec Maya",
    "nhw": "Eastern Huasteca Nahuatl",
    "ars": "Najdi Arabic",
    "afb": "Gulf Arabic",
    "acm": "Mesopotamian Arabic",
    "acw": "Hejazi Arabic",
    "ayl": "Libyan Arabic",
    "pnb": "Western Punjabi",
    "mwr": "Marwari",
    "bgc": "Haryanvi",
    "bho": "Bhojpuri",
    "mag": "Magahi",
    "mai": "Maithili",
}


def load_cldr_names() -> tuple[dict[str, str], dict[str, str]]:
    """Parse English display names for languages and territories from CLDR en.xml.

    Filters out both `alt` and `menu` variants so canonical names (e.g. 'Central Kurdish'
    for `ckb`, 'Kurdish' for `ku`) are never overwritten by menu sub-labels.
    """
    root = ET.parse(RAW_DIR / "en.xml").getroot()
    lang_names = {
        el.attrib["type"]: el.text
        for el in root.findall(".//localeDisplayNames/languages/language")
        if "alt" not in el.attrib and "menu" not in el.attrib and el.text
    }
    lang_names.update(DISPLAY_NAME_OVERRIDES)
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
    df = (
        df.groupby(["iso2", "lang"], as_index=False)["pct_speakers"]
        .max()
        .assign(pct_speakers=lambda d: d["pct_speakers"].clip(0.0, 100.0))
    )
    df["source"] = "cldr"
    df["definition"] = "cldr_l1_base"
    return df


def load_eb540_alllang() -> pd.DataFrame:
    """Extract L1+L2 combined speaker shares for EU-27 from Eurobarometer 540 Vol A (D48_alllang)."""
    wb = openpyxl.load_workbook(RAW_DIR / "EBs540_Vol_A.xlsx", read_only=True, data_only=True)
    ws = wb["D48_alllang"]
    rows = list(ws.iter_rows(values_only=True))

    header_idx = next(
        (i for i, r in enumerate(rows) if "BE" in r and "DE" in r and "FR" in r),
        None,
    )
    if header_idx is None:
        raise ValueError("Could not locate country header row in EBs540_Vol_A.xlsx (D48_alllang)")
    header = rows[header_idx]

    col_to_iso2 = {
        idx: EB540_COUNTRY_MAP[code]
        for idx, code in enumerate(header)
        if code in EB540_COUNTRY_MAP
    }
    assert len(col_to_iso2) == 27, f"Expected 27 EU columns in EB540, found {len(col_to_iso2)}"

    records = []
    seen_langs: set[str] = set()
    for row in rows[header_idx + 1:]:
        lang_label = row[1] if len(row) > 1 else None
        if lang_label not in EB540_LANG_MAP or lang_label in seen_langs:
            continue
        seen_langs.add(lang_label)
        lang_code = EB540_LANG_MAP[lang_label]
        for col_idx, iso2 in col_to_iso2.items():
            val = row[col_idx]
            pct = 0.0 if val in (None, "-", "") else round(float(val) * 100.0, 1)
            records.append({
                "iso2": iso2,
                "lang": lang_code,
                "pct_speakers": min(pct, 100.0),
                "source": "eurobarometer_540_alllang",
                "definition": "eb540_l1_l2_conversational",
            })

    expected = len(EB540_LANG_MAP) * 27
    assert len(records) == expected, f"Expected {expected} EB540 records, got {len(records)}"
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


def load_eurostat_eu27_2024() -> pd.DataFrame:
    """Aggregate 2024 foreign tourist arrivals across all 27 EU destinations by origin country."""
    df_eu = pd.read_csv(RAW_DIR / "eurostat_tour_occ_arnraw.csv", keep_default_na=False, na_values=[""])
    df_eu["OBS_VALUE"] = pd.to_numeric(df_eu["OBS_VALUE"], errors="coerce")
    df_eu["TIME_PERIOD"] = pd.to_numeric(df_eu["TIME_PERIOD"], errors="coerce")

    sub = df_eu[
        (df_eu["geo"].isin(EU27_EUROSTAT))
        & (df_eu["nace_r2"] == "I551-I553")
        & (df_eu["TIME_PERIOD"] == 2024)
    ]
    destinations_present = set(sub["geo"].unique())
    assert destinations_present == EU27_EUROSTAT, (
        f"Missing EU-27 destinations in Eurostat 2024: {EU27_EUROSTAT - destinations_present}"
    )

    world_tot = sub.loc[sub["c_resid"] == "WORLD", "OBS_VALUE"].sum()
    dom_tot = sub.loc[sub["c_resid"] == "DOM", "OBS_VALUE"].sum()
    foreign_tot = world_tot - dom_tot

    eu_foreign = sub[
        (sub["c_resid"] != sub["geo"])
        & ((sub["c_resid"].str.len() == 2) | (sub["c_resid"] == "CH_LI"))
    ].copy()
    eu_foreign["iso2"] = eu_foreign["c_resid"].replace({"EL": "GR", "UK": "GB", "CH_LI": "CH"})
    eu_arr_2024 = (
        eu_foreign.groupby("iso2", as_index=False)["OBS_VALUE"]
        .sum()
        .rename(columns={"OBS_VALUE": "eu_foreign_arrivals_2024"})
    )
    retained_pct = eu_arr_2024["eu_foreign_arrivals_2024"].sum() / foreign_tot * 100.0
    assert retained_pct >= 85.0, f"Eurostat retained foreign share too low: {retained_pct:.1f}%"
    print(f"Eurostat 2024 retained {retained_pct:.1f}% of total EU-27 foreign arrivals ({foreign_tot/1e6:.1f}M)")
    return eu_arr_2024


def impute_departures(countries: pd.DataFrame) -> pd.DataFrame:
    """Transparently impute missing 2019 outbound departures with per-capita sanity caps.

    1) Compute non-EU population-weighted departures per capita within 3 internet-penetration
       tiers using large non-EU countries (pop >= 10M, excluding >0.55 cross-border outliers
       like MX/UA) so tier rates are monotonic and immune to microstate / land-border distortion.
    2) If 2019 arrivals exist, scale by global median (departures / arrivals) ratio,
       capped at MAX_IMPUTED_DEP_PER_CAPITA trips per resident (preventing tourist-magnet
       microstates like Andorra or Bahamas from getting 10-70 trips/capita).
    3) Otherwise fall back to population * tier_rate (defaulting to the lowest tier when
       internet_pct is missing).
    """
    both_valid = countries.dropna(subset=["tourism_departures_2019", "tourism_arrivals_2019"])
    median_dep_to_arr = (
        both_valid["tourism_departures_2019"] / both_valid["tourism_arrivals_2019"]
    ).median()

    valid_non_eu = countries[
        (~countries["is_eu27"])
        & (countries["population"] >= 10e6)
        & countries["tourism_departures_2019"].notna()
        & countries["internet_pct"].notna()
    ].copy()
    valid_non_eu["dep_pc"] = valid_non_eu["tourism_departures_2019"] / valid_non_eu["population"]
    # Exclude heavy land-border commuter outliers (e.g. MX->US, UA->EU) when estimating baseline rate
    valid_non_eu = valid_non_eu[valid_non_eu["dep_pc"] <= 0.55]
    valid_non_eu["net_tier"] = pd.cut(
        valid_non_eu["internet_pct"], bins=NET_TIER_BINS, labels=NET_TIER_LABELS, include_lowest=True
    )
    tier_totals = valid_non_eu.groupby("net_tier", observed=False)[
        ["tourism_departures_2019", "population"]
    ].sum()
    tier_rates = (tier_totals["tourism_departures_2019"] / tier_totals["population"]).to_dict()
    assert all(pd.notna(v) and v > 0 for v in tier_rates.values()), f"Invalid tier rates: {tier_rates}"

    country_tiers = (
        pd.cut(countries["internet_pct"], bins=NET_TIER_BINS, labels=NET_TIER_LABELS, include_lowest=True)
        .astype("object")
        .fillna("low_mid")
    )
    max_cap = countries["population"] * MAX_IMPUTED_DEP_PER_CAPITA
    imputed_from_arr = (countries["tourism_arrivals_2019"] * median_dep_to_arr).clip(upper=max_cap)
    imputed_from_tier = countries["population"] * country_tiers.map(tier_rates)

    countries["departures_is_imputed"] = countries["tourism_departures_2019"].isna()
    countries["tourism_departures_imputed"] = (
        countries["tourism_departures_2019"]
        .fillna(imputed_from_arr)
        .fillna(imputed_from_tier)
        .round(0)
    )
    assert countries["tourism_departures_imputed"].notna().all(), "NaN remained after imputation"
    imp_pc = (
        countries.loc[countries["departures_is_imputed"], "tourism_departures_imputed"]
        / countries.loc[countries["departures_is_imputed"], "population"]
    )
    assert (imp_pc <= MAX_IMPUTED_DEP_PER_CAPITA + 1e-3).all(), f"Imputed cap exceeded: {imp_pc.max()}"
    return countries


def build_countries(cldr_iso2: set[str], terr_names: dict[str, str]) -> pd.DataFrame:
    """Build the cleaned country-level weights table across all 5 scenarios."""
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

    eu_arr_2024 = load_eurostat_eu27_2024()
    us_arr_2024 = (
        pd.read_csv(RAW_DIR / "ntto_us_arrivals_2024.csv", keep_default_na=False, na_values=[""])[
            ["iso2", "arrivals_2024"]
        ].rename(columns={"arrivals_2024": "us_foreign_arrivals_2024"})
    )

    countries = (
        pop.merge(net, on="iso2", how="left")
        .merge(dep_2019, on="iso2", how="left")
        .merge(arr_2019, on="iso2", how="left")
        .merge(eu_arr_2024, on="iso2", how="left")
        .merge(us_arr_2024, on="iso2", how="left")
    )

    countries["country"] = countries["iso2"].map(terr_names).fillna(countries["country"])
    countries["is_eu27"] = countries["iso2"].isin(EU27_ISO2)
    countries["online_users"] = (countries["population"] * countries["internet_pct"] / 100.0).round(0)
    countries = impute_departures(countries)
    countries["eu_foreign_arrivals_2024"] = countries["eu_foreign_arrivals_2024"].round(0)
    countries["us_foreign_arrivals_2024"] = countries["us_foreign_arrivals_2024"].round(0)

    return countries.sort_values("population", ascending=False).reset_index(drop=True)


def build_country_languages(
    cldr_base: pd.DataFrame, countries: pd.DataFrame, lang_names: dict[str, str]
) -> pd.DataFrame:
    """Merge CLDR base language shares with Eurobarometer 540 (EU-27) and curated overrides."""
    valid_iso2 = set(countries["iso2"])
    cldr_df = cldr_base[cldr_base["iso2"].isin(valid_iso2)].copy()

    eb_df = load_eb540_alllang()

    ov_raw = pd.read_csv(RAW_DIR / "l2_overrides.csv", keep_default_na=False, na_values=[""])
    ov_df = ov_raw[["iso2", "language", "l2_percent"]].rename(
        columns={"language": "lang", "l2_percent": "pct_speakers"}
    )
    ov_df["pct_speakers"] = ov_df["pct_speakers"].astype(float)
    ov_df["source"] = "l2_override"
    l1_census_pairs = {("MX", "es"), ("ID", "id"), ("BR", "pt"), ("HK", "zh")}
    ov_df["definition"] = ov_df.apply(
        lambda r: "override_l1_census" if (r["iso2"], r["lang"]) in l1_census_pairs else "override_l2_conversational",
        axis=1,
    )
    ov_df = ov_df[ov_df["iso2"].isin(valid_iso2)].copy()

    # Priority: curated overrides > Eurobarometer 540 > CLDR base
    merged = pd.concat([cldr_df, eb_df, ov_df], ignore_index=True)
    priority = {"cldr": 0, "eurobarometer_540_alllang": 1, "l2_override": 2}
    merged["_prio"] = merged["source"].map(priority)
    merged = (
        merged.sort_values("_prio")
        .drop_duplicates(subset=["iso2", "lang"], keep="last")
        .drop(columns=["_prio"])
    )

    merged = merged[merged["pct_speakers"] > 0].copy()

    country_map = dict(zip(countries["iso2"], countries["country"]))
    merged["country"] = merged["iso2"].map(country_map)
    merged["language_name"] = merged["lang"].map(lang_names).fillna(merged["lang"])

    cols = ["iso2", "country", "lang", "language_name", "pct_speakers", "source", "definition"]
    return (
        merged[cols]
        .sort_values(["iso2", "pct_speakers"], ascending=[True, False])
        .reset_index(drop=True)
    )


def export_interactive_model(countries: pd.DataFrame, country_languages: pd.DataFrame) -> None:
    """Export a compact JSON model for index.html (top 80 global + all 24 EU official + extra Nordic/key langs)."""
    pop_map = dict(zip(countries["iso2"], countries["population"]))
    lang_vol = (
        country_languages.assign(vol=lambda d: d["iso2"].map(pop_map) * d["pct_speakers"] / 100.0)
        .groupby(["lang", "language_name"], as_index=False)["vol"]
        .sum()
        .sort_values("vol", ascending=False)
    )
    top80_codes = set(lang_vol.head(80)["lang"])
    keep_codes = top80_codes | EU24_OFFICIAL_LANGS | {"nb", "is", "he", "sq", "lo", "sr"}
    kept_langs = lang_vol[lang_vol["lang"].isin(keep_codes)].sort_values("vol", ascending=False)

    sub_langs = country_languages[country_languages["lang"].isin(keep_codes)]
    country_lang_map: dict[str, dict[str, float]] = {}
    for iso2, grp in sub_langs.groupby("iso2"):
        country_lang_map[iso2] = {
            row["lang"]: round(float(row["pct_speakers"]) / 100.0, 4)
            for _, row in grp.iterrows()
        }

    scenario_defs = [
        ("world", "Everyone on Earth", "population", "#2563EB", "Random resident worldwide (World Bank 2025)"),
        ("online", "People Online", "online_users", "#BE185D", "Random internet user (World Bank 2021–2025)"),
        ("travelers", "Global Travelers", "tourism_departures_imputed", "#D97706", "Outbound international trips (World Bank 2019)"),
        ("us_tourists", "Tourists in the U.S.", "us_foreign_arrivals_2024", "#059669", "Top-14 inbound markets (NTTO 2024, 80.6% of total)"),
        ("eu_tourists", "Tourists in Europe (EU-27)", "eu_foreign_arrivals_2024", "#7C3AED", "Foreign arrivals in EU-27 (Eurostat 2024, 90.2% retained)"),
    ]

    scenarios_out = []
    for key, label, col, color, desc in scenario_defs:
        valid = countries.dropna(subset=[col])
        valid = valid[valid[col] > 0]
        total = float(valid[col].sum())
        raw_w = {row["iso2"]: float(row[col]) / total for _, row in valid.iterrows()}
        rounded_w = {k: round(v, 6) for k, v in raw_w.items()}
        # Re-normalize largest weight by rounding remainder so weights sum to 1.000000
        largest_k = max(rounded_w, key=rounded_w.get)
        rounded_w[largest_k] = round(rounded_w[largest_k] + (1.0 - sum(rounded_w.values())), 6)
        scenarios_out.append({
            "id": key,
            "label": label,
            "color": color,
            "description": desc,
            "weights": rounded_w,
        })

    payload = {
        "languages": [
            {"code": row["lang"], "name": row["language_name"], "global_speakers_m": round(float(row["vol"]) / 1e6, 1)}
            for _, row in kept_langs.iterrows()
        ],
        "scenarios": scenarios_out,
        "country_langs": country_lang_map,
    }

    out_path = PROCESSED_DIR / "interactive_model.json"
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print(f"Saved {out_path.name}: {out_path.stat().st_size / 1024:.1f} KB ({len(kept_langs)} languages, {len(country_lang_map)} countries)")


def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    lang_names, terr_names = load_cldr_names()
    cldr_base = load_cldr_languages()
    cldr_iso2 = set(cldr_base["iso2"].unique())

    countries = build_countries(cldr_iso2, terr_names)
    country_languages = build_country_languages(cldr_base, countries, lang_names)

    countries_path = PROCESSED_DIR / "countries.csv"
    langs_path = PROCESSED_DIR / "country_languages.csv"
    countries.to_csv(countries_path, index=False)
    country_languages.to_csv(langs_path, index=False)

    print(f"Saved {countries_path.name}: {countries.shape[0]} countries, {countries.shape[1]} columns")
    print(f"Saved {langs_path.name}: {country_languages.shape[0]} rows, {country_languages['lang'].nunique()} languages")
    export_interactive_model(countries, country_languages)
    print("\nDefinition breakdown:")
    print(country_languages["definition"].value_counts().to_string())


if __name__ == "__main__":
    main()
