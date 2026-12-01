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

## Deploy to Vercel

1. Push this project folder to a Git repository and import it into Vercel. Vercel detects the Flask application from `app.py` and installs dependencies from `requirements.txt`.
2. Add a PostgreSQL database through the Vercel Marketplace (for example, Neon). Make its connection string available to the project as `DATABASE_URL`. The app also recognizes `POSTGRES_URL`.
3. Generate a long random secret locally with `python -c "import secrets; print(secrets.token_hex(32))"`. Add the result as the `SECRET_KEY` environment variable in Vercel. Do not commit the value.
4. Deploy. The app creates its PostgreSQL tables on the first request. Vercel serves the stylesheet from `public/styles.css`.

The app requires PostgreSQL on Vercel; it deliberately refuses to use a local SQLite file there because that file is not durable deployment storage. Local SQLite data is not automatically copied to PostgreSQL.
