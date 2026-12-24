"""Canal de correo por SMTP (biblioteca estándar, en un hilo para no bloquear)."""

import asyncio
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from app.modules.notifications.domain.messages import DeliveryError
from app.shared.config import Settings


class DisabledEmailChannel:
    """Sin ``SMTP_HOST``: el correo está apagado y nunca se intenta."""

    @property
    def enabled(self) -> bool:
        return False

    async def send(self, to: str, subject: str, body: str) -> None:
        raise DeliveryError("email_disabled", transient=False)


class SmtpEmailChannel:
    def __init__(
        self,
        host: str,
        port: int,
        sender: str,
        *,
        username: str | None = None,
        password: str | None = None,
        starttls: bool = True,
        use_ssl: bool = False,
        timeout: float = 15.0,
    ) -> None:
        self._host = host
        self._port = port
        self._sender = sender
        self._username = username
        self._password = password
        self._starttls = starttls
        self._ssl = use_ssl
        self._timeout = timeout

    @property
    def enabled(self) -> bool:
        return True

    async def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"] = self._sender
        message["To"] = to
        message["Subject"] = subject
        message["Date"] = formatdate(localtime=False)
        message["Message-ID"] = make_msgid(domain=self._sender.rpartition("@")[2] or None)
        message.set_content(body)
        await asyncio.to_thread(self._send_sync, message)

    def _send_sync(self, message: EmailMessage) -> None:
        context = ssl.create_default_context()
        try:
            client: smtplib.SMTP
            if self._ssl:
                client = smtplib.SMTP_SSL(
                    self._host, self._port, timeout=self._timeout, context=context
                )
            else:
                client = smtplib.SMTP(self._host, self._port, timeout=self._timeout)
            with client:
                if self._starttls and not self._ssl:
                    client.starttls(context=context)
                if self._username:
                    client.login(self._username, self._password or "")
                client.send_message(message)
        except smtplib.SMTPRecipientsRefused as error:
            raise DeliveryError("smtp_recipient_refused", transient=False) from error
        except smtplib.SMTPAuthenticationError as error:
            # Credenciales malas: reintentar no ayuda hasta que alguien las corrija, pero
            # se reintenta igual para que el mensaje salga apenas se corrijan.
            raise DeliveryError("smtp_auth_failed", transient=True) from error
        except smtplib.SMTPResponseException as error:
            transient = 400 <= error.smtp_code < 500
            raise DeliveryError(f"smtp_{error.smtp_code}", transient=transient) from error
        except (OSError, smtplib.SMTPException) as error:
            # Sin internet, DNS, servidor caído o conexión cortada.
            raise DeliveryError("smtp_unreachable", transient=True) from error


def build_email_channel(settings: Settings) -> SmtpEmailChannel | DisabledEmailChannel:
    if not settings.smtp_host or not settings.smtp_from:
        return DisabledEmailChannel()
    return SmtpEmailChannel(
        settings.smtp_host,
        settings.smtp_port,
        settings.smtp_from,
        username=settings.smtp_username,
        password=(settings.smtp_password.get_secret_value() if settings.smtp_password else None),
        starttls=settings.smtp_starttls,
        use_ssl=settings.smtp_ssl,
        timeout=settings.smtp_timeout_seconds,
    )
