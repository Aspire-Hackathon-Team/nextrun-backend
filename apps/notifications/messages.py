"""Default message texts and safe filling of templates."""

import re

from .models import Event

VARIABLES = ("business", "token", "source", "link", "wait", "customer", "service", "time")
_VARIABLE = re.compile(r"\{([^{}]*)\}")

TITLES = {
    Event.BOOKING_RECEIVED: "Booking received",
    Event.BOOKING_CONFIRMED: "Booking confirmed",
    Event.BOOKING_REJECTED: "Booking not accepted",
    Event.RESCHEDULED: "Booking rescheduled",
    Event.CANCELLED: "Booking cancelled",
    Event.QUEUE_JOINED: "You are in the queue",
    Event.QUEUE_POSITION: "Queue position updated",
    Event.TURN_APPROACHING: "Your turn is approaching",
    Event.TOKEN_CALLED: "It is your turn",
}

DEFAULT_BODIES = {
    Event.BOOKING_RECEIVED: (
        "{business} received your request for {service} on {time}. "
        "We will tell you when it is confirmed. Token {token}. Track it here: {link}"
    ),
    Event.BOOKING_CONFIRMED: (
        "Your {service} booking at {business} is confirmed for {time}. "
        "Token {token}. Track it here: {link}"
    ),
    Event.BOOKING_REJECTED: "{business} could not accept your {service} booking for {time}.",
    Event.RESCHEDULED: (
        "Your {service} booking at {business} is now on {time}. Token {token}. "
        "Track it here: {link}"
    ),
    Event.CANCELLED: "Your {service} booking at {business} for {time} is cancelled.",
    Event.QUEUE_JOINED: "You joined the queue at {business}. Token {token}. Track it here: {link}",
    Event.QUEUE_POSITION: "{business}: token {token} is moving up. Estimated wait {wait}.",
    Event.TURN_APPROACHING: (
        "{business}: your turn is approaching. Token {token}, estimated wait {wait}."
    ),
    Event.TOKEN_CALLED: "{business}: token {token} is being called now. Please come to reception.",
}


def unknown_variables(text: str) -> list[str]:
    return sorted({name for name in _VARIABLE.findall(text) if name not in VARIABLES})


def fill(text: str, values: dict) -> str:
    """Plain replacement of known names. `str.format` is avoided: it can reach object attributes."""
    return _VARIABLE.sub(lambda match: str(values.get(match.group(1), match.group(0))), text)
