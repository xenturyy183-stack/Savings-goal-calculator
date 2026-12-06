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

## Windows desktop app

Create a standalone desktop shortcut by following [the Windows desktop app instructions](desktop/README.md). It opens the live planner in a Microsoft Edge app window and requires an internet connection.


