import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Boolean, DateTime, Table, ForeignKey, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.core.database import Base

class UnitChannel(Base):
    __tablename__ = "unit_channels"

    unit_id = Column(UUID(as_uuid=True), ForeignKey("units.id", ondelete="CASCADE"), primary_key=True)
    channel_id = Column(UUID(as_uuid=True), ForeignKey("channels.id", ondelete="CASCADE"), primary_key=True)
    is_distribution_paused = Column(Boolean, default=False, server_default="false", nullable=False)
    paused_at = Column(DateTime(timezone=True), nullable=True)
    paused_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    unit = relationship("Unit", back_populates="unit_channels")
    channel = relationship("Channel", back_populates="unit_channels")


unit_channels = UnitChannel.__table__

channel_dispositions = Table(
    "channel_dispositions",
    Base.metadata,
    Column("channel_id", UUID(as_uuid=True), ForeignKey("channels.id", ondelete="CASCADE"), primary_key=True),
    Column("disposition_id", UUID(as_uuid=True), ForeignKey("dispositions.id", ondelete="CASCADE"), primary_key=True),
)

class Channel(Base):
    __tablename__ = "channels"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    code = Column(String(50), unique=True, nullable=False, index=True)
    is_active = Column(Boolean, default=True, nullable=False)
    allowed_fields = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    unit_channels = relationship("UnitChannel", back_populates="channel", cascade="all, delete-orphan")
    units = relationship("Unit", secondary="unit_channels", back_populates="channels", viewonly=True)
    dispositions = relationship("Disposition", secondary=channel_dispositions, back_populates="channels")
    disposition_slas = relationship("ChannelDispositionSla", back_populates="channel", cascade="all, delete-orphan")


