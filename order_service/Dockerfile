FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY order_service/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# order_service imports user_service.security (which pulls database + models)
COPY order_service ./order_service
COPY user_service ./user_service

EXPOSE 8002
CMD ["uvicorn", "order_service.main:app", "--host", "0.0.0.0", "--port", "8002"]
