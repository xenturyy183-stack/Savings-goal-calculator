# Savings planner

A Flask savings planner with individual accounts, recurring deposit plans, goal comparisons, progress charts, and milestone forecasts.

## Run locally

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000` and create an account. Local development uses SQLite and creates `savings.sqlite3` automatically.

## Install as a desktop app

In Microsoft Edge, open the deployed planner and select **Install app** when the prompt appears. You can also install it from **Settings and more → Apps → Install this site as an app**. The app uses your online account and needs an internet connection; private pages and savings data are not cached for offline use.


