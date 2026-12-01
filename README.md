# Languages to 80%

Data analysis and interactive language calculator behind the blog post:
**"How many languages do you need to speak with 80% of the people you'll actually meet?"**

## Headline Findings ($K_{80}$ = Languages to Reach 80%)

| Scenario | $K_{80}$ (Independence) | Overlap Bounds `[zero..max]` | Macro $K_{80}$ | 1 Language (%) | 3 Languages (%) | Top Languages |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **World Population** | **37** | `[19, ∞ (max 75.2%)]` | 35 | 18.18% | 40.18% | English, Mandarin Chinese, Hindi, Spanish, Arabic... |
| **Online Population** | **22** | `[15, ∞ (max 79.3%)]` | 20 | 20.23% | 46.08% | Mandarin Chinese, English, Hindi, Spanish, Arabic... |
| **Global Travelers (2019)** | **10** | `[7, 12]` | 9 | 43.00% | 61.23% | English, Mandarin Chinese, Spanish, Russian, Arabic... |
| **Tourists in the U.S. (2024, Top 14)** | **3** | `[3, 4]` | 3 | 48.72% | 80.08% | English, Spanish, Portuguese |
| **Tourists in EU-27 (2024)** | **3** | `[3, 5]` | 3 | 63.79% | 80.16% | English, German, French |

## Project Structure

```text
languages-80-percent/
├── index.html                            # Standalone interactive language calculator (zero dependencies)
├── data/
│   ├── raw/
│   │   ├── eurobarometer_540_l2.csv      # Reference L2-only extract (tracked in git)
│   │   ├── l2_overrides.csv              # 31 verified overrides: 27 non-EU EN L2 + 4 L1 census fixes (tracked)
│   │   ├── ntto_us_arrivals_2024.csv     # NTTO 2024 top-14 U.S. inbound markets (tracked in git)
│   │   └── ...                           # Automated downloads (CLDR, WB, Eurostat, EB540 xlsx; gitignored)
│   └── processed/
│       ├── countries.csv                 # 216 ISO-2 territories with 5 scenario weights
│       ├── country_languages.csv         # Harmonized spoken-language shares + construct tags
│       ├── results_summary.json          # Enriched scenario curves, bounds & metadata
│       └── interactive_model.json        # Compact 25 KB client-side model powering index.html (101 languages)
├── notebooks/
│   ├── 01_exploration.ipynb              # Raw dataset inspection & EDA charts
│   ├── 02_cleaning_validation.ipynb      # Automated integrity assertions & Before/After validation
│   └── 03_analysis.ipynb                 # Greedy coverage model, re-optimized bounds & JSON export
├── scripts/
│   ├── download_data.py                  # Automated downloader with pinned URLs & payload validation
│   └── build_processed.py                # Reproducible cleaning, harmonization & interactive model export
└── requirements.txt
```

## Quick Start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 1. Download automated raw datasets (Unicode CLDR release-46, World Bank, Eurostat, Eurobarometer 540)
python3 scripts/download_data.py

# 2. Build cleaned tables & interactive_model.json in data/processed/
python3 scripts/build_processed.py

# 3. Preview the interactive language calculator locally
python3 -m http.server 8000
# Open http://localhost:8000

# 4. Or explore the executed notebooks
jupyter lab notebooks/03_analysis.ipynb
```

## Data Sources, Vintages & Attribution

- **Unicode CLDR (`release-46`)** (`supplementalData.xml` `<territoryInfo>` & `en.xml`, Unicode License v3): base language shares per territory and English display names.
- **World Bank Open Data API** (CC-BY-4.0): population (`SP.POP.TOTL`, 2021–2025; excludes Taiwan ~23M), internet users (`IT.NET.USER.ZS`, 2021–2025; covers 97.2% of world pop), outbound tourism departures (`ST.INT.DPRT`, 2019 pre-COVID) and arrivals (`ST.INT.ARVL`, 2019).
- **Eurostat** (`tour_occ_arnraw`, 2024, CC-BY-4.0): foreign tourist arrivals across all 27 EU member states by country of residence (individual countries retain 90.2% of all EU-27 foreign arrivals).
- **Special Eurobarometer 540 (2024)** (`EBs540_Vol_A.xlsx`, sheet `D48_alllang`, European Commission): self-reported mother tongue + conversational foreign-language ability for 25 European languages across all EU-27 countries.
- **U.S. Department of Commerce / NTTO (2024)** (`ntto_us_arrivals_2024.csv`): top 14 international inbound visitor markets to the United States (58.36M of 72.39M total = 80.6%).
- **Curated Overrides** (`l2_overrides.csv`): 27 non-EU conversational English L2 estimates (national censuses, SWS 2023, British Council, FSO, Eurostat AES, KIIS, EF EPI/Ethnologue) + 4 L1 census corrections (Mexico Spanish 99.2% INEGI 2020, Indonesia Indonesian 94% BPS, Brazil Portuguese 98% IBGE, Hong Kong spoken Mandarin 54.2% HK 2021 Census).

## Key Methodological Notes

- **Construct:** Measures *L1 (CLDR base + L1 census overrides) + conversational English L2 (non-EU overrides) + EU-27 L1/L2 conversational (Eurobarometer 540, 25 languages)*.
- **Model & Bounds:** Uses within-country conditional independence (noisy-OR) as the baseline, re-optimizes greedy separately under zero-overlap and max-overlap to report true `[min, max]` $K_{80}$ intervals (explicitly flagging `∞` when the max-overlap theoretical ceiling is `< 80%`), and includes a macro-language grouping sensitivity check in `03_analysis.ipynb`.
- **Self-Selection Caveat:** International travelers and internet users likely speak English at higher rates than national averages, making traveler/online $K_{80}$ estimates conservative upper bounds.
