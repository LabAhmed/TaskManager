"""
Agente Stress - Anti-Procrastination Task Hunter (APTH)

Calcola il livello di stress dell'utente in base a:
- Numero di task pending con scadenza ravvicinata (peso temporale esponenziale)
- Difficoltà e importanza media dei task pendenti (normalizzate)
- Task scaduti non completati (malus pesato)
- Densità del carico (task per giorno nelle prossime 2 settimane)
- Trend rispetto all'ultima valutazione (stress in crescita = aggravante)

Aggiorna: stress_score, stress_logs
"""

import sqlite3
import math
from datetime import datetime, timezone, timedelta
import pytz


class StressAgent:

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
        """Calcola e salva il livello di stress dell'utente."""
        conn  = self._get_conn()
        now = self._get_now()
        
        stats       = self._collect_stats(conn, user_id, now)
        trend       = self._compute_trend(conn, user_id)
        stress      = self._compute_stress(stats, trend)
        level_text  = self._stress_label(stress)

        self._save(conn, user_id, stress, now)
        conn.close()

        return {
            "stress_score": stress,
            "level":        level_text,
            "stats":        stats,
            "trend":        trend,
            "advice":       self._advice(stress, stats, trend)
        }

    # ── Raccolta statistiche ─────────────────────────────────────────────────

    def _collect_stats(self, conn, user_id: int, now: datetime) -> dict:
        now_iso  = now.isoformat()
        in_6h    = (now + timedelta(hours=6)).isoformat()
        in_24h   = (now + timedelta(hours=24)).isoformat()
        in_3days = (now + timedelta(days=3)).isoformat()
        in_7days = (now + timedelta(days=7)).isoformat()
        in_14days = (now + timedelta(days=14)).isoformat()

        # Task scaduti (non completati)
        overdue = conn.execute("""
            SELECT COUNT(*) FROM tasks
            WHERE user_id=? AND status='pending' AND deadline < ?
        """, (user_id, now_iso)).fetchone()[0]

        # Task critici: scadono entro 6 ore
        critical_6h = conn.execute("""
            SELECT COUNT(*) FROM tasks
            WHERE user_id=? AND status='pending'
              AND deadline BETWEEN ? AND ?
        """, (user_id, now_iso, in_6h)).fetchone()[0]

        # Task urgenti: scadono entro 24 ore
        urgent_24h = conn.execute("""
            SELECT COUNT(*) FROM tasks
            WHERE user_id=? AND status='pending'
              AND deadline BETWEEN ? AND ?
        """, (user_id, now_iso, in_24h)).fetchone()[0]

        # Task a breve: scadono entro 3 giorni
        due_3days = conn.execute("""
            SELECT COUNT(*) FROM tasks
            WHERE user_id=? AND status='pending'
              AND deadline BETWEEN ? AND ?
        """, (user_id, now_iso, in_3days)).fetchone()[0]

        # Task nella settimana
        due_7days = conn.execute("""
            SELECT COUNT(*) FROM tasks
            WHERE user_id=? AND status='pending'
              AND deadline BETWEEN ? AND ?
        """, (user_id, now_iso, in_7days)).fetchone()[0]

        # Task nelle 2 settimane (per densità)
        due_14days = conn.execute("""
            SELECT COUNT(*) FROM tasks
            WHERE user_id=? AND status='pending'
              AND deadline BETWEEN ? AND ?
        """, (user_id, now_iso, in_14days)).fetchone()[0]

        # Difficoltà media pending — pesata per vicinanza scadenza
        pending_tasks = conn.execute("""
            SELECT difficulty, importance, deadline FROM tasks
            WHERE user_id=? AND status='pending'
        """, (user_id,)).fetchall()

        total_pending = len(pending_tasks)

        # Calcolo weighted difficulty e importance
        # Peso: task più vicini pesano di più (decadimento esponenziale)
        weighted_diff = 0.0
        weighted_imp  = 0.0
        total_weight  = 0.0

        for task in pending_tasks:
            try:
                deadline_dt = datetime.fromisoformat(
                    task["deadline"].replace(" ", "T")
                )
                if deadline_dt.tzinfo is None:
                    deadline_dt = deadline_dt.replace(tzinfo=timezone.utc)
                hours_left = max(0, (deadline_dt - now).total_seconds() / 3600)
            except Exception:
                hours_left = 168  # default: 1 settimana

            # Peso esponenziale: task entro 24h pesano ~7x rispetto a task tra 2 settimane
            weight = math.exp(-hours_left / 72)  # τ = 72h
            weight = max(weight, 0.05)            # peso minimo per task lontani

            weighted_diff += task["difficulty"] * weight
            weighted_imp  += task["importance"] * weight
            total_weight  += weight

        avg_difficulty = round(weighted_diff / total_weight, 2) if total_weight > 0 else 0.0
        avg_importance = round(weighted_imp  / total_weight, 2) if total_weight > 0 else 0.0

        # Densità: task per giorno nelle prossime 2 settimane
        density = round(due_14days / 14, 2) if due_14days > 0 else 0.0

        # Task ad alta importanza (>=4) e scadenza ravvicinata (<=3 giorni)
        high_importance_urgent = conn.execute("""
            SELECT COUNT(*) FROM tasks
            WHERE user_id=? AND status='pending'
              AND importance >= 4
              AND deadline BETWEEN ? AND ?
        """, (user_id, now_iso, in_3days)).fetchone()[0]

        # Task con difficoltà alta (>=8) pending
        hard_pending = conn.execute("""
            SELECT COUNT(*) FROM tasks
            WHERE user_id=? AND status='pending' AND difficulty >= 8
        """, (user_id,)).fetchone()[0]

        return {
            "overdue":               overdue,
            "critical_6h":          critical_6h,
            "urgent_24h":           urgent_24h,
            "due_3days":            due_3days,
            "due_7days":            due_7days,
            "due_14days":           due_14days,
            "avg_difficulty":       avg_difficulty,
            "avg_importance":       avg_importance,
            "total_pending":        total_pending,
            "density":              density,
            "high_importance_urgent": high_importance_urgent,
            "hard_pending":         hard_pending,
        }

    # ── Calcolo trend ────────────────────────────────────────────────────────

    def _compute_trend(self, conn, user_id: int) -> dict:
        """
        Confronta lo stress corrente con gli ultimi log.
        Restituisce: delta, direction ('up'|'down'|'stable'), last_score
        """
        rows = conn.execute("""
            SELECT stress_score FROM stress_logs
            WHERE user_id=?
            ORDER BY evaluated_at DESC
            LIMIT 3
        """, (user_id,)).fetchall()

        if not rows:
            return {"direction": "stable", "delta": 0, "last_score": None}

        last_score = rows[0]["stress_score"]

        if len(rows) >= 2:
            avg_recent = sum(r["stress_score"] for r in rows) / len(rows)
        else:
            avg_recent = last_score

        return {
            "direction": "stable",   # sarà aggiornato dopo compute_stress
            "delta": 0,              # sarà aggiornato dopo compute_stress
            "last_score": last_score,
            "_avg_recent": avg_recent
        }

    # ── Calcolo stress (0-100) ───────────────────────────────────────────────

    def _compute_stress(self, stats: dict, trend: dict) -> int:
        """
        Formula normalizzata con componenti indipendenti, ognuna contribuisce
        a una quota del punteggio finale (0-100).

        Componenti:
          A. Urgenza temporale      → max 40 pt
          B. Qualità carico (diff/imp pesate) → max 25 pt
          C. Densità lavoro         → max 15 pt
          D. Task critici/speciali  → max 20 pt
        """
        score = 0.0

        # ── A. Urgenza temporale (max 40) ──────────────────────────────────
        # Task scaduti: peso massimo
        overdue_pts = min(stats["overdue"] * 8, 20)

        # Task critici <6h: molto alto (capped a 10)
        critical_pts = min(stats["critical_6h"] * 5, 10)

        # Task urgenti <24h: alto (capped a 8)
        urgent_pts = min(stats["urgent_24h"] * 3, 8)

        # Task entro 3 giorni: medio
        near_pts = min(stats["due_3days"] * 1.5, 6)

        # Sottrai i già contati per evitare double counting
        near_pts_net = max(0, near_pts - urgent_pts * 0.5)

        score += overdue_pts + critical_pts + urgent_pts + near_pts_net

        # ── B. Qualità del carico (max 25) ─────────────────────────────────
        # avg_difficulty: 0-10 → 0-15 pt (normalizzato)
        diff_pts = (stats["avg_difficulty"] / 10) * 15

        # avg_importance: 0-5 → 0-10 pt (normalizzato)
        imp_pts = (stats["avg_importance"] / 5) * 10

        score += diff_pts + imp_pts

        # ── C. Densità lavoro (max 15) ─────────────────────────────────────
        # density = task/giorno nelle prossime 2 settimane
        # Soglie: 0.5 task/giorno = basso, 2+ = alto
        if stats["density"] >= 2.0:
            density_pts = 15
        elif stats["density"] >= 1.0:
            density_pts = 10
        elif stats["density"] >= 0.5:
            density_pts = 5
        elif stats["density"] > 0:
            density_pts = 2
        else:
            density_pts = 0

        score += density_pts

        # ── D. Task critici speciali (max 20) ──────────────────────────────
        # Task molto difficili pending (difficoltà >= 8)
        hard_pts = min(stats["hard_pending"] * 3, 10)

        # Task ad alta importanza con scadenza ravvicinata
        hi_imp_urg_pts = min(stats["high_importance_urgent"] * 4, 10)

        score += hard_pts + hi_imp_urg_pts

        # ── Trend aggravante ───────────────────────────────────────────────
        # Se lo stress è in crescita costante, aggiungi un piccolo malus
        if trend.get("_avg_recent") is not None:
            if score > trend["_avg_recent"] + 5:
                score = min(score * 1.05, score + 5)  # +5% max

        final = min(100, max(0, int(round(score))))

        # Aggiorna trend con i dati finali
        if trend.get("last_score") is not None:
            delta = final - trend["last_score"]
            trend["delta"] = delta
            if delta > 5:
                trend["direction"] = "up"
            elif delta < -5:
                trend["direction"] = "down"
            else:
                trend["direction"] = "stable"
        else:
            trend["delta"] = 0
            trend["direction"] = "stable"

        return final

    # ── Etichetta stress ─────────────────────────────────────────────────────

    def _stress_label(self, stress: int) -> str:
        if stress <= 10:
            return "Rilassato 😊"
        elif stress <= 25:
            return "Lieve stress 🙂"
        elif stress <= 45:
            return "Stress moderato 😐"
        elif stress <= 65:
            return "Stress alto 😟"
        elif stress <= 80:
            return "Stress molto alto 😰"
        else:
            return "Sovraccarico! 🔥"

    # ── Consigli contestuali ─────────────────────────────────────────────────

    def _advice(self, stress: int, stats: dict, trend: dict) -> str:
        parts = []

        # Messaggio principale
        if stress <= 10:
            parts.append("Ottimo! Hai tutto sotto controllo.")
        elif stress <= 25:
            parts.append("La situazione è gestibile. Mantieni il ritmo attuale.")
        elif stress <= 45:
            if stats["overdue"] > 0:
                parts.append(f"Hai {stats['overdue']} task scaduti: affrontali subito.")
            else:
                parts.append("Stress moderato. Concentrati sui task più urgenti prima di iniziarne di nuovi.")
        elif stress <= 65:
            if stats["critical_6h"] > 0:
                parts.append(f"ATTENZIONE: {stats['critical_6h']} task scadono entro 6 ore! Interrompi tutto il resto.")
            else:
                parts.append("Livello alto. Fai una pausa breve, riordina le priorità e attacca un task alla volta.")
        else:
            parts.append("Sei in sovraccarico! Considera di posticipare o delegare i task meno urgenti.")

        # Aggiunte contestuali
        if stats["hard_pending"] >= 3:
            parts.append(f"Hai {stats['hard_pending']} task molto difficili: suddividili in subtask più piccoli.")

        if stats["density"] >= 1.5:
            parts.append(f"Carico denso: {stats['density']} task/giorno nelle prossime 2 settimane. Pianifica con anticipo.")

        # Trend
        if trend["direction"] == "up" and trend["delta"] > 10:
            parts.append(f"⚠️ Lo stress è aumentato di {trend['delta']} punti dall'ultima valutazione.")
        elif trend["direction"] == "down":
            parts.append(f"📉 Trend positivo: stress calato di {abs(trend['delta'])} punti. Continua così!")

        return " ".join(parts)

    # ── Salvataggio ──────────────────────────────────────────────────────────

    def _save(self, conn, user_id: int, stress: int, now: datetime):
        now_iso = now.isoformat()
        conn.execute("""
            UPDATE users SET stress_score=?, last_evaluation=? WHERE id=?
        """, (stress, now_iso, user_id))
        conn.execute("""
            INSERT INTO stress_logs (user_id, stress_score, evaluated_at)
            VALUES (?, ?, ?)
        """, (user_id, stress, now_iso))
        conn.commit()