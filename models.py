import uuid
from sqlalchemy import (
    Column,
    String,
    Text,
    JSON,
    TIMESTAMP,
    func,
    ForeignKey,
    UniqueConstraint,
    BigInteger,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID, JSONB
from database import Base, engine


def uuid_py() -> uuid.UUID:
    return uuid.uuid4()


def uuid_str() -> str:
    return str(uuid.uuid4())


# Detecta Postgres para usar JSONB
IS_PG = engine.dialect.name == "postgresql"
JSONType = JSONB if IS_PG else JSON


class User(Base):
    __tablename__ = "users"
    # DB: uuid primary key default gen_random_uuid()
    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid_py)
    email = Column(String, unique=True, nullable=False)
    name = Column(String)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())


class Notification(Base):
    __tablename__ = "notifications"
    # DB: uuid primary key default gen_random_uuid()
    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid_py)
    kind = Column(String, nullable=False)  # 'transactional' | 'campaign'
    type = Column(String, nullable=False)  # 'mention' | 'ticket_opened' | ...
    title = Column(Text, nullable=False)
    body = Column(Text, nullable=False)
    data = Column(JSONType, nullable=False, default=dict)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())


class UserNotification(Base):
    __tablename__ = "user_notifications"
    # DB: bigserial primary key
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    # DB: uuid FKs
    notification_id = Column(
        PG_UUID(as_uuid=True), ForeignKey("notifications.id"), nullable=False
    )
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    sent_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    read_at = Column(TIMESTAMP(timezone=True))

    __table_args__ = (
        UniqueConstraint("notification_id", "user_id", name="uq_user_notif_once"),
    )


class Campaign(Base):
    __tablename__ = "campaigns"
    # DB: uuid primary key default gen_random_uuid()
    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid_py)
    name = Column(Text, nullable=False)
    payload = Column(JSONType, nullable=False, default=dict)
    schedule_at = Column(TIMESTAMP(timezone=True))
    status = Column(String, default="scheduled")
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
