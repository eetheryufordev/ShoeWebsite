
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, Field
import httpx

app = FastAPI(
    title="ShoeStore Integration Service",
    description="API trung gian kết nối các service",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5500",
        "http://127.0.0.1:5500",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)

PRODUCT_SERVICE_URL = "http://127.0.0.1:8001"
ORDER_SERVICE_URL = "http://127.0.0.1:8002"


class ProductCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    price: float = Field(ge=0)
    stock: int = Field(ge=0)
    category_id: int = Field(gt=0)
    image_url: str | None = None
    description: str | None = None


class ProductVariantCreate(BaseModel):
    size: str = Field(min_length=1, max_length=20)
    stock: int = Field(default=0, ge=0)


class ProductVariantUpdate(BaseModel):
    size: str | None = Field(default=None, min_length=1, max_length=20)
    stock: int | None = Field(default=None, ge=0)


class OrderItemCreate(BaseModel):
    variant_id: int = Field(gt=0)
    quantity: int = Field(gt=0)


class OrderCreate(BaseModel):
    customer_name: str = Field(min_length=1, max_length=200)
    phone: str = Field(min_length=9, max_length=30)
    email: EmailStr
    shipping_address: str = Field(min_length=5, max_length=500)
    items: list[OrderItemCreate] = Field(min_length=1)


class OrderStatusUpdate(BaseModel):
    status: str


def forward_request(service_url: str, method: str, path: str, **kwargs):
    try:
        response = httpx.request(
            method,
            f"{service_url}{path}",
            timeout=10.0,
            **kwargs
        )
        response.raise_for_status()

        if response.status_code == 204:
            return {"message": "Thao tac thanh cong"}

        return response.json()

    except httpx.HTTPStatusError as exc:
        try:
            payload = exc.response.json()
            detail = payload.get("detail") if isinstance(payload, dict) else None
        except ValueError:
            detail = None

        raise HTTPException(
            status_code=exc.response.status_code,
            detail=detail or "Downstream service returned an error",
        ) from exc

    except httpx.RequestError:
        raise HTTPException(
            status_code=503,
            detail="Khong the ket noi den dich vu phia sau"
        )


@app.get("/")
def home():
    return {"message": "ShoeStore Integration Service is running"}


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "integration_service"
    }


@app.get("/products")
def get_products(skip: int = 0, limit: int = 100):
    return forward_request(
        PRODUCT_SERVICE_URL,
        "GET",
        "/products",
        params={"skip": skip, "limit": limit}
    )


@app.get("/products/{product_id}")
def get_product(product_id: int):
    return forward_request(PRODUCT_SERVICE_URL, "GET", f"/products/{product_id}")


@app.post("/products")
def create_product(product: ProductCreate):
    return forward_request(
        PRODUCT_SERVICE_URL,
        "POST",
        "/products",
        json=product.model_dump()
    )


@app.put("/products/{product_id}")
def update_product(product_id: int, product: ProductCreate):
    return forward_request(
        PRODUCT_SERVICE_URL,
        "PUT",
        f"/products/{product_id}",
        json=product.model_dump()
    )


@app.delete("/products/{product_id}")
def delete_product(product_id: int):
    return forward_request(PRODUCT_SERVICE_URL, "DELETE", f"/products/{product_id}")


@app.get("/products/{product_id}/variants")
def get_product_variants(product_id: int):
    return forward_request(
        PRODUCT_SERVICE_URL,
        "GET",
        f"/products/{product_id}/variants",
    )


@app.get("/variants")
def get_variants():
    return forward_request(PRODUCT_SERVICE_URL, "GET", "/variants")


@app.post("/products/{product_id}/variants", status_code=201)
def create_product_variant(product_id: int, variant: ProductVariantCreate):
    return forward_request(
        PRODUCT_SERVICE_URL,
        "POST",
        f"/products/{product_id}/variants",
        json=variant.model_dump(),
    )


@app.put("/variants/{variant_id}")
def update_product_variant(variant_id: int, variant: ProductVariantUpdate):
    return forward_request(
        PRODUCT_SERVICE_URL,
        "PUT",
        f"/variants/{variant_id}",
        json=variant.model_dump(exclude_unset=True),
    )


@app.delete("/variants/{variant_id}")
def delete_product_variant(variant_id: int):
    return forward_request(
        PRODUCT_SERVICE_URL,
        "DELETE",
        f"/variants/{variant_id}",
    )


@app.get("/orders")
def get_orders(status: str | None = None, skip: int = 0, limit: int = 100):
    params = {"skip": skip, "limit": limit}
    if status:
        params["status"] = status
    return forward_request(ORDER_SERVICE_URL, "GET", "/orders", params=params)


@app.get("/orders/{order_id}")
def get_order(order_id: int):
    return forward_request(ORDER_SERVICE_URL, "GET", f"/orders/{order_id}")


@app.post("/orders", status_code=201)
def create_order(order: OrderCreate):
    return forward_request(
        ORDER_SERVICE_URL,
        "POST",
        "/orders",
        json=order.model_dump(mode="json"),
    )


@app.patch("/orders/{order_id}/status")
def update_order_status(order_id: int, update: OrderStatusUpdate):
    return forward_request(
        ORDER_SERVICE_URL,
        "PATCH",
        f"/orders/{order_id}/status",
        json=update.model_dump(),
    )
