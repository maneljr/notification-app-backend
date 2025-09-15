"""Database configuration and setup using SQLAlchemy (sync).
- Lê DATABASE_URL do .env
- Converte postgresql+asyncpg -> postgresql+psycopg2
- Tenta conectar; se falhar, faz fallback para SQLite local
"""

import os
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./local.db")

# Converte driver async para sync, se necessário
if DATABASE_URL.startswith("postgresql+asyncpg"):
    DATABASE_URL = DATABASE_URL.replace("postgresql+asyncpg", "postgresql+psycopg2", 1)

# Cria engine inicial
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, echo=False, future=True, connect_args=connect_args)

# Testa conexão e realiza fallback para SQLite se necessário
try:
    with engine.connect() as conn:
        pass
except Exception as e:  # credenciais inválidas, host inacessível, etc.
    print(
        "[database] Aviso: não foi possível conectar ao DATABASE_URL. Fallback para SQLite ./local.db. Erro:",
        e,
    )
    DATABASE_URL = "sqlite:///./local.db"
    connect_args = {"check_same_thread": False}
    engine = create_engine(
        DATABASE_URL, echo=False, future=True, connect_args=connect_args
    )

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
