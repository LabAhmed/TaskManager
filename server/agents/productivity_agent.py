"""
Agente Produttività - Anti-Procrastination Task Hunter (APTH)

Valuta la produttività dell'utente in base a:
- Task completati in tempo (bonus pesato per importanza)
- Task completati in ritardo (bonus ridotto)
- Task scaduti non completati (malus pesato per importanza)
- Percentuale subtask completati
- Frequenza di completamento (task/settimana)
- Trend rispetto alle ultime valutazioni
- Contesto: utente nuovo / senza task / carico zero

Aggiorna: productivity_score, penalty_level, productivity_logs, suggestions
"""

import sqlite3
from datetime import datetime, timezone, timedelta
import pytz

class ProductivityAgent:

    # Soglie punteggio produttività (1-5)
    SCORE_EXCELLENT = 5
    SCORE_GOOD      = 4
    SCORE_AVERAGE   = 3
    SCORE_POOR      = 2
    SCORE_BAD       = 1

    def __init__(self, db_path: str):
        self.db_path = db_path
        self.tz = pytz.timezone("Europe/Rome")

    def _get_conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _get_now(self):
        return datetime.now(self.tz)
    
    # ── Logica principale ────────────────────────────────────────────────────

    def evaluate(self, user_id: int) -> dict:
        """Valuta la produttività dell'utente e aggiorna il database."""
        conn = self._get_conn()
        now  = datetime.now(timezone.utc)

        stats       = self._collect_stats(conn, user_id, now)
        trend       = self._compute_trend(conn, user_id)
        score, comment = self._compute_score(stats, trend)
        penalty     = self._compute_penalty(stats)
        suggestions = self._generate_suggestions(conn, user_id, stats, score, now)

        self._save(conn, user_id, score, penalty, comment, suggestions, now)
        conn.close()

        return {
            "score":       score,
            "penalty":     penalty,
            "comment":     comment,
            "stats":       stats,
            "trend":       trend,
            "suggestions": suggestions
        }

    # ── Raccolta statistiche ─────────────────────────────────────────────────

    def _collect_stats(self, conn, user_id: int, now: datetime) -> dict:
        now_iso     = now.isoformat()
        week_ago    = (now - timedelta(days=7)).isoformat()
        month_ago   = (now - timedelta(days=30)).isoformat()

        # Task completati in tempo (con importanza media)
        on_time_rows = conn.execute("""
            SELECT importance FROM tasks
            WHERE user_id=? AND status='completed'
              AND completed_at <= deadline
        """, (user_id,)).fetchall()
        completed_on_time     = len(on_time_rows)
        avg_imp_on_time       = (sum(r["importance"] for r in on_time_rows) / completed_on_time
                                 if completed_on_time > 0 else 0)

        # Task completati in ritardo
        late_rows = conn.execute("""
            SELECT importance FROM tasks
            WHERE user_id=? AND status='completed'
              AND completed_at > deadline
        """, (user_id,)).fetchall()
        completed_late  = len(late_rows)
        avg_imp_late    = (sum(r["importance"] for r in late_rows) / completed_late
                          if completed_late > 0 else 0)

        # Task scaduti ancora pending
        overdue_rows = conn.execute("""
            SELECT importance FROM tasks
            WHERE user_id=? AND status='pending'
              AND deadline < ?
        """, (user_id, now_iso)).fetchall()
        overdue        = len(overdue_rows)
        avg_imp_overdue = (sum(r["importance"] for r in overdue_rows) / overdue
                          if overdue > 0 else 0)

        # Task pending non ancora scaduti
        pending = conn.execute("""
            SELECT COUNT(*) FROM tasks
            WHERE user_id=? AND status='pending'
              AND deadline >= ?
        """, (user_id, now_iso)).fetchone()[0]

        # Subtask totali e completati
        total_subtasks = conn.execute("""
            SELECT COUNT(*) FROM subtasks s
            JOIN tasks t ON s.task_id = t.id
            WHERE t.user_id=?
        """, (user_id,)).fetchone()[0]

        completed_subtasks = conn.execute("""
            SELECT COUNT(*) FROM subtasks s
            JOIN tasks t ON s.task_id = t.id
            WHERE t.user_id=? AND s.is_completed=1
        """, (user_id,)).fetchone()[0]

        subtask_ratio = round(completed_subtasks / total_subtasks, 2) if total_subtasks > 0 else None

        # Frequenza: task completati nell'ultima settimana
        completed_last_week = conn.execute("""
            SELECT COUNT(*) FROM tasks
            WHERE user_id=? AND status='completed'
              AND completed_at >= ?
        """, (user_id, week_ago)).fetchone()[0]

        # Task completati nell'ultimo mese (per contesto)
        completed_last_month = conn.execute("""
            SELECT COUNT(*) FROM tasks
            WHERE user_id=? AND status='completed'
              AND completed_at >= ?
        """, (user_id, month_ago)).fetchone()[0]

        # Task totali creati (per capire se utente nuovo)
        total_ever = conn.execute("""
            SELECT COUNT(*) FROM tasks WHERE user_id=?
        """, (user_id,)).fetchone()[0]

        return {
            "completed_on_time":    completed_on_time,
            "avg_imp_on_time":      round(avg_imp_on_time, 2),
            "completed_late":       completed_late,
            "avg_imp_late":         round(avg_imp_late, 2),
            "overdue":              overdue,
            "avg_imp_overdue":      round(avg_imp_overdue, 2),
            "pending":              pending,
            "total_subtasks":       total_subtasks,
            "completed_subtasks":   completed_subtasks,
            "subtask_ratio":        subtask_ratio,
            "completed_last_week":  completed_last_week,
            "completed_last_month": completed_last_month,
            "total_ever":           total_ever,
        }

    # ── Calcolo trend ────────────────────────────────────────────────────────

    def _compute_trend(self, conn, user_id: int) -> dict:
        """Confronta con gli ultimi log di produttività."""
        rows = conn.execute("""
            SELECT score FROM productivity_logs
            WHERE user_id=?
            ORDER BY logged_at DESC
            LIMIT 5
        """, (user_id,)).fetchall()

        if not rows:
            return {"direction": "stable", "delta": 0, "last_score": None, "avg_recent": None}

        last_score  = rows[0]["score"]
        avg_recent  = round(sum(r["score"] for r in rows) / len(rows), 2)

        return {
            "direction":  "stable",   # aggiornato dopo compute_score
            "delta":      0,
            "last_score": last_score,
            "avg_recent": avg_recent
        }

    # ── Calcolo score ────────────────────────────────────────────────────────

    def _compute_score(self, stats: dict, trend: dict) -> tuple:
        """
        Restituisce (score 1-5, commento).

        Casi speciali gestiti:
          - Utente nuovo (total_ever == 0): score neutro 3
          - Nessun task completato e nessuno scaduto: score neutro 3
          - Solo task completati in tempo, nessuno scaduto: score massimo

        Formula basata su un ratio pesato per importanza:
          points = (on_time * w_on_time) - (overdue * w_overdue) + bonus_subtask + bonus_freq
        """
        total_ever    = stats["total_ever"]
        on_time       = stats["completed_on_time"]
        late          = stats["completed_late"]
        overdue       = stats["overdue"]
        subtask_ratio = stats["subtask_ratio"]

        # ── Caso: utente senza storico ───────────────────────────────────
        if total_ever == 0:
            return self.SCORE_AVERAGE, (
                "Nessun task ancora. Crea il tuo primo task per iniziare a tracciare la produttività!"
            )

        # ── Caso: nessun task completato e nessuno scaduto ───────────────
        # (es. ha solo task futuri, non ancora scaduti)
        if on_time == 0 and late == 0 and overdue == 0:
            return self.SCORE_AVERAGE, (
                "Nessun task completato o scaduto ancora. "
                "Completa i tuoi task per sbloccare una valutazione reale."
            )

        # ── Punteggio pesato per importanza ──────────────────────────────
        # I task ad alta importanza valgono di più, sia in positivo che in negativo
        w_on_time = 1 + (stats["avg_imp_on_time"] / 5)   # 1.0 – 2.0
        w_late    = 1 + (stats["avg_imp_late"]    / 10)  # 1.0 – 1.5 (ridotto)
        w_overdue = 1 + (stats["avg_imp_overdue"] / 5)   # 1.0 – 2.0

        points = (on_time * 2 * w_on_time) + (late * 0.5 * w_late) - (overdue * 2.5 * w_overdue)

        # ── Bonus subtask ─────────────────────────────────────────────────
        if subtask_ratio is not None:
            if subtask_ratio >= 0.8:
                points += 3
            elif subtask_ratio >= 0.5:
                points += 1.5
            elif subtask_ratio >= 0.2:
                points += 0.5

        # ── Bonus frequenza (ultima settimana) ────────────────────────────
        freq = stats["completed_last_week"]
        if freq >= 5:
            points += 3
        elif freq >= 3:
            points += 2
        elif freq >= 1:
            points += 1

        # ── Normalizzazione su scala 1-5 ──────────────────────────────────
        # Normalizziamo rispetto al totale di task "giudicabili"
        judged = on_time + late + overdue
        if judged > 0:
            normalized = points / judged   # punti medi per task
        else:
            normalized = 0

        # Mapping normalized → 1-5
        # normalized > 2.5  → Eccellente
        # normalized > 1.5  → Buono
        # normalized > 0.5  → Medio
        # normalized > -0.5 → Scarso
        # else              → Pessimo
        if normalized > 2.5:
            score   = self.SCORE_EXCELLENT
        elif normalized > 1.5:
            score   = self.SCORE_GOOD
        elif normalized > 0.5:
            score   = self.SCORE_AVERAGE
        elif normalized > -0.5:
            score   = self.SCORE_POOR
        else:
            score   = self.SCORE_BAD

        # ── Aggiusta trend ────────────────────────────────────────────────
        if trend.get("last_score") is not None:
            delta = score - trend["last_score"]
            trend["delta"] = delta
            if delta > 0:
                trend["direction"] = "up"
            elif delta < 0:
                trend["direction"] = "down"
            else:
                trend["direction"] = "stable"

        # ── Costruisci commento ───────────────────────────────────────────
        comment = self._build_comment(score, stats, trend)

        return score, comment

    def _build_comment(self, score: int, stats: dict, trend: dict) -> str:
        parts = []

        base_comments = {
            self.SCORE_EXCELLENT: "Eccellente! Stai gestendo i task in modo impeccabile.",
            self.SCORE_GOOD:      "Buon lavoro! Stai completando la maggior parte dei task in tempo.",
            self.SCORE_AVERAGE:   "Nella media. Puoi migliorare rispettando più le scadenze.",
            self.SCORE_POOR:      "Sotto la media. Diversi task scaduti: cerca di essere più costante!",
            self.SCORE_BAD:       "Attenzione! Troppi task scaduti. Riorganizza le priorità subito.",
        }
        parts.append(base_comments[score])

        # Dettagli numerici rilevanti
        if stats["overdue"] > 0:
            parts.append(f"Hai {stats['overdue']} task scaduti non completati.")
        if stats["completed_on_time"] > 0:
            parts.append(f"Hai completato {stats['completed_on_time']} task nei tempi.")
        if stats["completed_last_week"] >= 3:
            parts.append(f"Ottima frequenza: {stats['completed_last_week']} task completati questa settimana.")

        # Trend
        if trend.get("direction") == "up":
            parts.append(f"📈 Produttività in crescita (+{trend['delta']} rispetto all'ultima valutazione).")
        elif trend.get("direction") == "down":
            parts.append(f"📉 Produttività in calo ({trend['delta']} rispetto all'ultima valutazione).")

        return " ".join(parts)

    # ── Calcolo penalty ──────────────────────────────────────────────────────

    def _compute_penalty(self, stats: dict) -> int:
        """
        Calcola il livello di penalità (0-5).
        Considera sia il numero di task scaduti sia la loro importanza media.
        """
        overdue = stats["overdue"]
        if overdue == 0:
            return 0

        # Penalità base per numero
        if overdue <= 1:
            base = 1
        elif overdue <= 3:
            base = 2
        elif overdue <= 5:
            base = 3
        elif overdue <= 8:
            base = 4
        else:
            base = 5

        # Aggravio per alta importanza media dei task scaduti
        avg_imp = stats["avg_imp_overdue"]
        if avg_imp >= 4.5:
            base = min(5, base + 1)
        elif avg_imp <= 2.0 and base > 1:
            base = base - 1  # lieve sconto se importanza bassa

        return base

    # ── Generazione suggerimenti prioritizzati ────────────────────────────────

    def _generate_suggestions(self, conn, user_id: int, stats: dict,
                              score: int, now: datetime) -> list:
        """
        Genera suggerimenti ordinati per priorità (importanza × urgenza).
        Massimo 5 suggerimenti totali per non sovraccaricare l'utente.
        """
        suggestions = []
        now_iso     = now.isoformat()
        in_24h      = (now + timedelta(hours=24)).isoformat()
        in_3days    = (now + timedelta(days=3)).isoformat()

        # ── 1. Task scaduti: urgenza massima ─────────────────────────────
        # Ordinati per importanza DESC, poi deadline ASC
        if stats["overdue"] > 0:
            overdue_tasks = conn.execute("""
                SELECT id, title, importance, deadline FROM tasks
                WHERE user_id=? AND status='pending' AND deadline < ?
                ORDER BY importance DESC, deadline ASC
                LIMIT 3
            """, (user_id, now_iso)).fetchall()

            for t in overdue_tasks:
                hours_late = ""
                try:
                    dl = datetime.fromisoformat(t["deadline"].replace(" ", "T"))
                    if dl.tzinfo is None:
                        dl = dl.replace(tzinfo=timezone.utc)
                    diff_h = int((now - dl).total_seconds() / 3600)
                    if diff_h < 24:
                        hours_late = f" ({diff_h}h fa)"
                    else:
                        days_late = diff_h // 24
                        hours_late = f" ({days_late}g fa)"
                except Exception:
                    pass

                suggestions.append({
                    "task_id":  t["id"],
                    "priority": "critical",
                    "text":     (
                        f'⚠️ "{t["title"]}" è scaduto{hours_late}! '
                        f'Importanza: {t["importance"]}/5. Completalo subito o rivaluta la scadenza.'
                    )
                })

        # ── 2. Task urgenti entro 24h ─────────────────────────────────────
        urgent_tasks = conn.execute("""
            SELECT id, title, importance, deadline FROM tasks
            WHERE user_id=? AND status='pending'
              AND deadline BETWEEN ? AND ?
            ORDER BY importance DESC, deadline ASC
            LIMIT 2
        """, (user_id, now_iso, in_24h)).fetchall()

        for t in urgent_tasks:
            try:
                dl = datetime.fromisoformat(t["deadline"].replace(" ", "T"))
                if dl.tzinfo is None:
                    dl = dl.replace(tzinfo=timezone.utc)
                mins_left = int((dl - now).total_seconds() / 60)
                time_str = f"{mins_left // 60}h {mins_left % 60}m" if mins_left >= 60 else f"{mins_left}m"
            except Exception:
                time_str = "< 24h"

            suggestions.append({
                "task_id":  t["id"],
                "priority": "high",
                "text":     (
                    f'🔴 "{t["title"]}" scade in {time_str}! '
                    f'Importanza: {t["importance"]}/5. Priorità massima.'
                )
            })

        # ── 3. Task difficili (diff>=8) senza subtask ─────────────────────
        hard_tasks = conn.execute("""
            SELECT t.id, t.title, t.difficulty, t.deadline
            FROM tasks t
            LEFT JOIN subtasks s ON t.id = s.task_id
            WHERE t.user_id=? AND t.status='pending' AND t.difficulty >= 8
              AND t.deadline BETWEEN ? AND ?
            GROUP BY t.id HAVING COUNT(s.id) = 0
            ORDER BY t.deadline ASC
            LIMIT 2
        """, (user_id, now_iso, in_3days)).fetchall()

        for t in hard_tasks:
            suggestions.append({
                "task_id":  t["id"],
                "priority": "medium",
                "text":     (
                    f'🧩 "{t["title"]}" ha difficoltà {t["difficulty"]}/10 e nessun subtask. '
                    f'Suddividilo in passi più piccoli per non bloccarti!'
                )
            })

        # ── 4. Suggerimento generale se score basso ───────────────────────
        if score <= 2 and stats["completed_last_week"] == 0:
            suggestions.append({
                "task_id":  None,
                "priority": "info",
                "text":     (
                    "📊 Non hai completato nessun task questa settimana. "
                    "Inizia con il task più piccolo e meno impegnativo per riprendere slancio."
                )
            })

        # ── 5. Suggerimento se ottima frequenza ───────────────────────────
        if score >= 4 and stats["completed_last_week"] >= 5:
            suggestions.append({
                "task_id":  None,
                "priority": "info",
                "text":     (
                    f"🏆 Hai completato {stats['completed_last_week']} task questa settimana. "
                    "Stai andando alla grande: assicurati di prenderti anche del tempo per recuperare!"
                )
            })

        # Limita a 5 suggerimenti totali, ordine: critical → high → medium → info
        priority_order = {"critical": 0, "high": 1, "medium": 2, "info": 3}
        suggestions.sort(key=lambda s: priority_order.get(s.get("priority", "info"), 3))

        return suggestions[:5]

    # ── Salvataggio ──────────────────────────────────────────────────────────

    def _save(self, conn, user_id: int, score: int, penalty: int,
              comment: str, suggestions: list, now: datetime):
        now_iso = now.isoformat()

        conn.execute("""
            UPDATE users SET productivity_score=?, penalty_level=?, last_evaluation=?
            WHERE id=?
        """, (score, penalty, now_iso, user_id))

        conn.execute("""
            INSERT INTO productivity_logs (user_id, score, comment, logged_at)
            VALUES (?, ?, ?, ?)
        """, (user_id, score, comment, now_iso))

        for s in suggestions:
            task_id = s.get("task_id")
            if task_id is None:
                continue  # suggerimenti generali senza task_id non possono essere salvati
            conn.execute("""
                INSERT INTO suggestions (user_id, task_id, suggestion_text, created_at)
                VALUES (?, ?, ?, ?)
            """, (user_id, task_id, s["text"], now_iso))

        conn.commit()