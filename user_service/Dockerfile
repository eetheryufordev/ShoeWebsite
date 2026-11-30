FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY user_service/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# user_service is self-contained
COPY user_service ./user_service

EXPOSE 8004
CMD ["uvicorn", "user_service.main:app", "--host", "0.0.0.0", "--port", "8004"]
