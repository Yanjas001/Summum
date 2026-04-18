"""
SMS module – confirmations, 24h/2h reminders, marketing blasts.

All messages are in French and comply with opt-out regulations
(STOP keyword accepted via /sms/inbound endpoint in main.py).
"""

from datetime import datetime

from twilio.rest import Client

from app.config import settings

_twilio = Client(settings.twilio_account_sid, settings.twilio_auth_token)


# ── Low-level helper ────────────────────────────────────────────────────────

def send(to: str, body: str) -> str:
    """Send an SMS and return the message SID."""
    msg = _twilio.messages.create(
        body=body,
        from_=settings.twilio_phone_number,
        to=to,
    )
    return msg.sid


# ── Appointment lifecycle messages ──────────────────────────────────────────

def send_confirmation(
    phone: str, name: str, service: str, appt_dt: datetime
) -> str:
    date_str = appt_dt.strftime("%d/%m/%Y")
    time_str = appt_dt.strftime("%H:%M")
    body = (
        f"Bonjour {name} ! ✅ Votre rendez-vous est confirmé chez "
        f"{settings.garage_name} le {date_str} à {time_str} "
        f"pour : {service}. "
        f"Adresse : {settings.garage_address}. "
        "Pour annuler, répondez ANNULER."
    )
    return send(phone, body)


def send_reminder_24h(
    phone: str, name: str, service: str, appt_dt: datetime
) -> str:
    date_str = appt_dt.strftime("%d/%m/%Y")
    time_str = appt_dt.strftime("%H:%M")
    body = (
        f"Rappel : Bonjour {name}, votre rendez-vous chez "
        f"{settings.garage_name} est demain le {date_str} à {time_str} "
        f"pour : {service}. "
        "Pour annuler, répondez ANNULER."
    )
    return send(phone, body)


def send_reminder_2h(
    phone: str, name: str, service: str, appt_dt: datetime
) -> str:
    time_str = appt_dt.strftime("%H:%M")
    body = (
        f"Rappel : Bonjour {name}, votre rendez-vous chez "
        f"{settings.garage_name} est aujourd'hui à {time_str} "
        f"pour : {service}. Nous vous attendons ! "
        f"Adresse : {settings.garage_address}."
    )
    return send(phone, body)


def send_cancellation_confirmation(phone: str, name: str, appt_dt: datetime) -> str:
    date_str = appt_dt.strftime("%d/%m/%Y")
    time_str = appt_dt.strftime("%H:%M")
    body = (
        f"Bonjour {name}, votre rendez-vous du {date_str} à {time_str} "
        f"chez {settings.garage_name} a bien été annulé. "
        "Pour reprendre un rendez-vous, appelez-nous ou répondez RDV."
    )
    return send(phone, body)


# ── Marketing messages ──────────────────────────────────────────────────────

def send_marketing(
    phone: str,
    offer: str,
    name: str | None = None,
) -> str:
    """
    Send a promotional SMS.

    Args:
        phone:  Recipient phone number (E.164).
        offer:  Promotional text, e.g. "Vidange à -20 % ce mois-ci !"
        name:   Optional first name for personalisation.
    """
    greeting = f"Bonjour {name} !" if name else "Bonjour !"
    body = (
        f"{greeting} {settings.garage_name} : {offer} "
        f"Prenez rendez-vous : {settings.garage_phone}. "
        "Pour ne plus recevoir ces messages, répondez STOP."
    )
    return send(phone, body)


def send_marketing_bulk(
    phones: list[str],
    offer: str,
    name_map: dict[str, str] | None = None,
) -> list[dict]:
    """
    Send a marketing SMS to multiple numbers.

    Args:
        phones:   List of E.164 phone numbers.
        offer:    Promotional message text.
        name_map: Optional mapping {phone: first_name}.

    Returns:
        List of {phone, status, sid/error} dicts.
    """
    name_map = name_map or {}
    results = []
    for phone in phones:
        try:
            sid = send_marketing(phone, offer, name_map.get(phone))
            results.append({"phone": phone, "status": "sent", "sid": sid})
        except Exception as exc:  # noqa: BLE001
            results.append({"phone": phone, "status": "failed", "error": str(exc)})
    return results
