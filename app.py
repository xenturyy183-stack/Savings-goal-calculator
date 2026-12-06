import calendar
import math
import os
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import wraps
from pathlib import Path

from flask import Flask, abort, flash, redirect, render_template, request, send_from_directory, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash


PROJECT_DIR = Path(__file__).resolve().parent
DATABASE_FILE = Path(os.environ.get("SAVINGS_DATABASE", PROJECT_DIR / "savings.sqlite3"))
ANDROID_APP_FILE = PROJECT_DIR / "public" / "downloads" / "savings-goal-calculator.apk"
ANDROID_APP_URL = "/downloads/savings-goal-calculator.apk"
DESKTOP_APP_FILE = PROJECT_DIR / "public" / "downloads" / "SavingsGoalPlanner.cmd"
DESKTOP_APP_URL = "/downloads/SavingsGoalPlanner.cmd"
FREQUENCIES = {"weekly": "Weekly", "biweekly": "Every two weeks", "monthly": "Monthly"}
MAX_AMOUNT_CENTS = 9_000_000_000_000_000

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
    DATABASE=str(DATABASE_FILE),
    DATABASE_URL=os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV")),
)


class DatabaseConnection:
    def __init__(self, connection, dialect):
        self.connection = connection
        self.dialect = dialect

    def execute(self, query, parameters=()):
        if self.dialect == "postgres":
            query = query.replace("?", "%s")
        return self.connection.execute(query, parameters)

    def commit(self):
        self.connection.commit()

    def close(self):
        self.connection.close()


def connect_db():
    database_url = app.config.get("DATABASE_URL")
    if database_url:
        import psycopg
        from psycopg.rows import dict_row

        return DatabaseConnection(
            psycopg.connect(database_url, row_factory=dict_row), "postgres"
        )
    if os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"):
        raise RuntimeError(
            "Set DATABASE_URL to a persistent PostgreSQL database in Vercel."
        )
    connection = sqlite3.connect(app.config["DATABASE"])
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return DatabaseConnection(connection, "sqlite")


def init_db():
    if (os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV")) and not app.config.get("DATABASE_URL"):
        raise RuntimeError(
            "Set DATABASE_URL to a persistent PostgreSQL database in Vercel."
        )
    if not app.config.get("DATABASE_URL"):
        Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_db()) as connection:
        id_type = "INTEGER PRIMARY KEY AUTOINCREMENT" if connection.dialect == "sqlite" else "BIGSERIAL PRIMARY KEY"
        amount_type = "INTEGER" if connection.dialect == "sqlite" else "BIGINT"
        user_id_type = "INTEGER" if connection.dialect == "sqlite" else "BIGINT"
        statements = [
            f"""
            CREATE TABLE IF NOT EXISTS users (
                id {id_type},
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS goals (
                id {id_type},
                user_id {user_id_type} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                target_cents {amount_type} NOT NULL CHECK (target_cents > 0),
                starting_cents {amount_type} NOT NULL DEFAULT 0 CHECK (starting_cents >= 0),
                planned_cents {amount_type} NOT NULL CHECK (planned_cents >= 0),
                frequency TEXT NOT NULL CHECK (frequency IN ('weekly', 'biweekly', 'monthly')),
                target_date TEXT,
                created_on TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS deposits (
                id {id_type},
                goal_id {user_id_type} NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
                amount_cents {amount_type} NOT NULL CHECK (amount_cents > 0),
                deposited_on TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS goals_by_user
                ON goals (user_id, id)
            """,
            """
            CREATE INDEX IF NOT EXISTS deposits_by_goal_date
                ON deposits (goal_id, deposited_on, id)
            """,
        ]
        for statement in statements:
            connection.execute(statement)
        connection.commit()


@app.before_request
def ensure_database():
    if not app.extensions.get("savings_database_initialized"):
        if (os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV")) and not os.environ.get("SECRET_KEY"):
            raise RuntimeError("Set a stable SECRET_KEY in the Vercel project environment.")
        init_db()
        app.extensions["savings_database_initialized"] = True


def csrf_token():
    token = session.get("_csrf_token")
    if token is None:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


@app.context_processor
def inject_template_helpers():
    return {
        "csrf_token": csrf_token,
        "frequencies": FREQUENCIES,
        "android_app_available": ANDROID_APP_FILE.is_file()
        or bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV")),
        "desktop_app_available": DESKTOP_APP_FILE.is_file()
        or bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV")),
    }


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


@app.before_request
def protect_post_requests():
    if request.method == "POST":
        submitted = request.form.get("csrf_token", "")
        stored = session.get("_csrf_token", "")
        if not stored or not secrets.compare_digest(submitted, stored):
            abort(400, description="The form expired. Reload the page and try again.")


def amount_to_cents(value, label, allow_zero=False):
    try:
        amount = Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{label} must be a valid amount.")
    if not amount.is_finite() or amount < 0 or (not allow_zero and amount == 0):
        qualifier = "zero or more" if allow_zero else "greater than zero"
        raise ValueError(f"{label} must be {qualifier}.")
    cents = int(amount * 100)
    if cents > MAX_AMOUNT_CENTS:
        raise ValueError(f"{label} is too large.")
    return cents


def parse_date(value, label, optional=False):
    if not value and optional:
        return None
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a valid date.")


def add_period(start, periods, frequency):
    if frequency == "weekly":
        return start + timedelta(days=7 * periods)
    if frequency == "biweekly":
        return start + timedelta(days=14 * periods)
    if frequency != "monthly":
        raise ValueError("Choose a valid deposit frequency.")
    month_index = start.year * 12 + start.month - 1 + periods
    year, month_zero_based = divmod(month_index, 12)
    month = month_zero_based + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def periods_until(start, end, frequency):
    periods = 0
    while True:
        try:
            next_date = add_period(start, periods + 1, frequency)
        except (OverflowError, ValueError):
            return periods
        if next_date > end:
            return periods
        periods += 1


def required_deposit(target_cents, balance_cents, target_date, frequency, today=None):
    today = today or date.today()
    remaining = max(0, target_cents - balance_cents)
    periods = periods_until(today, target_date, frequency)
    if remaining == 0:
        return 0
    if periods == 0:
        return None
    return (remaining + periods - 1) // periods


def estimate_completion(target_cents, balance_cents, deposit_cents, frequency, today=None):
    today = today or date.today()
    remaining = max(0, target_cents - balance_cents)
    if remaining == 0:
        return today
    if deposit_cents <= 0:
        return None
    periods = (remaining + deposit_cents - 1) // deposit_cents
    try:
        return add_period(today, periods, frequency)
    except (OverflowError, ValueError):
        return None


def money(cents):
    return f"${Decimal(cents) / Decimal(100):,.2f}"


app.jinja_env.filters["money"] = money


def make_chart(goal, deposits, today):
    left, top, width, height = 42, 18, 572, 150
    current = goal["balance_cents"]
    eta = estimate_completion(
        goal["target_cents"], current, goal["planned_cents"], goal["frequency"], today
    )
    target_date = date.fromisoformat(goal["target_date"]) if goal["target_date"] else None
    end = max(filter(None, [target_date, eta, today + timedelta(days=30)]))
    start = date.fromisoformat(goal["created_on"])
    span_days = max(1, (end - start).days)
    target = goal["target_cents"]

    def point(day, amount):
        x = left + width * (day - start).days / span_days
        y = top + height * (1 - min(amount, target) / target)
        return f"{x:.1f},{y:.1f}"

    actual_points = [point(start, goal["starting_cents"])]
    running = goal["starting_cents"]
    for deposit in deposits:
        deposited_on = date.fromisoformat(deposit["deposited_on"])
        running += deposit["amount_cents"]
        actual_points.append(point(deposited_on, running))
    if not deposits or date.fromisoformat(deposits[-1]["deposited_on"]) < today:
        actual_points.append(point(today, current))

    projected_points = [point(today, current)]
    if eta and eta > today:
        count = periods_until(today, eta, goal["frequency"])
        for period in range(1, min(count, 60) + 1):
            try:
                day = add_period(today, period, goal["frequency"])
            except (OverflowError, ValueError):
                break
            projected_points.append(point(day, current + period * goal["planned_cents"]))
        if len(projected_points) > 1 and count > 60:
            projected_points[-1] = point(eta, target)

    return {
        "actual": " ".join(actual_points),
        "projected": " ".join(projected_points),
        "start_label": start.strftime("%b %Y"),
        "end_label": end.strftime("%b %Y"),
        "today_marker": point(today, current),
        "target_y": top,
    }


def get_goals(user_id, today):
    with closing(connect_db()) as connection:
        rows = connection.execute(
            """
            SELECT g.*,
                   COALESCE(SUM(d.amount_cents), 0) AS deposited_cents
            FROM goals g
            LEFT JOIN deposits d ON d.goal_id = g.id
            WHERE g.user_id = ?
            GROUP BY g.id
            ORDER BY g.id DESC
            """,
            (user_id,),
        ).fetchall()
        goals = []
        for row in rows:
            goal = dict(row)
            goal["deposited_cents"] = int(goal["deposited_cents"])
            goal["balance_cents"] = goal["starting_cents"] + goal["deposited_cents"]
            goal["progress"] = min(
                100, goal["balance_cents"] * 100 / goal["target_cents"]
            )
            goal["remaining_cents"] = max(
                0, goal["target_cents"] - goal["balance_cents"]
            )
            goal["eta"] = estimate_completion(
                goal["target_cents"],
                goal["balance_cents"],
                goal["planned_cents"],
                goal["frequency"],
                today,
            )
            goal["required_cents"] = (
                required_deposit(
                    goal["target_cents"],
                    goal["balance_cents"],
                    date.fromisoformat(goal["target_date"]),
                    goal["frequency"],
                    today,
                )
                if goal["target_date"]
                else None
            )
            goal["milestones"] = []
            for percent in (25, 50, 75, 100):
                milestone_cents = math.ceil(goal["target_cents"] * percent / 100)
                if milestone_cents <= goal["balance_cents"]:
                    milestone_date = "Reached"
                elif goal["planned_cents"] <= 0:
                    milestone_date = "Add a deposit plan"
                else:
                    milestone_date = estimate_completion(
                        milestone_cents,
                        goal["balance_cents"],
                        goal["planned_cents"],
                        goal["frequency"],
                        today,
                    )
                    milestone_date = milestone_date.strftime("%b %d, %Y") if milestone_date else "Not estimated"
                goal["milestones"].append(
                    {
                        "percent": percent,
                        "amount_cents": milestone_cents,
                        "date": milestone_date,
                    }
                )
            deposits = connection.execute(
                """
                SELECT amount_cents, deposited_on FROM deposits
                WHERE goal_id = ? ORDER BY deposited_on, id
                """,
                (goal["id"],),
            ).fetchall()
            goal["chart"] = make_chart(goal, deposits, today)
            goal["latest_deposits"] = list(reversed(deposits[-5:]))
            goals.append(goal)
    return goals


def render_dashboard(compare_result=None, compare_values=None):
    goals = get_goals(session["user_id"], date.today())
    return render_template(
        "index.html",
        goals=goals,
        username=session.get("username", ""),
        today=date.today().isoformat(),
        tomorrow=(date.today() + timedelta(days=1)).isoformat(),
        compare_result=compare_result,
        compare_values=compare_values or {},
    )


def find_goal(connection, goal_id, user_id):
    goal = connection.execute(
        "SELECT id, created_on FROM goals WHERE id = ? AND user_id = ?",
        (goal_id, user_id),
    ).fetchone()
    if goal is None:
        abort(404)
    return goal


@app.get("/register")
def register():
    if "user_id" in session:
        return redirect(url_for("index"))
    return render_template("auth.html", mode="register")


@app.post("/register")
def create_account():
    username = request.form.get("username", "").strip().lower()
    password = request.form.get("password", "")
    if not re.fullmatch(r"[a-z0-9._-]{3,30}", username):
        flash("Username must be 3–30 characters: letters, numbers, dots, dashes, or underscores.", "error")
        return render_template("auth.html", mode="register"), 400
    if len(password) < 10 or len(password) > 128:
        flash("Password must be between 10 and 128 characters.", "error")
        return render_template("auth.html", mode="register"), 400

    with closing(connect_db()) as connection:
        result = connection.execute(
            """
            INSERT INTO users (username, password_hash) VALUES (?, ?)
            ON CONFLICT (username) DO NOTHING
            """,
            (username, generate_password_hash(password)),
        )
        if result.rowcount == 0:
            flash("That username is already taken. Try another.", "error")
            return render_template("auth.html", mode="register"), 409
        user = connection.execute(
            "SELECT id, username FROM users WHERE username = ?", (username,)
        ).fetchone()
        connection.commit()

    session.clear()
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    flash("Your account is ready. Start planning your first goal.", "success")
    return redirect(url_for("index"))


@app.get("/login")
def login():
    if "user_id" in session:
        return redirect(url_for("index"))
    return render_template("auth.html", mode="login")


@app.post("/login")
def sign_in():
    username = request.form.get("username", "").strip().lower()
    password = request.form.get("password", "")
    with closing(connect_db()) as connection:
        user = connection.execute(
            "SELECT id, username, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()
    if user is None or not check_password_hash(user["password_hash"], password):
        flash("Username or password is incorrect.", "error")
        return render_template("auth.html", mode="login"), 401

    session.clear()
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    return redirect(url_for("index"))


@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/")
@login_required
def index():
    return render_dashboard()


@app.get("/styles.css")
def stylesheet():
    return send_from_directory(PROJECT_DIR / "public", "styles.css")


@app.get("/download/mobile-app")
def download_mobile_app():
    if not ANDROID_APP_FILE.is_file():
        if os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"):
            return redirect(ANDROID_APP_URL)
        return "The Android app download is not available yet.", 404
    response = send_from_directory(
        ANDROID_APP_FILE.parent,
        ANDROID_APP_FILE.name,
        mimetype="application/vnd.android.package-archive",
        as_attachment=True,
        download_name="savings-goal-calculator.apk",
        conditional=True,
    )
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.get("/download/desktop-app")
def download_desktop_app():
    if not DESKTOP_APP_FILE.is_file():
        if os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"):
            return redirect(DESKTOP_APP_URL)
        return "The Windows desktop app download is not available yet.", 404
    response = send_from_directory(
        DESKTOP_APP_FILE.parent,
        DESKTOP_APP_FILE.name,
        mimetype="application/octet-stream",
        as_attachment=True,
        download_name="SavingsGoalPlanner.cmd",
        conditional=True,
    )
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.post("/goals")
@login_required
def create_goal():
    try:
        name = request.form.get("name", "").strip()
        if not name or len(name) > 80:
            raise ValueError("Give your goal a name of 1–80 characters.")
        target_cents = amount_to_cents(request.form.get("target_amount", ""), "Target")
        starting_cents = amount_to_cents(
            request.form.get("starting_amount", "0"), "Already saved", allow_zero=True
        )
        planned_cents = amount_to_cents(
            request.form.get("deposit_amount", "0"), "Planned deposit", allow_zero=True
        )
        frequency = request.form.get("frequency", "")
        if frequency not in FREQUENCIES:
            raise ValueError("Choose a valid deposit frequency.")
        target = parse_date(request.form.get("target_date", ""), "Target date", optional=True)
        if target and target <= date.today():
            raise ValueError("Target date must be in the future.")
        with closing(connect_db()) as connection:
            connection.execute(
                """
                INSERT INTO goals
                    (user_id, name, target_cents, starting_cents, planned_cents, frequency, target_date, created_on)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session["user_id"],
                    name,
                    target_cents,
                    starting_cents,
                    planned_cents,
                    frequency,
                    target.isoformat() if target else None,
                    date.today().isoformat(),
                ),
            )
            connection.commit()
        flash(f"“{name}” is ready to track.", "success")
    except ValueError as error:
        flash(str(error), "error")
    return redirect(url_for("index"))


@app.post("/goals/<int:goal_id>/deposit")
@login_required
def add_deposit(goal_id):
    try:
        amount_cents = amount_to_cents(request.form.get("amount", ""), "Deposit")
        deposited_on = parse_date(request.form.get("deposited_on", ""), "Deposit date")
        if deposited_on > date.today():
            raise ValueError("Deposit date cannot be in the future.")
        with closing(connect_db()) as connection:
            goal = find_goal(connection, goal_id, session["user_id"])
            if deposited_on < date.fromisoformat(goal["created_on"]):
                raise ValueError("Deposit date cannot be before this goal was created.")
            connection.execute(
                "INSERT INTO deposits (goal_id, amount_cents, deposited_on) VALUES (?, ?, ?)",
                (goal_id, amount_cents, deposited_on.isoformat()),
            )
            connection.commit()
        flash("Deposit added to your progress.", "success")
    except ValueError as error:
        flash(str(error), "error")
    return redirect(url_for("index"))


@app.post("/goals/<int:goal_id>/plan")
@login_required
def update_plan(goal_id):
    try:
        planned_cents = amount_to_cents(
            request.form.get("deposit_amount", ""), "Planned deposit", allow_zero=True
        )
        frequency = request.form.get("frequency", "")
        if frequency not in FREQUENCIES:
            raise ValueError("Choose a valid deposit frequency.")
        target = parse_date(request.form.get("target_date", ""), "Target date", optional=True)
        if target and target <= date.today():
            raise ValueError("Target date must be in the future.")
        with closing(connect_db()) as connection:
            find_goal(connection, goal_id, session["user_id"])
            connection.execute(
                "UPDATE goals SET planned_cents = ?, frequency = ?, target_date = ? WHERE id = ? AND user_id = ?",
                (
                    planned_cents,
                    frequency,
                    target.isoformat() if target else None,
                    goal_id,
                    session["user_id"],
                ),
            )
            connection.commit()
        flash("Your savings plan was updated.", "success")
    except ValueError as error:
        flash(str(error), "error")
    return redirect(url_for("index"))


@app.post("/goals/<int:goal_id>/delete")
@login_required
def delete_goal(goal_id):
    with closing(connect_db()) as connection:
        find_goal(connection, goal_id, session["user_id"])
        connection.execute(
            "DELETE FROM goals WHERE id = ? AND user_id = ?",
            (goal_id, session["user_id"]),
        )
        connection.commit()
    flash("Savings goal deleted.", "success")
    return redirect(url_for("index"))


@app.post("/compare")
@login_required
def compare():
    values = {
        "goal_id": request.form.get("goal_id", ""),
        "amount_a": request.form.get("amount_a", ""),
        "frequency_a": request.form.get("frequency_a", "weekly"),
        "amount_b": request.form.get("amount_b", ""),
        "frequency_b": request.form.get("frequency_b", "monthly"),
    }
    try:
        goal_id = int(values["goal_id"])
        amount_a = amount_to_cents(values["amount_a"], "Scenario A deposit")
        amount_b = amount_to_cents(values["amount_b"], "Scenario B deposit")
        if values["frequency_a"] not in FREQUENCIES or values["frequency_b"] not in FREQUENCIES:
            raise ValueError("Choose valid deposit frequencies.")
        with closing(connect_db()) as connection:
            row = connection.execute(
                """
                SELECT g.*, COALESCE(SUM(d.amount_cents), 0) AS deposited_cents
                FROM goals g LEFT JOIN deposits d ON d.goal_id = g.id
                WHERE g.id = ? AND g.user_id = ? GROUP BY g.id
                """,
                (goal_id, session["user_id"]),
            ).fetchone()
        if row is None:
            raise ValueError("Choose a savings goal to compare.")
        balance = row["starting_cents"] + int(row["deposited_cents"])
        scenarios = []
        for label, amount, frequency in (
            ("Scenario A", amount_a, values["frequency_a"]),
            ("Scenario B", amount_b, values["frequency_b"]),
        ):
            eta = estimate_completion(
                row["target_cents"], balance, amount, frequency, date.today()
            )
            scenarios.append(
                {
                    "label": label,
                    "amount_cents": amount,
                    "frequency": FREQUENCIES[frequency],
                    "eta": eta.strftime("%b %d, %Y") if eta else "Not estimated",
                    "total_cents": amount
                    * periods_until(date.today(), eta, frequency)
                    + balance
                    if eta
                    else None,
                }
            )
        comparison = {"goal_name": row["name"], "scenarios": scenarios}
        return render_dashboard(comparison, values)
    except (ValueError, TypeError):
        flash("Enter two valid deposits and select a goal to compare.", "error")
        return render_dashboard(compare_values=values)


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
