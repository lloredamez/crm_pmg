from typing import Optional
from uuid import UUID
from pydantic import BaseModel, Field


class MercantilAgencyBase(BaseModel):
    numero_agencia: str = Field(..., min_length=1, max_length=20)
    nome_agencia: str = Field(..., min_length=1, max_length=255)
    endereco: Optional[str] = Field(None, max_length=255)
    bairro: Optional[str] = Field(None, max_length=120)
    cidade: Optional[str] = Field(None, max_length=120)
    uf: Optional[str] = Field(None, max_length=10)
    is_active: bool = Field(default=True)


class MercantilAgencyCreate(MercantilAgencyBase):
    pass


class MercantilAgencyUpdate(BaseModel):
    numero_agencia: Optional[str] = Field(None, min_length=1, max_length=20)
    nome_agencia: Optional[str] = Field(None, min_length=1, max_length=255)
    endereco: Optional[str] = Field(None, max_length=255)
    bairro: Optional[str] = Field(None, max_length=120)
    cidade: Optional[str] = Field(None, max_length=120)
    uf: Optional[str] = Field(None, max_length=10)
    is_active: Optional[bool] = None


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
