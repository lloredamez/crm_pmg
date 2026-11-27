import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime, ForeignKey, Text, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.core.database import Base


class SimulationLead(Base):
    """
    Tabela exclusiva para leads gerados a partir do módulo de Simulações.
    Estes leads não possuem SLA, tabulações ou timeout de atendimento.
    """
    __tablename__ = "simulation_leads"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False, default="Aguardando simulação...")
    phone = Column(String(50), nullable=True, default="", index=True)
    cpf = Column(String(14), nullable=True, index=True)

    proposta_prospect_id = Column(String(255), nullable=True, index=True)
    notes = Column(Text, nullable=True)
    custom_fields = Column(JSON, nullable=True, default=dict)

    @property
    def PropostaProspectId(self):
        return self.proposta_prospect_id

    @PropostaProspectId.setter
    def PropostaProspectId(self, value):
        self.proposta_prospect_id = value

    simulation_status = Column(String(50), nullable=False, default="pending", index=True)
    status = Column(String(50), nullable=False, default="assigned", index=True)

    current_attendant_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    unit_id = Column(UUID(as_uuid=True), ForeignKey("units.id", ondelete="SET NULL"), nullable=True, index=True)

    webhook_sent_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=True)

    # Relacionamentos diretos
    unit = relationship("Unit")
    current_attendant = relationship("User", foreign_keys=[current_attendant_id])
    products = relationship(
        "SimulationProduct",
        back_populates="lead",
        cascade="all, delete-orphan",
        order_by="asc(SimulationProduct.created_at)"
    )
    offers = relationship(
        "SimulationOffer",
        back_populates="lead",
        cascade="all, delete-orphan",
        order_by="desc(SimulationOffer.created_at)"
    )
    cadastral_data = relationship(
        "SimulationLeadData",
        back_populates="lead",
        uselist=False,
        cascade="all, delete-orphan"
    )
    proposal_stages = relationship(
        "SimulationProposalStage",
        back_populates="lead",
        cascade="all, delete-orphan",
        order_by="asc(SimulationProposalStage.created_at)"
    )
