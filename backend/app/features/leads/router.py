from datetime import date
import math
from uuid import UUID
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.user import User
from app.schemas.lead import (
    LeadCreate,
    LeadResponse,
    LeadPaginationResponse,
    LeadUpdateStatus,
    LeadUpdateDetails,
    LeadReassign,
    BulkReassignRequest
)
from app.schemas.sla_breach import SlaBreachResponse, SlaBreachPaginationResponse
from app.schemas.lead_history import LeadHistoryItem
from app.schemas.performance import (
    AttendantPerformanceResponse,
    AttendantPerformanceItem,
    DashboardAnalyticsResponse,
)
from app.features.leads.service import LeadService


router = APIRouter(prefix="/leads", tags=["Leads"])

@router.get("/performance", response_model=AttendantPerformanceResponse)
async def get_attendant_performance(
    year: Optional[int] = Query(None),
    month: Optional[int] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    unit_id: Optional[UUID] = Query(None),
    channel: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    service = LeadService(db)
    items = await service.get_attendant_performance(
        year=year,
        month=month,
        start_date=start_date,
        end_date=end_date,
        unit_id=unit_id,
        channel=channel,
        current_user=current_user
    )
    return AttendantPerformanceResponse(
        items=items,
        total_attendants=len(items)
    )


@router.get("/analytics", response_model=DashboardAnalyticsResponse)
async def get_dashboard_analytics(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    unit_id: Optional[UUID] = Query(None),
    channel: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="start_date não pode ser maior que end_date"
        )
    service = LeadService(db)
    return await service.get_dashboard_analytics(
        start_date=start_date,
        end_date=end_date,
        unit_id=unit_id,
        channel=channel,
        current_user=current_user
    )

@router.get("/sla-breaches", response_model=SlaBreachPaginationResponse)
async def list_sla_breaches(
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100),
    attendant_id: Optional[UUID] = Query(None),
    unit_id: Optional[UUID] = Query(None),
    breach_type: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    # Se atendente, restringe a visualização apenas às suas próprias quebras de SLA
    if current_user.role == "attendant":
        attendant_id = current_user.id
    elif current_user.role == "supervisor" and current_user.unit_id:
        unit_id = current_user.unit_id

    service = LeadService(db)
    items, total = await service.list_sla_breaches(
        page=page,
        limit=limit,
        attendant_id=attendant_id,
        unit_id=unit_id,
        breach_type=breach_type
    )
    pages = math.ceil(total / limit) if total > 0 else 1
    return SlaBreachPaginationResponse(
        items=items,
        total=total,
        page=page,
        limit=limit,
        pages=pages
    )

@router.post("", response_model=LeadResponse, status_code=status.HTTP_201_CREATED)
async def create_lead(
    lead_in: LeadCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    service = LeadService(db)
    return await service.create_and_assign_lead(lead_in)


@router.get("", response_model=LeadPaginationResponse)
async def list_leads(
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=1000),
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    attendant_id: Optional[UUID] = Query(None),
    unit_id: Optional[UUID] = Query(None),
    banco: Optional[str] = Query(None),
    tabela: Optional[str] = Query(None),
    disposition: Optional[str] = Query(None),
    channel: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=400,
            detail="start_date não pode ser maior que end_date"
        )
    service = LeadService(db)
    leads, total = await service.list_leads(
        page=page,
        limit=limit,
        status_filter=status,
        search=search,
        attendant_id=attendant_id,
        unit_id=unit_id,
        banco_filter=banco,
        tabela_filter=tabela,
        disposition_filter=disposition,
        channel_filter=channel,
        start_date=start_date,
        end_date=end_date,
        current_user=current_user
    )
    pages = math.ceil(total / limit) if total > 0 else 1
    return LeadPaginationResponse(
        items=leads,
        total=total,
        page=page,
        limit=limit,
        pages=pages
    )

@router.get("/{lead_id}", response_model=LeadResponse)
async def get_lead(
    lead_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    service = LeadService(db)
    lead = await service.get_lead_by_id(lead_id, current_user=current_user)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead não encontrado")
    return lead

@router.patch("/{lead_id}/status", response_model=LeadResponse)
async def update_lead_status(
    lead_id: UUID,
    status_in: LeadUpdateStatus,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    service = LeadService(db)
    lead = await service.update_status(lead_id, status_in.status, current_user=current_user)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead não encontrado")
    return lead

@router.patch("/{lead_id}/details", response_model=LeadResponse)
async def update_lead_details(
    lead_id: UUID,
    details_in: LeadUpdateDetails,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    service = LeadService(db)
    lead = await service.update_details(lead_id, details_in, current_user=current_user)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead não encontrado")
    return lead

@router.post("/{lead_id}/reveal", response_model=LeadResponse)
async def reveal_lead(
    lead_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.role in ["manager", "supervisor"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Gerentes e supervisores não podem revelar dados de leads")
    service = LeadService(db)
    lead = await service.reveal_lead(lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead não encontrado")
    return lead

@router.post("/{lead_id}/reassign", response_model=LeadResponse)
async def reassign_lead(
    lead_id: UUID,
    reassign_in: LeadReassign,
    current_user: User = Depends(require_roles(["admin", "manager", "supervisor"])),
    db: AsyncSession = Depends(get_db)
):
    service = LeadService(db)
    lead = await service.reassign_lead(
        lead_id,
        reassign_in.attendant_id,
        reason="manually_reassigned",
        assigned_by=current_user,
    )
    if not lead:
        raise HTTPException(status_code=404, detail="Lead não encontrado")
    return lead

@router.post("/bulk-reassign", status_code=status.HTTP_200_OK)
async def bulk_reassign_leads(
    bulk_in: BulkReassignRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["admin", "manager", "supervisor"]))
):
    service = LeadService(db)
    reassigned_count = 0
    for lead_id in bulk_in.lead_ids:
        lead = await service.reassign_lead(
            lead_id,
            bulk_in.attendant_id,
            reason="bulk_manually_reassigned",
            assigned_by=current_user,
        )
        if lead:
            reassigned_count += 1
    return {"message": f"{reassigned_count} leads reatribuídos com sucesso"}

@router.get("/{lead_id}/history", response_model=List[LeadHistoryItem])
async def get_lead_history(
    lead_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    service = LeadService(db)
    lead = await service.get_lead_by_id(lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead não encontrado")
    return await service.get_lead_history(lead_id)

@router.post("/{lead_id}/claim", response_model=LeadResponse)
async def claim_lead(
    lead_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    service = LeadService(db)
    return await service.claim_lead(lead_id, current_user)

