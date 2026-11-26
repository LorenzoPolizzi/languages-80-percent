# Languages to 80%

Data analysis and interactive dataset behind the blog post:
**"How many languages do you need to speak with 80% of the people you'll actually meet?"**

## Project structure

```text
languages-80-percent/
├── data/
│   ├── raw/          # Downloaded raw datasets (Unicode CLDR, World Bank)
│   └── processed/    # Cleaned tables and JSON export for the interactive card
├── notebooks/
│   └── 01_exploration.ipynb
├── scripts/
│   └── download_data.py
└── requirements.txt
```

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 1. Download Unicode CLDR + World Bank datasets
python3 scripts/download_data.py

# 2. Open the exploration notebook
jupyter lab notebooks/01_exploration.ipynb
```

## Data sources

- **Unicode CLDR (`territoryInfo.xml` & `en.xml`)**: language shares per territory and display names.
- **World Bank Open Data API**: population (`SP.POP.TOTL`), internet users (`IT.NET.USER.ZS`), international tourism departures (`ST.INT.DPRT`) and arrivals (`ST.INT.ARVL`).
- *(Planned)* **Special Eurobarometer 540 (2024)** + extra-EU L2 English estimates to correct CLDR's undercounting of foreign-language proficiency.
