import logging
import threading

from django.conf import settings
from django.core.mail import send_mail
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)


class EmailNotConfigured(Exception):
    pass


class NotConfiguredBackend(BaseEmailBackend):
    """Used in production without an email key.

    Printing messages instead would put password-reset links into the server logs, and silently
    dropping them would record them as sent.
    """

    def send_messages(self, email_messages):
        raise EmailNotConfigured


def send_email(to: str, subject: str, body: str) -> str:
    """Send one plain-text email. Returns an error description, or "" on success.

    A mail problem must never break the action that triggered it, so nothing is raised.
    """
    try:
        send_mail(" ".join(subject.split()), body, None, [to])
    except Exception as error:
        # The exception text can contain the address, so only its type is kept.
        logger.warning("Email could not be sent: %s", type(error).__name__)
        return type(error).__name__
    return ""


def send_email_in_background(to: str, subject: str, body: str) -> None:
    """For account emails: the response time must not reveal whether an address is registered."""
    if settings.EMAIL_IN_BACKGROUND:
        threading.Thread(target=send_email, args=(to, subject, body), daemon=True).start()
    else:
        send_email(to, subject, body)
