
import logging
import os
import uuid
from decimal import Decimal
from enum import Enum
from typing import Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field, EmailStr
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from order_service.database import SessionLocal
from order_service.notifications import send_order_notifications
from user_service.security import require_role


logger = logging.getLogger(__name__)
PRODUCT_SERVICE_URL = os.getenv("PRODUCT_SERVICE_URL", "http://127.0.0.1:8001")


app = FastAPI(
    title="ShoeStore Order Service",
    description="Order management with size-based inventory",
    version="2.0.0",
    dependencies=[Depends(require_role)],
)


@app.on_event("startup")
def ensure_order_columns():
    db = SessionLocal()
    try:
        migrations = {
            "payment_method": (
                "ALTER TABLE orders "
                "ADD COLUMN payment_method VARCHAR(20) NOT NULL DEFAULT 'COD'"
            ),
            "payment_status": (
                "ALTER TABLE orders "
                "ADD COLUMN payment_status VARCHAR(20) NOT NULL DEFAULT 'UNPAID'"
            ),
            "customer_code": (
                "ALTER TABLE orders "
                "ADD COLUMN customer_code VARCHAR(40) NULL"
            ),
        }
        for column_name, alter_statement in migrations.items():
            exists = db.execute(
                text("SHOW COLUMNS FROM orders LIKE :column_name"),
                {"column_name": column_name},
            ).first()
            if exists is None:
                db.execute(text(alter_statement))
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise
    finally:
        db.close()


def _adjust_product_inventory(
    request: Request,
    operation_id: str,
    direction: str,
    items: list[dict],
):
    service_token = os.getenv("SERVICE_AUTH_TOKEN", "")
    if not service_token:
        raise HTTPException(
            status_code=503,
            detail="Internal service authentication is not configured",
        )

    headers = {"X-Service-Token": service_token}
    authorization = request.headers.get("authorization")
    if authorization:
        headers["Authorization"] = authorization

    request_error = None
    for attempt in range(2):
        try:
            response = httpx.post(
                f"{PRODUCT_SERVICE_URL}/internal/inventory/adjust",
                json={
                    "operation_id": operation_id,
                    "direction": direction,
                    "items": items,
                },
                headers=headers,
                timeout=10.0,
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            try:
                detail = exc.response.json().get(
                    "detail",
                    "Product Service returned an error",
                )
            except ValueError:
                detail = "Product Service returned an error"
            raise HTTPException(
                status_code=exc.response.status_code,
                detail=detail,
            ) from exc
        except httpx.RequestError as exc:
            request_error = exc
            if attempt == 1:
                break
        except ValueError as exc:
            request_error = exc
            if attempt == 1:
                break

    raise HTTPException(
        status_code=503,
        detail=(
            "Khong the ket noi den Product Service; "
            f"ma doi soat: {operation_id}"
        ),
    ) from request_error


class OrderStatus(str, Enum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    PROCESSING = "PROCESSING"
    SHIPPING = "SHIPPING"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class OrderItemRequest(BaseModel):
    variant_id: int = Field(gt=0)
    quantity: int = Field(gt=0)


class OrderCreateRequest(BaseModel):
    customer_name: str = Field(min_length=1, max_length=200)
    phone: str = Field(min_length=9, max_length=30)
    email: EmailStr
    shipping_address: str = Field(min_length=5, max_length=500)
    items: list[OrderItemRequest] = Field(min_length=1)
    payment_method: Literal["COD", "MOMO"] = "COD"
    momo_paid: bool = False


class OrderStatusUpdate(BaseModel):
    status: OrderStatus


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "order_service"
    }


@app.post("/orders", status_code=201)
def create_order(
    order: OrderCreateRequest,
    request: Request,
    claims: dict = Depends(require_role),
):
    db = SessionLocal()
    inventory_operation_id = f"order-create:{uuid.uuid4()}"
    inventory_items = []
    inventory_applied = False
    order_committed = False

    try:
        customer_name = order.customer_name.strip()
        phone = order.phone.strip()
        email = str(order.email).strip()
        shipping_address = order.shipping_address.strip()
        payment_method = order.payment_method
        payment_status = (
            "PAID" if payment_method == "MOMO" and order.momo_paid
            else "PENDING" if payment_method == "MOMO"
            else "UNPAID"
        )

        if not customer_name or not phone or not shipping_address:
            raise HTTPException(
                status_code=422,
                detail="Thong tin khach hang khong duoc de trong"
            )

        # Gộp các dòng đặt trùng cùng một size.
        quantities = {}
        for item in order.items:
            quantities[item.variant_id] = (
                quantities.get(item.variant_id, 0) + item.quantity
            )

        inventory_items = [
            {"variant_id": variant_id, "quantity": quantities[variant_id]}
            for variant_id in sorted(quantities)
        ]
        inventory = _adjust_product_inventory(
            request,
            inventory_operation_id,
            "SUBTRACT",
            inventory_items,
        )
        inventory_applied = True
        variants = {
            item["variant_id"]: item for item in inventory["items"]
        }

        total_amount = Decimal("0.00")
        for variant_id, variant in variants.items():
            total_amount += Decimal(str(variant["unit_price"])) * quantities[
                variant_id
            ]

        result = db.execute(
            text("""
                INSERT INTO orders (
                    customer_code,
                    customer_name,
                    phone,
                    email,
                    shipping_address,
                    total_amount,
                    status,
                    payment_method,
                    payment_status
                )
                VALUES (
                    :customer_code,
                    :customer_name,
                    :phone,
                    :email,
                    :shipping_address,
                    :total_amount,
                    'PENDING',
                    :payment_method,
                    :payment_status
                )
            """),
            {
                "customer_code": claims["sub"],
                "customer_name": customer_name,
                "phone": phone,
                "email": email,
                "shipping_address": shipping_address,
                "total_amount": total_amount,
                "payment_method": payment_method,
                "payment_status": payment_status
            }
        )

        order_id = result.lastrowid
        db.execute(
            text("""
                INSERT INTO order_status_history (
                    order_id,
                    previous_status,
                    new_status
                )
                VALUES (:order_id, NULL, 'PENDING')
            """),
            {"order_id": order_id}
        )
        order_items = []

        for variant_id in sorted(variants):
            variant = variants[variant_id]
            quantity = quantities[variant_id]
            unit_price = Decimal(str(variant["unit_price"]))
            subtotal = unit_price * quantity

            db.execute(
                text("""
                    INSERT INTO order_items (
                        order_id,
                        product_id,
                        variant_id,
                        size,
                        product_name,
                        quantity,
                        unit_price,
                        subtotal
                    )
                    VALUES (
                        :order_id,
                        :product_id,
                        :variant_id,
                        :size,
                        :product_name,
                        :quantity,
                        :unit_price,
                        :subtotal
                    )
                """),
                {
                    "order_id": order_id,
                    "product_id": variant["product_id"],
                    "variant_id": variant_id,
                    "size": variant["size"],
                    "product_name": variant["product_name"],
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "subtotal": subtotal
                }
            )

            order_items.append({
                "product_id": variant["product_id"],
                "variant_id": variant_id,
                "product_name": variant["product_name"],
                "size": variant["size"],
                "quantity": quantity,
                "unit_price": str(unit_price),
                "subtotal": str(subtotal)
            })

        db.commit()
        order_committed = True

        result = {
            "order_id": order_id,
            "customer_name": customer_name,
            "phone": phone,
            "email": email,
            "shipping_address": shipping_address,
            "total_amount": str(total_amount),
            "status": OrderStatus.PENDING.value,
            "payment_method": payment_method,
            "payment_status": payment_status,
            "items": order_items,
        }
        email_notifications = send_order_notifications(result)

        return {
            "message": "Dat hang thanh cong",
            **result,
            "email_notifications": email_notifications,
        }

    except HTTPException:
        db.rollback()
        if inventory_applied and not order_committed:
            try:
                _adjust_product_inventory(
                    request,
                    f"{inventory_operation_id}:rollback",
                    "ADD",
                    inventory_items,
                )
            except HTTPException as compensation_error:
                logger.exception(
                    "Inventory compensation failed (operation_id=%s)",
                    inventory_operation_id,
                )
                raise HTTPException(
                    status_code=503,
                    detail=(
                        "Don hang chua duoc tao va viec hoan ton kho dang loi. "
                        f"Ma doi soat: {inventory_operation_id}"
                    ),
                ) from compensation_error
        raise

    except SQLAlchemyError as exc:
        db.rollback()
        if inventory_applied and not order_committed:
            try:
                _adjust_product_inventory(
                    request,
                    f"{inventory_operation_id}:rollback",
                    "ADD",
                    inventory_items,
                )
            except HTTPException as compensation_error:
                logger.exception(
                    "Inventory compensation failed (operation_id=%s)",
                    inventory_operation_id,
                )
                raise HTTPException(
                    status_code=503,
                    detail=(
                        "Don hang chua duoc tao va viec hoan ton kho dang loi. "
                        f"Ma doi soat: {inventory_operation_id}"
                    ),
                ) from compensation_error
        raise HTTPException(
            status_code=500,
            detail="Loi database khi tao don hang; giao dich da rollback"
        ) from exc

    finally:
        db.close()


@app.get("/orders")
def get_orders(
    status: OrderStatus | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500)
):
    db = SessionLocal()

    try:
        query = """
            SELECT
                id,
                customer_name,
                phone,
                email,
                shipping_address,
                total_amount,
                status,
                payment_method,
                payment_status,
                created_at,
                updated_at
            FROM orders
        """
        parameters = {"limit": limit, "skip": skip}

        if status is not None:
            query += " WHERE status = :status"
            parameters["status"] = status.value

        query += " ORDER BY created_at DESC, id DESC LIMIT :limit OFFSET :skip"

        orders = db.execute(text(query), parameters).mappings().all()
        return [dict(order) for order in orders]

    except SQLAlchemyError:
        raise HTTPException(
            status_code=500,
            detail="Loi database khi lay danh sach don hang"
        )

    finally:
        db.close()


@app.get("/orders/mine")
def get_customer_orders(claims: dict = Depends(require_role)):
    db = SessionLocal()
    owner_filter = """
        (
            customer_code = :customer_code
            OR (
                customer_code IS NULL
                AND (
                    LOWER(email) = LOWER(:customer_email)
                    OR EXISTS (
                        SELECT 1
                        FROM user_email_aliases AS email_alias
                        WHERE email_alias.user_id = (
                            SELECT id
                            FROM users
                            WHERE public_code = :customer_code
                        )
                          AND LOWER(email_alias.email) = LOWER(orders.email)
                    )
                )
            )
        )
    """
    aliased_owner_filter = """
        (
            customer_order.customer_code = :customer_code
            OR (
                customer_order.customer_code IS NULL
                AND (
                    LOWER(customer_order.email) = LOWER(:customer_email)
                    OR EXISTS (
                        SELECT 1
                        FROM user_email_aliases AS email_alias
                        WHERE email_alias.user_id = (
                            SELECT id
                            FROM users
                            WHERE public_code = :customer_code
                        )
                          AND LOWER(email_alias.email) = LOWER(customer_order.email)
                    )
                )
            )
        )
    """

    try:
        orders = db.execute(
            text(f"""
                SELECT
                    id,
                    total_amount,
                    status,
                    payment_method,
                    payment_status,
                    created_at,
                    updated_at
                FROM orders
                WHERE {owner_filter}
                ORDER BY created_at DESC, id DESC
            """),
            {
                "customer_code": claims["sub"],
                "customer_email": claims["email"],
            }
        ).mappings().all()
        customer_orders = {order["id"]: dict(order) for order in orders}
        if not customer_orders:
            return []

        order_ids = list(customer_orders)
        order_id_parameters = {
            f"order_id_{index}": order_id
            for index, order_id in enumerate(order_ids)
        }
        order_id_placeholders = ", ".join(
            f":{name}" for name in order_id_parameters
        )
        query_parameters = {
            **order_id_parameters,
            "customer_code": claims["sub"],
            "customer_email": claims["email"],
        }
        history = db.execute(
            text(f"""
                SELECT
                    history.order_id,
                    history.previous_status,
                    history.new_status,
                    history.changed_at
                FROM order_status_history AS history
                JOIN orders AS customer_order
                    ON customer_order.id = history.order_id
                WHERE history.order_id IN ({order_id_placeholders})
                  AND {aliased_owner_filter}
                ORDER BY history.order_id, history.id
            """),
            query_parameters
        ).mappings().all()
        for entry in history:
            customer_orders[entry["order_id"]].setdefault(
                "status_history", []
            ).append({
                "previous_status": entry["previous_status"],
                "new_status": entry["new_status"],
                "changed_at": entry["changed_at"],
            })

        items = db.execute(
            text(f"""
                SELECT
                    items.order_id,
                    items.product_name,
                    items.size,
                    items.quantity,
                    items.unit_price,
                    items.subtotal
                FROM order_items AS items
                JOIN orders AS customer_order
                    ON customer_order.id = items.order_id
                WHERE items.order_id IN ({order_id_placeholders})
                  AND {aliased_owner_filter}
                ORDER BY items.order_id, items.id
            """),
            query_parameters
        ).mappings().all()
        for item in items:
            customer_orders[item["order_id"]].setdefault("items", []).append({
                "product_name": item["product_name"],
                "size": item["size"],
                "quantity": item["quantity"],
                "unit_price": item["unit_price"],
                "subtotal": item["subtotal"],
            })

        return list(customer_orders.values())

    except SQLAlchemyError:
        raise HTTPException(
            status_code=500,
            detail="Loi database khi lay lich su don hang"
        )

    finally:
        db.close()


@app.get("/orders/{order_id}")
def get_order(order_id: int = Path(gt=0)):
    db = SessionLocal()

    try:
        order = db.execute(
            text("""
                SELECT
                    id,
                    customer_name,
                    phone,
                    email,
                    shipping_address,
                    total_amount,
                    status,
                    payment_method,
                    payment_status,
                    created_at,
                    updated_at
                FROM orders
                WHERE id = :order_id
            """),
            {"order_id": order_id}
        ).mappings().first()

        if order is None:
            raise HTTPException(status_code=404, detail="Khong tim thay don hang")

        items = db.execute(
            text("""
                SELECT
                    product_id,
                    variant_id,
                    product_name,
                    size,
                    quantity,
                    unit_price,
                    subtotal
                FROM order_items
                WHERE order_id = :order_id
                ORDER BY id
            """),
            {"order_id": order_id}
        ).mappings().all()
        history = db.execute(
            text("""
                SELECT previous_status, new_status, changed_at
                FROM order_status_history
                WHERE order_id = :order_id
                ORDER BY id
            """),
            {"order_id": order_id}
        ).mappings().all()

        return {
            **dict(order),
            "items": [dict(item) for item in items],
            "status_history": [dict(entry) for entry in history]
        }

    except HTTPException:
        raise

    except SQLAlchemyError:
        raise HTTPException(
            status_code=500,
            detail="Loi database khi lay chi tiet don hang"
        )

    finally:
        db.close()


@app.delete("/orders/{order_id}")
def delete_order(order_id: int = Path(gt=0)):
    db = SessionLocal()

    try:
        order = db.execute(
            text("""
                SELECT status
                FROM orders
                WHERE id = :order_id
                FOR UPDATE
            """),
            {"order_id": order_id}
        ).mappings().first()

        if order is None:
            raise HTTPException(status_code=404, detail="Khong tim thay don hang")

        if order["status"] != OrderStatus.CANCELLED.value:
            raise HTTPException(
                status_code=409,
                detail="Chi co the xoa don hang da huy"
            )

        db.execute(
            text("DELETE FROM orders WHERE id = :order_id"),
            {"order_id": order_id}
        )
        db.commit()
        return {"message": "Da xoa don hang"}

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Loi database khi xoa don hang"
        )

    finally:
        db.close()


@app.patch("/orders/{order_id}/status")
def update_order_status(
    update: OrderStatusUpdate,
    request: Request,
    order_id: int = Path(gt=0),
):
    db = SessionLocal()
    inventory_operation_id = None

    try:
        order = db.execute(
            text("""
                SELECT status
                FROM orders
                WHERE id = :order_id
                FOR UPDATE
            """),
            {"order_id": order_id}
        ).mappings().first()

        if order is None:
            raise HTTPException(status_code=404, detail="Khong tim thay don hang")

        current_status = OrderStatus(order["status"])
        new_status = update.status

        if new_status == current_status:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Don hang dang o trang thai nay",
                    "current_status": current_status.value,
                }
            )

        if current_status == OrderStatus.CANCELLED or new_status == OrderStatus.CANCELLED:
            items = db.execute(
                text("""
                    SELECT variant_id, SUM(quantity) AS quantity
                    FROM order_items
                    WHERE order_id = :order_id
                    GROUP BY variant_id
                    ORDER BY variant_id
                """),
                {"order_id": order_id}
            ).mappings().all()

            history_count = db.execute(
                text("""
                    SELECT COUNT(*) AS change_count
                    FROM order_status_history
                    WHERE order_id = :order_id
                """),
                {"order_id": order_id},
            ).mappings().first()["change_count"]
            inventory_operation_id = (
                f"order-status:{order_id}:{history_count}"
            )
            if items:
                _adjust_product_inventory(
                    request,
                    inventory_operation_id,
                    (
                        "SUBTRACT"
                        if current_status == OrderStatus.CANCELLED
                        else "ADD"
                    ),
                    [
                        {
                            "variant_id": item["variant_id"],
                            "quantity": item["quantity"],
                        }
                        for item in items
                    ],
                )

        db.execute(
            text("""
                UPDATE orders
                SET status = :status,
                    payment_status = CASE
                        WHEN :status = 'DELIVERED'
                            AND payment_method = 'COD' THEN 'PAID'
                        WHEN :status = 'CANCELLED'
                            AND payment_method = 'MOMO' THEN 'FAILED'
                        ELSE payment_status
                    END
                WHERE id = :order_id
            """),
            {"status": new_status.value, "order_id": order_id}
        )
        db.execute(
            text("""
                INSERT INTO order_status_history (
                    order_id,
                    previous_status,
                    new_status
                )
                VALUES (:order_id, :previous_status, :new_status)
            """),
            {
                "order_id": order_id,
                "previous_status": current_status.value,
                "new_status": new_status.value
            }
        )
        db.commit()

        return {
            "order_id": order_id,
            "previous_status": current_status.value,
            "status": new_status.value
        }

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503 if inventory_operation_id else 500,
            detail=(
                "Trang thai don chua duoc luu; hay thu lai cung thao tac "
                f"(ma doi soat: {inventory_operation_id})"
                if inventory_operation_id
                else "Loi database khi cap nhat trang thai don hang"
            ),
        ) from exc

    finally:
        db.close()
