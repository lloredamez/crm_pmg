from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.user import User
from app.models.bank import Bank
from app.models.mercantil_agency import MercantilAgency
from app.schemas.bank import BankResponse
from app.schemas.mercantil_agency import (
    MercantilAgencyCreate,
    MercantilAgencyResponse,
    MercantilAgencyUpdate,
)

router = APIRouter(prefix="/banks", tags=["Bancos"])

@router.get("", response_model=List[BankResponse])
async def list_banks(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Lista as instituições bancárias ativas cadastradas no sistema ordenadas por código e nome."""
    query = select(Bank).where(Bank.is_active == True).order_by(Bank.code.asc(), Bank.name.asc())
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/mercantil-agencies", response_model=List[MercantilAgencyResponse])
async def list_mercantil_agencies(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Lista as agências do Banco Mercantil ativas ordenadas por UF, cidade e nome."""
    query = (
        select(MercantilAgency)
        .where(MercantilAgency.is_active == True)
        .order_by(MercantilAgency.uf.asc(), MercantilAgency.cidade.asc(), MercantilAgency.nome_agencia.asc())
    )
    result = await db.execute(query)
    return result.scalars().all()


def _clean_optional_str(value: Optional[str], upper: bool = False) -> Optional[str]:
    """Normaliza strings opcionais removendo espaços extras e convertendo vazio para None."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    return cleaned.upper() if upper else cleaned


@router.post("/mercantil-agencies", response_model=MercantilAgencyResponse, status_code=status.HTTP_201_CREATED)
async def create_mercantil_agency(
    agency_in: MercantilAgencyCreate,
    current_user: User = Depends(require_roles(["admin"])),
    db: AsyncSession = Depends(get_db)
):
    """Cria uma nova agência do Banco Mercantil."""
    numero_agencia = agency_in.numero_agencia.strip()
    nome_agencia = agency_in.nome_agencia.strip()
    if not numero_agencia or not nome_agencia:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Número e nome da agência são obrigatórios."
        )

    existing = await db.execute(
        select(MercantilAgency).where(MercantilAgency.numero_agencia == numero_agencia)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Já existe uma agência cadastrada com este número."
        )

    agency = MercantilAgency(
        numero_agencia=numero_agencia,
        nome_agencia=nome_agencia,
        endereco=_clean_optional_str(agency_in.endereco),
        bairro=_clean_optional_str(agency_in.bairro),
        cidade=_clean_optional_str(agency_in.cidade),
        uf=_clean_optional_str(agency_in.uf, upper=True),
        is_active=agency_in.is_active,
    )
    db.add(agency)
    try:
        await db.commit()
        await db.refresh(agency)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Não foi possível cadastrar a agência. Verifique os dados informados."
        )
    return agency


@router.put("/mercantil-agencies/{agency_id}", response_model=MercantilAgencyResponse)
async def update_mercantil_agency(
    agency_id: UUID,
    agency_in: MercantilAgencyUpdate,
    current_user: User = Depends(require_roles(["admin"])),
    db: AsyncSession = Depends(get_db)
):
    """Atualiza os dados de uma agência do Banco Mercantil existente."""
    result = await db.execute(select(MercantilAgency).where(MercantilAgency.id == agency_id))
    agency = result.scalar_one_or_none()
    if not agency:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agência do Banco Mercantil não encontrada."
        )

    if agency_in.numero_agencia is not None:
        numero_agencia = agency_in.numero_agencia.strip()
        if not numero_agencia:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Número da agência não pode ser vazio."
            )
        if numero_agencia != agency.numero_agencia:
            duplicate = await db.execute(
                select(MercantilAgency).where(
                    MercantilAgency.numero_agencia == numero_agencia,
                    MercantilAgency.id != agency_id,
                )
            )
            if duplicate.scalar_one_or_none():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Já existe outra agência cadastrada com este número."
                )
        agency.numero_agencia = numero_agencia

    if agency_in.nome_agencia is not None:
        nome_agencia = agency_in.nome_agencia.strip()
        if not nome_agencia:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Nome da agência não pode ser vazio."
            )
        agency.nome_agencia = nome_agencia

    if "endereco" in agency_in.model_fields_set:
        agency.endereco = _clean_optional_str(agency_in.endereco)
    if "bairro" in agency_in.model_fields_set:
        agency.bairro = _clean_optional_str(agency_in.bairro)
    if "cidade" in agency_in.model_fields_set:
        agency.cidade = _clean_optional_str(agency_in.cidade)
    if "uf" in agency_in.model_fields_set:
        agency.uf = _clean_optional_str(agency_in.uf, upper=True)
    if agency_in.is_active is not None:
        agency.is_active = agency_in.is_active

    try:
        await db.commit()
        await db.refresh(agency)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Não foi possível atualizar a agência. Verifique os dados informados."
        )
    return agency

