"""API key management and optional authentication for mutating API requests."""
import hashlib
import hmac
import os
import secrets
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import String, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from ..db import Base, SessionLocal, UTCDateTime, get_db, utcnow

router = APIRouter(tags=["apikeys"])


class APIKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    prefix: Mapped[str] = mapped_column(String(8))
    key_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    revoked: Mapped[bool] = mapped_column(default=False)


class APIKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class APIKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None
    revoked: bool


class APIKeyCreated(BaseModel):
    id: int
    name: str
    key: str


def _key_hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


@router.get("/api-keys", response_model=list[APIKeyOut])
def list_api_keys(db: Session = Depends(get_db)):
    return db.scalars(select(APIKey).order_by(APIKey.id)).all()


@router.post("/api-keys", response_model=APIKeyCreated, status_code=201)
def create_api_key(payload: APIKeyCreate, db: Session = Depends(get_db)):
    key = "bk_" + secrets.token_urlsafe(24)
    api_key = APIKey(name=payload.name, prefix=key[:8], key_hash=_key_hash(key))
    db.add(api_key)
    db.commit()
    db.refresh(api_key)
    return APIKeyCreated(id=api_key.id, name=api_key.name, key=key)


@router.delete("/api-keys/{key_id}", status_code=204)
def revoke_api_key(key_id: int, db: Session = Depends(get_db)):
    api_key = db.get(APIKey, key_id)
    if api_key is None:
        raise HTTPException(status_code=404, detail="API key not found")
    api_key.revoked = True
    db.commit()


# Reads that expose secrets (push tokens, webhook secrets, Slack URLs, key names, audit trail).
SENSITIVE_READS = ("/api/config/export", "/api/channels", "/api/api-keys", "/api/audit")


def install(app):
    @app.middleware("http")
    async def require_api_key(request: Request, call_next):
        path = request.url.path
        if (
            os.getenv("BEACON_REQUIRE_AUTH", "false") != "true"
            or (request.method not in {"POST", "PUT", "PATCH", "DELETE"}
                and not path.startswith(SENSITIVE_READS))
            or not path.startswith("/api/")
            or path.startswith("/api/push/")
        ):
            return await call_next(request)

        with SessionLocal() as db:
            if request.method == "POST" and path == "/api/api-keys":
                key_count = db.scalar(select(func.count()).select_from(APIKey))
                if key_count == 0:
                    return await call_next(request)

            key = request.headers.get("X-API-Key")
            if key:
                digest = _key_hash(key)
                candidates = db.scalars(
                    select(APIKey).where(APIKey.prefix == key[:8], APIKey.revoked.is_(False))
                ).all()
                api_key = next(
                    (candidate for candidate in candidates if hmac.compare_digest(candidate.key_hash, digest)),
                    None,
                )
                if api_key is not None:
                    api_key.last_used_at = utcnow()
                    db.commit()
                    request.state.api_key_name = api_key.name
                    return await call_next(request)

        return JSONResponse(status_code=401, content={"detail": "missing or invalid API key"})
