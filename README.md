# crickpy

Python cricket simulation app with a Streamlit interface.

## Run

```bash
cd crickpy
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run main.py
```

## Features

- Signup and login UI
- Host setup for single match, series, and tournament
- Saved match listing for hosts
- Audience dashboard for live/upcoming/completed views

Note: Ball-by-ball match simulation remains CLI-only in the current codebase.

## DB config

Uses the same default MySQL connection as Java:
- host: `localhost`
- port: `8889`
- db: `cricket Simulation`
- user: `root`
- password: `root`

Override using env vars:
- `CRICKPY_DB_HOST`
- `CRICKPY_DB_PORT`
- `CRICKPY_DB_NAME`
- `CRICKPY_DB_USER`
- `CRICKPY_DB_PASSWORD`
