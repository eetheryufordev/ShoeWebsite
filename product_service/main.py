
import hmac
import os

from fastapi import FastAPI, Depends, HTTPException, status
from fastapi import Header
from sqlalchemy import func, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from product_service.database import engine, get_db
from product_service import models, schemas
from user_service.security import require_role

app = FastAPI(
    title="ShoeStore Product Service",
    description="API quan ly san pham giay",
    version="1.0.0",
    dependencies=[Depends(require_role)],
)


def require_internal_service(
    service_token: str | None = Header(default=None, alias="X-Service-Token"),
):
    expected_token = os.getenv("SERVICE_AUTH_TOKEN", "")
    if not expected_token:
        raise HTTPException(
            status_code=503,
            detail="Internal service authentication is not configured",
        )
    if not service_token or not hmac.compare_digest(service_token, expected_token):
        raise HTTPException(status_code=401, detail="Invalid service credentials")


@app.on_event("startup")
def initialize_inventory_adjustments():
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS inventory_adjustments (
                operation_id VARCHAR(100) PRIMARY KEY,
                direction VARCHAR(10) NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT chk_inventory_adjustment_direction
                    CHECK (direction IN ('ADD', 'SUBTRACT'))
            )
        """))
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS inventory_adjustment_items (
                operation_id VARCHAR(100) NOT NULL,
                variant_id INT NOT NULL,
                product_id INT NOT NULL,
                size VARCHAR(20) NOT NULL,
                product_name VARCHAR(200) NOT NULL,
                quantity INT NOT NULL,
                unit_price DECIMAL(12, 2) NOT NULL,
                PRIMARY KEY (operation_id, variant_id),
                CONSTRAINT fk_inventory_adjustment_items_operation
                    FOREIGN KEY (operation_id)
                    REFERENCES inventory_adjustments(operation_id)
                    ON DELETE CASCADE
                    ON UPDATE CASCADE,
                CONSTRAINT chk_inventory_adjustment_quantity
                    CHECK (quantity > 0)
            )
        """))
        connection.execute(text("""
            UPDATE products
            SET stock = (
                    SELECT COALESCE(SUM(product_variant.stock), 0)
                    FROM product_variants AS product_variant
                    WHERE product_variant.product_id = products.id
            )
            WHERE EXISTS (
                    SELECT 1
                    FROM product_variants AS product_variant
                    WHERE product_variant.product_id = products.id
            )
        """))


@app.get("/")
def home():
    return {"message": "Product Service dang hoat dong"}


@app.get("/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database connection failed")


def get_product_or_404(db: Session, product_id: int):
    product = db.query(models.Product).filter(
        models.Product.id == product_id
    ).first()

    if product is None:
        raise HTTPException(
            status_code=404,
            detail="Khong tim thay san pham",
        )

    return product


def get_variant_or_404(db: Session, product_id: int, variant_id: int):
    variant = (
        db.query(models.ProductVariant)
        .filter(
            models.ProductVariant.id == variant_id,
            models.ProductVariant.product_id == product_id,
        )
        .first()
    )

    if variant is None:
        raise HTTPException(
            status_code=404,
            detail="Khong tim thay size giay",
        )

    return variant


def sync_product_stock(db: Session, product_id: int):
    product = get_product_or_404(db, product_id)
    total_stock = (
        db.query(func.coalesce(func.sum(models.ProductVariant.stock), 0))
        .filter(models.ProductVariant.product_id == product_id)
        .scalar()
        or 0
    )
    product.stock = int(total_stock)
    db.add(product)


def _inventory_adjustment_response(db: Session, operation_id: str, direction: str):
    items = db.execute(
        text("""
            SELECT variant_id, product_id, size, product_name, quantity, unit_price
            FROM inventory_adjustment_items
            WHERE operation_id = :operation_id
            ORDER BY variant_id
        """),
        {"operation_id": operation_id},
    ).mappings().all()
    return {
        "operation_id": operation_id,
        "direction": direction,
        "items": [
            {
                **dict(item),
                "unit_price": str(item["unit_price"]),
            }
            for item in items
        ],
    }


@app.post(
    "/internal/inventory/adjust",
    dependencies=[Depends(require_internal_service)],
)
def adjust_inventory(
    adjustment: schemas.InventoryAdjustmentRequest,
    db: Session = Depends(get_db),
):
    quantities = {}
    for item in adjustment.items:
        quantities[item.variant_id] = (
            quantities.get(item.variant_id, 0) + item.quantity
        )

    try:
        existing = db.execute(
            text("""
                SELECT direction
                FROM inventory_adjustments
                WHERE operation_id = :operation_id
                FOR UPDATE
            """),
            {"operation_id": adjustment.operation_id},
        ).mappings().first()
        if existing is not None:
            if existing["direction"] != adjustment.direction:
                raise HTTPException(
                    status_code=409,
                    detail="Operation ID already used for a different adjustment",
                )
            previous_items = db.execute(
                text("""
                    SELECT variant_id, quantity
                    FROM inventory_adjustment_items
                    WHERE operation_id = :operation_id
                """),
                {"operation_id": adjustment.operation_id},
            ).mappings().all()
            previous_quantities = {
                item["variant_id"]: item["quantity"] for item in previous_items
            }
            if previous_quantities != quantities:
                raise HTTPException(
                    status_code=409,
                    detail="Operation ID already used with different items",
                )
            return _inventory_adjustment_response(
                db,
                adjustment.operation_id,
                existing["direction"],
            )

        variants = {}
        for variant_id in sorted(quantities):
            variant = db.execute(
                text("""
                    SELECT
                        variant.id AS variant_id,
                        variant.product_id,
                        variant.size,
                        variant.stock,
                        product.name AS product_name,
                        product.price
                    FROM product_variants AS variant
                    JOIN products AS product ON product.id = variant.product_id
                    WHERE variant.id = :variant_id
                    FOR UPDATE
                """),
                {"variant_id": variant_id},
            ).mappings().first()
            if variant is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Khong tim thay size giay ID {variant_id}",
                )
            if (
                adjustment.direction == "SUBTRACT"
                and variant["stock"] < quantities[variant_id]
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Khong du ton kho: {variant['product_name']} "
                        f"size {variant['size']}. Con lai: {variant['stock']}"
                    ),
                )
            variants[variant_id] = variant

        db.execute(
            text("""
                INSERT INTO inventory_adjustments (operation_id, direction)
                VALUES (:operation_id, :direction)
            """),
            {
                "operation_id": adjustment.operation_id,
                "direction": adjustment.direction,
            },
        )

        for variant_id in sorted(quantities):
            variant = variants[variant_id]
            quantity = quantities[variant_id]
            stock_update = (
                "stock = stock - :quantity WHERE id = :variant_id "
                "AND stock >= :quantity"
                if adjustment.direction == "SUBTRACT"
                else "stock = stock + :quantity WHERE id = :variant_id"
            )
            update_result = db.execute(
                text(f"UPDATE product_variants SET {stock_update}"),
                {"quantity": quantity, "variant_id": variant_id},
            )
            if update_result.rowcount != 1:
                raise HTTPException(
                    status_code=409,
                    detail="Ton kho size giay da thay doi, vui long thu lai",
                )
            db.execute(
                text("""
                    INSERT INTO inventory_adjustment_items (
                        operation_id, variant_id, product_id, size,
                        product_name, quantity, unit_price
                    )
                    VALUES (
                        :operation_id, :variant_id, :product_id, :size,
                        :product_name, :quantity, :unit_price
                    )
                """),
                {
                    "operation_id": adjustment.operation_id,
                    "variant_id": variant_id,
                    "product_id": variant["product_id"],
                    "size": variant["size"],
                    "product_name": variant["product_name"],
                    "quantity": quantity,
                    "unit_price": variant["price"],
                },
            )

        for product_id in sorted({
            variant["product_id"] for variant in variants.values()
        }):
            db.execute(
                text("""
                    UPDATE products
                    SET stock = (
                        SELECT COALESCE(SUM(product_variant.stock), 0)
                        FROM product_variants AS product_variant
                        WHERE product_variant.product_id = :product_id
                    )
                    WHERE id = :product_id
                """),
                {"product_id": product_id},
            )

        response_data = {
            "operation_id": adjustment.operation_id,
            "direction": adjustment.direction,
            "items": [
                {
                    "variant_id": variant_id,
                    "product_id": variants[variant_id]["product_id"],
                    "size": variants[variant_id]["size"],
                    "product_name": variants[variant_id]["product_name"],
                    "quantity": quantities[variant_id],
                    "unit_price": str(variants[variant_id]["price"]),
                }
                for variant_id in sorted(quantities)
            ],
        }
        db.commit()
        return response_data
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Khong the cap nhat ton kho",
        ) from exc


def check_category(db: Session, category_id: int):
    category = db.query(models.Category).filter(
        models.Category.id == category_id
    ).first()

    if category is None:
        raise HTTPException(
            status_code=400,
            detail="category_id khong ton tai",
        )


# 1. Lay danh sach san pham
@app.get("/products", response_model=list[schemas.ProductResponse])
def get_products(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    if skip < 0 or limit < 1 or limit > 500:
        raise HTTPException(
            status_code=400,
            detail="skip phai >= 0 va limit tu 1 den 500",
        )

    return (
        db.query(models.Product)
        .order_by(models.Product.id)
        .offset(skip)
        .limit(limit)
        .all()
    )


# 2. Lay chi tiet mot san pham
@app.get("/products/{product_id}", response_model=schemas.ProductResponse)
def get_product(product_id: int, db: Session = Depends(get_db)):
    return get_product_or_404(db, product_id)


# 2.1. Lay danh sach size cua san pham
@app.get(
    "/products/{product_id}/variants",
    response_model=list[schemas.ProductVariantResponse],
)
def get_product_variants(product_id: int, db: Session = Depends(get_db)):
    get_product_or_404(db, product_id)
    return (
        db.query(models.ProductVariant)
        .filter(models.ProductVariant.product_id == product_id)
        .order_by(models.ProductVariant.size)
        .all()
    )


@app.get(
    "/products/{product_id}/variants/{variant_id}",
    response_model=schemas.ProductVariantResponse,
)
def get_product_variant(product_id: int, variant_id: int, db: Session = Depends(get_db)):
    get_product_or_404(db, product_id)
    return get_variant_or_404(db, product_id, variant_id)


# 3. Them san pham
@app.post(
    "/products",
    response_model=schemas.ProductResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_product(
    product_data: schemas.ProductCreate,
    db: Session = Depends(get_db),
):
    check_category(db, product_data.category_id)

    product = models.Product(**product_data.model_dump())

    try:
        db.add(product)
        db.commit()
        db.refresh(product)
        return product
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Khong the them san pham",
        )


# 3.1. Them size cho san pham
@app.post(
    "/products/{product_id}/variants",
    response_model=schemas.ProductVariantResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_product_variant(
    product_id: int,
    variant_data: schemas.ProductVariantCreate,
    db: Session = Depends(get_db),
):
    get_product_or_404(db, product_id)

    normalized_size = variant_data.size.strip()
    if not normalized_size:
        raise HTTPException(
            status_code=422,
            detail="Size giay khong duoc de trong",
        )

    existing_variant = (
        db.query(models.ProductVariant)
        .filter(
            models.ProductVariant.product_id == product_id,
            models.ProductVariant.size == normalized_size,
        )
        .first()
    )
    if existing_variant is not None:
        raise HTTPException(
            status_code=409,
            detail="Size giay da ton tai cho san pham nay",
        )

    variant = models.ProductVariant(
        product_id=product_id,
        size=normalized_size,
        stock=variant_data.stock,
    )

    try:
        db.add(variant)
        db.commit()
        db.refresh(variant)
        sync_product_stock(db, product_id)
        db.commit()
        return variant
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Khong the them size giay",
        )


# 4. Cap nhat san pham
@app.put("/products/{product_id}", response_model=schemas.ProductResponse)
def update_product(
    product_id: int,
    product_data: schemas.ProductUpdate,
    db: Session = Depends(get_db),
):
    product = get_product_or_404(db, product_id)
    updates = product_data.model_dump(exclude_unset=True)

    if "category_id" in updates and updates["category_id"] is not None:
        check_category(db, updates["category_id"])

    for field, value in updates.items():
        setattr(product, field, value)

    try:
        db.commit()
        db.refresh(product)
        return product
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Khong the cap nhat san pham",
        )


@app.put(
    "/products/{product_id}/variants/{variant_id}",
    response_model=schemas.ProductVariantResponse,
)
def update_product_variant(
    product_id: int,
    variant_id: int,
    variant_data: schemas.ProductVariantUpdate,
    db: Session = Depends(get_db),
):
    get_product_or_404(db, product_id)
    variant = get_variant_or_404(db, product_id, variant_id)
    updates = variant_data.model_dump(exclude_unset=True)

    if "size" in updates and updates["size"] is not None:
        normalized_size = updates["size"].strip()
        if not normalized_size:
            raise HTTPException(
                status_code=422,
                detail="Size giay khong duoc de trong",
            )
        if (
            normalized_size != variant.size
            and db.query(models.ProductVariant)
            .filter(
                models.ProductVariant.product_id == product_id,
                models.ProductVariant.size == normalized_size,
                models.ProductVariant.id != variant_id,
            )
            .first()
            is not None
        ):
            raise HTTPException(
                status_code=409,
                detail="Size giay da ton tai cho san pham nay",
            )
        updates["size"] = normalized_size

    for field, value in updates.items():
        setattr(variant, field, value)

    try:
        db.commit()
        db.refresh(variant)
        sync_product_stock(db, product_id)
        db.commit()
        return variant
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Khong the cap nhat size giay",
        )


# 5. Xoa san pham
@app.delete("/products/{product_id}")
def delete_product(
    product_id: int,
    db: Session = Depends(get_db),
):
    product = get_product_or_404(db, product_id)

    try:
        db.delete(product)
        db.commit()
        return {
            "message": "Xoa san pham thanh cong",
            "id": product_id,
        }
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Khong the xoa san pham",
        )


@app.delete("/products/{product_id}/variants/{variant_id}")
def delete_product_variant(
    product_id: int,
    variant_id: int,
    db: Session = Depends(get_db),
):
    get_product_or_404(db, product_id)
    variant = get_variant_or_404(db, product_id, variant_id)

    try:
        db.delete(variant)
        db.commit()
        sync_product_stock(db, product_id)
        db.commit()
        return {
            "message": "Xoa size giay thanh cong",
            "product_id": product_id,
            "variant_id": variant_id,
        }
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Khong the xoa size giay",
        )
