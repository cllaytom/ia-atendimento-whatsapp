from __future__ import annotations

import os
from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, Integer, String, Text, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def _url() -> str:
    return os.getenv("CENTRAL_DATABASE_URL", "sqlite:///./central-pagamentos.db")


DATABASE_URL = _url()
_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def agora() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class PagamentoCentral(Base):
    """Cobrança avulsa, sem vínculo com assinatura SSH/IPTV."""
    __tablename__ = "pagamentos_central"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    payment_id: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True, index=True)
    active_key: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True)
    serial: Mapped[str] = mapped_column(String(80), index=True)
    operacao: Mapped[str] = mapped_column(String(30), index=True)
    plano_id: Mapped[int] = mapped_column(Integer)
    valor: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(30), default="criando", index=True)
    qr_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    qr_code_base64: Mapped[str | None] = mapped_column(Text, nullable=True)
    expiracao: Mapped[str | None] = mapped_column(String(80), nullable=True)
    cliente_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class PagamentoCentralRequest(Base):
    """Aliases de request_id que reutilizam um PIX pendente já criado."""
    __tablename__ = "pagamentos_central_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    pagamento_id: Mapped[int] = mapped_column(Integer, index=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


def migrar_schema(bind=engine) -> None:
    """Cria tabelas novas e adiciona colunas que o create_all não altera."""
    Base.metadata.create_all(bind=bind)
    inspetor = inspect(bind)
    if "pagamentos_central" not in inspetor.get_table_names():
        return
    existentes = {col["name"] for col in inspetor.get_columns("pagamentos_central")}
    timestamp = (
        "TIMESTAMP WITH TIME ZONE"
        if bind.dialect.name == "postgresql"
        else "DATETIME"
    )
    adicoes = {
        "active_key": "VARCHAR(120)",
        "cliente_hash": "VARCHAR(64)",
        "ip_hash": "VARCHAR(64)",
        "criado_em": timestamp,
        "atualizado_em": timestamp,
    }
    with bind.begin() as conn:
        for nome, tipo in adicoes.items():
            if nome not in existentes:
                conn.execute(
                    text(f"ALTER TABLE pagamentos_central ADD COLUMN {nome} {tipo}")
                )
        # Linhas legadas ganham timestamps coerentes (evita NULL em filtros e na conciliacao).
        conn.execute(
            text(
                "UPDATE pagamentos_central SET criado_em = CURRENT_TIMESTAMP "
                "WHERE criado_em IS NULL"
            )
        )
        conn.execute(
            text(
                "UPDATE pagamentos_central SET atualizado_em = CURRENT_TIMESTAMP "
                "WHERE atualizado_em IS NULL"
            )
        )
        # Banco legado pode ter active_key repetido (ex.: migracao interrompida/copia);
        # mantem so a tentativa mais recente por chave para o indice unico nao derrubar o boot.
        duplicadas = conn.execute(
            text(
                "SELECT COUNT(*) FROM pagamentos_central WHERE active_key IS NOT NULL "
                "AND id NOT IN (SELECT MAX(id) FROM pagamentos_central "
                "WHERE active_key IS NOT NULL GROUP BY active_key)"
            )
        ).scalar()
        if duplicadas:
            conn.execute(
                text(
                    "UPDATE pagamentos_central SET active_key = NULL "
                    "WHERE active_key IS NOT NULL AND id NOT IN ("
                    "SELECT MAX(id) FROM pagamentos_central "
                    "WHERE active_key IS NOT NULL GROUP BY active_key)"
                )
            )
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_pagamentos_central_active_key "
                "ON pagamentos_central (active_key)"
            )
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_pagamentos_central_ip_hash "
                "ON pagamentos_central (ip_hash)"
            )
        )


def get_db():
    with SessionLocal() as db:
        yield db
