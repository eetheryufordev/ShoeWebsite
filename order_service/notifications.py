import html
import logging
import os
import smtplib
import ssl
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from email.message import EmailMessage


logger = logging.getLogger(__name__)


def _format_money(amount: str) -> str:
    return f"{Decimal(str(amount)):,.0f}"


def _send_order_email(order: dict, recipient: str, recipient_type: str) -> None:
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

    if not host or not sender:
        raise ValueError("SMTP_HOST and SMTP_FROM_EMAIL must be configured")
    if (username and not password) or (password and not username):
        raise ValueError("SMTP_USERNAME and SMTP_PASSWORD must be configured together")
    if use_tls and use_ssl:
        raise ValueError("SMTP_USE_TLS and SMTP_USE_SSL cannot both be enabled")

    items = order["items"]
    item_lines = [
        f"- {item['product_name']} / size {item['size']} x {item['quantity']}: "
        f"{_format_money(item['subtotal'])} VND"
        for item in items
    ]
    subject = (
        f"Đơn hàng mới #{order['order_id']}"
        if recipient_type == "store"
        else f"Shoe Store - Xác nhận đơn hàng #{order['order_id']}"
    )
    plain_lines = [
        f"Mã đơn hàng: #{order['order_id']}",
        f"Trạng thái: {order['status']}",
        "",
        "Sản phẩm:",
        *item_lines,
        "",
        f"Tổng tiền: {_format_money(order['total_amount'])} VND",
        f"Thanh toán: {order.get('payment_method', 'COD')} "
        f"- {order.get('payment_status', 'UNPAID')}",
    ]
    if recipient_type == "store":
        plain_lines.extend([
            "",
            f"Khách hàng: {order['customer_name']}",
            f"Số điện thoại: {order['phone']}",
            f"Email: {order['email']}",
            f"Địa chỉ giao hàng: {order['shipping_address']}",
        ])

    rows = "".join(
        "<tr>"
        f"<td>{html.escape(str(item['product_name']))}</td>"
        f"<td>{html.escape(str(item['size']))}</td>"
        f"<td>{int(item['quantity'])}</td>"
        f"<td>{_format_money(item['subtotal'])} VND</td>"
        "</tr>"
        for item in items
    )
    customer_details = ""
    if recipient_type == "store":
        customer_details = (
            "<h2>Thông tin khách hàng</h2><p>"
            f"<strong>Họ tên:</strong> {html.escape(order['customer_name'])}<br>"
            f"<strong>Số điện thoại:</strong> {html.escape(order['phone'])}<br>"
            f"<strong>Email:</strong> {html.escape(order['email'])}<br>"
            f"<strong>Địa chỉ:</strong> {html.escape(order['shipping_address'])}"
            "</p>"
        )

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = recipient
    message.set_content("\n".join(plain_lines))
    message.add_alternative(
        "<html><body>"
        f"<h1>{html.escape(subject)}</h1>"
        f"<p>Mã đơn hàng: <strong>#{order['order_id']}</strong><br>"
        f"Trạng thái: {html.escape(order['status'])}</p>"
        "<table border='1' cellpadding='8' cellspacing='0'>"
        "<thead><tr><th>Sản phẩm</th><th>Size</th><th>Số lượng</th>"
        f"<th>Thành tiền</th></tr></thead><tbody>{rows}</tbody></table>"
        f"<p><strong>Tổng tiền: {_format_money(order['total_amount'])} VND</strong></p>"
        f"{customer_details}"
        "</body></html>",
        subtype="html",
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


def send_order_notifications(order: dict) -> dict[str, str]:
    customer_email = order["email"]
    store_email = os.getenv("ORDER_NOTIFICATION_EMAIL", "").strip()
    recipients = {
        "customer": customer_email,
        "store": store_email,
    }
    results = {"customer": "not_configured", "store": "not_configured"}

    if not os.getenv("SMTP_HOST", "").strip() or not os.getenv(
        "SMTP_FROM_EMAIL", ""
    ).strip():
        logger.warning(
            "Order email notifications are not configured (order_id=%s)",
            order["order_id"],
        )
        return results

    if not store_email:
        logger.warning(
            "Store order notification recipient is not configured (order_id=%s)",
            order["order_id"],
        )

    active_recipients = [
        (recipient_type, recipient)
        for recipient_type, recipient in recipients.items()
        if recipient
    ]
    if not active_recipients:
        return results

    def deliver(recipient_type: str, recipient: str) -> tuple[str, str]:
        try:
            _send_order_email(order, recipient, recipient_type)
            return recipient_type, "sent"
        except (OSError, smtplib.SMTPException, ValueError):
            logger.exception(
                "Could not send %s order email (order_id=%s)",
                recipient_type,
                order["order_id"],
            )
            return recipient_type, "failed"

    if len(active_recipients) == 1:
        recipient_type, status = deliver(*active_recipients[0])
        results[recipient_type] = status
        return results

    with ThreadPoolExecutor(max_workers=len(active_recipients)) as executor:
        for recipient_type, status in executor.map(
            lambda item: deliver(*item),
            active_recipients,
        ):
            results[recipient_type] = status

    return results
