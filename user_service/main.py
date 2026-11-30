import hashlib
import hmac
import logging
import secrets
import smtplib
import uuid

from fastapi import Depends, FastAPI, HTTPException, Path, Query, status
from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from user_service import models, schemas
from user_service.database import get_db, initialize_user_schema
from user_service.security import (
    JWT_SECRET_KEY,
    create_access_token,
    hash_password,
    require_role,
    verify_password,
)
from user_service.notifications import (
    send_account_otp,
    validate_otp_email_configuration,
)


logger = logging.getLogger(__name__)
OTP_MAX_ATTEMPTS = 5
OTP_MAX_PER_HOUR = 5
PASSWORD_RESET_PURPOSE = "PASSWORD_RESET"
EMAIL_CHANGE_PURPOSE = "EMAIL_CHANGE"

app = FastAPI(
    title="ShoeStore User Service",
    description="API quan ly ho so khach hang",
    version="1.0.0",
    dependencies=[Depends(require_role)],
)


@app.on_event("startup")
def startup():
    initialize_user_schema()


@app.get("/")
def home():
    return {"message": "User Service dang hoat dong"}


@app.get("/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Database connection failed",
        ) from exc


def get_user_or_404(db: Session, user_id: int):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="Khong tim thay nguoi dung")
    return user


def check_unique(
    db: Session,
    field: str,
    value: str,
    exclude_user_id: int | None = None,
):
    column = getattr(models.User, field)
    comparison = (
        func.lower(column) == value.lower()
        if field == "email"
        else column == value
    )
    query = db.query(models.User).filter(comparison)
    if exclude_user_id is not None:
        query = query.filter(models.User.id != exclude_user_id)
    if query.first() is not None:
        message = "Username da duoc su dung" if field == "username" else "Email da duoc su dung"
        raise HTTPException(status_code=409, detail=message)
    if field == "email":
        alias = db.execute(
            text("""
                SELECT user_id
                FROM user_email_aliases
                WHERE LOWER(email) = LOWER(:email)
            """),
            {"email": value},
        ).mappings().first()
        if alias is not None and alias["user_id"] != exclude_user_id:
            raise HTTPException(status_code=409, detail="Email da duoc su dung")


def _store_previous_email_alias(db: Session, user_id: int, email: str):
    normalized_email = email.strip().lower()
    alias = db.execute(
        text("""
            SELECT user_id
            FROM user_email_aliases
            WHERE LOWER(email) = LOWER(:email)
        """),
        {"email": normalized_email},
    ).mappings().first()
    if alias is None:
        db.execute(
            text("""
                INSERT INTO user_email_aliases (user_id, email)
                VALUES (:user_id, :email)
            """),
            {"user_id": user_id, "email": normalized_email},
        )
    elif alias["user_id"] != user_id:
        raise HTTPException(status_code=409, detail="Email da duoc su dung")


def _require_otp_email_configuration():
    try:
        validate_otp_email_configuration()
    except ValueError as exc:
        raise HTTPException(
            status_code=503,
            detail="Dich vu email OTP chua duoc cau hinh",
        ) from exc


def _otp_digest(user_id: int, purpose: str, target_email: str, code: str) -> str:
    payload = f"{purpose}:{user_id}:{target_email}:{code}".encode("utf-8")
    return hmac.new(
        JWT_SECRET_KEY.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()


def _issue_account_otp(
    db: Session,
    user_id: int,
    purpose: str,
    target_email: str,
):
    db.execute(
        text("SELECT id FROM users WHERE id = :user_id FOR UPDATE"),
        {"user_id": user_id},
    )
    recent_requests = db.execute(
        text("""
            SELECT COUNT(*) AS request_count
            FROM account_otps
            WHERE user_id = :user_id
              AND purpose = :purpose
              AND created_at >= DATE_SUB(CURRENT_TIMESTAMP, INTERVAL 1 HOUR)
        """),
        {"user_id": user_id, "purpose": purpose},
    ).mappings().first()
    if recent_requests["request_count"] >= OTP_MAX_PER_HOUR:
        db.rollback()
        raise HTTPException(
            status_code=429,
            detail="Da vuot qua so lan gui ma OTP. Vui long thu lai sau.",
        )

    recent_minute = db.execute(
        text("""
            SELECT COUNT(*) AS request_count
            FROM account_otps
            WHERE user_id = :user_id
              AND purpose = :purpose
              AND created_at >= DATE_SUB(CURRENT_TIMESTAMP, INTERVAL 1 MINUTE)
        """),
        {"user_id": user_id, "purpose": purpose},
    ).mappings().first()
    if recent_minute["request_count"] > 0:
        db.rollback()
        raise HTTPException(
            status_code=429,
            detail="Vui long doi 1 phut truoc khi gui ma OTP moi.",
        )

    db.execute(
        text("""
            DELETE FROM account_otps
            WHERE created_at < DATE_SUB(CURRENT_TIMESTAMP, INTERVAL 30 DAY)
        """)
    )
    db.execute(
        text("""
            UPDATE account_otps
            SET consumed_at = CURRENT_TIMESTAMP
            WHERE user_id = :user_id
              AND purpose = :purpose
              AND consumed_at IS NULL
        """),
        {"user_id": user_id, "purpose": purpose},
    )
    code = f"{secrets.randbelow(1_000_000):06d}"
    result = db.execute(
        text("""
            INSERT INTO account_otps (
                user_id,
                purpose,
                target_email,
                code_hash,
                expires_at
            )
            VALUES (
                :user_id,
                :purpose,
                :target_email,
                :code_hash,
                DATE_ADD(CURRENT_TIMESTAMP, INTERVAL 10 MINUTE)
            )
        """),
        {
            "user_id": user_id,
            "purpose": purpose,
            "target_email": target_email,
            "code_hash": _otp_digest(user_id, purpose, target_email, code),
        },
    )
    otp_id = result.lastrowid
    db.commit()

    try:
        send_account_otp(target_email, code, purpose)
    except (OSError, smtplib.SMTPException, ValueError):
        logger.exception(
            "Could not send account OTP (user_id=%s, purpose=%s)",
            user_id,
            purpose,
        )
        db.execute(
            text("""
                UPDATE account_otps
                SET consumed_at = CURRENT_TIMESTAMP
                WHERE id = :otp_id
            """),
            {"otp_id": otp_id},
        )
        db.commit()
        raise HTTPException(
            status_code=503,
            detail="Khong gui duoc email OTP. Vui long thu lai sau.",
        )


def _verify_account_otp(
    db: Session,
    user_id: int,
    purpose: str,
    code: str,
):
    otp = db.execute(
        text("""
            SELECT id, target_email, code_hash
            FROM account_otps
            WHERE user_id = :user_id
              AND purpose = :purpose
              AND consumed_at IS NULL
              AND expires_at > CURRENT_TIMESTAMP
              AND attempts < :max_attempts
            ORDER BY id DESC
            LIMIT 1
            FOR UPDATE
        """),
        {
            "user_id": user_id,
            "purpose": purpose,
            "max_attempts": OTP_MAX_ATTEMPTS,
        },
    ).mappings().first()
    if otp is None:
        raise HTTPException(
            status_code=400,
            detail="Ma OTP khong hop le hoac da het han",
        )

    expected_hash = _otp_digest(
        user_id,
        purpose,
        otp["target_email"],
        code,
    )
    if not hmac.compare_digest(otp["code_hash"], expected_hash):
        db.execute(
            text("""
                UPDATE account_otps
                SET attempts = attempts + 1,
                    consumed_at = CASE
                        WHEN attempts + 1 >= :max_attempts
                            THEN CURRENT_TIMESTAMP
                        ELSE consumed_at
                    END
                WHERE id = :otp_id
            """),
            {
                "max_attempts": OTP_MAX_ATTEMPTS,
                "otp_id": otp["id"],
            },
        )
        db.commit()
        raise HTTPException(
            status_code=400,
            detail="Ma OTP khong hop le hoac da het han",
        )
    return otp


def _consume_account_otp(db: Session, user_id: int, purpose: str):
    db.execute(
        text("""
            UPDATE account_otps
            SET consumed_at = CURRENT_TIMESTAMP
            WHERE user_id = :user_id
              AND purpose = :purpose
              AND consumed_at IS NULL
        """),
        {"user_id": user_id, "purpose": purpose},
    )


def create_user_record(
    db: Session,
    full_name: str,
    username: str,
    password: str,
    role: str,
    email: str,
    phone: str | None,
    address: str | None,
):
    full_name = full_name.strip()
    if not full_name:
        raise HTTPException(status_code=422, detail="Ten khong duoc de trong")

    username = username.strip().lower()
    email = email.strip().lower()
    check_unique(db, "username", username)
    check_unique(db, "email", email)

    user = models.User(
        public_code=f"USR-{uuid.uuid4().hex.upper()}",
        full_name=full_name,
        username=username,
        password_hash=hash_password(password),
        role=role,
        email=email,
        phone=phone.strip() if phone else None,
        address=address.strip() if address else None,
    )
    db.add(user)
    return user


@app.post("/auth/login", response_model=schemas.LoginResponse)
def login(login_data: schemas.LoginRequest, db: Session = Depends(get_db)):
    username = login_data.username.strip().lower()
    user = db.query(models.User).filter(models.User.username == username).first()
    if (
        user is None
        or user.password_hash == "DISABLED"
        or not verify_password(login_data.password, user.password_hash)
    ):
        raise HTTPException(
            status_code=401,
            detail="Username hoac mat khau khong dung",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(user.public_code, user.role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user,
    }


@app.post(
    "/auth/register",
    response_model=schemas.UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    user_data: schemas.UserRegister,
    db: Session = Depends(get_db),
):
    user = create_user_record(
        db=db,
        full_name=user_data.full_name,
        username=user_data.username,
        password=user_data.password,
        role="CUSTOMER",
        email=str(user_data.email),
        phone=user_data.phone,
        address=user_data.address,
    )
    try:
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Username hoac email da duoc su dung",
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Khong the tao tai khoan",
        ) from exc


@app.get("/auth/me", response_model=schemas.UserResponse)
def get_current_user(
    claims: dict = Depends(require_role),
    db: Session = Depends(get_db),
):
    user = (
        db.query(models.User)
        .filter(models.User.public_code == claims["sub"])
        .first()
    )
    if user is None:
        raise HTTPException(status_code=401, detail="Tai khoan khong con ton tai")
    return user


@app.put("/auth/me", response_model=schemas.UserResponse)
def update_current_customer(
    user_data: schemas.UserProfileUpdate,
    claims: dict = Depends(require_role),
    db: Session = Depends(get_db),
):
    user = (
        db.query(models.User)
        .filter(models.User.public_code == claims["sub"])
        .first()
    )
    if user is None:
        raise HTTPException(status_code=401, detail="Tai khoan khong con ton tai")
    if user.role != "CUSTOMER":
        raise HTTPException(status_code=403, detail="Chi khach hang duoc cap nhat ho so")

    updates = user_data.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="Khong co thong tin cap nhat")
    if "full_name" in updates:
        full_name = updates["full_name"]
        if full_name is None or not full_name.strip():
            raise HTTPException(status_code=422, detail="Ten khong duoc de trong")
        updates["full_name"] = full_name.strip()
    if "username" in updates:
        username = updates["username"]
        if username is None or not username.strip():
            raise HTTPException(status_code=422, detail="Username khong duoc de trong")
        username = username.strip().lower()
        check_unique(db, "username", username, exclude_user_id=user.id)
        updates["username"] = username
    for field in ("phone", "address"):
        if field in updates and updates[field] is not None:
            updates[field] = updates[field].strip() or None

    for field, value in updates.items():
        setattr(user, field, value)
    try:
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username da duoc su dung") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Khong the cap nhat ho so",
        ) from exc


@app.post("/auth/password-reset/request")
def request_password_reset(
    request_data: schemas.PasswordResetRequest,
    db: Session = Depends(get_db),
):
    _require_otp_email_configuration()
    email = str(request_data.email).strip().lower()
    user = (
        db.query(models.User)
        .filter(
            func.lower(models.User.email) == email,
            models.User.role == "CUSTOMER",
        )
        .first()
    )
    if user is not None:
        try:
            _issue_account_otp(
                db,
                user.id,
                PASSWORD_RESET_PURPOSE,
                email,
            )
        except HTTPException as exc:
            if exc.status_code not in {429, 503}:
                raise
    return {
        "message": (
            "Neu email thuoc tai khoan khach hang, ma OTP se duoc gui "
            "va co hieu luc trong 10 phut."
        )
    }


@app.post("/auth/password-reset/confirm")
def confirm_password_reset(
    request_data: schemas.PasswordResetConfirm,
    db: Session = Depends(get_db),
):
    email = str(request_data.email).strip().lower()
    user = (
        db.query(models.User)
        .filter(
            func.lower(models.User.email) == email,
            models.User.role == "CUSTOMER",
        )
        .first()
    )
    if user is None:
        raise HTTPException(
            status_code=400,
            detail="Ma OTP khong hop le hoac da het han",
        )

    otp = _verify_account_otp(
        db,
        user.id,
        PASSWORD_RESET_PURPOSE,
        request_data.code,
    )
    user.password_hash = hash_password(request_data.new_password)
    _consume_account_otp(
        db,
        user.id,
        PASSWORD_RESET_PURPOSE,
    )
    try:
        db.commit()
        return {"message": "Dat lai mat khau thanh cong"}
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Khong the cap nhat mat khau",
        ) from exc


@app.post("/auth/password-reset/verify")
def verify_password_reset(
    request_data: schemas.PasswordResetVerify,
    db: Session = Depends(get_db),
):
    email = str(request_data.email).strip().lower()
    user = (
        db.query(models.User)
        .filter(
            func.lower(models.User.email) == email,
            models.User.role == "CUSTOMER",
        )
        .first()
    )
    if user is None:
        raise HTTPException(
            status_code=400,
            detail="Ma OTP khong hop le hoac da het han",
        )

    _verify_account_otp(
        db,
        user.id,
        PASSWORD_RESET_PURPOSE,
        request_data.code,
    )
    db.rollback()
    return {"message": "Ma OTP hop le"}


@app.post("/auth/me/email-change/request")
def request_email_change(
    request_data: schemas.EmailChangeRequest,
    claims: dict = Depends(require_role),
    db: Session = Depends(get_db),
):
    _require_otp_email_configuration()
    user = (
        db.query(models.User)
        .filter(models.User.public_code == claims["sub"])
        .first()
    )
    if user is None:
        raise HTTPException(status_code=401, detail="Tai khoan khong con ton tai")
    if user.role != "CUSTOMER":
        raise HTTPException(status_code=403, detail="Chi khach hang duoc doi email")

    target_email = str(request_data.email).strip().lower()
    if target_email == user.email.lower():
        raise HTTPException(status_code=409, detail="Email moi dang la email hien tai")
    check_unique(db, "email", target_email, exclude_user_id=user.id)
    _issue_account_otp(
        db,
        user.id,
        EMAIL_CHANGE_PURPOSE,
        target_email,
    )
    return {"message": "Da gui ma OTP den email moi"}


@app.post("/auth/me/email-change/confirm", response_model=schemas.UserResponse)
def confirm_email_change(
    request_data: schemas.EmailChangeConfirm,
    claims: dict = Depends(require_role),
    db: Session = Depends(get_db),
):
    user = (
        db.query(models.User)
        .filter(models.User.public_code == claims["sub"])
        .first()
    )
    if user is None:
        raise HTTPException(status_code=401, detail="Tai khoan khong con ton tai")
    if user.role != "CUSTOMER":
        raise HTTPException(status_code=403, detail="Chi khach hang duoc doi email")

    otp = _verify_account_otp(
        db,
        user.id,
        EMAIL_CHANGE_PURPOSE,
        request_data.code,
    )
    target_email = otp["target_email"]
    check_unique(db, "email", target_email, exclude_user_id=user.id)
    _store_previous_email_alias(db, user.id, user.email)
    user.email = target_email
    _consume_account_otp(
        db,
        user.id,
        EMAIL_CHANGE_PURPOSE,
    )
    try:
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email da duoc su dung") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Khong the cap nhat email",
        ) from exc


@app.get("/users", response_model=list[schemas.UserResponse])
def get_users(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return (
        db.query(models.User)
        .order_by(models.User.id)
        .offset(skip)
        .limit(limit)
        .all()
    )


@app.get("/users/{user_id}", response_model=schemas.UserResponse)
def get_user(user_id: int = Path(gt=0), db: Session = Depends(get_db)):
    return get_user_or_404(db, user_id)


@app.post(
    "/users",
    response_model=schemas.UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_user(user_data: schemas.UserCreate, db: Session = Depends(get_db)):
    user = create_user_record(
        db=db,
        full_name=user_data.full_name,
        username=user_data.username,
        password=user_data.password,
        role=user_data.role,
        email=str(user_data.email),
        phone=user_data.phone,
        address=user_data.address,
    )

    try:
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Username hoac email da duoc su dung",
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Khong the tao nguoi dung",
        ) from exc


@app.put("/users/{user_id}", response_model=schemas.UserResponse)
def update_user(
    user_data: schemas.UserUpdate,
    user_id: int = Path(gt=0),
    db: Session = Depends(get_db),
):
    user = get_user_or_404(db, user_id)
    updates = user_data.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="Khong co thong tin cap nhat")

    if "full_name" in updates:
        full_name = updates["full_name"]
        if full_name is None or not full_name.strip():
            raise HTTPException(status_code=422, detail="Ten khong duoc de trong")
        updates["full_name"] = full_name.strip()

    if "username" in updates:
        username = updates["username"]
        if username is None:
            raise HTTPException(status_code=422, detail="Username khong duoc de trong")
        username = username.strip().lower()
        check_unique(db, "username", username, exclude_user_id=user_id)
        updates["username"] = username

    if "password" in updates:
        password = updates.pop("password")
        if password is None:
            raise HTTPException(status_code=422, detail="Mat khau khong duoc de trong")
        updates["password_hash"] = hash_password(password)

    if "role" in updates and updates["role"] is None:
        raise HTTPException(status_code=422, detail="Vai tro khong duoc de trong")
    if user.role == "ADMIN" and updates.get("role") == "CUSTOMER":
        admin_count = db.query(func.count(models.User.id)).filter(
            models.User.role == "ADMIN"
        ).scalar()
        if admin_count <= 1:
            raise HTTPException(
                status_code=409,
                detail="Khong the ha quyen ADMIN cuoi cung",
            )

    if "email" in updates:
        email = updates["email"]
        if email is None:
            raise HTTPException(status_code=422, detail="Email khong duoc de trong")
        email = str(email).strip().lower()
        check_unique(db, "email", email, exclude_user_id=user_id)
        if email != user.email.lower():
            _store_previous_email_alias(db, user.id, user.email)
        updates["email"] = email

    for field in ("phone", "address"):
        if field in updates and updates[field] is not None:
            updates[field] = updates[field].strip() or None

    for field, value in updates.items():
        setattr(user, field, value)

    try:
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email da duoc su dung") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Khong the cap nhat nguoi dung",
        ) from exc


@app.delete("/users/{user_id}")
def delete_user(user_id: int = Path(gt=0), db: Session = Depends(get_db)):
    user = get_user_or_404(db, user_id)
    if user.role == "ADMIN":
        admin_count = db.query(func.count(models.User.id)).filter(
            models.User.role == "ADMIN"
        ).scalar()
        if admin_count <= 1:
            raise HTTPException(
                status_code=409,
                detail="Khong the xoa ADMIN cuoi cung",
            )
    try:
        db.delete(user)
        db.commit()
        return {"message": "Xoa nguoi dung thanh cong", "id": user_id}
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Khong the xoa nguoi dung",
        ) from exc
