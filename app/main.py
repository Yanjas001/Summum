"""
FastAPI application – French AI Mechanic Agent

Endpoints
─────────
Voice (Twilio webhooks)
  POST /voice/outbound        First webhook when outbound call is answered
  POST /voice/gather          Speech transcript from Gather verb
  POST /voice/status          Call status callbacks

SMS (Twilio webhooks)
  POST /sms/inbound           Handles ANNULER / STOP from clients

REST API
  POST /api/leads             Add a lead
  GET  /api/leads             List all leads
  POST /api/calls/initiate    Dial a lead
  POST /api/calls/bulk        Dial multiple leads
  POST /api/appointments/book Manually book an appointment
  GET  /api/appointments      List upcoming appointments
  PUT  /api/appointments/{id}/cancel   Cancel an appointment
  PUT  /api/appointments/{id}/complete Mark appointment as completed
  POST /api/sms/marketing     Send promotional SMS blast
  GET  /health                Liveness check
"""

import json
from datetime import datetime

from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session
from twilio.twiml.messaging_response import MessagingResponse

from app import agent, appointments, calling, scheduler, sms
from app.database import Appointment, CallSession, Lead, get_db, init_db

app = FastAPI(title="Agent IA Mécanicien Français", version="1.0.0")


# ── App lifecycle ─────────────────────────────────────────────────────────────

@app.on_event("startup")
async def _startup():
    init_db()
    scheduler.start()


@app.on_event("shutdown")
async def _shutdown():
    scheduler.stop()


# ═════════════════════════════════════════════════════════════════════════════
# Voice webhooks
# ═════════════════════════════════════════════════════════════════════════════

@app.post("/voice/outbound", response_class=Response)
async def voice_outbound(
    request: Request,
    CallSid: str = Form(...),
    To: str = Form(...),
    AnsweredBy: str = Form(default="human"),
    db: Session = Depends(get_db),
):
    """Twilio fires this when the outbound call is answered."""

    # Answering-machine detection – leave voicemail and hang up
    if AnsweredBy in ("machine_start", "machine_end_beep", "machine_end_silence"):
        return Response(
            content=calling.twiml_voicemail_detected(), media_type="text/xml"
        )

    # Create a new conversation session
    session = CallSession(call_sid=CallSid, lead_phone=To)
    db.add(session)
    db.commit()
    db.refresh(session)

    greeting = agent.get_initial_greeting()
    # Add greeting to history so Claude has context
    history = [{"role": "assistant", "content": greeting}]
    session.conversation_history = json.dumps(history)
    db.commit()

    return Response(
        content=calling.twiml_gather(greeting, session.id), media_type="text/xml"
    )


@app.post("/voice/gather", response_class=Response)
async def voice_gather(
    request: Request,
    session_id: int,
    CallSid: str = Form(...),
    SpeechResult: str = Form(default=""),
    Confidence: str = Form(default="0"),
    db: Session = Depends(get_db),
):
    """Twilio posts the speech transcript here after each Gather."""
    session = db.query(CallSession).filter(CallSession.id == session_id).first()
    if not session:
        return Response(
            content=calling.twiml_say_and_hangup(
                "Une erreur est survenue. Veuillez nous rappeler. Au revoir !"
            ),
            media_type="text/xml",
        )

    history: list[dict] = json.loads(session.conversation_history)

    # Append caller's utterance (skip if empty / no speech detected)
    if SpeechResult.strip():
        history.append({"role": "user", "content": SpeechResult.strip()})

    # Get Claude's French response
    reply_text, appointment_data = agent.get_ai_response(history)
    history.append({"role": "assistant", "content": reply_text})

    session.conversation_history = json.dumps(history)
    db.commit()

    # ── Appointment booked ────────────────────────────────────────────────
    if appointment_data:
        try:
            appt_dt = datetime.strptime(
                f"{appointment_data['date']} {appointment_data['time']}",
                "%Y-%m-%d %H:%M",
            )
            appointments.book(
                db=db,
                phone_number=session.lead_phone,
                customer_name=appointment_data.get("name", "Client"),
                service_type=appointment_data.get("service", "Service général"),
                appointment_datetime=appt_dt,
            )
            session.status = "completed"
            db.commit()
        except Exception:
            pass  # booking failure must not crash the call

        return Response(
            content=calling.twiml_say_and_hangup(reply_text), media_type="text/xml"
        )

    # ── Detect natural call-end ───────────────────────────────────────────
    farewell_markers = ("au revoir", "bonne journée", "bonne soirée", "merci d'avoir appelé")
    is_farewell = any(m in reply_text.lower() for m in farewell_markers)
    if is_farewell and len(history) > 4:
        session.status = "completed"
        db.commit()
        return Response(
            content=calling.twiml_say_and_hangup(reply_text), media_type="text/xml"
        )

    return Response(
        content=calling.twiml_gather(reply_text, session_id), media_type="text/xml"
    )


@app.post("/voice/status")
async def voice_status(
    CallSid: str = Form(...),
    CallStatus: str = Form(...),
    db: Session = Depends(get_db),
):
    """Update session status when call ends."""
    session = db.query(CallSession).filter(CallSession.call_sid == CallSid).first()
    if session and session.status == "active":
        session.status = CallStatus  # e.g. "completed", "no-answer", "busy"
        db.commit()
    return Response(content="<Response/>", media_type="text/xml")


# ═════════════════════════════════════════════════════════════════════════════
# Inbound SMS webhook  (handles ANNULER / STOP)
# ═════════════════════════════════════════════════════════════════════════════

@app.post("/sms/inbound", response_class=Response)
async def sms_inbound(
    Body: str = Form(...),
    From: str = Form(...),
    db: Session = Depends(get_db),
):
    keyword = Body.strip().upper()
    twiml = MessagingResponse()

    if keyword in ("ANNULER", "CANCEL"):
        cancelled = appointments.cancel_by_phone(db, From)
        if cancelled:
            date_str = cancelled.appointment_datetime.strftime("%d/%m/%Y à %H:%M")
            twiml.message(
                f"Votre rendez-vous du {date_str} chez {settings_msg()} "
                "a bien été annulé. Pour reprendre rendez-vous, appelez-nous."
            )
        else:
            twiml.message(
                "Aucun rendez-vous à venir trouvé. "
                "Pour prendre rendez-vous, appelez-nous."
            )
    elif keyword == "STOP":
        # Mark lead as unsubscribed
        lead = db.query(Lead).filter(Lead.phone_number == From).first()
        if lead:
            lead.status = "unsubscribed"
            db.commit()
        twiml.message(
            "Vous avez été désinscrit des communications marketing. "
            "Vos rendez-vous déjà confirmés ne sont pas affectés."
        )
    elif keyword == "RDV":
        twiml.message(
            f"Pour prendre rendez-vous chez {settings_msg()}, "
            "appelez-nous ou attendez notre prochain appel."
        )

    return Response(content=str(twiml), media_type="text/xml")


def settings_msg() -> str:
    from app.config import settings
    return settings.garage_name


# ═════════════════════════════════════════════════════════════════════════════
# REST API – Leads
# ═════════════════════════════════════════════════════════════════════════════

class LeadIn(BaseModel):
    phone_number: str
    name: str | None = None
    email: str | None = None
    source: str | None = None
    notes: str | None = None


@app.post("/api/leads", status_code=201)
async def create_lead(body: LeadIn, db: Session = Depends(get_db)):
    existing = db.query(Lead).filter(Lead.phone_number == body.phone_number).first()
    if existing:
        return JSONResponse(status_code=409, content={"detail": "Lead already exists."})
    lead = Lead(**body.model_dump())
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return {"id": lead.id, "phone_number": lead.phone_number, "status": lead.status}


@app.get("/api/leads")
async def list_leads(db: Session = Depends(get_db)):
    leads = db.query(Lead).order_by(Lead.created_at.desc()).all()
    return [
        {
            "id": l.id,
            "name": l.name,
            "phone_number": l.phone_number,
            "email": l.email,
            "status": l.status,
            "created_at": l.created_at.isoformat(),
        }
        for l in leads
    ]


# ═════════════════════════════════════════════════════════════════════════════
# REST API – Calls
# ═════════════════════════════════════════════════════════════════════════════

class CallIn(BaseModel):
    phone_number: str


class BulkCallIn(BaseModel):
    phone_numbers: list[str]


@app.post("/api/calls/initiate")
async def initiate_call(body: CallIn):
    call_sid = calling.initiate_call(body.phone_number)
    return {"call_sid": call_sid, "status": "initiated", "to": body.phone_number}


@app.post("/api/calls/bulk")
async def bulk_calls(body: BulkCallIn):
    results = []
    for phone in body.phone_numbers:
        try:
            sid = calling.initiate_call(phone)
            results.append({"phone": phone, "call_sid": sid, "status": "initiated"})
        except Exception as exc:
            results.append({"phone": phone, "status": "failed", "error": str(exc)})
    return {"results": results, "total": len(results)}


# ═════════════════════════════════════════════════════════════════════════════
# REST API – Appointments
# ═════════════════════════════════════════════════════════════════════════════

class AppointmentIn(BaseModel):
    phone_number: str
    customer_name: str
    service_type: str
    appointment_datetime: str  # ISO-8601, e.g. "2026-04-25T10:00:00"
    notes: str | None = None


def _appt_dict(a: Appointment) -> dict:
    return {
        "id": a.id,
        "customer_name": a.customer_name,
        "phone_number": a.phone_number,
        "service_type": a.service_type,
        "appointment_datetime": a.appointment_datetime.isoformat(),
        "status": a.status,
        "reminder_24h_sent": a.reminder_24h_sent,
        "reminder_2h_sent": a.reminder_2h_sent,
    }


@app.post("/api/appointments", status_code=201)
async def book_appointment(body: AppointmentIn, db: Session = Depends(get_db)):
    appt_dt = datetime.fromisoformat(body.appointment_datetime)
    appt = appointments.book(
        db=db,
        phone_number=body.phone_number,
        customer_name=body.customer_name,
        service_type=body.service_type,
        appointment_datetime=appt_dt,
        notes=body.notes,
    )
    return _appt_dict(appt)


@app.get("/api/appointments")
async def list_appointments(db: Session = Depends(get_db)):
    return [_appt_dict(a) for a in appointments.list_upcoming(db)]


@app.put("/api/appointments/{appointment_id}/cancel")
async def cancel_appointment(appointment_id: int, db: Session = Depends(get_db)):
    appt = appointments.cancel(db, appointment_id)
    if not appt:
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    return _appt_dict(appt)


@app.put("/api/appointments/{appointment_id}/complete")
async def complete_appointment(appointment_id: int, db: Session = Depends(get_db)):
    appt = appointments.mark_completed(db, appointment_id)
    if not appt:
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    return _appt_dict(appt)


# ═════════════════════════════════════════════════════════════════════════════
# REST API – Marketing SMS
# ═════════════════════════════════════════════════════════════════════════════

class MarketingIn(BaseModel):
    phones: list[str]
    offer: str
    name_map: dict[str, str] = {}  # {phone: first_name}


@app.post("/api/sms/marketing")
async def send_marketing(body: MarketingIn):
    results = sms.send_marketing_bulk(body.phones, body.offer, body.name_map)
    sent = sum(1 for r in results if r["status"] == "sent")
    return {"sent": sent, "total": len(results), "results": results}


# ═════════════════════════════════════════════════════════════════════════════
# Health
# ═════════════════════════════════════════════════════════════════════════════

@app.get("/health")
async def health():
    return {"status": "ok", "service": "Agent IA Mécanicien Français"}
