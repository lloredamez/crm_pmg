from uuid import UUID
from typing import Optional, List
from pydantic import BaseModel


class AttendantPerformanceItem(BaseModel):
    id: UUID
    name: str
    email: Optional[str] = ""
    role: str = "attendant"
    status: str = "offline"
    total_leads: int = 0
    vendas: int = 0
    perdas: int = 0
    outros: int = 0
    valor_total_liberado: float = 0.0
    conversion_rate: float = 0.0
    avg_ticket: float = 0.0
    avg_first_contact_minutes: Optional[float] = None
    sla_breaches: int = 0

    class Config:
        from_attributes = True


class AttendantPerformanceResponse(BaseModel):
    items: List[AttendantPerformanceItem]
    total_attendants: int


class AnalyticsSummary(BaseModel):
    total_leads: int = 0
    prev_total_leads: Optional[int] = None
    active_sla_leads: int = 0
    converted_leads: int = 0
    prev_converted_leads: Optional[int] = None
    lost_leads: int = 0
    prev_lost_leads: Optional[int] = None
    expired_leads: int = 0
    conversion_rate: float = 0.0
    avg_ticket: float = 0.0
    total_valor_liberado: float = 0.0
    valor_liberado_ativos: float = 0.0
    valor_liberado_convertidos: float = 0.0
    valor_liberado_perdidos: float = 0.0
    avg_first_contact_minutes: Optional[float] = None
    avg_resolution_hours: Optional[float] = None
    sla_compliance_rate: float = 100.0
    total_sla_breaches: int = 0


class AnalyticsTimelinePoint(BaseModel):
    date: str
    label: str
    total: int = 0
    converted: int = 0
    lost: int = 0
    valor_liberado: float = 0.0


class AnalyticsFunnelStage(BaseModel):
    stage: str
    label: str
    count: int = 0
    percentage: float = 0.0


class AnalyticsLossReason(BaseModel):
    name: str
    category: Optional[str] = None
    count: int = 0
    percentage: float = 0.0


class AnalyticsChannelItem(BaseModel):
    channel: str
    total: int = 0
    converted: int = 0
    lost: int = 0
    conversion_rate: float = 0.0
    valor_liberado: float = 0.0


class AnalyticsBankItem(BaseModel):
    banco: str
    total: int = 0
    converted: int = 0
    valor_liberado: float = 0.0
    avg_ticket: float = 0.0


class AnalyticsUnitItem(BaseModel):
    unit_id: Optional[str] = None
    unit_name: str
    total: int = 0
    converted: int = 0
    conversion_rate: float = 0.0
    valor_liberado: float = 0.0
    sla_breaches: int = 0


class AnalyticsSlaBreakdown(BaseModel):
    first_contact_timeout: int = 0
    disposition_timeout: int = 0
    reallocated: int = 0
    marked_expired: int = 0


class DashboardAnalyticsResponse(BaseModel):
    summary: AnalyticsSummary
    timeline: List[AnalyticsTimelinePoint]
    funnel: List[AnalyticsFunnelStage]
    loss_reasons: List[AnalyticsLossReason]
    by_channel: List[AnalyticsChannelItem]
    by_bank: List[AnalyticsBankItem]
    by_unit: List[AnalyticsUnitItem]
    sla_breakdown: AnalyticsSlaBreakdown
