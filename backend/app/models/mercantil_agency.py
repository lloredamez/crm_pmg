import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Boolean, DateTime
from sqlalchemy.dialects.postgresql import UUID
from app.core.database import Base


class MercantilAgency(Base):
    """
    Tabela com a listagem de agências do Banco Mercantil para seleção na migração/dados bancários.
    """
    __tablename__ = "mercantil_agencies"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    numero_agencia = Column(String(20), nullable=False, unique=True, index=True)
    nome_agencia = Column(String(255), nullable=False, index=True)
    endereco = Column(String(255), nullable=True)
    bairro = Column(String(120), nullable=True)
    cidade = Column(String(120), nullable=True)
    uf = Column(String(10), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
