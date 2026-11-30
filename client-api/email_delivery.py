"""Email delivery for public client account verification."""

import os
import smtplib
import ssl
from email.message import EmailMessage

try:
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError
except ModuleNotFoundError:
    boto3 = None

    class BotoCoreError(Exception):
        pass

    class ClientError(Exception):
        pass


class EmailDeliveryError(RuntimeError):
    pass


def send_email(*, recipient: str, subject: str, text_body: str, reply_to: str | None = None) -> None:
    sender = (
        (os.getenv("AWS_SES_FROM_EMAIL") or "").strip()
        or (os.getenv("SMTP_FROM_EMAIL") or "").strip()
        or (os.getenv("SMTP_USERNAME") or "").strip()
    )
    if not sender:
        raise EmailDeliveryError("Email sender is not configured.")

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = recipient
    if reply_to:
        message["Reply-To"] = reply_to
    message.set_content(text_body)

    ses_region = (os.getenv("AWS_SES_REGION") or os.getenv("AWS_REGION") or "us-east-1").strip()
    if boto3 is not None:
        try:
            boto3.client("sesv2", region_name=ses_region).send_email(
                FromEmailAddress=sender,
                Destination={"ToAddresses": [recipient]},
                Content={"Raw": {"Data": message.as_bytes()}},
                **({"ReplyToAddresses": [reply_to]} if reply_to else {}),
            )
            return
        except (BotoCoreError, ClientError):
            if not (os.getenv("SMTP_HOST") or "").strip():
                raise EmailDeliveryError("Email delivery failed. Check the configured SES sender.") from None

    smtp_host = (os.getenv("SMTP_HOST") or "").strip()
    if not smtp_host:
        raise EmailDeliveryError("Email delivery is not configured.")
    try:
        smtp_port = int((os.getenv("SMTP_PORT") or "587").strip())
        smtp_username = (os.getenv("SMTP_USERNAME") or "").strip()
        smtp_password = os.getenv("SMTP_PASSWORD") or ""
        use_ssl = (os.getenv("SMTP_USE_SSL") or "").strip().lower() in {"1", "true", "yes", "on"}
        use_tls = (os.getenv("SMTP_USE_TLS") or "true").strip().lower() in {"1", "true", "yes", "on"}
        if use_ssl:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, context=ssl.create_default_context(), timeout=20) as server:
                if smtp_username:
                    server.login(smtp_username, smtp_password)
                server.send_message(message)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
                if use_tls:
                    server.starttls(context=ssl.create_default_context())
                if smtp_username:
                    server.login(smtp_username, smtp_password)
                server.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        raise EmailDeliveryError("Email delivery failed. Check the configured SES/SMTP sender.") from exc
