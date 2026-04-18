"""
Twilio voice-call helpers.

Outbound call flow:
  1. initiate_call()  → Twilio dials the lead
  2. /voice/outbound  → webhook fires; we return TwiML greeting + Gather
  3. /voice/gather    → Twilio posts the speech transcript; Claude replies
  4. Repeat until appointment booked or goodbye detected
"""

from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse, Gather

from app.config import settings

_twilio = Client(settings.twilio_account_sid, settings.twilio_auth_token)

# AWS Polly French voice available through Twilio
_VOICE = "Polly.Lea"
_LANGUAGE = "fr-FR"


# ── Outbound call initiation ────────────────────────────────────────────────

def initiate_call(phone_number: str) -> str:
    """Dial a lead.  Returns Twilio call SID."""
    call = _twilio.calls.create(
        to=phone_number,
        from_=settings.twilio_phone_number,
        url=f"{settings.base_url}/voice/outbound",
        status_callback=f"{settings.base_url}/voice/status",
        status_callback_method="POST",
        status_callback_event=["completed", "no-answer", "busy", "failed"],
        machine_detection="Enable",
    )
    return call.sid


# ── TwiML builders ──────────────────────────────────────────────────────────

def twiml_gather(message: str, session_id: int) -> str:
    """
    Speak *message* (French TTS) then listen for a speech response.
    Posts transcript to /voice/gather?session_id=<id>.
    """
    response = VoiceResponse()
    gather = Gather(
        input="speech",
        action=f"{settings.base_url}/voice/gather?session_id={session_id}",
        method="POST",
        language=_LANGUAGE,
        speech_timeout="auto",
        timeout=8,
        enhanced=True,
    )
    gather.say(message, voice=_VOICE, language=_LANGUAGE)
    response.append(gather)

    # Fallback if caller is silent
    response.say(
        "Je n'ai pas entendu votre réponse. Merci de nous rappeler. Au revoir !",
        voice=_VOICE,
        language=_LANGUAGE,
    )
    response.hangup()
    return str(response)


def twiml_say_and_hangup(message: str) -> str:
    """Speak a final message then hang up."""
    response = VoiceResponse()
    response.say(message, voice=_VOICE, language=_LANGUAGE)
    response.hangup()
    return str(response)


def twiml_voicemail_detected() -> str:
    """Leave a short voicemail when an answering machine is detected."""
    msg = (
        f"Bonjour, ici {settings.garage_name}. "
        "Nous vous avons appelé pour vous proposer nos services automobiles. "
        f"Rapplez-nous au {settings.garage_phone} ou visitez notre site. "
        "Bonne journée !"
    )
    return twiml_say_and_hangup(msg)
