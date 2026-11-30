FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY integration_service/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# integration_service imports schemas + security from all 4 services,
# and order_service.main for shared Pydantic request/response models.
COPY integration_service ./integration_service
COPY user_service ./user_service
COPY product_service ./product_service
COPY category_service ./category_service
COPY order_service ./order_service
COPY storage ./storage

EXPOSE 8000
CMD ["uvicorn", "integration_service.main:app", "--host", "0.0.0.0", "--port", "8000"]
