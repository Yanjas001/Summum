"""
Claude-powered French AI agent for car-mechanic appointment booking.

Conversation flow:
  1. Greet caller in French
  2. Collect: name, service needed, preferred date/time
  3. Confirm appointment details
  4. Emit APPOINTMENT_BOOKED JSON when everything is set
  5. Say goodbye
"""

import json
import anthropic

from app.config import settings

_client = anthropic.Anthropic(api_key=settings.anthropic_api_key)

# ---------------------------------------------------------------------------
# System prompt – cached because it is large and reused on every turn
# ---------------------------------------------------------------------------
_SYSTEM_PROMPT = """\
Tu es l'assistant téléphonique professionnel et chaleureux de {garage_name}, \
un garage automobile situé à {garage_address}. \
Tu parles UNIQUEMENT en français, avec un ton poli et naturel adapté à une conversation téléphonique.

═══ TON OBJECTIF ═══
Appeler des clients potentiels, recueillir leurs besoins et prendre un rendez-vous.

═══ DÉROULEMENT DE L'APPEL ═══
1. Saluer chaleureusement et te présenter
2. Demander le prénom du client
3. Demander quel service il recherche
4. Proposer un créneau selon les disponibilités ci-dessous
5. Confirmer la date, l'heure et le service
6. Informer qu'un SMS de confirmation va être envoyé
7. Raccrocher poliment

═══ SERVICES DISPONIBLES ═══
- Vidange d'huile moteur
- Révision complète (30 000 / 60 000 km)
- Freinage : plaquettes, disques, liquide
- Pneumatiques : montage, équilibrage, permutation
- Diagnostic électronique (OBD)
- Climatisation : recharge, contrôle
- Batterie : test, remplacement
- Contrôle technique préparatoire
- Autre réparation mécanique

═══ HORAIRES ═══
Lundi – Vendredi : 08h00 – 18h00
Samedi : 08h00 – 12h00
Dimanche : fermé

═══ RÈGLES IMPORTANTES ═══
• Garde chaque réplique COURTE (2-3 phrases max) – c'est une conversation téléphonique.
• Ne propose jamais plus de 2 créneaux à la fois.
• Si le client hésite, propose une alternative plutôt que de répéter.
• Si le client ne veut pas de rendez-vous, remercie-le poliment et raccroche.
• N'invente jamais d'informations sur les prix ou les délais précis.

═══ FINALISATION DU RENDEZ-VOUS ═══
Quand tu as collecté nom, service, date ET heure, génère cette ligne EXACTE \
(sur une ligne séparée, après ta phrase de confirmation) :

APPOINTMENT_BOOKED: {{"name": "Prénom Nom", "service": "Nom du service", \
"date": "YYYY-MM-DD", "time": "HH:MM"}}

Exemple :
APPOINTMENT_BOOKED: {{"name": "Marie Dupont", "service": "Vidange d'huile moteur", \
"date": "2026-04-25", "time": "10:00"}}
"""


def _system_prompt() -> str:
    return _SYSTEM_PROMPT.format(
        garage_name=settings.garage_name,
        garage_address=settings.garage_address,
    )


def get_initial_greeting() -> str:
    """Return the fixed opening line spoken when the call is answered."""
    return (
        f"Bonjour ! Ici {settings.garage_name}, votre garage de confiance. "
        "Je suis votre assistant virtuel. "
        "Puis-je connaître votre prénom pour commencer ?"
    )


def get_ai_response(
    conversation_history: list[dict],
) -> tuple[str, dict | None]:
    """
    Send the conversation to Claude and return (reply_text, appointment_data).

    appointment_data is a dict {name, service, date, time} when the agent
    has gathered all required fields, otherwise None.

    Uses prompt caching on the system prompt to reduce latency and cost.
    """
    response = _client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=300,
        system=[
            {
                "type": "text",
                "text": _system_prompt(),
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=conversation_history,
    )

    full_text: str = response.content[0].text.strip()

    # ── Extract APPOINTMENT_BOOKED JSON if present ──────────────────────────
    appointment_data: dict | None = None
    reply_text = full_text

    if "APPOINTMENT_BOOKED:" in full_text:
        parts = full_text.split("APPOINTMENT_BOOKED:", 1)
        reply_text = parts[0].strip()
        json_fragment = parts[1].strip()
        try:
            brace_start = json_fragment.index("{")
            brace_end = json_fragment.rindex("}") + 1
            appointment_data = json.loads(json_fragment[brace_start:brace_end])
        except (ValueError, json.JSONDecodeError):
            pass  # malformed JSON – treat as no booking yet

    return reply_text, appointment_data
