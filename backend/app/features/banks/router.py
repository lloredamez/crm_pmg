from typing import List
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.models.bank import Bank
from app.models.mercantil_agency import MercantilAgency
from app.schemas.bank import BankResponse
from app.schemas.mercantil_agency import MercantilAgencyResponse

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

