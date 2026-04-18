"""
Background scheduler – fires appointment reminders automatically.

Runs two jobs every 15 minutes:
  • 24-hour reminder  – sent when appointment is 23–25 h away
  • 2-hour  reminder  – sent when appointment is 1h45–2h15 away
"""

from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler

from app.database import Appointment, SessionLocal
from app import sms

_scheduler = BackgroundScheduler(timezone="Europe/Paris")


# ── Jobs ─────────────────────────────────────────────────────────────────────

def _send_due_reminders() -> None:
    db = SessionLocal()
    try:
        now = datetime.utcnow()

        # ── 24-hour window ──────────────────────────────────────────────────
        window_24h = (now + timedelta(hours=23), now + timedelta(hours=25))
        due_24h = (
            db.query(Appointment)
            .filter(
                Appointment.appointment_datetime.between(*window_24h),
                Appointment.reminder_24h_sent.is_(False),
                Appointment.status.in_(["scheduled", "confirmed"]),
            )
            .all()
        )
        for appt in due_24h:
            try:
                sms.send_reminder_24h(
                    appt.phone_number,
                    appt.customer_name,
                    appt.service_type,
                    appt.appointment_datetime,
                )
                appt.reminder_24h_sent = True
            except Exception:
                pass

        # ── 2-hour window ───────────────────────────────────────────────────
        window_2h = (
            now + timedelta(hours=1, minutes=45),
            now + timedelta(hours=2, minutes=15),
        )
        due_2h = (
            db.query(Appointment)
            .filter(
                Appointment.appointment_datetime.between(*window_2h),
                Appointment.reminder_2h_sent.is_(False),
                Appointment.status.in_(["scheduled", "confirmed"]),
            )
            .all()
        )
        for appt in due_2h:
            try:
                sms.send_reminder_2h(
                    appt.phone_number,
                    appt.customer_name,
                    appt.service_type,
                    appt.appointment_datetime,
                )
                appt.reminder_2h_sent = True
            except Exception:
                pass

        db.commit()
    finally:
        db.close()


# ── Lifecycle ─────────────────────────────────────────────────────────────────

def start() -> None:
    _scheduler.add_job(
        _send_due_reminders,
        trigger="interval",
        minutes=15,
        id="reminder_check",
        replace_existing=True,
    )
    _scheduler.start()


def stop() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
