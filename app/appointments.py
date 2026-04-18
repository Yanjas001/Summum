"""
Appointment booking, listing, and cancellation logic.
Sends an SMS confirmation automatically after each booking.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from app.database import Appointment, Lead
from app import sms


# ── Booking ─────────────────────────────────────────────────────────────────

def book(
    db: Session,
    phone_number: str,
    customer_name: str,
    service_type: str,
    appointment_datetime: datetime,
    notes: str | None = None,
    send_sms: bool = True,
) -> Appointment:
    """
    Create or update a Lead record, then create an Appointment.
    Sends an SMS confirmation unless *send_sms* is False.
    """
    lead = db.query(Lead).filter(Lead.phone_number == phone_number).first()
    if lead:
        lead.name = customer_name
        lead.status = "appointment_booked"
    else:
        lead = Lead(
            phone_number=phone_number,
            name=customer_name,
            status="appointment_booked",
        )
        db.add(lead)
        db.flush()  # get lead.id without committing

    appointment = Appointment(
        lead_id=lead.id,
        customer_name=customer_name,
        phone_number=phone_number,
        service_type=service_type,
        appointment_datetime=appointment_datetime,
        notes=notes,
    )
    db.add(appointment)
    db.commit()
    db.refresh(appointment)

    if send_sms:
        try:
            sms.send_confirmation(
                phone_number, customer_name, service_type, appointment_datetime
            )
        except Exception:
            pass  # SMS failure must not roll back the booking

    return appointment


# ── Queries ─────────────────────────────────────────────────────────────────

def list_upcoming(db: Session) -> list[Appointment]:
    return (
        db.query(Appointment)
        .filter(
            Appointment.appointment_datetime > datetime.utcnow(),
            Appointment.status.in_(["scheduled", "confirmed"]),
        )
        .order_by(Appointment.appointment_datetime)
        .all()
    )


def get_by_id(db: Session, appointment_id: int) -> Appointment | None:
    return db.query(Appointment).filter(Appointment.id == appointment_id).first()


def get_by_phone(db: Session, phone_number: str) -> list[Appointment]:
    return (
        db.query(Appointment)
        .filter(
            Appointment.phone_number == phone_number,
            Appointment.status.in_(["scheduled", "confirmed"]),
        )
        .order_by(Appointment.appointment_datetime)
        .all()
    )


# ── Mutations ────────────────────────────────────────────────────────────────

def cancel(
    db: Session,
    appointment_id: int,
    notify: bool = True,
) -> Appointment | None:
    appt = get_by_id(db, appointment_id)
    if not appt or appt.status in ("cancelled", "completed"):
        return appt
    appt.status = "cancelled"
    db.commit()
    if notify:
        try:
            sms.send_cancellation_confirmation(
                appt.phone_number, appt.customer_name, appt.appointment_datetime
            )
        except Exception:
            pass
    return appt


def cancel_by_phone(db: Session, phone_number: str) -> Appointment | None:
    """Cancel the next upcoming appointment for a given phone number."""
    upcoming = (
        db.query(Appointment)
        .filter(
            Appointment.phone_number == phone_number,
            Appointment.appointment_datetime > datetime.utcnow(),
            Appointment.status.in_(["scheduled", "confirmed"]),
        )
        .order_by(Appointment.appointment_datetime)
        .first()
    )
    if upcoming:
        return cancel(db, upcoming.id, notify=False)  # caller handles the reply
    return None


def mark_completed(db: Session, appointment_id: int) -> Appointment | None:
    appt = get_by_id(db, appointment_id)
    if appt:
        appt.status = "completed"
        db.commit()
    return appt
