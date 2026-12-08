"""Dormitory server.

The browser only sends form submissions to this process. This process is
the only one that opens PostgreSQL. Students and staff share the sign-in
page, then each role is sent to a different home.
"""

import os
import sys
import traceback
from functools import wraps
from pathlib import Path

import psycopg
from flask import Flask, flash, redirect, render_template, request, session, url_for
from psycopg.rows import dict_row
from werkzeug.exceptions import HTTPException

ROOT = Path(__file__).resolve().parent.parent

DB = {
    "host": "localhost",
    "port": 5432,
    "dbname": "csc3170",
    "user": "postgres",
}

STATUS_LABELS = {
    "pending": "Pending",
    "in_progress": "In progress",
    "completed": "Completed",
    "approved": "Approved",
    "rejected": "Rejected",
    "unpaid": "Unpaid",
    "paid": "Paid",
}

ROOMS_SQL = """
SELECT r.room_id,
       r.building_no,
       r.floor_no,
       r.door_no,
       r.capacity,
       COUNT(a.assignment_id) AS occupants,
       r.capacity - COUNT(a.assignment_id) AS vacancies
FROM room r
LEFT JOIN assignment a
    ON a.room_id = r.room_id
   AND a.end_date IS NULL
GROUP BY r.room_id, r.building_no, r.floor_no, r.door_no, r.capacity
ORDER BY r.room_id
"""

app = Flask(__name__)
app.secret_key = "csc3170-dormitory-desk"


def database_password():
    from_env = os.environ.get("PGPASSWORD", "").strip()
    if from_env:
        return from_env
    password_file = ROOT / "db.password"
    if password_file.exists():
        return password_file.read_text(encoding="utf-8").strip()
    return ""


def connect():
    password = database_password()
    if not password:
        raise psycopg.OperationalError(
            "Create Submission\\db.password with the postgres password, then start the server again."
        )
    return psycopg.connect(password=password, row_factory=dict_row, **DB)


def log_sql(statement):
    print("\n" + statement.strip() + "\n", flush=True)


def home_for(role):
    return "student_home" if role == "student" else "admin_home"


def signed_in(role):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "account_id" not in session:
                return redirect(url_for("login"))
            if session.get("role") != role:
                flash("That page is for the other role.", "bad")
                return redirect(url_for(home_for(session.get("role"))))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def room_counts(connection):
    with connection.cursor() as cur:
        cur.execute(ROOMS_SQL)
        return cur.fetchall()


@app.context_processor
def inject_labels():
    return {"status_label": STATUS_LABELS, "signed_in_user": session if session.get("account_id") else None}


@app.get("/")
def index():
    if session.get("account_id"):
        return redirect(url_for(home_for(session.get("role"))))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        sql = """
SELECT account_id, username, full_name, role
FROM account
WHERE username = %s
  AND password = %s
"""
        log_sql(
            "SELECT account_id, username, full_name, role\n"
            f"FROM account\nWHERE username = '{username}'\n  AND password = '{password}';"
        )
        with connect() as connection:
            with connection.cursor() as cur:
                cur.execute(sql, (username, password))
                account = cur.fetchone()
        if account is None:
            flash("That username and password do not match.", "bad")
            return render_template("login.html", username=username)
        session.clear()
        session["account_id"] = account["account_id"]
        session["username"] = account["username"]
        session["full_name"] = account["full_name"]
        session["role"] = account["role"]
        return redirect(url_for(home_for(account["role"])))
    return render_template("login.html", username="")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not full_name or not username or not password:
            flash("Name, username, and password are all required.", "bad")
            return render_template("register.html", full_name=full_name, username=username)
        sql = """
INSERT INTO account (username, password, full_name, role)
VALUES (%s, %s, %s, 'student')
"""
        log_sql(
            "INSERT INTO account (username, password, full_name, role)\n"
            f"VALUES ('{username}', '{password}', '{full_name}', 'student');"
        )
        try:
            with connect() as connection:
                with connection.transaction():
                    with connection.cursor() as cur:
                        cur.execute(sql, (username, password, full_name))
        except psycopg.errors.UniqueViolation:
            flash("That username is already taken.", "bad")
            return render_template("register.html", full_name=full_name, username=username)
        flash("Account created. Sign in with it.", "ok")
        return redirect(url_for("login"))
    return render_template("register.html", full_name="", username="")


@app.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/student")
@signed_in("student")
def student_home():
    account_id = session["account_id"]
    with connect() as connection:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT tel FROM account WHERE account_id = %s
                """,
                (account_id,),
            )
            account = cur.fetchone()
            cur.execute(
                """
                SELECT a.room_id, r.building_no, r.floor_no, r.door_no, r.capacity
                FROM assignment AS a
                JOIN room AS r ON r.room_id = a.room_id
                WHERE a.account_id = %s
                  AND a.end_date IS NULL
                """,
                (account_id,),
            )
            current = cur.fetchone()
            cur.execute(
                """
                SELECT account.full_name
                FROM assignment AS me
                JOIN assignment AS mates
                    ON mates.room_id = me.room_id
                   AND mates.end_date IS NULL
                   AND mates.account_id <> me.account_id
                JOIN account ON account.account_id = mates.account_id
                WHERE me.account_id = %s
                  AND me.end_date IS NULL
                ORDER BY account.full_name
                """,
                (account_id,),
            )
            roommates = [row["full_name"] for row in cur.fetchall()]
            cur.execute(
                """
                SELECT request_id, from_room_id, to_room_id, status
                FROM room_change_request
                WHERE account_id = %s
                ORDER BY request_id DESC
                """,
                (account_id,),
            )
            moves = cur.fetchall()
            cur.execute(
                """
                SELECT request_id, room_id, issue, status
                FROM maintenance_request
                WHERE account_id = %s
                ORDER BY request_id DESC
                """,
                (account_id,),
            )
            repairs = cur.fetchall()
            cur.execute(
                """
                SELECT period, room_id, water_cny, electricity_cny, total_cny, status
                FROM bill
                WHERE account_id = %s
                ORDER BY period DESC
                """,
                (account_id,),
            )
            bills = cur.fetchall()
        rooms = room_counts(connection)
    occupancy = None
    if current is not None:
        occupancy = next((room for room in rooms if room["room_id"] == current["room_id"]), None)
    return render_template(
        "student.html",
        account=account,
        current=current,
        occupancy=occupancy,
        roommates=roommates,
        rooms=rooms,
        moves=moves,
        repairs=repairs,
        bills=bills,
    )


@app.route("/profile", methods=["GET", "POST"])
def profile():
    if "account_id" not in session:
        return redirect(url_for("login"))
    if request.method == "POST":
        tel = request.form.get("tel", "").strip()
        log_sql(
            "UPDATE account\n"
            f"SET tel = '{tel}'\n"
            f"WHERE account_id = {session['account_id']};"
        )
        with connect() as connection:
            with connection.transaction():
                with connection.cursor() as cur:
                    cur.execute(
                        "UPDATE account SET tel = %s WHERE account_id = %s",
                        (tel or None, session["account_id"]),
                    )
        flash("Phone number saved.", "ok")
        return redirect(url_for("profile"))
    with connect() as connection:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT full_name, username, role, tel
                FROM account
                WHERE account_id = %s
                """,
                (session["account_id"],),
            )
            account = cur.fetchone()
    return render_template("profile.html", account=account)


@app.post("/student/room-change")
@signed_in("student")
def student_room_change():
    to_room = request.form.get("to_room_id", "").strip()
    account_id = session["account_id"]
    with connect() as connection:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT assignment_id, room_id
                FROM assignment
                WHERE account_id = %s
                  AND end_date IS NULL
                """,
                (account_id,),
            )
            current = cur.fetchone()
        if current is None:
            flash("You do not have a room yet, so a move cannot be requested.", "bad")
            return redirect(url_for("student_home"))
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT request_id
                FROM room_change_request
                WHERE account_id = %s
                  AND status = 'pending'
                """,
                (account_id,),
            )
            waiting = cur.fetchone()
        if waiting is not None:
            flash(
                f"Request A{waiting['request_id']} is already waiting. A second request was not created.",
                "bad",
            )
            return redirect(url_for("student_home"))
        evidence = (
            "SELECT assignment_id, room_id\n"
            "FROM assignment\n"
            f"WHERE account_id = {account_id}\n"
            "  AND end_date IS NULL;\n"
            f"-- Open assignment is room {current['room_id']}. This is the row the check uses."
        )
        log_sql(evidence)
        if to_room == current["room_id"]:
            flash(f"Student already occupies room {current['room_id']}. Your room remains {current['room_id']}.", "bad")
            return redirect(url_for("student_home"))
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT room.capacity, COUNT(assignment.assignment_id) AS occupants
                FROM room
                LEFT JOIN assignment
                    ON assignment.room_id = room.room_id
                   AND assignment.end_date IS NULL
                WHERE room.room_id = %s
                GROUP BY room.capacity
                """,
                (to_room,),
            )
            target = cur.fetchone()
        if target is not None and target["occupants"] >= target["capacity"]:
            log_sql(
                "SELECT COUNT(*) AS occupants\n"
                "FROM assignment\n"
                f"WHERE room_id = '{to_room}' AND end_date IS NULL;\n"
                f"-- Room {to_room} has {target['occupants']} of {target['capacity']} beds. No insert."
            )
            flash(f"Room {to_room} is full. Your room remains {current['room_id']}.", "bad")
            return redirect(url_for("student_home"))
        shown = (
            "INSERT INTO room_change_request (account_id, from_room_id, to_room_id)\n"
            f"VALUES ({account_id}, '{current['room_id']}', '{to_room}');"
        )
        log_sql(shown)
        try:
            with connection.transaction():
                with connection.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO room_change_request (account_id, from_room_id, to_room_id)
                        VALUES (%s, %s, %s)
                        RETURNING request_id
                        """,
                        (account_id, current["room_id"], to_room),
                    )
                    created = cur.fetchone()
        except psycopg.errors.RaiseException as exc:
            reason = (exc.diag.message_primary if exc.diag else None) or str(exc)
            flash(f"{reason}. Your room remains {current['room_id']}.", "bad")
            return redirect(url_for("student_home"))
        except psycopg.errors.UniqueViolation:
            flash("A move is already waiting. A second request was not created.", "bad")
            return redirect(url_for("student_home"))
    flash(f"Request A{created['request_id']} is pending. Your room remains {current['room_id']}.", "ok")
    return redirect(url_for("student_home"))


@app.post("/student/maintenance")
@signed_in("student")
def student_maintenance():
    room_id = request.form.get("room_id", "").strip()
    issue = request.form.get("issue", "").strip()
    if not room_id or not issue:
        flash("Choose a room and describe the problem.", "bad")
        return redirect(url_for("student_home"))
    account_id = session["account_id"]
    with connect() as connection:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT request_id
                FROM maintenance_request
                WHERE account_id = %s
                  AND room_id = %s
                  AND issue = %s
                  AND status <> 'completed'
                """,
                (account_id, room_id, issue),
            )
            existing = cur.fetchone()
        if existing is not None:
            log_sql(
                "SELECT request_id\n"
                "FROM maintenance_request\n"
                f"WHERE account_id = {account_id}\n"
                f"  AND room_id = '{room_id}'\n"
                f"  AND issue = '{issue}'\n"
                "  AND status <> 'completed';\n"
                f"-- Open repair R{existing['request_id']} already exists. No insert."
            )
            flash(
                f"Repair R{existing['request_id']} is already open for this problem. A second one was not created.",
                "bad",
            )
            return redirect(url_for("student_home"))
        log_sql(
            "INSERT INTO maintenance_request (account_id, room_id, issue)\n"
            f"VALUES ({account_id}, '{room_id}', '{issue}');"
        )
        try:
            with connection.transaction():
                with connection.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO maintenance_request (account_id, room_id, issue)
                        VALUES (%s, %s, %s)
                        RETURNING request_id
                        """,
                        (account_id, room_id, issue),
                    )
                    created = cur.fetchone()
        except psycopg.errors.UniqueViolation:
            flash("That repair is already open. A second one was not created.", "bad")
            return redirect(url_for("student_home"))
        except psycopg.errors.ForeignKeyViolation:
            flash("That room does not exist.", "bad")
            return redirect(url_for("student_home"))
        flash(f"Repair R{created['request_id']} has been sent.", "ok")
        return redirect(url_for("student_home"))


@app.get("/admin")
@signed_in("admin")
def admin_home():
    with connect() as connection:
        rooms = room_counts(connection)
        with connection.cursor() as cur:
            cur.execute("SELECT tel FROM account WHERE account_id = %s", (session["account_id"],))
            account = cur.fetchone()
            cur.execute(
                """
                SELECT r.request_id, r.from_room_id, r.to_room_id, r.status, a.full_name
                FROM room_change_request AS r
                JOIN account AS a ON a.account_id = r.account_id
                ORDER BY r.request_id DESC
                """
            )
            moves = cur.fetchall()
            cur.execute(
                """
                SELECT m.request_id, m.room_id, m.issue, m.status, a.full_name
                FROM maintenance_request AS m
                JOIN account AS a ON a.account_id = m.account_id
                ORDER BY m.request_id DESC
                """
            )
            repairs = cur.fetchall()
            cur.execute(
                """
                SELECT account_id, full_name, username
                FROM account
                WHERE role = 'student'
                ORDER BY full_name
                """
            )
            students = cur.fetchall()
            cur.execute(
                """
                SELECT a.room_id, account.full_name
                FROM assignment AS a
                JOIN account ON account.account_id = a.account_id
                WHERE a.end_date IS NULL
                ORDER BY account.full_name
                """
            )
            residents = {}
            for row in cur.fetchall():
                residents.setdefault(row["room_id"], []).append(row["full_name"])
        for room in rooms:
            room["residents"] = residents.get(room["room_id"], [])
    return render_template(
        "admin.html",
        account=account,
        rooms=rooms,
        moves=moves,
        repairs=repairs,
        students=students,
    )


@app.get("/admin/students/<int:account_id>")
@signed_in("admin")
def student_info(account_id):
    with connect() as connection:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT full_name, username, tel, role
                FROM account
                WHERE account_id = %s
                """,
                (account_id,),
            )
            account = cur.fetchone()
            cur.execute(
                """
                SELECT r.room_id, r.building_no, r.floor_no, r.door_no
                FROM assignment AS a
                JOIN room AS r ON r.room_id = a.room_id
                WHERE a.account_id = %s
                  AND a.end_date IS NULL
                """,
                (account_id,),
            )
            room = cur.fetchone()
    if account is None or account["role"] != "student":
        flash("That student was not found.", "bad")
        return redirect(url_for("admin_home"))
    log_sql(
        "SELECT full_name, username, tel FROM account WHERE account_id = "
        f"{account_id};\n"
        "SELECT r.room_id, r.building_no, r.floor_no, r.door_no\n"
        "FROM assignment AS a\n"
        "JOIN room AS r ON r.room_id = a.room_id\n"
        f"WHERE a.account_id = {account_id} AND a.end_date IS NULL;"
    )
    return render_template("student_info.html", account=account, room=room)


@app.post("/admin/students/<int:account_id>/delete")
@signed_in("admin")
def delete_student(account_id):
    if account_id == session["account_id"]:
        flash("You cannot delete the account you are signed in with.", "bad")
        return redirect(url_for("admin_home"))
    shown = f"""
BEGIN;
DELETE FROM room_change_request WHERE account_id = {account_id};
DELETE FROM maintenance_request WHERE account_id = {account_id};
DELETE FROM bill WHERE account_id = {account_id};
DELETE FROM assignment WHERE account_id = {account_id};
DELETE FROM account WHERE account_id = {account_id} AND role = 'student';
COMMIT;
"""
    log_sql(shown)
    with connect() as connection:
        with connection.transaction():
            with connection.cursor() as cur:
                cur.execute(
                    "SELECT full_name, role FROM account WHERE account_id = %s",
                    (account_id,),
                )
                person = cur.fetchone()
                if person is None or person["role"] != "student":
                    flash("That student was not found.", "bad")
                    return redirect(url_for("admin_home"))
                cur.execute("DELETE FROM room_change_request WHERE account_id = %s", (account_id,))
                cur.execute("DELETE FROM maintenance_request WHERE account_id = %s", (account_id,))
                cur.execute("DELETE FROM bill WHERE account_id = %s", (account_id,))
                cur.execute("DELETE FROM assignment WHERE account_id = %s", (account_id,))
                cur.execute(
                    "DELETE FROM account WHERE account_id = %s AND role = 'student'",
                    (account_id,),
                )
    flash(f"{person['full_name']} was deleted, including their room and requests.", "ok")
    return redirect(url_for("admin_home"))


@app.post("/admin/requests/<int:request_id>/approve")
@signed_in("admin")
def approve_move(request_id):
    with connect() as connection:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT request_id, account_id, from_room_id, to_room_id, status
                FROM room_change_request
                WHERE request_id = %s
                """,
                (request_id,),
            )
            change = cur.fetchone()
        if change is None:
            flash("That request was not found.", "bad")
            return redirect(url_for("admin_home"))

        shown = f"""
BEGIN;
UPDATE room_change_request
SET status = 'approved', decided_at = CURRENT_TIMESTAMP
WHERE request_id = {request_id};
-- If this row is already decided, reject_repeat_decision aborts the transaction
-- before either assignment statement runs.
UPDATE assignment
SET end_date = CURRENT_DATE
WHERE account_id = {change['account_id']} AND end_date IS NULL;
INSERT INTO assignment (account_id, room_id)
VALUES ({change['account_id']}, '{change['to_room_id']}');
COMMIT;
"""
        log_sql(shown)
        try:
            with connection.transaction():
                with connection.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE room_change_request
                        SET status = 'approved', decided_at = CURRENT_TIMESTAMP
                        WHERE request_id = %s
                        """,
                        (request_id,),
                    )
                    cur.execute(
                        """
                        UPDATE assignment
                        SET end_date = CURRENT_DATE
                        WHERE account_id = %s AND end_date IS NULL
                        """,
                        (change["account_id"],),
                    )
                    if cur.rowcount != 1:
                        raise psycopg.errors.RaiseException("The student has no open room to leave.")
                    cur.execute(
                        """
                        INSERT INTO assignment (account_id, room_id)
                        VALUES (%s, %s)
                        """,
                        (change["account_id"], change["to_room_id"]),
                    )
        except psycopg.errors.RaiseException as exc:
            reason = (exc.diag.message_primary if exc.diag else None) or str(exc)
            counts = room_counts(connection)
            focus = [change["from_room_id"], change["to_room_id"]]
            summary = ". ".join(
                f"Room {row['room_id']} is {row['occupants']}/{row['capacity']}"
                for room_id in focus
                for row in counts
                if row["room_id"] == room_id
            )
            flash(f"{reason} Nobody was moved. {summary}.", "bad")
            return redirect(url_for("admin_home"))
    flash(
        f"Request A{request_id} is approved. The student moved from room {change['from_room_id']} to room {change['to_room_id']}.",
        "ok",
    )
    return redirect(url_for("admin_home"))


@app.post("/admin/requests/<int:request_id>/reject")
@signed_in("admin")
def reject_move(request_id):
    log_sql(
        "UPDATE room_change_request\n"
        "SET status = 'rejected', decided_at = CURRENT_TIMESTAMP\n"
        f"WHERE request_id = {request_id} AND status = 'pending';"
    )
    with connect() as connection:
        with connection.transaction():
            with connection.cursor() as cur:
                cur.execute(
                    """
                    UPDATE room_change_request
                    SET status = 'rejected', decided_at = CURRENT_TIMESTAMP
                    WHERE request_id = %s AND status = 'pending'
                    """,
                    (request_id,),
                )
                changed = cur.rowcount
    if changed != 1:
        flash("That request was not waiting for a decision.", "bad")
    else:
        flash(f"Request {request_id} is rejected. The student's room is unchanged.", "ok")
    return redirect(url_for("admin_home"))


@app.post("/admin/repairs/<int:request_id>")
@signed_in("admin")
def update_repair(request_id):
    status = request.form.get("status", "").strip()
    if status not in ("in_progress", "completed"):
        flash("That status is not used.", "bad")
        return redirect(url_for("admin_home"))
    log_sql(
        "UPDATE maintenance_request\n"
        f"SET status = '{status}'\n"
        f"WHERE request_id = {request_id};\n"
        "-- room_id is not updated, so the repair stays on the room that was reported."
    )
    with connect() as connection:
        with connection.transaction():
            with connection.cursor() as cur:
                cur.execute(
                    """
                    UPDATE maintenance_request
                    SET status = %s
                    WHERE request_id = %s
                    RETURNING request_id, room_id, status
                    """,
                    (status, request_id),
                )
                updated = cur.fetchone()
    if updated is None:
        flash("That repair was not found.", "bad")
    else:
        flash(
            f"Repair R{updated['request_id']} is {STATUS_LABELS[status]}.",
            "ok",
        )
    return redirect(url_for("admin_home"))


@app.errorhandler(Exception)
def show_failure(exc):
    if isinstance(exc, HTTPException):
        return exc
    traceback.print_exc()
    return f"<p>{exc}</p>", 500


def main():
    if not database_password():
        sys.exit(
            "Create Submission\\db.password with the postgres password on the first line, "
            "then run: python server\\app.py"
        )
    try:
        with connect() as connection:
            with connection.cursor() as cur:
                cur.execute("SELECT current_database()")
                name = cur.fetchone()["current_database"]
    except psycopg.Error as exc:
        sys.exit(f"Could not connect to PostgreSQL: {exc}")
    print(f"Connected to database {name}.")
    print("Open http://127.0.0.1:5000")
    print("Leave this window open. Each action prints its SQL here.")
    app.run(host="127.0.0.1", port=5000, debug=False)


if __name__ == "__main__":
    main()
