-- =============================================
-- Database: task_master.db
-- Progetto: Anti-Procrastination Task Hunter (APTH)
-- Versione per SQLite
-- ORDINE CORRETTO: PRIMA TABELLE, POI INDICI, POI DATI
-- =============================================

-- =============================================
-- 1. PRIMA CREIAMO LE TABELLE
-- =============================================

-- -----------------------------------------------------
-- Tabella users
-- -----------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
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
);

-- -----------------------------------------------------
-- Tabella tasks
-- -----------------------------------------------------
CREATE TABLE IF NOT EXISTS tasks (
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
);

-- -----------------------------------------------------
-- Tabella subtasks
-- -----------------------------------------------------
CREATE TABLE IF NOT EXISTS subtasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL,
    description TEXT NOT NULL,
    is_completed BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at DATETIME,
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
);

-- -----------------------------------------------------
-- Tabella action_logs
-- -----------------------------------------------------
CREATE TABLE IF NOT EXISTS action_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    task_id INTEGER,
    action_type TEXT NOT NULL CHECK (action_type IN ('task_created', 'task_completed', 'subtask_completed', 'login', 'logout')),
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE SET NULL
);

-- -----------------------------------------------------
-- Tabella productivity_logs
-- -----------------------------------------------------
CREATE TABLE IF NOT EXISTS productivity_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    score INTEGER CHECK (score BETWEEN 1 AND 5),
    comment TEXT,
    logged_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

-- -----------------------------------------------------
-- Tabella suggestions
-- -----------------------------------------------------
CREATE TABLE IF NOT EXISTS suggestions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    task_id INTEGER NOT NULL,
    suggestion_text TEXT NOT NULL,
    is_read BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
);

-- -----------------------------------------------------
-- Tabella stress_logs
-- -----------------------------------------------------
CREATE TABLE IF NOT EXISTS stress_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    stress_score INTEGER NOT NULL,
    evaluated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

-- =============================================
-- 2. DOPO AVER CREATO LE TABELLE, CREIAMO GLI INDICI
-- =============================================

CREATE INDEX IF NOT EXISTS idx_tasks_user_status ON tasks(user_id, status);
CREATE INDEX IF NOT EXISTS idx_subtasks_task ON subtasks(task_id);
CREATE INDEX IF NOT EXISTS idx_actionlogs_user_time ON action_logs(user_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_suggestions_user_read ON suggestions(user_id, is_read);

-- =============================================
-- 3. INFINE INSERIAMO I DATI DI ESEMPIO
-- =============================================

-- Inserisci utenti
INSERT INTO users (username, password, email, productivity_score, penalty_level, stress_score)
VALUES 
    ('mario_rossi', 'hash_password_123', 'mario@email.com', 4, 0, 5),
    ('luca_verdi', 'hash_password_456', 'luca@email.com', 2, 1, 15);

-- Inserisci task
INSERT INTO tasks (user_id, title, description, difficulty, importance, deadline, status)
VALUES 
    (1, 'Completare progetto APTH', 'Sviluppare database e agenti', 8, 5, '2026-03-15 18:00:00', 'pending'),
    (1, 'Studiare esame', 'Preparare capitoli 1-5', 6, 4, '2026-02-28 10:00:00', 'pending'),
    (2, 'Fare la spesa', 'Comprare latte e pane', 2, 3, '2026-02-13 20:00:00', 'pending');

-- Inserisci subtask
INSERT INTO subtasks (task_id, description, is_completed)
VALUES 
    (1, 'Creare schema ER', 1),
    (1, 'Scrivere script SQL', 0),
    (1, 'Testare query', 0),
    (2, 'Leggere capitolo 1', 1),
    (2, 'Leggere capitolo 2', 1),
    (2, 'Fare esercizi', 0);

-- Inserisci log produttività
INSERT INTO productivity_logs (user_id, score, comment)
VALUES 
    (1, 4, 'Buon progresso oggi!'),
    (2, 2, 'Sei stato pigro, dai che puoi fare meglio!');

-- Inserisci suggerimenti
INSERT INTO suggestions (user_id, task_id, suggestion_text)
VALUES 
    (2, 3, 'Sposta "Fare la spesa" a domani, hai troppi task urgenti!');