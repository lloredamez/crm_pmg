from typing import Optional
from uuid import UUID
from pydantic import BaseModel


class MercantilAgencyResponse(BaseModel):
    id: UUID
    numero_agencia: str
    nome_agencia: str
    endereco: Optional[str] = None
    bairro: Optional[str] = None
    cidade: Optional[str] = None
    uf: Optional[str] = None
    is_active: bool

    class Config:
        from_attributes = True
