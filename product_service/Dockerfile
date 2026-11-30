FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY product_service/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# product_service imports user_service.security (which pulls database + models)
COPY product_service ./product_service
COPY user_service ./user_service

EXPOSE 8001
CMD ["uvicorn", "product_service.main:app", "--host", "0.0.0.0", "--port", "8001"]
