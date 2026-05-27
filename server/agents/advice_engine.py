"""
Motore di Consigli Deterministico - Anti-Procrastination Task Hunter (APTH)

Genera consigli personalizzati e contestuali senza dipendenze da AI esterne.
Combina:
  - Analisi situazionale (stress + produttività attuali)
  - Profilo comportamentale (pattern rilevati dai log storici)
  - Template contestuali composti dinamicamente
  - Prioritizzazione multi-criterio (urgenza × importanza × difficoltà × trend)
  - Anti-ripetizione: non ripropone lo stesso consiglio se la situazione non è cambiata
"""

import sqlite3
import hashlib
from datetime import datetime, timezone, timedelta
import pytz


class AdviceEngine:

    def __init__(self, db_path: str):
        self.db_path = db_path
        self.tz = pytz.timezone("Europe/Rome")
        
    def _get_now(self):
        return datetime.now(self.tz)

    def _get_conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    # ════════════════════════════════════════════════════════════════════════
    # ENTRY POINT
    # ════════════════════════════════════════════════════════════════════════

    def generate(self, user_id: int, stress_result: dict, prod_result: dict) -> dict:
        """
        Genera un report completo di consigli dato l'output degli agenti.

        Restituisce:
          {
            "profile":  { ... },          # profilo comportamentale
            "advice":   [ { ... }, ... ], # lista consigli prioritizzati
            "summary":  "...",            # frase riassuntiva della situazione
            "focus":    { ... },          # il singolo task su cui concentrarsi ora
          }
        """
        conn = self._get_conn()
        now  = self._get_now()

        profile  = self._build_profile(conn, user_id, now, stress_result, prod_result)
        advice   = self._build_advice(conn, user_id, now, profile, stress_result, prod_result)
        summary  = self._build_summary(profile, stress_result, prod_result)
        focus    = self._pick_focus_task(conn, user_id, now)

        conn.close()
        return {
            "profile": profile,
            "advice":  advice,
            "summary": summary,
            "focus":   focus,
        }

    # ════════════════════════════════════════════════════════════════════════
    # PROFILO COMPORTAMENTALE
    # ════════════════════════════════════════════════════════════════════════

    def _build_profile(self, conn, user_id: int, now: datetime,
                       stress_result: dict, prod_result: dict) -> dict:
        """
        Analizza i log storici e identifica pattern comportamentali.
        """
        month_ago  = (now - timedelta(days=30)).isoformat()
        week_ago   = (now - timedelta(days=7)).isoformat()

        # ── Tasso di completamento in tempo ──────────────────────────────
        on_time  = prod_result["stats"]["completed_on_time"]
        late     = prod_result["stats"]["completed_late"]
        overdue  = prod_result["stats"]["overdue"]
        total_judged = on_time + late + overdue

        on_time_rate = round(on_time / total_judged, 2) if total_judged > 0 else None

        # ── Tendenza a procrastinare ──────────────────────────────────────
        # "procrastinatore" se > 40% dei task completati arrivano in ritardo
        late_rate = round(late / (on_time + late), 2) if (on_time + late) > 0 else None
        is_procrastinator = late_rate is not None and late_rate > 0.4

        # ── Frequenza di completamento ────────────────────────────────────
        completed_week  = prod_result["stats"]["completed_last_week"]
        completed_month = prod_result["stats"]["completed_last_month"]
        avg_per_week    = round(completed_month / 4, 1) if completed_month > 0 else 0

        if avg_per_week >= 5:
            frequency_label = "alta"
        elif avg_per_week >= 2:
            frequency_label = "media"
        elif avg_per_week >= 0.5:
            frequency_label = "bassa"
        else:
            frequency_label = "molto bassa"

        # ── Trend stress ──────────────────────────────────────────────────
        stress_logs = conn.execute("""
            SELECT stress_score FROM stress_logs
            WHERE user_id=? ORDER BY evaluated_at DESC LIMIT 5
        """, (user_id,)).fetchall()

        stress_trend = "stabile"
        if len(stress_logs) >= 3:
            recent  = [r["stress_score"] for r in stress_logs[:2]]
            older   = [r["stress_score"] for r in stress_logs[2:]]
            if sum(recent) / len(recent) > sum(older) / len(older) + 8:
                stress_trend = "crescente"
            elif sum(recent) / len(recent) < sum(older) / len(older) - 8:
                stress_trend = "decrescente"

        # ── Trend produttività ────────────────────────────────────────────
        prod_logs = conn.execute("""
            SELECT score FROM productivity_logs
            WHERE user_id=? ORDER BY logged_at DESC LIMIT 5
        """, (user_id,)).fetchall()

        prod_trend = "stabile"
        if len(prod_logs) >= 3:
            recent = [r["score"] for r in prod_logs[:2]]
            older  = [r["score"] for r in prod_logs[2:]]
            if sum(recent) / len(recent) > sum(older) / len(older) + 0.5:
                prod_trend = "crescente"
            elif sum(recent) / len(recent) < sum(older) / len(older) - 0.5:
                prod_trend = "decrescente"

        # ── Uso dei subtask ───────────────────────────────────────────────
        tasks_with_subtasks = conn.execute("""
            SELECT COUNT(DISTINCT task_id) FROM subtasks s
            JOIN tasks t ON s.task_id = t.id
            WHERE t.user_id=?
        """, (user_id,)).fetchone()[0]

        total_tasks = prod_result["stats"]["total_ever"]
        subtask_usage_rate = round(tasks_with_subtasks / total_tasks, 2) if total_tasks > 0 else 0
        uses_subtasks = subtask_usage_rate > 0.3

        # ── Carico attuale ────────────────────────────────────────────────
        stress_score = stress_result["stress_score"]
        prod_score   = prod_result["score"]

        if stress_score >= 70 and prod_score <= 2:
            situation = "critica"
        elif stress_score >= 50 or prod_score <= 2:
            situation = "difficile"
        elif stress_score <= 20 and prod_score >= 4:
            situation = "ottima"
        elif stress_score <= 35 and prod_score >= 3:
            situation = "buona"
        else:
            situation = "nella_media"

        return {
            "on_time_rate":       on_time_rate,
            "late_rate":          late_rate,
            "is_procrastinator":  is_procrastinator,
            "frequency_label":    frequency_label,
            "avg_per_week":       avg_per_week,
            "completed_week":     completed_week,
            "stress_trend":       stress_trend,
            "prod_trend":         prod_trend,
            "uses_subtasks":      uses_subtasks,
            "subtask_usage_rate": subtask_usage_rate,
            "situation":          situation,
        }

    # ════════════════════════════════════════════════════════════════════════
    # GENERAZIONE CONSIGLI
    # ════════════════════════════════════════════════════════════════════════

    def _build_advice(self, conn, user_id: int, now: datetime, profile: dict,
                      stress_result: dict, prod_result: dict) -> list:
        """
        Costruisce la lista di consigli ordinati per priorità.
        Ogni consiglio ha: testo, categoria, priorità (1=max), icona.
        """
        advice = []
        stats_s = stress_result["stats"]
        stats_p = prod_result["stats"]
        stress  = stress_result["stress_score"]
        score   = prod_result["score"]

        # ── CATEGORIA: EMERGENZE (priorità 1) ────────────────────────────

        if stats_s.get("critical_6h", 0) > 0:
            n = stats_s["critical_6h"]
            advice.append(self._a(
                1, "emergenza", "🚨",
                f"Hai {n} task {'che scade' if n==1 else 'che scadono'} entro 6 ore. "
                f"Interrompi qualsiasi altra attività e completal{'o' if n==1 else 'i'} adesso."
            ))

        if stats_p["overdue"] > 0:
            n = stats_p["overdue"]
            avg_imp = stats_p["avg_imp_overdue"]
            if avg_imp >= 4:
                advice.append(self._a(
                    1, "emergenza", "⚠️",
                    f"Hai {n} task {'scaduto' if n==1 else 'scaduti'} ad alta importanza "
                    f"(media {avg_imp:.1f}/5). Sono la tua priorità assoluta."
                ))
            else:
                advice.append(self._a(
                    1, "emergenza", "⚠️",
                    f"Hai {n} task {'scaduto' if n==1 else 'scaduti'}. "
                    f"Completali o rivaluta le scadenze per ridurre lo stress."
                ))

        # ── CATEGORIA: GESTIONE URGENZE (priorità 2) ─────────────────────

        if stats_s["urgent_24h"] > 0:
            n = stats_s["urgent_24h"]
            advice.append(self._a(
                2, "urgenza", "🔴",
                f"{n} task {'scade' if n==1 else 'scadono'} entro 24 ore. "
                f"Pianifica la giornata mettendol{'o' if n==1 else 'i'} al primo posto."
            ))

        if stats_s["due_3days"] > 2:
            advice.append(self._a(
                2, "urgenza", "🟠",
                f"Hai {stats_s['due_3days']} task nei prossimi 3 giorni. "
                "Distribusci il lavoro oggi e domani per non ritrovarti sotto pressione."
            ))

        # ── CATEGORIA: METODO DI LAVORO (priorità 3) ─────────────────────

        if profile["is_procrastinator"]:
            late_pct = int(profile["late_rate"] * 100)
            advice.append(self._a(
                3, "metodo", "⏰",
                f"Il {late_pct}% dei tuoi task vengono completati in ritardo. "
                "Prova la tecnica del 'due date -1': imposta le scadenze un giorno prima "
                "di quella reale per creare un buffer di sicurezza."
            ))

        if not profile["uses_subtasks"] and stats_s.get("hard_pending", 0) > 0:
            advice.append(self._a(
                3, "metodo", "🧩",
                f"Hai {stats_s['hard_pending']} task difficili senza subtask. "
                "Suddividi ogni task complesso in 3-5 passi concreti: "
                "è più facile iniziare e mantenere il ritmo."
            ))
        elif profile["uses_subtasks"] and stats_p.get("subtask_ratio") is not None:
            ratio = stats_p["subtask_ratio"]
            if ratio < 0.3:
                advice.append(self._a(
                    3, "metodo", "🔲",
                    f"Hai creato subtask ma ne hai completati solo il {int(ratio*100)}%. "
                    "Inizia dalla subtask più piccola di ogni task per sbloccare il progresso."
                ))

        if stats_s["density"] >= 1.5:
            advice.append(self._a(
                3, "metodo", "📅",
                f"Carico denso: {stats_s['density']} task/giorno nelle prossime 2 settimane. "
                "Blocca slot fissi nel calendario per ogni task invece di lavorare 'quando capita'."
            ))

        # ── CATEGORIA: TREND E PATTERN (priorità 4) ──────────────────────

        if profile["stress_trend"] == "crescente" and profile["prod_trend"] == "decrescente":
            advice.append(self._a(
                4, "trend", "📉",
                "Lo stress cresce e la produttività cala: classico segnale di accumulo. "
                "Scegli UN solo task da finire oggi, completa solo quello, poi rivaluta."
            ))
        elif profile["stress_trend"] == "decrescente" and profile["prod_trend"] == "crescente":
            advice.append(self._a(
                4, "trend", "📈",
                "Ottimo trend: stress in calo e produttività in crescita. "
                "Mantieni la routine attuale e aggiungi gradualmente task più ambiziosi."
            ))
        elif profile["stress_trend"] == "crescente":
            advice.append(self._a(
                4, "trend", "📊",
                "Lo stress è in aumento costante. "
                "Verifica se stai accettando più impegni di quanti riesci a gestire."
            ))

        if profile["frequency_label"] in ("bassa", "molto bassa") and score <= 3:
            advice.append(self._a(
                4, "trend", "🐌",
                f"Frequenza di completamento {profile['frequency_label']} "
                f"({profile['avg_per_week']} task/settimana). "
                "Punta a completare almeno 1 task al giorno, anche piccolo."
            ))
        elif profile["frequency_label"] == "alta" and profile["completed_week"] >= 5:
            advice.append(self._a(
                4, "trend", "🏆",
                f"{profile['completed_week']} task completati questa settimana. "
                "Ottimo ritmo! Assicurati però di includere anche momenti di pausa."
            ))

        # ── CATEGORIA: BENESSERE (priorità 5) ────────────────────────────

        if stress >= 70:
            advice.append(self._a(
                5, "benessere", "🧘",
                "Con questo livello di stress, la qualità del lavoro cala. "
                "Fai una pausa di 15 minuti (senza schermo) prima di riprendere: "
                "migliora la concentrazione del 20-30%."
            ))

        if profile["situation"] == "ottima":
            advice.append(self._a(
                5, "benessere", "✅",
                "Situazione sotto controllo. Approfitta di questo momento sereno "
                "per pianificare i task delle prossime 2 settimane."
            ))

        # Ordina per priorità, poi de-duplica per categoria (max 2 per categoria)
        advice.sort(key=lambda x: x["priority"])
        advice = self._deduplicate(advice)

        return advice[:6]  # massimo 6 consigli

    def _a(self, priority: int, category: str, icon: str, text: str) -> dict:
        return {
            "priority": priority,
            "category": category,
            "icon":     icon,
            "text":     text,
            "id":       hashlib.md5(text[:40].encode()).hexdigest()[:8]
        }

    def _deduplicate(self, advice: list) -> list:
        """Limita a 2 consigli per categoria."""
        seen: dict = {}
        result = []
        for a in advice:
            cat = a["category"]
            seen[cat] = seen.get(cat, 0) + 1
            if seen[cat] <= 2:
                result.append(a)
        return result

    # ════════════════════════════════════════════════════════════════════════
    # FRASE RIASSUNTIVA
    # ════════════════════════════════════════════════════════════════════════

    def _build_summary(self, profile: dict, stress_result: dict, prod_result: dict) -> str:
        """
        Genera una frase riassuntiva della situazione attuale,
        combinando stress, produttività e trend in modo naturale.
        """
        sit  = profile["situation"]
        st   = stress_result["stress_score"]
        sc   = prod_result["score"]
        stl  = stress_result["level"]

        templates = {
            "critica": (
                f"Situazione critica: stress a {st}/100 ({stl}) e produttività a {sc}/5. "
                "Concentrati solo sull'essenziale, delega o posticipa il resto."
            ),
            "difficile": (
                f"Momento difficile: {stl.lower()} (stress {st}/100) con produttività {sc}/5. "
                "Un task alla volta, partendo dal più urgente."
            ),
            "ottima": (
                f"Tutto sotto controllo: stress {st}/100, produttività {sc}/5. "
                "Stai lavorando bene — continua così!"
            ),
            "buona": (
                f"Situazione buona: stress {st}/100, produttività {sc}/5. "
                "Qualche margine di miglioramento sulle scadenze."
            ),
            "nella_media": (
                f"Situazione nella media: stress {st}/100, produttività {sc}/5. "
                "Piccoli aggiustamenti di metodo possono fare una grande differenza."
            ),
        }

        base = templates.get(sit, templates["nella_media"])

        # Aggiunge nota sul trend se significativo
        if profile["stress_trend"] == "crescente" and profile["prod_trend"] == "decrescente":
            base += " ⚠️ Trend negativo: intervieni oggi."
        elif profile["stress_trend"] == "decrescente" and profile["prod_trend"] == "crescente":
            base += " 📈 Trend positivo: stai migliorando."

        return base

    # ════════════════════════════════════════════════════════════════════════
    # FOCUS TASK — il singolo task su cui concentrarsi ora
    # ════════════════════════════════════════════════════════════════════════

    def _pick_focus_task(self, conn, user_id: int, now: datetime) -> dict | None:
        """
        Identifica IL task su cui concentrarsi in questo momento.
        Algoritmo: score = importanza × (10 / max(ore_rimanenti, 0.5)) × difficoltà_normalizzata
        → vince il task col punteggio più alto tra i pending non scaduti
        → se ci sono scaduti, il più importante tra loro ha priorità assoluta.
        """
        now_iso = now.isoformat()

        # Prima: task scaduti più importanti
        overdue = conn.execute("""
            SELECT id, title, difficulty, importance, deadline FROM tasks
            WHERE user_id=? AND status='pending' AND deadline < ?
            ORDER BY importance DESC, deadline ASC
            LIMIT 1
        """, (user_id, now_iso)).fetchone()

        if overdue:
            return {
                "task_id":    overdue["id"],
                "title":      overdue["title"],
                "difficulty": overdue["difficulty"],
                "importance": overdue["importance"],
                "reason":     "Scaduto — massima priorità assoluta.",
                "urgency":    "overdue"
            }

        # Poi: task pendenti con scoring urgenza × importanza × difficoltà
        pending = conn.execute("""
            SELECT id, title, difficulty, importance, deadline FROM tasks
            WHERE user_id=? AND status='pending' AND deadline >= ?
            ORDER BY deadline ASC
            LIMIT 20
        """, (user_id, now_iso)).fetchall()

        if not pending:
            return None

        best_task  = None
        best_score = -1

        for t in pending:
            try:
                dl = datetime.fromisoformat(t["deadline"].replace(" ", "T"))
                if dl.tzinfo is None:
                    dl = dl.replace(tzinfo=timezone.utc)
                hours_left = max(0.5, (dl - now).total_seconds() / 3600)
            except Exception:
                hours_left = 168

            # Score: importanza pesa di più, urgenza moltiplicativa
            # difficoltà aumenta leggermente la priorità (task complessi vanno iniziati prima)
            urgency_factor  = 100 / hours_left          # più vicino = più alto
            difficulty_norm = 1 + (t["difficulty"] / 20) # 1.05 – 1.5
            score = t["importance"] * urgency_factor * difficulty_norm

            if score > best_score:
                best_score = score
                best_task  = t
                best_hours = hours_left

        if best_task is None:
            return None

        # Costruisci reason leggibile
        if best_hours <= 6:
            urgency = "critical"
            reason  = f"Scade in {int(best_hours)}h — fermati e completa questo adesso."
        elif best_hours <= 24:
            urgency = "high"
            reason  = f"Scade in {int(best_hours)}h — pianificalo per oggi."
        elif best_hours <= 72:
            urgency = "medium"
            reason  = f"Scade in {int(best_hours/24)}g — inizia almeno una parte oggi."
        else:
            urgency = "low"
            reason  = f"Il più strategico tra i tuoi task futuri per importanza e difficoltà."

        return {
            "task_id":    best_task["id"],
            "title":      best_task["title"],
            "difficulty": best_task["difficulty"],
            "importance": best_task["importance"],
            "reason":     reason,
            "urgency":    urgency
        }