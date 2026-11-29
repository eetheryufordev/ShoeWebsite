import os
import smtplib
import ssl
from email.message import EmailMessage


def validate_otp_email_configuration() -> None:
    host = os.getenv("SMTP_HOST", "").strip()
    sender = os.getenv("SMTP_FROM_EMAIL", "").strip()
    username = os.getenv("SMTP_USERNAME", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    use_tls = os.getenv("SMTP_USE_TLS", "true").strip().lower() in {
        "1", "true", "yes", "on"
    }
    use_ssl = os.getenv("SMTP_USE_SSL", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }

    if not host or not sender:
        raise ValueError("SMTP_HOST and SMTP_FROM_EMAIL must be configured")
    if (username and not password) or (password and not username):
        raise ValueError("SMTP_USERNAME and SMTP_PASSWORD must be configured together")
    if use_tls and use_ssl:
        raise ValueError("SMTP_USE_TLS and SMTP_USE_SSL cannot both be enabled")


def send_account_otp(recipient: str, code: str, purpose: str) -> None:
    validate_otp_email_configuration()

    host = os.getenv("SMTP_HOST", "").strip()
    sender = os.getenv("SMTP_FROM_EMAIL", "").strip()
    username = os.getenv("SMTP_USERNAME", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    port = int(os.getenv("SMTP_PORT", "587"))
    use_tls = os.getenv("SMTP_USE_TLS", "true").strip().lower() in {
        "1", "true", "yes", "on"
    }
    use_ssl = os.getenv("SMTP_USE_SSL", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    action = "đặt lại mật khẩu" if purpose == "PASSWORD_RESET" else "đổi email"

    message = EmailMessage()
    message["Subject"] = "Shoe Store - Mã OTP tài khoản"
    message["From"] = sender
    message["To"] = recipient
    message.set_content(
        f"Mã OTP để {action} của bạn là: {code}\n"
        "Mã có hiệu lực trong 10 phút và chỉ sử dụng được một lần. "
        "Nếu bạn không yêu cầu mã này, hãy bỏ qua email."
    )

    context = ssl.create_default_context()
    if use_ssl:
        with smtplib.SMTP_SSL(
            host,
            port,
            timeout=10,
            context=context,
        ) as server:
            if username:
                server.login(username, password)
            server.send_message(message)
        return

    with smtplib.SMTP(host, port, timeout=10) as server:
        server.ehlo()
        if use_tls:
            server.starttls(context=context)
            server.ehlo()
        if username:
            server.login(username, password)
        server.send_message(message)
