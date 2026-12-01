import os
import unittest
from decimal import Decimal
from types import SimpleNamespace
from typing import cast
from unittest.mock import patch

from integration_service import main as integration_main
from order_service import notifications
from order_service import main as order_main
from product_service import main as product_main
from product_service import schemas as product_schemas
from sqlalchemy.orm import Session
from user_service import main as user_main
from user_service import notifications as user_notifications
from user_service import security
from fastapi import HTTPException
from pydantic import ValidationError
from user_service import schemas as user_schemas


class SMTPStub:
    def __init__(self, *args, **kwargs):
        self.messages = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def ehlo(self):
        pass

    def starttls(self, context):
        pass

    def login(self, username, password):
        pass

    def send_message(self, message):
        self.messages.append(message)


class FakeResult:
    def __init__(self, row=None, lastrowid=None, rowcount=1, rows=None):
        self.row = row
        self.lastrowid = lastrowid
        self.rowcount = rowcount
        self.rows = rows or []

    def mappings(self):
        return self

    def first(self):
        return self.row

    def all(self):
        return self.rows


class FakeDatabase:
    def __init__(self, fail_on_order_item=False):
        self.committed = False
        self.rolled_back = False
        self.closed = False
        self.statements = []
        self.fail_on_order_item = fail_on_order_item

    def execute(self, statement, parameters=None):
        query = str(statement)
        self.statements.append((query, parameters))
        if self.fail_on_order_item and "INSERT INTO order_items" in query:
            raise HTTPException(status_code=500, detail="order item insert failed")
        if "SELECT" in query:
            return FakeResult({
                "variant_id": 101,
                "product_id": 5,
                "size": "40",
                "stock": 10,
                "product_name": "Giày thể thao",
                "price": Decimal("1480000.00"),
            })
        if "INSERT INTO orders" in query:
            return FakeResult(lastrowid=42)
        return FakeResult()

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


class FakeOrderStatusDatabase:
    def __init__(self):
        self.statements = []
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def execute(self, statement, parameters=None):
        query = str(statement)
        self.statements.append((query, parameters))
        if "SELECT status" in query and "FROM orders" in query:
            return FakeResult(row={"status": "PROCESSING"})
        if "SELECT variant_id, SUM(quantity)" in query:
            return FakeResult(rows=[{"variant_id": 101, "quantity": 2}])
        if "SELECT COUNT(*) AS change_count" in query:
            return FakeResult(row={"change_count": 1})
        return FakeResult()

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


class FakeEmptyOrderListDatabase:
    def __init__(self):
        self.statements = []
        self.closed = False

    def execute(self, statement, parameters=None):
        self.statements.append((str(statement), parameters))
        return FakeResult()

    def close(self):
        self.closed = True


class FakeCustomerOrderDatabase(FakeEmptyOrderListDatabase):
    def execute(self, statement, parameters=None):
        query = str(statement)
        self.statements.append((query, parameters))
        if "FROM orders" in query:
            return FakeResult(rows=[{
                "id": 42,
                "total_amount": Decimal("1480000.00"),
                "status": "SHIPPING",
                "payment_method": "COD",
                "payment_status": "UNPAID",
                "created_at": "2026-11-28 12:00:00",
                "updated_at": "2026-11-28 13:00:00",
            }])
        if "FROM order_status_history" in query:
            return FakeResult(rows=[{
                "order_id": 42,
                "previous_status": "PROCESSING",
                "new_status": "SHIPPING",
                "changed_at": "2026-11-28 13:00:00",
            }])
        if "FROM order_items" in query:
            return FakeResult(rows=[{
                "order_id": 42,
                "product_name": "Giày thể thao",
                "size": "40",
                "quantity": 1,
                "unit_price": Decimal("1480000.00"),
                "subtotal": Decimal("1480000.00"),
            }])
        return FakeResult()


class FakeOTPDatabase:
    def __init__(self, otp_row=None):
        self.statements = []
        self.otp_row = otp_row
        self.commits = 0
        self.rollbacks = 0

    def execute(self, statement, parameters=None):
        query = str(statement)
        self.statements.append((query, parameters))
        if "SELECT COUNT(*)" in query:
            return FakeResult(row={"request_count": 0})
        if "SELECT id, target_email, code_hash" in query:
            return FakeResult(row=self.otp_row)
        if "INSERT INTO account_otps" in query:
            return FakeResult(lastrowid=5)
        return FakeResult()

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakeInventoryDatabase:
    def __init__(self):
        self.operation = None
        self.items = []
        self.statements = []
        self.commits = 0
        self.rollbacks = 0

    def execute(self, statement, parameters=None):
        query = str(statement)
        self.statements.append((query, parameters))
        if "SELECT direction" in query and "inventory_adjustments" in query:
            return FakeResult(row=self.operation)
        if "FROM product_variants AS variant" in query:
            return FakeResult(row={
                "variant_id": 101,
                "product_id": 5,
                "size": "40",
                "stock": 10,
                "product_name": "Giày thể thao",
                "price": Decimal("1480000.00"),
            })
        if "INSERT INTO inventory_adjustments" in query:
            self.operation = {"direction": parameters["direction"]}
        elif "INSERT INTO inventory_adjustment_items" in query:
            self.items.append(parameters.copy())
        elif (
            "SELECT variant_id, quantity" in query
            and "inventory_adjustment_items" in query
        ):
            return FakeResult(rows=[
                {"variant_id": item["variant_id"], "quantity": item["quantity"]}
                for item in self.items
            ])
        elif "SELECT variant_id, product_id, size" in query:
            return FakeResult(rows=[
                {
                    key: item[key]
                    for key in (
                        "variant_id",
                        "product_id",
                        "size",
                        "product_name",
                        "quantity",
                        "unit_price",
                    )
                }
                for item in self.items
            ])
        return FakeResult()

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakeUserDatabase:
    def __init__(self, user):
        self.user = user

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def query(self, model):
        return self

    def filter(self, *args):
        return self

    def first(self):
        return self.user


class FakePasswordResetDatabase(FakeOTPDatabase, FakeUserDatabase):
    def __init__(self, user, otp_row=None):
        FakeOTPDatabase.__init__(self, otp_row=otp_row)
        self.user = user


class FakeProfileDatabase(FakeUserDatabase):
    def __init__(self, user):
        super().__init__(user)
        self.committed = False

    def commit(self):
        self.committed = True

    def refresh(self, user):
        return None


class FakeEmailAliasDatabase:
    def __init__(self, alias=None):
        self.alias = alias
        self.statements = []

    def query(self, model):
        return self

    def filter(self, *args):
        return self

    def first(self):
        return None

    def execute(self, statement, parameters=None):
        query = str(statement)
        self.statements.append((query, parameters))
        if "SELECT user_id" in query:
            return FakeResult(row=self.alias)
        return FakeResult()


class OrderNotificationTests(unittest.TestCase):
    def setUp(self):
        self.order = {
            "order_id": 42,
            "customer_name": "Nguyễn An",
            "phone": "0900000000",
            "email": "customer@example.com",
            "shipping_address": "<script>alert(1)</script>",
            "total_amount": "1480000.00",
            "status": "PENDING",
            "items": [
                {
                    "product_name": "Giày thể thao",
                    "size": "40",
                    "quantity": 1,
                    "subtotal": "1480000.00",
                }
            ],
        }

    def test_sends_html_and_plain_text_confirmation(self):
        smtp = SMTPStub()
        with patch.dict(os.environ, {
            "SMTP_HOST": "smtp.example.com",
            "SMTP_PORT": "587",
            "SMTP_FROM_EMAIL": "store@example.com",
            "SMTP_USE_TLS": "true",
            "SMTP_USE_SSL": "false",
        }, clear=True), patch.object(
            notifications.smtplib,
            "SMTP",
            return_value=smtp,
        ), patch.object(
            notifications.ssl,
            "create_default_context",
            return_value=object(),
        ):
            notifications._send_order_email(
                self.order,
                "customer@example.com",
                "customer",
            )

        message = smtp.messages[0]
        self.assertEqual(message["To"], "customer@example.com")
        self.assertIn("#42", message.get_body(preferencelist=("plain",)).get_content())
        self.assertIn("1,480,000 VND", message.get_body(preferencelist=("plain",)).get_content())
        html_body = message.get_body(preferencelist=("html",)).get_content()
        self.assertIn("Giày thể thao", html_body)
        self.assertNotIn("<script>", html_body)

    def test_reports_smtp_not_configured_without_failing_order(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(
            notifications,
            "_send_order_email",
        ) as send_email:
            result = notifications.send_order_notifications(self.order)

        self.assertEqual(result, {
            "customer": "not_configured",
            "store": "not_configured",
        })
        send_email.assert_not_called()

    def test_order_is_committed_before_email_notifications(self):
        database = FakeDatabase()
        request = order_main.OrderCreateRequest(
            customer_name="Nguyễn An",
            phone="0900000000",
            email="customer@example.com",
            shipping_address="Số 1 đường Nguyễn Huệ",
            items=[{"variant_id": 101, "quantity": 1}],
            payment_method="MOMO",
            momo_paid=True,
        )

        def notify_after_commit(order):
            self.assertTrue(database.committed)
            self.assertEqual(order["order_id"], 42)
            return {"customer": "sent", "store": "sent"}

        with patch.object(order_main, "SessionLocal", return_value=database), patch.object(
            order_main,
            "send_order_notifications",
            side_effect=notify_after_commit,
        ), patch.object(
            order_main,
            "_adjust_product_inventory",
            return_value={
                "items": [{
                    "variant_id": 101,
                    "product_id": 5,
                    "size": "40",
                    "product_name": "Giày thể thao",
                    "quantity": 1,
                    "unit_price": "1480000.00",
                }],
            },
        ) as adjust_inventory:
            result = order_main.create_order(
                request,
                SimpleNamespace(headers={"authorization": "Bearer token"}),
                {"sub": "customer-code"},
            )

        self.assertEqual(result["order_id"], 42)
        self.assertEqual(result["email_notifications"]["customer"], "sent")
        self.assertEqual(result["payment_method"], "MOMO")
        self.assertEqual(result["payment_status"], "PAID")
        adjust_inventory.assert_called_once()
        self.assertEqual(adjust_inventory.call_args.args[2], "SUBTRACT")
        self.assertEqual(adjust_inventory.call_args.args[3], [
            {"variant_id": 101, "quantity": 1},
        ])
        self.assertFalse(any(
            "product_variants" in query or "FROM products" in query
            for query, _ in database.statements
        ))
        self.assertTrue(database.closed)
        self.assertFalse(database.rolled_back)

    def test_inventory_is_compensated_if_order_persistence_fails(self):
        database = FakeDatabase(fail_on_order_item=True)
        request = order_main.OrderCreateRequest(
            customer_name="Nguyễn An",
            phone="0900000000",
            email="customer@example.com",
            shipping_address="Số 1 đường Nguyễn Huệ",
            items=[{"variant_id": 101, "quantity": 1}],
        )
        inventory_snapshot = {
            "items": [{
                "variant_id": 101,
                "product_id": 5,
                "size": "40",
                "product_name": "Giày thể thao",
                "quantity": 1,
                "unit_price": "1480000.00",
            }],
        }

        with patch.object(order_main, "SessionLocal", return_value=database), patch.object(
            order_main,
            "_adjust_product_inventory",
            side_effect=[inventory_snapshot, {}],
        ) as adjust_inventory:
            with self.assertRaises(HTTPException):
                order_main.create_order(
                    request,
                    SimpleNamespace(headers={"authorization": "Bearer token"}),
                    {"sub": "customer-code"},
                )

        self.assertEqual(adjust_inventory.call_count, 2)
        self.assertEqual(adjust_inventory.call_args_list[0].args[2], "SUBTRACT")
        self.assertEqual(adjust_inventory.call_args_list[1].args[2], "ADD")
        self.assertTrue(database.rolled_back)

    def test_order_status_uses_product_service_inventory_api(self):
        database = FakeOrderStatusDatabase()
        request = SimpleNamespace(headers={"authorization": "Bearer token"})
        update = order_main.OrderStatusUpdate(status="CANCELLED")

        with patch.object(order_main, "SessionLocal", return_value=database), patch.object(
            order_main,
            "_adjust_product_inventory",
            return_value={},
        ) as adjust_inventory:
            result = order_main.update_order_status(update, request, 42)

        self.assertEqual(result["status"], "CANCELLED")
        self.assertEqual(adjust_inventory.call_args.args[1], "order-status:42:1")
        self.assertEqual(adjust_inventory.call_args.args[2], "ADD")
        self.assertEqual(adjust_inventory.call_args.args[3], [
            {"variant_id": 101, "quantity": 2},
        ])
        self.assertFalse(any(
            "product_variants" in query or "FROM products" in query
            for query, _ in database.statements
        ))

    def test_inventory_api_call_forwards_user_and_service_credentials(self):
        response = SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"operation_id": "order-create:unit-test-001"},
        )
        request = SimpleNamespace(
            headers={"authorization": "Bearer customer-token"},
        )

        with patch.dict(os.environ, {"SERVICE_AUTH_TOKEN": "internal-token"}), patch.object(
            order_main.httpx,
            "post",
            return_value=response,
        ) as post:
            result = order_main._adjust_product_inventory(
                request,
                "order-create:unit-test-001",
                "SUBTRACT",
                [{"variant_id": 101, "quantity": 1}],
            )

        self.assertEqual(result["operation_id"], "order-create:unit-test-001")
        self.assertEqual(
            post.call_args.kwargs["headers"],
            {
                "X-Service-Token": "internal-token",
                "Authorization": "Bearer customer-token",
            },
        )

    def test_reports_customer_and_store_delivery(self):
        with patch.dict(os.environ, {
            "SMTP_HOST": "smtp.example.com",
            "SMTP_FROM_EMAIL": "store@example.com",
            "ORDER_NOTIFICATION_EMAIL": "orders@example.com",
        }, clear=True), patch.object(
            notifications,
            "_send_order_email",
        ) as send_email:
            result = notifications.send_order_notifications(self.order)

        self.assertEqual(result, {"customer": "sent", "store": "sent"})
        self.assertEqual(send_email.call_count, 2)

    def test_reports_email_failure_without_reversing_order_result(self):
        with patch.dict(os.environ, {
            "SMTP_HOST": "smtp.example.com",
            "SMTP_FROM_EMAIL": "store@example.com",
        }, clear=True), patch.object(
            notifications,
            "_send_order_email",
            side_effect=OSError("SMTP unavailable"),
        ), self.assertLogs(notifications.logger, level="WARNING"):
            result = notifications.send_order_notifications(self.order)

        self.assertEqual(result, {
            "customer": "failed",
            "store": "not_configured",
        })

    def test_order_requires_authentication(self):
        request = SimpleNamespace(
            method="POST",
            url=SimpleNamespace(path="/orders"),
        )

        with self.assertRaises(HTTPException) as raised:
            security.require_role(request, None)

        self.assertEqual(raised.exception.status_code, 401)

    def test_order_requires_customer_role(self):
        request = SimpleNamespace(
            method="POST",
            url=SimpleNamespace(path="/orders"),
        )
        credentials = SimpleNamespace(credentials="valid-token")
        admin = SimpleNamespace(
            public_code="admin-code",
            role="ADMIN",
        )

        with patch.object(security, "decode_access_token", return_value={
            "sub": "admin-code",
            "role": "ADMIN",
        }), patch(
            "user_service.database.SessionLocal",
            return_value=FakeUserDatabase(admin),
        ):
            with self.assertRaises(HTTPException) as raised:
                security.require_role(request, credentials)

        self.assertEqual(raised.exception.status_code, 403)

    def test_customer_can_create_order(self):
        request = SimpleNamespace(
            method="POST",
            url=SimpleNamespace(path="/orders"),
        )
        credentials = SimpleNamespace(credentials="valid-token")
        customer = SimpleNamespace(
            public_code="customer-code",
            role="CUSTOMER",
        )

        with patch.object(security, "decode_access_token", return_value={
            "sub": "customer-code",
            "role": "CUSTOMER",
        }), patch(
            "user_service.database.SessionLocal",
            return_value=FakeUserDatabase(customer),
        ):
            result = security.require_role(request, credentials)

        self.assertEqual(result["sub"], "customer-code")

    def test_customer_can_view_own_orders(self):
        request = SimpleNamespace(
            method="GET",
            url=SimpleNamespace(path="/orders/mine"),
        )
        credentials = SimpleNamespace(credentials="valid-token")
        customer = SimpleNamespace(
            public_code="customer-code",
            role="CUSTOMER",
            email="customer@example.com",
        )

        with patch.object(security, "decode_access_token", return_value={
            "sub": "customer-code",
            "role": "CUSTOMER",
        }), patch(
            "user_service.database.SessionLocal",
            return_value=FakeUserDatabase(customer),
        ):
            result = security.require_role(request, credentials)

        self.assertEqual(result, {
            "sub": "customer-code",
            "role": "CUSTOMER",
            "email": "customer@example.com",
        })

    def test_admin_cannot_use_customer_order_history(self):
        request = SimpleNamespace(
            method="GET",
            url=SimpleNamespace(path="/orders/mine"),
        )
        credentials = SimpleNamespace(credentials="valid-token")
        admin = SimpleNamespace(
            public_code="admin-code",
            role="ADMIN",
            email="admin@example.com",
        )

        with patch.object(security, "decode_access_token", return_value={
            "sub": "admin-code",
            "role": "ADMIN",
        }), patch(
            "user_service.database.SessionLocal",
            return_value=FakeUserDatabase(admin),
        ):
            with self.assertRaises(HTTPException) as raised:
                security.require_role(request, credentials)

        self.assertEqual(raised.exception.status_code, 403)

    def test_customer_order_history_query_is_scoped_to_account(self):
        database = FakeEmptyOrderListDatabase()
        claims = {
            "sub": "customer-code",
            "email": "customer@example.com",
        }

        with patch.object(order_main, "SessionLocal", return_value=database):
            result = order_main.get_customer_orders(claims)

        self.assertEqual(result, [])
        self.assertIn("customer_code = :customer_code", database.statements[0][0])
        self.assertIn("LOWER(email) = LOWER(:customer_email)", database.statements[0][0])
        self.assertEqual(database.statements[0][1], {
            "customer_code": "customer-code",
            "customer_email": "customer@example.com",
        })
        self.assertIn("user_email_aliases", database.statements[0][0])
        self.assertIn("LOWER(email_alias.email) = LOWER(orders.email)", database.statements[0][0])
        self.assertTrue(database.closed)

    def test_customer_order_history_includes_status_and_items(self):
        database = FakeCustomerOrderDatabase()
        claims = {
            "sub": "customer-code",
            "email": "customer@example.com",
        }

        with patch.object(order_main, "SessionLocal", return_value=database):
            result = order_main.get_customer_orders(claims)

        self.assertEqual(result[0]["status"], "SHIPPING")
        self.assertEqual(result[0]["status_history"][0]["new_status"], "SHIPPING")
        self.assertEqual(result[0]["items"][0]["product_name"], "Giày thể thao")
        self.assertTrue(database.closed)

    def test_gateway_forwards_customer_order_history_route(self):
        route = next(
            route for route in integration_main.app.routes
            if getattr(route, "path", None) == "/orders/mine"
        )
        self.assertIn("GET", route.methods)

        with patch.object(
            integration_main,
            "forward_order_request",
            return_value=[],
        ) as forward:
            result = integration_main.get_customer_orders()

        self.assertEqual(result, [])
        forward.assert_called_once_with("GET", "/orders/mine")

    def test_gateway_forwards_password_reset_otp_verification(self):
        request_data = integration_main.PasswordResetVerify(
            email="customer@example.com",
            code="123456",
        )
        response = {"message": "Ma OTP hop le"}

        with patch.object(
            integration_main,
            "forward_user_request",
            return_value=response,
        ) as forward:
            result = integration_main.verify_password_reset(request_data)

        self.assertEqual(result, response)
        forward.assert_called_once_with(
            "POST",
            "/auth/password-reset/verify",
            json={
                "email": "customer@example.com",
                "code": "123456",
            },
        )

    def test_password_reset_endpoints_are_public(self):
        for path in (
            "/auth/password-reset/request",
            "/auth/password-reset/verify",
            "/auth/password-reset/confirm",
        ):
            request = SimpleNamespace(
                method="POST",
                url=SimpleNamespace(path=path),
            )
            self.assertIsNone(security.require_role(request, None))

    def test_password_reset_otp_verification_does_not_change_password(self):
        purpose = user_main.PASSWORD_RESET_PURPOSE
        user = SimpleNamespace(id=7, password_hash="existing-hash")
        database = FakePasswordResetDatabase(
            user,
            otp_row={
                "id": 5,
                "target_email": "customer@example.com",
                "code_hash": user_main._otp_digest(
                    7,
                    purpose,
                    "customer@example.com",
                    "123456",
                ),
            },
        )

        result = user_main.verify_password_reset(
            user_main.schemas.PasswordResetVerify(
                email="customer@example.com",
                code="123456",
            ),
            cast(Session, database),
        )

        self.assertEqual(result, {"message": "Ma OTP hop le"})
        self.assertEqual(user.password_hash, "existing-hash")
        self.assertEqual(database.rollbacks, 1)

    def test_customer_can_update_own_profile(self):
        customer = SimpleNamespace(
            id=3,
            public_code="customer-code",
            role="CUSTOMER",
            full_name="Old Name",
            username="customer",
            phone=None,
            address=None,
        )
        database = FakeProfileDatabase(customer)
        request_data = user_main.schemas.UserProfileUpdate(
            full_name="New Name",
            phone="0900000000",
            address="New address",
        )

        with patch.object(security, "decode_access_token", return_value={
            "sub": "customer-code",
            "role": "CUSTOMER",
        }), patch(
            "user_service.database.SessionLocal",
            return_value=FakeUserDatabase(customer),
        ):
            claims = security.require_role(
                SimpleNamespace(
                    method="PUT",
                    url=SimpleNamespace(path="/auth/me"),
                ),
                SimpleNamespace(credentials="valid-token"),
            )

        updated = user_main.update_current_customer(
            request_data,
            claims,
            database,
        )
        self.assertEqual(updated.full_name, "New Name")
        self.assertEqual(updated.phone, "0900000000")
        self.assertEqual(updated.address, "New address")
        self.assertTrue(database.committed)

    def test_previous_email_is_saved_as_normalized_alias(self):
        database = FakeEmailAliasDatabase()

        user_main._store_previous_email_alias(
            database,
            7,
            " Old.Email@Example.com ",
        )

        insert = next(
            parameters
            for statement, parameters in database.statements
            if "INSERT INTO user_email_aliases" in statement
        )
        self.assertEqual(insert, {
            "user_id": 7,
            "email": "old.email@example.com",
        })

    def test_email_alias_cannot_be_claimed_by_another_user(self):
        database = FakeEmailAliasDatabase(alias={"user_id": 7})

        with self.assertRaises(HTTPException) as raised:
            user_main.check_unique(
                database,
                "email",
                "old.email@example.com",
                exclude_user_id=8,
            )

        self.assertEqual(raised.exception.status_code, 409)

    def test_otp_is_stored_as_hash_and_sent_to_email(self):
        database = FakeOTPDatabase()
        with patch.object(user_main.secrets, "randbelow", return_value=42), patch.object(
            user_main,
            "send_account_otp",
        ) as send_otp:
            user_main._issue_account_otp(
                database,
                7,
                user_main.PASSWORD_RESET_PURPOSE,
                "customer@example.com",
            )

        insert = next(
            parameters
            for statement, parameters in database.statements
            if "INSERT INTO account_otps" in statement
        )
        self.assertNotEqual(insert["code_hash"], "000042")
        self.assertEqual(
            insert["code_hash"],
            user_main._otp_digest(
                7,
                user_main.PASSWORD_RESET_PURPOSE,
                "customer@example.com",
                "000042",
            ),
        )
        send_otp.assert_called_once_with(
            "customer@example.com",
            "000042",
            user_main.PASSWORD_RESET_PURPOSE,
        )
        self.assertEqual(database.commits, 1)

    def test_invalid_otp_is_counted_and_rejected(self):
        purpose = user_main.PASSWORD_RESET_PURPOSE
        database = FakeOTPDatabase(otp_row={
            "id": 5,
            "target_email": "customer@example.com",
            "code_hash": user_main._otp_digest(
                7,
                purpose,
                "customer@example.com",
                "123456",
            ),
        })

        with self.assertRaises(HTTPException) as raised:
            user_main._verify_account_otp(database, 7, purpose, "000000")

        self.assertEqual(raised.exception.status_code, 400)
        self.assertIn("attempts = attempts + 1", database.statements[-1][0])
        self.assertEqual(database.commits, 1)

    def test_inventory_adjustment_is_idempotent_in_product_service(self):
        database = FakeInventoryDatabase()
        request = product_schemas.InventoryAdjustmentRequest(
            operation_id="order-create:unit-test-001",
            direction="SUBTRACT",
            items=[{"variant_id": 101, "quantity": 2}],
        )

        first_result = product_main.adjust_inventory(request, database)
        update_count = sum(
            "UPDATE product_variants" in statement
            for statement, _ in database.statements
        )
        replay_result = product_main.adjust_inventory(request, database)

        self.assertEqual(first_result, replay_result)
        self.assertEqual(update_count, 1)
        self.assertEqual(
            sum("UPDATE product_variants" in statement for statement, _ in database.statements),
            1,
        )
        self.assertEqual(database.commits, 1)

    def test_internal_inventory_adjustment_requires_service_token(self):
        with patch.dict(os.environ, {"SERVICE_AUTH_TOKEN": "internal-secret"}):
            product_main.require_internal_service("internal-secret")
            with self.assertRaises(HTTPException) as raised:
                product_main.require_internal_service("wrong-token")

        self.assertEqual(raised.exception.status_code, 401)

    def test_internal_inventory_route_bypasses_user_role_check(self):
        request = SimpleNamespace(
            method="POST",
            url=SimpleNamespace(path="/internal/inventory/adjust"),
            headers={"X-Service-Token": "internal-secret"},
        )

        with patch.dict(os.environ, {"SERVICE_AUTH_TOKEN": "internal-secret"}):
            result = security.require_role(request, None)

        self.assertIsNone(result)

        request.headers["X-Service-Token"] = "wrong-token"
        with patch.dict(os.environ, {"SERVICE_AUTH_TOKEN": "internal-secret"}):
            with self.assertRaises(HTTPException) as raised:
                security.require_role(request, None)

        self.assertEqual(raised.exception.status_code, 401)

    def test_send_order_notifications_handles_partial_failure_concurrently(self):
        def fake_send(order, recipient, recipient_type):
            if recipient_type == "store":
                raise OSError("Store mailbox unreachable")

        with patch.dict(os.environ, {
            "SMTP_HOST": "smtp.example.com",
            "SMTP_FROM_EMAIL": "store@example.com",
            "ORDER_NOTIFICATION_EMAIL": "orders@example.com",
        }, clear=True), patch.object(
            notifications,
            "_send_order_email",
            side_effect=fake_send,
        ), self.assertLogs(notifications.logger, level="ERROR"):
            result = notifications.send_order_notifications(self.order)

        self.assertEqual(result, {"customer": "sent", "store": "failed"})

    def test_gateway_forward_request_uses_extended_timeout(self):
        response = SimpleNamespace(
            status_code=201,
            raise_for_status=lambda: None,
            json=lambda: {"order_id": 42},
        )
        with patch.object(
            integration_main.httpx,
            "request",
            return_value=response,
        ) as mock_request:
            result = integration_main.forward_order_request("POST", "/orders", json={})

        self.assertEqual(result, {"order_id": 42})
        self.assertGreaterEqual(mock_request.call_args.kwargs["timeout"], 30.0)

    def test_password_restrictions_reject_weak_passwords_and_accept_strong_ones(self):
        weak_passwords = [
            "Short1!",       # < 8 chars
            "lowercase1!",   # no uppercase
            "UPPERCASE1!",   # no lowercase
            "NoDigits!!",    # no digit
            "NoSpecial123",  # no special char
            "With Space1!",  # whitespace
        ]
        for bad_password in weak_passwords:
            with self.subTest(password=bad_password):
                with self.assertRaises(ValidationError):
                    user_schemas.UserRegister(
                        full_name="Test User",
                        username="testuser",
                        password=bad_password,
                        email="test@example.com",
                    )
                with self.assertRaises(ValidationError):
                    user_schemas.UserCreate(
                        full_name="Test User",
                        username="testuser",
                        password=bad_password,
                        email="test@example.com",
                    )
                with self.assertRaises(ValidationError):
                    user_schemas.UserUpdate(password=bad_password)
                with self.assertRaises(ValidationError):
                    user_schemas.PasswordResetConfirm(
                        email="test@example.com",
                        code="123456",
                        new_password=bad_password,
                    )

        strong_password = "StrongPass1!"
        registered = user_schemas.UserRegister(
            full_name="Test User",
            username="testuser",
            password=strong_password,
            email="test@example.com",
        )
        created = user_schemas.UserCreate(
            full_name="Test User",
            username="testuser",
            password=strong_password,
            email="test@example.com",
        )
        updated_empty = user_schemas.UserUpdate(full_name="Updated Name")
        updated_password = user_schemas.UserUpdate(password=strong_password)
        reset = user_schemas.PasswordResetConfirm(
            email="test@example.com",
            code="123456",
            new_password=strong_password,
        )
        legacy_login = user_schemas.LoginRequest(username="admin", password="12345678")

        self.assertEqual(registered.password, strong_password)
        self.assertEqual(created.password, strong_password)
        self.assertIsNone(updated_empty.password)
        self.assertEqual(updated_password.password, strong_password)
        self.assertEqual(reset.new_password, strong_password)
        self.assertEqual(legacy_login.password, "12345678")


if __name__ == "__main__":
    unittest.main()
