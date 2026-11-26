import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime, ForeignKey, Integer, Float, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.core.database import Base


class SimulationProduct(Base):
    """
    Tabela de produtos vinculados a um Lead de Simulação.
    Cada produto possui seus próprios limites máximos (valor bruto, valor liberado, prazo, parcela)
    e suas próprias cotações (SimulationOffer).
    """
    __tablename__ = "simulation_products"
    __table_args__ = (
        UniqueConstraint("simulation_lead_id", "produto_id", name="uq_simulation_products_lead_produto"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    simulation_lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("simulation_leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    produto_id = Column(String(255), nullable=False, index=True)
    nome_produto = Column(String(255), nullable=True)

    prazo_maximo = Column(Integer, nullable=True)
    valor_bruto_maximo = Column(Float, nullable=True)
    valor_liberado_maximo = Column(Float, nullable=True)
    valor_parcela_maximo = Column(Float, nullable=True)
    numero_beneficio = Column(String(50), nullable=True)
    especie_beneficio = Column(String(50), nullable=True)
    observacao = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=True)

    lead = relationship("SimulationLead", back_populates="products")
    offers = relationship(
        "SimulationOffer",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="desc(SimulationOffer.created_at)"
    )
