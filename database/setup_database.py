# setup_completo.py
import sqlite3
import os

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.path.join(SCRIPT_DIR, "task_master.db")

# Crea il database direttamente senza file SQL esterno
def create_database():
    # Rimuovi database esistente
    if os.path.exists(DB_NAME):
        os.remove(DB_NAME)
        print(f"🗑️  Rimosso: {DB_NAME}")
    
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON;")
    
    # 1. CREA TABELLE
    print("📦 Creazione tabelle...")
    
    cursor.execute('''
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            productivity_score INTEGER DEFAULT 3,
            penalty_level INTEGER DEFAULT 0,
            stress_score INTEGER DEFAULT 0,
            last_evaluation TIMESTAMP,
            last_login TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            difficulty INTEGER NOT NULL CHECK (difficulty BETWEEN 1 AND 10),
            importance INTEGER DEFAULT 3 CHECK (importance BETWEEN 1 AND 5),
            status TEXT DEFAULT 'pending' CHECK (status IN ('pending', 'completed')),
            deadline DATETIME NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            completed_at DATETIME,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE subtasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            description TEXT NOT NULL,
            is_completed BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            completed_at DATETIME,
            FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE action_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            task_id INTEGER,
            action_type TEXT NOT NULL CHECK (action_type IN ('task_created', 'task_completed', 'subtask_completed', 'login', 'logout')),
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE SET NULL
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE productivity_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            score INTEGER CHECK (score BETWEEN 1 AND 5),
            comment TEXT,
            logged_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE suggestions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            task_id INTEGER NOT NULL,
            suggestion_text TEXT NOT NULL,
            is_read BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE stress_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            stress_score INTEGER NOT NULL,
            evaluated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    ''')
    
    # 2. CREA INDICI
    print("📊 Creazione indici...")
    cursor.execute("CREATE INDEX idx_tasks_user_status ON tasks(user_id, status)")
    cursor.execute("CREATE INDEX idx_subtasks_task ON subtasks(task_id)")
    cursor.execute("CREATE INDEX idx_actionlogs_user_time ON action_logs(user_id, timestamp)")
    cursor.execute("CREATE INDEX idx_suggestions_user_read ON suggestions(user_id, is_read)")
    
    # 3. INSERISCI DATI ESEMPIO
    print("📝 Inserimento dati esempio...")
    
    cursor.execute('''
        INSERT INTO users (username, password, email, productivity_score, penalty_level, stress_score)
        VALUES 
            ('mario_rossi', 'hash_password_123', 'mario@email.com', 4, 0, 5),
            ('luca_verdi', 'hash_password_456', 'luca@email.com', 2, 1, 15)
    ''')
    
    cursor.execute('''
        INSERT INTO tasks (user_id, title, description, difficulty, importance, deadline, status)
        VALUES 
            (1, 'Completare progetto APTH', 'Sviluppare database e agenti', 8, 5, '2026-03-15 18:00:00', 'pending'),
            (1, 'Studiare esame', 'Preparare capitoli 1-5', 6, 4, '2026-02-28 10:00:00', 'pending'),
            (2, 'Fare la spesa', 'Comprare latte e pane', 2, 3, '2026-02-13 20:00:00', 'pending')
    ''')
    
    cursor.execute('''
        INSERT INTO subtasks (task_id, description, is_completed)
        VALUES 
            (1, 'Creare schema ER', 1),
            (1, 'Scrivere script SQL', 0),
            (1, 'Testare query', 0),
            (2, 'Leggere capitolo 1', 1),
            (2, 'Leggere capitolo 2', 1),
            (2, 'Fare esercizi', 0)
    ''')
    
    cursor.execute('''
        INSERT INTO productivity_logs (user_id, score, comment)
        VALUES 
            (1, 4, 'Buon progresso oggi!'),
            (2, 2, 'Sei stato pigro, dai che puoi fare meglio!')
    ''')
    
    cursor.execute('''
        INSERT INTO suggestions (user_id, task_id, suggestion_text)
        VALUES 
            (2, 3, 'Sposta "Fare la spesa" a domani, hai troppi task urgenti!')
    ''')
    
    conn.commit()
    conn.close()
    
    print(f"\n✅ Database creato con successo: {DB_NAME}")
    
    # Verifica
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = cursor.fetchall()
    print(f"\n📋 Tabelle create: {len(tables)}")
    for table in tables:
        cursor.execute(f"SELECT COUNT(*) FROM {table[0]}")
        count = cursor.fetchone()[0]
        print(f"   - {table[0]}: {count} record")
    conn.close()

if __name__ == "__main__":
    create_database()