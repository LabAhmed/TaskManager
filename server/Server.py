"""
Server Flask - Anti-Procrastination Task Hunter (APTH)
API REST per gestione utenti, task, subtask e agenti
AGGIORNAMENTO: Scheduler automatico integrato — parte con il server
"""

from flask import Flask, request, jsonify, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import os
import atexit
import signal
import sys
from datetime import datetime, timezone

# ── APScheduler ───────────────────────────────────────────────────────────
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

# ── Agenti ────────────────────────────────────────────────────────────────
from agents.productivity_agent import ProductivityAgent
from agents.stress_agent import StressAgent
from agents.advice_engine import AdviceEngine

app = Flask(__name__)

# Percorsi
BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR   = os.path.abspath(os.path.join(BASE_DIR, ".."))
DB_PATH    = os.path.join(ROOT_DIR, "database", "task_master.db")
CLIENT_DIR = os.path.join(ROOT_DIR, "client")

# ── Scheduler globale ─────────────────────────────────────────────────────
scheduler = None


# ════════════════════════════════════════════════════════════════════════════
# SCHEDULER AUTOMATICO — parte con il server
# ════════════════════════════════════════════════════════════════════════════

def run_agents_auto():
    """Lancia gli agenti per tutti gli utenti ogni minuto."""
    timestamp = datetime.now().strftime("%H:%M:%S")
    print(f"\n{'='*80}")
    print(f"🚀 SCHEDULER AGENTI ESEGUITO - {timestamp} (Europe/Rome)")
    print(f"{'='*80}")

    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        users = conn.execute("SELECT id, username FROM users").fetchall()
        conn.close()

        if not users:
            print("ℹ️ Nessun utente trovato.")
            return

        print(f"👥 Trovati {len(users)} utenti da elaborare.")

        for user in users:
            user_id = user["id"]
            username = user["username"]
            print(f"   → Utente: {username} (ID: {user_id})")

            try:
                prod_agent = ProductivityAgent(DB_PATH)
                stress_agent = StressAgent(DB_PATH)
                advice_engine = AdviceEngine(DB_PATH)

                prod_result = prod_agent.evaluate(user_id)
                stress_result = stress_agent.evaluate(user_id)
                advice_result = advice_engine.generate(user_id, stress_result, prod_result)

                print(f"      ✅ Prod: {prod_result.get('score', '?')}/5 | Stress: {stress_result.get('stress_score', '?')}/100")

            except Exception as e:
                print(f"      ❌ ERRORE utente {username}: {e}")
                import traceback
                traceback.print_exc()

        print(f"✅ Ciclo scheduler completato correttamente.\n")

    except Exception as e:
        print(f"❌ ERRORE GENERALE SCHEDULER: {e}")
        import traceback
        traceback.print_exc()
        
def start_scheduler():
    """Avvia lo scheduler in background."""
    global scheduler
    try:
        scheduler = BackgroundScheduler(
            timezone="Europe/Rome",
            job_defaults={
                "coalesce": True,
                "max_instances": 1,
                "misfire_grace_time": 90
            }
        )

        scheduler.add_job(
            func=run_agents_auto,
            trigger=IntervalTrigger(minutes=1),
            id="apth_auto_agents",
            name="APTH Auto Agents Every Minute",
            replace_existing=True
        )

        scheduler.start()
        print("✅ Scheduler avviato correttamente (ogni 1 minuto)")

        # Esecuzione immediata
        print("🚀 Prima esecuzione agenti...")
        run_agents_auto()

        atexit.register(lambda: scheduler.shutdown(wait=False) if scheduler and scheduler.running else None)

    except Exception as e:
        print(f"❌ Errore avvio scheduler: {e}")
        import traceback
        traceback.print_exc()
        
        
# ════════════════════════════════════════════════════════════════════════════
# SERVE CLIENT WEB
# ════════════════════════════════════════════════════════════════════════════

@app.route("/")
def index():
    return send_from_directory(CLIENT_DIR, "index.html")


# ── Utility ────────────────────────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def row_to_dict(row):
    return dict(row) if row else None

def rows_to_list(rows):
    return [dict(r) for r in rows]


# ════════════════════════════════════════════════════════════════════════════
# USERS
# ════════════════════════════════════════════════════════════════════════════

@app.route("/users", methods=["GET"])
def get_users():
    db = get_db()
    users = rows_to_list(db.execute("SELECT * FROM users").fetchall())
    db.close()
    return jsonify(users)


@app.route("/users/<int:user_id>", methods=["GET"])
def get_user(user_id):
    db = get_db()
    user = row_to_dict(db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone())
    db.close()
    if not user:
        return jsonify({"error": "Utente non trovato"}), 404
    return jsonify(user)


@app.route("/users", methods=["POST"])
def create_user():
    data = request.get_json()
    required = ["username", "password", "email"]
    for field in required:
        if field not in data:
            return jsonify({"error": f"Campo obbligatorio mancante: {field}"}), 400

    db = get_db()
    try:
        hashed_password = generate_password_hash(data["password"], method='pbkdf2:sha256')
        cur = db.execute(
            "INSERT INTO users (username, password, email) VALUES (?, ?, ?)",
            (data["username"], hashed_password, data["email"])
        )
        db.commit()
        user = row_to_dict(db.execute("SELECT * FROM users WHERE id=?", (cur.lastrowid,)).fetchone())
        db.close()
        return jsonify(user), 201
    except sqlite3.IntegrityError as e:
        db.close()
        return jsonify({"error": "Username o email già esistenti"}), 409


@app.route("/login", methods=["POST"])
def login():
    data = request.get_json()
    if not data or "username" not in data or "password" not in data:
        return jsonify({"error": "Username e password richiesti"}), 400

    db = get_db()
    user_row = db.execute("SELECT * FROM users WHERE username=?", (data["username"],)).fetchone()

    if not user_row or not check_password_hash(user_row["password"], data["password"]):
        db.close()
        return jsonify({"error": "Credenziali errate"}), 401

    user = row_to_dict(user_row)
    now = datetime.now(timezone.utc).isoformat()
    db.execute("UPDATE users SET last_login=? WHERE id=?", (now, user["id"]))
    db.execute("INSERT INTO action_logs (user_id, action_type) VALUES (?, 'login')", (user["id"],))
    db.commit()
    db.close()
    return jsonify({"message": "Login effettuato", "user": user})


# ════════════════════════════════════════════════════════════════════════════
# TASKS
# ════════════════════════════════════════════════════════════════════════════

@app.route("/users/<int:user_id>/tasks", methods=["GET"])
def get_tasks(user_id):
    db = get_db()
    status = request.args.get("status")
    if status:
        tasks = rows_to_list(db.execute(
            "SELECT * FROM tasks WHERE user_id=? AND status=? ORDER BY deadline",
            (user_id, status)
        ).fetchall())
    else:
        tasks = rows_to_list(db.execute(
            "SELECT * FROM tasks WHERE user_id=? ORDER BY deadline",
            (user_id,)
        ).fetchall())
    db.close()
    return jsonify(tasks)


@app.route("/users/<int:user_id>/tasks", methods=["POST"])
def create_task(user_id):
    data = request.get_json()
    required = ["title", "difficulty", "deadline"]
    for field in required:
        if field not in data:
            return jsonify({"error": f"Campo obbligatorio mancante: {field}"}), 400

    db = get_db()
    cur = db.execute(
        """INSERT INTO tasks (user_id, title, description, difficulty, importance, deadline)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (user_id, data["title"], data.get("description", ""),
         data["difficulty"], data.get("importance", 3), data["deadline"])
    )
    task_id = cur.lastrowid
    db.execute("INSERT INTO action_logs (user_id, task_id, action_type) VALUES (?, ?, 'task_created')",
               (user_id, task_id))
    db.commit()
    task = row_to_dict(db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())
    db.close()
    return jsonify(task), 201


@app.route("/tasks/<int:task_id>/complete", methods=["PUT"])
def complete_task(task_id):
    db = get_db()
    task = row_to_dict(db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())
    if not task:
        db.close()
        return jsonify({"error": "Task non trovato"}), 404

    now = datetime.now(timezone.utc).isoformat()
    db.execute("UPDATE tasks SET status='completed', completed_at=? WHERE id=?", (now, task_id))
    db.execute("INSERT INTO action_logs (user_id, task_id, action_type) VALUES (?, ?, 'task_completed')",
               (task["user_id"], task_id))
    db.commit()

    agent = ProductivityAgent(DB_PATH)
    agent.evaluate(task["user_id"])

    task = row_to_dict(db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())
    db.close()
    return jsonify(task)


@app.route("/tasks/<int:task_id>", methods=["DELETE"])
def delete_task(task_id):
    db = get_db()
    task = row_to_dict(db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())
    if not task:
        db.close()
        return jsonify({"error": "Task non trovato"}), 404
    db.execute("DELETE FROM tasks WHERE id=?", (task_id,))
    db.commit()
    db.close()
    return jsonify({"message": "Task eliminato"})


# ════════════════════════════════════════════════════════════════════════════
# SUBTASKS
# ════════════════════════════════════════════════════════════════════════════

@app.route("/tasks/<int:task_id>/subtasks", methods=["GET"])
def get_subtasks(task_id):
    db = get_db()
    subtasks = rows_to_list(db.execute(
        "SELECT * FROM subtasks WHERE task_id=?", (task_id,)
    ).fetchall())
    db.close()
    return jsonify(subtasks)


@app.route("/tasks/<int:task_id>/subtasks", methods=["POST"])
def create_subtask(task_id):
    data = request.get_json()
    if "description" not in data:
        return jsonify({"error": "Campo 'description' obbligatorio"}), 400

    db = get_db()
    cur = db.execute(
        "INSERT INTO subtasks (task_id, description) VALUES (?, ?)",
        (task_id, data["description"])
    )
    db.commit()
    sub = row_to_dict(db.execute("SELECT * FROM subtasks WHERE id=?", (cur.lastrowid,)).fetchone())
    db.close()
    return jsonify(sub), 201


@app.route("/subtasks/<int:subtask_id>/complete", methods=["PUT"])
def complete_subtask(subtask_id):
    db = get_db()
    sub = row_to_dict(db.execute("SELECT * FROM subtasks WHERE id=?", (subtask_id,)).fetchone())
    if not sub:
        db.close()
        return jsonify({"error": "Subtask non trovato"}), 404

    now = datetime.now(timezone.utc).isoformat()
    db.execute("UPDATE subtasks SET is_completed=1, completed_at=? WHERE id=?", (now, subtask_id))

    task = row_to_dict(db.execute("SELECT user_id FROM tasks WHERE id=?", (sub["task_id"],)).fetchone())
    if task:
        db.execute("INSERT INTO action_logs (user_id, task_id, action_type) VALUES (?, ?, 'subtask_completed')",
                   (task["user_id"], sub["task_id"]))
    db.commit()
    sub = row_to_dict(db.execute("SELECT * FROM subtasks WHERE id=?", (subtask_id,)).fetchone())
    db.close()
    return jsonify(sub)


# ════════════════════════════════════════════════════════════════════════════
# SUGGERIMENTI
# ════════════════════════════════════════════════════════════════════════════

@app.route("/users/<int:user_id>/suggestions", methods=["GET"])
def get_suggestions(user_id):
    db = get_db()
    suggestions = rows_to_list(db.execute(
        "SELECT s.*, t.title AS task_title FROM suggestions s JOIN tasks t ON s.task_id=t.id WHERE s.user_id=? ORDER BY s.created_at DESC",
        (user_id,)
    ).fetchall())
    db.close()
    return jsonify(suggestions)


@app.route("/suggestions/<int:suggestion_id>/read", methods=["PUT"])
def mark_suggestion_read(suggestion_id):
    db = get_db()
    db.execute("UPDATE suggestions SET is_read=1 WHERE id=?", (suggestion_id,))
    db.commit()
    db.close()
    return jsonify({"message": "Suggerimento segnato come letto"})

@app.route("/users/<int:user_id>/suggestions", methods=["DELETE"])
def delete_all_suggestions(user_id):
    db = get_db()
    db.execute("DELETE FROM suggestions WHERE user_id=?", (user_id,))
    db.commit()
    db.close()
    return jsonify({"message": "Tutti i suggerimenti eliminati"})

# ════════════════════════════════════════════════════════════════════════════
# AGENTI — valutazione manuale (opzionale, mantiene compatibilità)
# ════════════════════════════════════════════════════════════════════════════

@app.route("/users/<int:user_id>/evaluate", methods=["POST"])
def evaluate_user(user_id):
    """Lancia entrambi gli agenti e il motore di consigli per un utente (manuale)."""
    prod_agent   = ProductivityAgent(DB_PATH)
    stress_agent = StressAgent(DB_PATH)
    advice_engine = AdviceEngine(DB_PATH)

    prod_result   = prod_agent.evaluate(user_id)
    stress_result = stress_agent.evaluate(user_id)
    advice_result = advice_engine.generate(user_id, stress_result, prod_result)

    return jsonify({
        "productivity": prod_result,
        "stress":       stress_result,
        "advice":       advice_result,
    })


@app.route("/users/<int:user_id>/productivity_logs", methods=["GET"])
def get_productivity_logs(user_id):
    db = get_db()
    logs = rows_to_list(db.execute(
        "SELECT * FROM productivity_logs WHERE user_id=? ORDER BY logged_at DESC LIMIT 20",
        (user_id,)
    ).fetchall())
    db.close()
    return jsonify(logs)


@app.route("/users/<int:user_id>/stress_logs", methods=["GET"])
def get_stress_logs(user_id):
    db = get_db()
    logs = rows_to_list(db.execute(
        "SELECT * FROM stress_logs WHERE user_id=? ORDER BY evaluated_at DESC LIMIT 20",
        (user_id,)
    ).fetchall())
    db.close()
    return jsonify(logs)


# ════════════════════════════════════════════════════════════════════════════
# MAIN
# ════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("🚀 APTH Server avviato su http://localhost:5000")
    print("⏱️  Avvio scheduler automatico...")
    start_scheduler()
    print("\n✅ Tutto pronto! Apri http://localhost:5000 nel browser\n")
    app.run(debug=True, port=5000, use_reloader=False)  # use_reloader=False per evitare doppio avvio scheduler