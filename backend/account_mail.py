import os
import smtplib
import ssl
import tempfile
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values

from database import BACKEND_DIR


@dataclass(frozen=True)
class AccountMail:
    frontend_origin: str
    inbox: Path
    smtp_host: str
    smtp_port: int
    smtp_from: str
    smtp_username: str
    smtp_password: str

    @property
    def secure_cookies(self) -> bool:
        return self.frontend_origin.startswith("https://")

    def send_verification(self, recipient: str, token: str) -> None:
        message = EmailMessage()
        message["Subject"] = "Verify your Spoken Turn Studios account"
        message["From"] = self.smtp_from
        message["To"] = recipient
        message.set_content(
            f"Open this link to verify your email:\n\n{self.frontend_origin}/#verify-email={token}\n\n"
            "The link expires in one hour and can only be used once.",
            cte="8bit",
        )
        if self.smtp_host:
            with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=8) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                if self.smtp_username:
                    smtp.login(self.smtp_username, self.smtp_password)
                smtp.send_message(message)
            return
        self.inbox.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.inbox, suffix=".eml", delete=False) as delivery:
            delivery.write(message.as_bytes())


def configured_account_mail() -> AccountMail:
    config = dotenv_values(BACKEND_DIR / ".env", interpolate=False)

    def setting(name: str, default: str = "") -> str:
        return os.environ.get(name, config.get(name) or default)

    origin = setting("FRONTEND_ORIGIN", "http://127.0.0.1:5173").rstrip("/")
    parsed = urlsplit(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username:
        raise ValueError("FRONTEND_ORIGIN must be an HTTP or HTTPS origin without a path.")
    smtp_host = setting("SMTP_HOST")
    local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if not local and (parsed.scheme != "https" or not smtp_host):
        raise ValueError("A hosted frontend requires HTTPS and SMTP verification delivery.")
    return AccountMail(
        frontend_origin=origin,
        inbox=Path(setting("DEV_MAIL_DIR", str(BACKEND_DIR / ".dev-mail"))),
        smtp_host=smtp_host,
        smtp_port=int(setting("SMTP_PORT", "587")),
        smtp_from=setting("SMTP_FROM", "no-reply@localhost"),
        smtp_username=setting("SMTP_USERNAME"),
        smtp_password=setting("SMTP_PASSWORD"),
    )
