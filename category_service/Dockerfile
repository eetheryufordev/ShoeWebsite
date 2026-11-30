FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY category_service/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# category_service imports user_service.security (which pulls database + models)
COPY category_service ./category_service
COPY user_service ./user_service

EXPOSE 8003
CMD ["uvicorn", "category_service.main:app", "--host", "0.0.0.0", "--port", "8003"]
