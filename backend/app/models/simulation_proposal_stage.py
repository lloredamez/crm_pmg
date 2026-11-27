import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime, ForeignKey, Text, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.core.database import Base


class SimulationProposalStage(Base):
    """
    Tabela de etapas dinâmicas de acompanhamento de uma proposta digitada.
    Recebe atualizações via webhook externo após a digitação da proposta.
    """
    __tablename__ = "simulation_proposal_stages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    simulation_lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("simulation_leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    simulation_offer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("simulation_offers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    stage_code = Column(String(100), nullable=True, index=True)
    title = Column(String(255), nullable=False)
    status = Column(String(50), nullable=False, default="in_progress", index=True)
    description = Column(Text, nullable=True)
    proposal_number = Column(String(100), nullable=True, index=True)
    custom_fields = Column(JSON, nullable=True, default=dict)

    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=True,
    )

    lead = relationship("SimulationLead", back_populates="proposal_stages")
    offer = relationship("SimulationOffer", back_populates="stages")
