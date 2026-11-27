import os
import re
import math
import logging
from uuid import UUID
from datetime import datetime, timezone
from typing import Optional, List, Tuple
import httpx
from sqlalchemy import select, func, or_, desc
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.simulation_lead import SimulationLead
from app.models.simulation_product import SimulationProduct
from app.models.simulation_offer import SimulationOffer
from app.models.simulation_offer_history import SimulationOfferHistory
from app.models.simulation_proposal_stage import SimulationProposalStage
from app.models.simulation_lead_data import SimulationLeadData
from app.models.user import User
from app.schemas.simulation import (
    SimulationCreate,
    SimulationQuoteCreate,
    SimulationUpdate,
    SimulationResponse,
    SimulationProductResponse,
    SimulationOfferResponse,
    SimulationOfferHistoryResponse,
    SimulationProposalStageCreate,
    SimulationProposalStageResponse,
    SimulationLeadDataResponse,
    SimulationLeadDataUpdate
)

logger = logging.getLogger(__name__)

def _format_cpf(clean_cpf: str) -> str:
    if len(clean_cpf) == 11:
        return f"{clean_cpf[:3]}.{clean_cpf[3:6]}.{clean_cpf[6:9]}-{clean_cpf[9:]}"
    return clean_cpf

def _clean_cpf(cpf_str: str) -> str:
    return re.sub(r"\D", "", cpf_str or "")

def _clean_phone(phone_str: Optional[str]) -> str:
    cleaned = re.sub(r"\D", "", phone_str or "")
    if cleaned.startswith("55") and len(cleaned) in (12, 13):
        cleaned = cleaned[2:]
    return cleaned

def _format_phone(clean_phone: str) -> str:
    if len(clean_phone) == 11:
        return f"({clean_phone[:2]}) {clean_phone[2:7]}-{clean_phone[7:]}"
    elif len(clean_phone) == 10:
        return f"({clean_phone[:2]}) {clean_phone[2:6]}-{clean_phone[6:]}"
    return clean_phone

def _get_simulation_webhook_url() -> Optional[str]:
    """Obtém a URL do webhook das configurações ou lê diretamente do arquivo .env."""
    url = settings.SIMULATION_WEBHOOK_URL or os.getenv("SIMULATION_WEBHOOK_URL")
    if url and url.strip():
        return url.strip()

    # Fallback dinâmico para garantir leitura imediata sem necessidade de restart de container
    for env_path in [".env", "../.env", "/app/.env", "/home/raul/project/crm_leads/.env"]:
        if os.path.exists(env_path):
            try:
                with open(env_path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("SIMULATION_WEBHOOK_URL="):
                            val = line.split("=", 1)[1].strip().strip('"').strip("'")
                            if val:
                                return val
            except Exception:
                pass
    return None

class SimulationService:
    def __init__(self, db: AsyncSession):
        self.db = db

    def _to_response(self, lead: SimulationLead) -> SimulationResponse:
        attendant_name = lead.current_attendant.name if lead.current_attendant else None
        unit_name = lead.unit.name if lead.unit else None
        notes_val = lead.notes

        # Mapeamento do histórico de simulações / propostas do lead
        lead_products = getattr(lead, "products", None) or []
        product_code_by_id = {str(p.id): p.produto_id for p in lead_products}
        offers_by_product: dict = {}

        offers_list: List[SimulationOfferResponse] = []
        latest_offer: Optional[SimulationOffer] = None
        if lead.offers:
            # Já ordenadas desc por created_at pelo relationship
            latest_offer = lead.offers[0]
            for o in lead.offers:
                att_name = o.attendant.name if o.attendant else None
                hist_items: List[SimulationOfferHistoryResponse] = []
                if getattr(o, "history", None):
                    for h in o.history:
                        hist_items.append(
                            SimulationOfferHistoryResponse(
                                id=h.id,
                                simulation_offer_id=h.simulation_offer_id,
                                simulation_lead_id=h.simulation_lead_id,
                                action=h.action,
                                user_id=h.user_id,
                                user_name=h.user_name,
                                custom_fields=h.custom_fields,
                                created_at=h.created_at,
                            )
                        )
                prod_code = (
                    product_code_by_id.get(str(o.simulation_product_id))
                    if o.simulation_product_id
                    else (o.custom_fields or {}).get("produto_id")
                )
                offer_resp = SimulationOfferResponse(
                    id=o.id,
                    simulation_lead_id=o.simulation_lead_id,
                    simulation_product_id=o.simulation_product_id,
                    produto_id=prod_code,
                    attendant_id=o.attendant_id,
                    attendant_name=att_name,
                    id_condicao_financiamento=o.id_condicao_financiamento,
                    valor_bruto=o.valor_bruto,
                    valor_liberado=o.valor_liberado,
                    parcela=o.parcela,
                    quantidade_parcelas=o.parcela,
                    valor_parcela=o.valor_parcela,
                    taxa_juros=o.taxa_juros,
                    status=o.status or "pending",
                    custom_fields=o.custom_fields,
                    created_at=o.created_at,
                    updated_at=o.updated_at,
                    history=hist_items,
                )
                offers_list.append(offer_resp)
                if o.simulation_product_id:
                    pid_key = str(o.simulation_product_id)
                    offers_by_product.setdefault(pid_key, []).append(offer_resp)

        products_list: List[SimulationProductResponse] = []
        for p in lead_products:
            p_offers = offers_by_product.get(str(p.id), [])
            products_list.append(
                SimulationProductResponse(
                    id=p.id,
                    simulation_lead_id=p.simulation_lead_id,
                    produto_id=p.produto_id,
                    nome_produto=p.nome_produto,
                    prazo_maximo=p.prazo_maximo,
                    valor_bruto_maximo=p.valor_bruto_maximo,
                    valor_liberado_maximo=p.valor_liberado_maximo,
                    valor_parcela_maximo=p.valor_parcela_maximo,
                    numero_beneficio=p.numero_beneficio,
                    especie_beneficio=p.especie_beneficio,
                    observacao=p.observacao,
                    created_at=p.created_at,
                    updated_at=p.updated_at,
                    offers=p_offers,
                    total_offers=len(p_offers),
                )
            )

        cadastral_resp = None
        if getattr(lead, "cadastral_data", None):
            c = lead.cadastral_data
            cadastral_resp = SimulationLeadDataResponse(
                id=c.id,
                simulation_lead_id=c.simulation_lead_id,
                data_nascimento=c.data_nascimento,
                sexo=c.sexo,
                estado_civil=c.estado_civil,
                nome_mae=c.nome_mae,
                numero_referencial_ipc=c.numero_referencial_ipc,
                valor_renda=c.valor_renda,
                cep=c.cep,
                tipo_logradouro=c.tipo_logradouro,
                logradouro=c.logradouro,
                numero=c.numero,
                bairro=c.bairro,
                cidade=c.cidade,
                uf=c.uf,
                ddd_celular=c.ddd_celular,
                numero_celular=c.numero_celular,
                email=c.email,
                tipo_documento=c.tipo_documento,
                numero_documento=c.numero_documento,
                orgao_emissor=c.orgao_emissor,
                uf_orgao_emissor=c.uf_orgao_emissor,
                data_emissao=c.data_emissao,
                banco_numero=c.banco_numero,
                banco_nome=c.banco_nome,
                agencia=c.agencia,
                conta=c.conta,
                conta_digito=c.conta_digito,
                agencia_mercantil=c.agencia_mercantil,
                created_at=c.created_at,
                updated_at=c.updated_at,
            )

        # Campos de status e metadados adicionais
        sim_status = latest_offer.status if latest_offer and latest_offer.status else (lead.simulation_status or "pending")
        primary_product = lead_products[0] if lead_products else None

        return SimulationResponse(
            id=lead.id,
            name=lead.name or "Aguardando simulação...",
            cpf=lead.cpf,
            phone=lead.phone,
            proposta_prospect_id=lead.proposta_prospect_id,
            produto_id=primary_product.produto_id if primary_product else None,
            ProdutoId=primary_product.produto_id if primary_product else None,
            nome_produto=primary_product.nome_produto if primary_product else None,
            NomeProduto=primary_product.nome_produto if primary_product else None,
            valor_bruto_maximo=primary_product.valor_bruto_maximo if primary_product else None,
            margem=primary_product.valor_bruto_maximo if primary_product else None,
            prazo=primary_product.prazo_maximo if primary_product else None,
            prazo_maximo=primary_product.prazo_maximo if primary_product else None,
            valor_liberado_maximo=primary_product.valor_liberado_maximo if primary_product else None,
            valor_parcela_maximo=primary_product.valor_parcela_maximo if primary_product else None,
            valor_liberado=primary_product.valor_liberado_maximo if primary_product else None,
            quantidade_parcelas=primary_product.prazo_maximo if primary_product else None,
            valor_parcela=primary_product.valor_parcela_maximo if primary_product else None,
            notes=notes_val,
            observacoes=notes_val,
            simulation_status=sim_status,
            status=lead.status,
            current_attendant_id=lead.current_attendant_id,
            attendant_name=attendant_name,
            unit_id=lead.unit_id,
            unit_name=unit_name,
            webhook_sent_at=lead.webhook_sent_at,
            created_at=lead.created_at,
            custom_fields=lead.custom_fields,
            offers=offers_list,
            total_offers=len(offers_list),
            products=products_list,
            cadastral_data=cadastral_resp,
            proposal_stages=[
                SimulationProposalStageResponse(
                    id=st.id,
                    simulation_lead_id=st.simulation_lead_id,
                    simulation_offer_id=st.simulation_offer_id,
                    stage_code=st.stage_code,
                    title=st.title,
                    status=st.status,
                    description=st.description,
                    proposal_number=st.proposal_number,
                    custom_fields=st.custom_fields,
                    created_at=st.created_at,
                    updated_at=st.updated_at,
                )
                for st in (getattr(lead, "proposal_stages", None) or [])
            ],
        )

    async def _upsert_product(
        self,
        lead: SimulationLead,
        produto_id: str,
        now: datetime,
        nome_produto: Optional[str] = None,
        valor_bruto_maximo: Optional[float] = None,
        valor_liberado_maximo: Optional[float] = None,
        prazo_maximo: Optional[int] = None,
        valor_parcela_maximo: Optional[float] = None,
        numero_beneficio: Optional[str] = None,
        especie_beneficio: Optional[str] = None,
        observacao: Optional[str] = None,
    ) -> SimulationProduct:
        clean_prod_id = str(produto_id).strip() or "default"
        existing: Optional[SimulationProduct] = None
        for p in (getattr(lead, "products", None) or []):
            if str(p.produto_id).strip() == clean_prod_id:
                existing = p
                break

        clean_obs = observacao.strip() if isinstance(observacao, str) and observacao.strip() else None
        clean_num_ben = numero_beneficio.strip() if isinstance(numero_beneficio, str) and numero_beneficio.strip() else None
        clean_esp_ben = especie_beneficio.strip() if isinstance(especie_beneficio, str) and especie_beneficio.strip() else None

        if not existing:
            existing = SimulationProduct(
                simulation_lead_id=lead.id,
                produto_id=clean_prod_id,
                nome_produto=nome_produto.strip() if isinstance(nome_produto, str) and nome_produto.strip() else None,
                valor_bruto_maximo=valor_bruto_maximo,
                valor_liberado_maximo=valor_liberado_maximo,
                prazo_maximo=prazo_maximo,
                valor_parcela_maximo=valor_parcela_maximo,
                numero_beneficio=clean_num_ben,
                especie_beneficio=clean_esp_ben,
                observacao=clean_obs,
                created_at=now,
                updated_at=now,
            )
            self.db.add(existing)
            await self.db.flush()
            if lead.products is not None:
                lead.products.append(existing)
        else:
            if isinstance(nome_produto, str) and nome_produto.strip():
                existing.nome_produto = nome_produto.strip()
            if valor_bruto_maximo is not None:
                existing.valor_bruto_maximo = float(valor_bruto_maximo)
            if valor_liberado_maximo is not None:
                existing.valor_liberado_maximo = float(valor_liberado_maximo)
            if prazo_maximo is not None:
                existing.prazo_maximo = int(prazo_maximo)
            if valor_parcela_maximo is not None:
                existing.valor_parcela_maximo = float(valor_parcela_maximo)
            if numero_beneficio is not None:
                existing.numero_beneficio = clean_num_ben
            if especie_beneficio is not None:
                existing.especie_beneficio = clean_esp_ben
            if observacao is not None:
                existing.observacao = clean_obs
            existing.updated_at = now

        return existing

    async def create_simulation(self, current_user: User, data: SimulationCreate) -> SimulationResponse:
        clean_cpf = _clean_cpf(data.cpf)
        if not clean_cpf or len(clean_cpf) != 11:
            raise ValueError("CPF inválido. Deve conter 11 dígitos numéricos.")

        clean_phone = _clean_phone(data.phone) if data.phone else ""
        if clean_phone and len(clean_phone) not in (10, 11):
            raise ValueError("Número de celular inválido. Deve conter DDD e 8 ou 9 dígitos.")
        formatted_phone = _format_phone(clean_phone) if clean_phone else (data.phone.strip() if data.phone else "")

        formatted_cpf = _format_cpf(clean_cpf)
        now = datetime.now(timezone.utc)
        notes_val = (data.notes or data.observacoes or "").strip() or None

        # 1. Regra de compartilhamento: verificar se já existe lead cadastrado com este CPF
        query_existing = (
            select(SimulationLead)
            .options(
                selectinload(SimulationLead.current_attendant),
                selectinload(SimulationLead.unit),
                selectinload(SimulationLead.cadastral_data),
                selectinload(SimulationLead.products),
                selectinload(SimulationLead.offers).selectinload(SimulationOffer.attendant),
                selectinload(SimulationLead.proposal_stages)
            )
            .where(or_(SimulationLead.cpf == clean_cpf, SimulationLead.cpf == formatted_cpf))
        )
        res_existing = await self.db.execute(query_existing)
        lead = res_existing.scalars().first()

        if lead:
            # Reaproveita o cadastro do lead existente
            if formatted_phone and not lead.phone:
                lead.phone = formatted_phone
            if notes_val:
                lead.notes = f"{lead.notes}\n[{current_user.name}]: {notes_val}" if lead.notes else notes_val
            lead.updated_at = now
            logger.info(f"CPF {clean_cpf} já existente. Reaproveitando lead {lead.id} para nova cotação do atendente {current_user.name}")
        else:
            # Cria novo lead para este cliente
            lead = SimulationLead(
                name="Aguardando simulação...",
                cpf=formatted_cpf,
                phone=formatted_phone,
                notes=notes_val,
                simulation_status="pending",
                status="assigned",
                current_attendant_id=current_user.id,
                unit_id=current_user.unit_id,
                created_at=now,
                updated_at=now
            )
            self.db.add(lead)
            await self.db.flush()

        # 2. Disparo do Webhook externo configurado no .env
        webhook_url = _get_simulation_webhook_url()
        if webhook_url:
            webhook_payload = {
                "event": "simulation_created",
                "lead_id": str(lead.id),
                "cpf": clean_cpf,
                "cpf_formatted": formatted_cpf,
                "phone": lead.phone or formatted_phone,
                "phone_clean": clean_phone,
                "notes": notes_val,
                "attendant_id": str(current_user.id),
                "attendant_name": current_user.name,
                "unit_id": str(current_user.unit_id) if current_user.unit_id else None,
                "created_at": now.isoformat()
            }
            logger.info(f"Disparando webhook de simulação para: {webhook_url} | Payload: {webhook_payload}")
            try:
                headers = {
                    "Content-Type": "application/json",
                    "User-Agent": "CRM-Leads/1.0"
                }
                async with httpx.AsyncClient(timeout=15.0, verify=False) as client:
                    resp = await client.post(webhook_url, json=webhook_payload, headers=headers)
                    logger.info(f"Resposta do webhook de simulação para {lead.id}: HTTP {resp.status_code} - {resp.text[:300]}")
                    if resp.is_success:
                        lead.webhook_sent_at = datetime.now(timezone.utc)
                    else:
                        logger.warning(f"Webhook de simulação retornou status HTTP {resp.status_code}: {resp.text}")
            except Exception as e:
                logger.error(f"Falha ao enviar webhook de simulação para {webhook_url}: {e}", exc_info=True)
        else:
            logger.warning(f"SIMULATION_WEBHOOK_URL não encontrada no ambiente ou .env. Webhook NÃO disparado para o lead {lead.id}.")

        await self.db.commit()

        # Recarregar relacionamentos para serialização
        query = (
            select(SimulationLead)
            .options(
                selectinload(SimulationLead.current_attendant),
                selectinload(SimulationLead.unit),
                selectinload(SimulationLead.cadastral_data),
                selectinload(SimulationLead.products),
                selectinload(SimulationLead.offers).selectinload(SimulationOffer.attendant),
                selectinload(SimulationLead.proposal_stages)
            )
            .where(SimulationLead.id == lead.id)
        )
        lead_res = await self.db.execute(query)
        lead_loaded = lead_res.scalar_one()

        response = self._to_response(lead_loaded)

        # Notificar via WebSocket
        try:
            from app.core.socket_manager import sio
            await sio.emit("simulation:created", {
                "id": str(lead_loaded.id),
                "offer_id": str(new_offer.id),
                "cpf": lead_loaded.cpf,
                "phone": lead_loaded.phone,
                "notes": lead_loaded.notes,
                "attendant_id": str(current_user.id),
                "attendant_name": current_user.name,
                "simulation_status": "pending",
                "total_offers": response.total_offers,
                "created_at": lead_loaded.created_at.isoformat()
            })
        except Exception as e:
            logger.warning(f"Falha ao emitir socket simulation:created: {e}")

        return response

    async def update_cadastral_data(
        self,
        lead_id: UUID,
        current_user: User,
        data: SimulationLeadDataUpdate
    ) -> SimulationResponse:
        """Atualiza ou cria os dados cadastrais (pessoal, endereço, contato, documento) de uma simulação."""
        query = (
            select(SimulationLead)
            .options(
                selectinload(SimulationLead.current_attendant),
                selectinload(SimulationLead.unit),
                selectinload(SimulationLead.cadastral_data),
                selectinload(SimulationLead.products),
                selectinload(SimulationLead.offers).selectinload(SimulationOffer.attendant),
                selectinload(SimulationLead.proposal_stages)
            )
            .where(SimulationLead.id == lead_id)
        )
        res = await self.db.execute(query)
        lead = res.scalar_one_or_none()
        if not lead:
            raise LookupError(f"Simulação não encontrada para o ID: {lead_id}")

        now = datetime.now(timezone.utc)
        cad_record = lead.cadastral_data
        if not cad_record:
            cad_record = SimulationLeadData(
                simulation_lead_id=lead.id,
                created_at=now,
                updated_at=now
            )
            self.db.add(cad_record)

        update_dict = data.model_dump(exclude_unset=True)
        for field, val in update_dict.items():
            if hasattr(cad_record, field):
                if isinstance(val, str):
                    val = val.strip()
                setattr(cad_record, field, val)

        cad_record.updated_at = now
        lead.updated_at = now
        await self.db.commit()

        # Recarregar relacionamentos atualizados
        res_reloaded = await self.db.execute(query)
        lead_loaded = res_reloaded.scalar_one()

        response = self._to_response(lead_loaded)

        # Notificar via WebSocket em tempo real
        try:
            from app.core.socket_manager import sio
            await sio.emit("simulation:updated", {
                "id": str(lead_loaded.id),
                "name": lead_loaded.name,
                "cpf": lead_loaded.cpf,
                "phone": lead_loaded.phone,
                "notes": lead_loaded.notes,
                "simulation_status": lead_loaded.simulation_status,
                "total_offers": response.total_offers,
                "offers": [o.model_dump(mode="json") for o in response.offers],
                "products": [p.model_dump(mode="json") for p in response.products],
                "cadastral_data": response.cadastral_data.model_dump(mode="json") if response.cadastral_data else None,
                "current_attendant_id": str(lead_loaded.current_attendant_id) if lead_loaded.current_attendant_id else None
            })
        except Exception as e:
            logger.warning(f"Falha ao emitir socket simulation:updated: {e}")

        return response

    async def request_quotation(
        self,
        lead_id: UUID,
        current_user: User,
        data: SimulationQuoteCreate
    ) -> SimulationResponse:
        query = (
            select(SimulationLead)
            .options(
                selectinload(SimulationLead.current_attendant),
                selectinload(SimulationLead.unit),
                selectinload(SimulationLead.cadastral_data),
                selectinload(SimulationLead.products),
                selectinload(SimulationLead.offers).selectinload(SimulationOffer.attendant),
                selectinload(SimulationLead.proposal_stages)
            )
            .where(SimulationLead.id == lead_id)
        )
        result = await self.db.execute(query)
        lead = result.scalars().first()
        if not lead:
            raise LookupError("Lead de simulação não encontrado.")

        tipo = data.tipo_simulacao.strip().lower()
        if tipo not in ("valor_emprestimo", "valor_parcela"):
            raise ValueError("tipo_simulacao deve ser 'valor_emprestimo' ou 'valor_parcela'.")

        valor = float(data.valor_simulado)
        if valor <= 0:
            raise ValueError("O valor a ser simulado deve ser maior que zero.")

        now = datetime.now(timezone.utc)
        target_product: Optional[SimulationProduct] = None
        if data.simulation_product_id:
            for p in (lead.products or []):
                if str(p.id) == str(data.simulation_product_id):
                    target_product = p
                    break
        if not target_product and data.produto_id:
            clean_req_prod = data.produto_id.strip()
            for p in (lead.products or []):
                if str(p.produto_id).strip() == clean_req_prod:
                    target_product = p
                    break
            if not target_product:
                target_product = await self._upsert_product(lead=lead, produto_id=clean_req_prod, now=now)
        if not target_product and lead.products:
            target_product = lead.products[0]

        if target_product and target_product.valor_liberado_maximo is not None and target_product.valor_liberado_maximo <= 0:
            raise ValueError("Não é possível solicitar cotação: o Valor Máx. Liberado deste produto é zero.")

        product_id = (
            target_product.produto_id
            if target_product
            else (data.produto_id.strip() if data.produto_id else None)
        )

        # Cria nova oferta pendente vinculada ao atendente e ao produto
        v_liberado = valor if tipo == "valor_emprestimo" else None
        v_parcela = valor if tipo == "valor_parcela" else None

        new_offer = SimulationOffer(
            simulation_lead_id=lead.id,
            simulation_product_id=target_product.id if target_product else None,
            attendant_id=current_user.id,
            valor_liberado=v_liberado,
            valor_parcela=v_parcela,
            status="pending",
            custom_fields={
                "tipo_simulacao": tipo,
                "valor_simulado": valor,
                "produto_id": product_id,
                "notes": data.notes
            },
            created_at=now,
            updated_at=now
        )
        self.db.add(new_offer)
        lead.updated_at = now
        await self.db.flush()

        # Registro no histórico da cotação
        creation_history = SimulationOfferHistory(
            simulation_offer_id=new_offer.id,
            simulation_lead_id=lead.id,
            action="created",
            user_id=current_user.id,
            user_name=current_user.name,
            custom_fields={
                "tipo_simulacao": tipo,
                "valor_simulado": valor,
                "notes": data.notes
            },
            created_at=now
        )
        self.db.add(creation_history)

        # Disparo do Webhook externo configurado no .env
        webhook_url = _get_simulation_webhook_url()
        if webhook_url:
            webhook_payload = {
                "event": "new_quotation",
                "lead_id": str(lead.id),
                "offer_id": str(new_offer.id),
                "produto_id": product_id,
                "tipo_simulacao": tipo,
                "valor_simulado": valor,
                "cpf": _clean_cpf(lead.cpf),
                "cpf_formatted": lead.cpf,
                "phone": lead.phone,
                "nome": lead.name,
                "attendant_id": str(current_user.id),
                "attendant_name": current_user.name,
                "unit_id": str(current_user.unit_id) if current_user.unit_id else None,
                "notes": data.notes,
                "created_at": now.isoformat()
            }
            logger.info(f"Disparando webhook de nova cotação para {webhook_url} | Payload: {webhook_payload}")
            try:
                headers = {
                    "Content-Type": "application/json",
                    "User-Agent": "CRM-Leads/1.0"
                }
                async with httpx.AsyncClient(timeout=15.0, verify=False) as client:
                    resp = await client.post(webhook_url, json=webhook_payload, headers=headers)
                    logger.info(f"Resposta webhook nova cotação {lead.id} (offer {new_offer.id}): HTTP {resp.status_code}")
                    if resp.is_success:
                        lead.webhook_sent_at = datetime.now(timezone.utc)
                    else:
                        logger.warning(f"Webhook de nova cotação retornou status HTTP {resp.status_code}: {resp.text}")
            except Exception as e:
                logger.error(f"Falha ao enviar webhook de nova cotação para {webhook_url}: {e}", exc_info=True)
        else:
            logger.warning(f"SIMULATION_WEBHOOK_URL não configurada. Webhook de nova cotação NÃO disparado para lead {lead.id}.")

        await self.db.commit()

        # Recarregar relacionamentos
        res_reloaded = await self.db.execute(query)
        lead_loaded = res_reloaded.scalar_one()

        response = self._to_response(lead_loaded)

        # Notificar via WebSocket em tempo real
        try:
            from app.core.socket_manager import sio
            await sio.emit("simulation:updated", {
                "id": str(lead_loaded.id),
                "name": lead_loaded.name,
                "cpf": lead_loaded.cpf,
                "phone": lead_loaded.phone,
                "notes": lead_loaded.notes,
                "simulation_status": lead_loaded.simulation_status,
                "total_offers": response.total_offers,
                "offers": [o.model_dump(mode="json") for o in response.offers],
                "products": [p.model_dump(mode="json") for p in response.products],
                "current_attendant_id": str(lead_loaded.current_attendant_id) if lead_loaded.current_attendant_id else None
            })
        except Exception as e:
            logger.warning(f"Falha ao emitir socket simulation:updated: {e}")

        return response

    async def reprocess_quotation(
        self,
        lead_id: UUID,
        offer_id: UUID,
        current_user: User
    ) -> SimulationResponse:
        query = (
            select(SimulationLead)
            .options(
                selectinload(SimulationLead.current_attendant),
                selectinload(SimulationLead.unit),
                selectinload(SimulationLead.cadastral_data),
                selectinload(SimulationLead.products),
                selectinload(SimulationLead.offers).selectinload(SimulationOffer.attendant),
                selectinload(SimulationLead.proposal_stages)
            )
            .where(SimulationLead.id == lead_id)
        )
        result = await self.db.execute(query)
        lead = result.scalars().first()
        if not lead:
            raise LookupError("Lead de simulação não encontrado.")

        target_offer: Optional[SimulationOffer] = None
        if lead.offers:
            for o in lead.offers:
                if str(o.id) == str(offer_id):
                    target_offer = o
                    break

        if not target_offer:
            raise LookupError("Cotação não encontrada para esta simulação.")

        if target_offer.valor_bruto is None or float(target_offer.valor_bruto) <= 0:
            raise ValueError("Não é possível reprocessar esta cotação: o Valor Bruto é zero ou nulo.")

        custom = target_offer.custom_fields or {}
        tipo = custom.get("tipo_simulacao")
        if not tipo:
            if target_offer.valor_parcela and not target_offer.valor_liberado:
                tipo = "valor_parcela"
            else:
                tipo = "valor_emprestimo"

        valor = custom.get("valor_simulado")
        if valor is None:
            valor = target_offer.valor_liberado if tipo == "valor_emprestimo" else target_offer.valor_parcela
        if valor is None:
            valor = target_offer.valor_bruto or 0.0
        try:
            valor = float(valor)
        except (ValueError, TypeError):
            valor = 0.0

        notes = custom.get("notes") or lead.notes
        target_product: Optional[SimulationProduct] = None
        if target_offer.simulation_product_id and lead.products:
            for p in lead.products:
                if str(p.id) == str(target_offer.simulation_product_id):
                    target_product = p
                    break
        product_id = (
            target_product.produto_id
            if target_product
            else (custom.get("produto_id") or (lead.products[0].produto_id if lead.products else None))
        )

        now = datetime.now(timezone.utc)
        target_offer.status = "pending"
        target_offer.updated_at = now
        lead.updated_at = now
        await self.db.flush()

        # Disparo do Webhook externo configurado no .env
        webhook_url = _get_simulation_webhook_url()
        if webhook_url:
            webhook_payload = {
                "event": "new_quotation",
                "lead_id": str(lead.id),
                "offer_id": str(target_offer.id),
                "produto_id": product_id,
                "tipo_simulacao": tipo,
                "valor_simulado": valor,
                "valor_bruto": target_offer.valor_bruto,
                "valor_liberado": target_offer.valor_liberado,
                "parcela": target_offer.parcela,
                "quantidade_parcelas": target_offer.parcela,
                "valor_parcela": target_offer.valor_parcela,
                "taxa_juros": target_offer.taxa_juros,
                "cpf": _clean_cpf(lead.cpf),
                "cpf_formatted": lead.cpf,
                "phone": lead.phone,
                "nome": lead.name,
                "attendant_id": str(current_user.id),
                "attendant_name": current_user.name,
                "unit_id": str(current_user.unit_id) if current_user.unit_id else None,
                "notes": notes,
                "created_at": now.isoformat()
            }
            logger.info(f"Disparando webhook de reprocessamento de cotação para {webhook_url} | Payload: {webhook_payload}")
            try:
                headers = {
                    "Content-Type": "application/json",
                    "User-Agent": "CRM-Leads/1.0"
                }
                async with httpx.AsyncClient(timeout=15.0, verify=False) as client:
                    resp = await client.post(webhook_url, json=webhook_payload, headers=headers)
                    logger.info(f"Resposta webhook reprocessamento cotação {lead.id} (offer {target_offer.id}): HTTP {resp.status_code}")
                    if resp.is_success:
                        lead.webhook_sent_at = datetime.now(timezone.utc)
                    else:
                        logger.warning(f"Webhook de reprocessamento cotação retornou status HTTP {resp.status_code}: {resp.text}")
            except Exception as e:
                logger.error(f"Falha ao enviar webhook de reprocessamento de cotação para {webhook_url}: {e}", exc_info=True)
        else:
            logger.warning(f"SIMULATION_WEBHOOK_URL não configurada. Webhook de reprocessamento cotação NÃO disparado para lead {lead.id}.")

        await self.db.commit()

        # Recarregar relacionamentos
        res_reloaded = await self.db.execute(query)
        lead_loaded = res_reloaded.scalar_one()

        response = self._to_response(lead_loaded)

        # Notificar via WebSocket em tempo real
        try:
            from app.core.socket_manager import sio
            await sio.emit("simulation:updated", {
                "id": str(lead_loaded.id),
                "name": lead_loaded.name,
                "cpf": lead_loaded.cpf,
                "phone": lead_loaded.phone,
                "notes": lead_loaded.notes,
                "simulation_status": lead_loaded.simulation_status,
                "total_offers": response.total_offers,
                "offers": [o.model_dump(mode="json") for o in response.offers],
                "products": [p.model_dump(mode="json") for p in response.products],
                "current_attendant_id": str(lead_loaded.current_attendant_id) if lead_loaded.current_attendant_id else None
            })
        except Exception as e:
            logger.warning(f"Falha ao emitir socket simulation:updated: {e}")

        return response

    async def reprocess_quotation(
        self,
        lead_id: UUID,
        offer_id: UUID,
        current_user: User
    ) -> SimulationResponse:
        query = (
            select(SimulationLead)
            .options(
                selectinload(SimulationLead.current_attendant),
                selectinload(SimulationLead.unit),
                selectinload(SimulationLead.cadastral_data),
                selectinload(SimulationLead.products),
                selectinload(SimulationLead.offers).selectinload(SimulationOffer.attendant),
                selectinload(SimulationLead.proposal_stages)
            )
            .where(SimulationLead.id == lead_id)
        )
        result = await self.db.execute(query)
        lead = result.scalars().first()
        if not lead:
            raise LookupError("Lead de simulação não encontrado.")

        target_offer: Optional[SimulationOffer] = None
        if lead.offers:
            for o in lead.offers:
                if str(o.id) == str(offer_id):
                    target_offer = o
                    break

        if not target_offer:
            raise LookupError("Cotação não encontrada para esta simulação.")

        if target_offer.valor_bruto is None or float(target_offer.valor_bruto) <= 0:
            raise ValueError("Não é possível reprocessar esta cotação: o Valor Bruto é zero ou nulo.")

        custom = target_offer.custom_fields or {}
        tipo = custom.get("tipo_simulacao")
        if not tipo:
            if target_offer.valor_parcela and not target_offer.valor_liberado:
                tipo = "valor_parcela"
            else:
                tipo = "valor_emprestimo"

        valor = custom.get("valor_simulado")
        if valor is None:
            valor = target_offer.valor_liberado if tipo == "valor_emprestimo" else target_offer.valor_parcela
        if valor is None:
            valor = target_offer.valor_bruto or 0.0
        try:
            valor = float(valor)
        except (ValueError, TypeError):
            valor = 0.0

        notes = custom.get("notes") or lead.notes
        target_product: Optional[SimulationProduct] = None
        if target_offer.simulation_product_id and lead.products:
            for p in lead.products:
                if str(p.id) == str(target_offer.simulation_product_id):
                    target_product = p
                    break
        product_id = (
            target_product.produto_id
            if target_product
            else (custom.get("produto_id") or (lead.products[0].produto_id if lead.products else None))
        )

        now = datetime.now(timezone.utc)
        target_offer.status = "pending"
        target_offer.updated_at = now
        lead.updated_at = now
        await self.db.flush()

        # Registro no histórico de reprocessamento da cotação
        reprocess_history = SimulationOfferHistory(
            simulation_offer_id=target_offer.id,
            simulation_lead_id=lead.id,
            action="reprocessed",
            user_id=current_user.id,
            user_name=current_user.name,
            custom_fields={
                "tipo_simulacao": tipo,
                "valor_simulado": valor,
                "valor_bruto": target_offer.valor_bruto,
                "valor_liberado": target_offer.valor_liberado,
                "parcela": target_offer.parcela,
                "quantidade_parcelas": target_offer.parcela,
                "valor_parcela": target_offer.valor_parcela,
                "taxa_juros": target_offer.taxa_juros,
                "notes": notes
            },
            created_at=now
        )
        self.db.add(reprocess_history)

        # Disparo do Webhook externo configurado no .env
        webhook_url = _get_simulation_webhook_url()
        if webhook_url:
            webhook_payload = {
                "event": "new_quotation",
                "lead_id": str(lead.id),
                "offer_id": str(target_offer.id),
                "produto_id": product_id,
                "tipo_simulacao": tipo,
                "valor_simulado": valor,
                "valor_bruto": target_offer.valor_bruto,
                "valor_liberado": target_offer.valor_liberado,
                "parcela": target_offer.parcela,
                "quantidade_parcelas": target_offer.parcela,
                "valor_parcela": target_offer.valor_parcela,
                "taxa_juros": target_offer.taxa_juros,
                "cpf": _clean_cpf(lead.cpf),
                "cpf_formatted": lead.cpf,
                "phone": lead.phone,
                "nome": lead.name,
                "attendant_id": str(current_user.id),
                "attendant_name": current_user.name,
                "unit_id": str(current_user.unit_id) if current_user.unit_id else None,
                "notes": notes,
                "created_at": now.isoformat()
            }
            logger.info(f"Disparando webhook de reprocessamento de cotação para {webhook_url} | Payload: {webhook_payload}")
            try:
                headers = {
                    "Content-Type": "application/json",
                    "User-Agent": "CRM-Leads/1.0"
                }
                async with httpx.AsyncClient(timeout=15.0, verify=False) as client:
                    resp = await client.post(webhook_url, json=webhook_payload, headers=headers)
                    logger.info(f"Resposta webhook reprocessamento cotação {lead.id} (offer {target_offer.id}): HTTP {resp.status_code}")
                    if resp.is_success:
                        lead.webhook_sent_at = datetime.now(timezone.utc)
                    else:
                        logger.warning(f"Webhook de reprocessamento cotação retornou status HTTP {resp.status_code}: {resp.text}")
            except Exception as e:
                logger.error(f"Falha ao enviar webhook de reprocessamento de cotação para {webhook_url}: {e}", exc_info=True)
        else:
            logger.warning(f"SIMULATION_WEBHOOK_URL não configurada. Webhook de reprocessamento cotação NÃO disparado para lead {lead.id}.")

        await self.db.commit()

        # Recarregar relacionamentos
        res_reloaded = await self.db.execute(query)
        lead_loaded = res_reloaded.scalar_one()

        response = self._to_response(lead_loaded)

        # Notificar via WebSocket em tempo real
        try:
            from app.core.socket_manager import sio
            await sio.emit("simulation:updated", {
                "id": str(lead_loaded.id),
                "name": lead_loaded.name,
                "cpf": lead_loaded.cpf,
                "phone": lead_loaded.phone,
                "notes": lead_loaded.notes,
                "simulation_status": lead_loaded.simulation_status,
                "total_offers": response.total_offers,
                "offers": [o.model_dump(mode="json") for o in response.offers],
                "products": [p.model_dump(mode="json") for p in response.products],
                "current_attendant_id": str(lead_loaded.current_attendant_id) if lead_loaded.current_attendant_id else None
            })
        except Exception as e:
            logger.warning(f"Falha ao emitir socket simulation:updated: {e}")

        return response

    async def type_proposal(
        self,
        lead_id: UUID,
        offer_id: UUID,
        current_user: User
    ) -> SimulationResponse:
        query = (
            select(SimulationLead)
            .options(
                selectinload(SimulationLead.current_attendant),
                selectinload(SimulationLead.unit),
                selectinload(SimulationLead.cadastral_data),
                selectinload(SimulationLead.products),
                selectinload(SimulationLead.offers).selectinload(SimulationOffer.attendant),
                selectinload(SimulationLead.proposal_stages)
            )
            .where(SimulationLead.id == lead_id)
        )
        result = await self.db.execute(query)
        lead = result.scalars().first()
        if not lead:
            raise LookupError("Lead de simulação não encontrado.")

        target_offer: Optional[SimulationOffer] = None
        if lead.offers:
            for o in lead.offers:
                if str(o.id) == str(offer_id):
                    target_offer = o
                    break

        if not target_offer:
            raise LookupError("Cotação não encontrada para esta simulação.")

        now = datetime.now(timezone.utc)

        # Regra de negócio: a ação de digitar fica desabilitada/bloqueada se o update da oferta tem mais de 5 minutos
        target_time = target_offer.updated_at or target_offer.created_at
        if target_time:
            if target_time.tzinfo is None:
                target_time = target_time.replace(tzinfo=timezone.utc)
            diff_seconds = (now - target_time).total_seconds()
            if diff_seconds > 300:  # 5 minutos (300s)
                raise ValueError("A digitação não pode ser realizada: a última atualização desta oferta ocorreu há mais de 5 minutos.")

        cad = lead.cadastral_data
        target_product: Optional[SimulationProduct] = None
        if target_offer.simulation_product_id and lead.products:
            for p in lead.products:
                if str(p.id) == str(target_offer.simulation_product_id):
                    target_product = p
                    break

        # Montar payload completo com todos os dados do cliente e da proposta
        webhook_payload = {
            "event": "digitar_proposta",
            "action": "digitar",
            "lead_id": str(lead.id),
            "offer_id": str(target_offer.id),
            "simulation_product_id": str(target_product.id) if target_product else None,
            "id_condicao_financiamento": target_offer.id_condicao_financiamento,
            "produto_id": target_product.produto_id if target_product else ((target_offer.custom_fields or {}).get("produto_id") or (lead.products[0].produto_id if lead.products else None)),
            "nome_produto": target_product.nome_produto if target_product else (lead.products[0].nome_produto if lead.products else None),
            "numero_beneficio": target_product.numero_beneficio if target_product else None,
            "proposta_prospect_id": lead.proposta_prospect_id,

            # Atendente responsável pela digitação
            "attendant_id": str(current_user.id),
            "attendant_name": current_user.name,
            "unit_id": str(current_user.unit_id) if current_user.unit_id else None,
            "disparado_em": now.isoformat(),

            # Objetos estruturados para integrações
            "cliente": {
                "id": str(lead.id),
                "nome": lead.name,
                "cpf": _clean_cpf(lead.cpf),
                "cpf_formatted": lead.cpf,
                "phone": lead.phone,
                "phone_clean": _clean_phone(lead.phone) if lead.phone else None,
                "notes": lead.notes,
                "prazo_maximo": target_product.prazo_maximo if target_product else None,
                "valor_bruto_maximo": target_product.valor_bruto_maximo if target_product else None,
                "valor_liberado_maximo": target_product.valor_liberado_maximo if target_product else None,
                "valor_parcela_maximo": target_product.valor_parcela_maximo if target_product else None,
                "custom_fields": lead.custom_fields or {},
                "cadastral": {
                    "data_nascimento": cad.data_nascimento if cad else None,
                    "sexo": cad.sexo if cad else None,
                    "estado_civil": cad.estado_civil if cad else None,
                    "nome_mae": cad.nome_mae if cad else None,
                    "numero_referencial_ipc": cad.numero_referencial_ipc if cad else None,
                    "valor_renda": cad.valor_renda if cad else None,
                    "cep": cad.cep if cad else None,
                    "tipo_logradouro": cad.tipo_logradouro if cad else None,
                    "logradouro": cad.logradouro if cad else None,
                    "numero": cad.numero if cad else None,
                    "bairro": cad.bairro if cad else None,
                    "cidade": cad.cidade if cad else None,
                    "uf": cad.uf if cad else None,
                    "ddd_celular": cad.ddd_celular if cad else None,
                    "numero_celular": cad.numero_celular if cad else None,
                    "email": cad.email if cad else None,
                    "tipo_documento": cad.tipo_documento if cad else None,
                    "numero_documento": cad.numero_documento if cad else None,
                    "orgao_emissor": cad.orgao_emissor if cad else None,
                    "uf_orgao_emissor": cad.uf_orgao_emissor if cad else None,
                    "data_emissao": cad.data_emissao if cad else None,
                    "banco_numero": cad.banco_numero if cad else None,
                    "banco_nome": cad.banco_nome if cad else None,
                    "agencia": cad.agencia if cad else None,
                    "conta": cad.conta if cad else None,
                    "conta_digito": cad.conta_digito if cad else None,
                    "agencia_mercantil": cad.agencia_mercantil if cad else None,
                    "raw_data": cad.raw_data if cad else {}
                } if cad else None
            },
            "oferta": {
                "id": str(target_offer.id),
                "id_condicao_financiamento": target_offer.id_condicao_financiamento,
                "valor_bruto": target_offer.valor_bruto,
                "valor_liberado": target_offer.valor_liberado,
                "parcela": target_offer.parcela,
                "quantidade_parcelas": target_offer.parcela,
                "valor_parcela": target_offer.valor_parcela,
                "taxa_juros": target_offer.taxa_juros,
                "status": target_offer.status,
                "custom_fields": target_offer.custom_fields or {},
                "created_at": target_offer.created_at.isoformat() if target_offer.created_at else None,
                "updated_at": target_offer.updated_at.isoformat() if target_offer.updated_at else None,
            }
        }

        # Registro no histórico da cotação
        type_history = SimulationOfferHistory(
            simulation_offer_id=target_offer.id,
            simulation_lead_id=lead.id,
            action="typed",
            user_id=current_user.id,
            user_name=current_user.name,
            custom_fields={
                "id_condicao_financiamento": target_offer.id_condicao_financiamento,
                "valor_bruto": target_offer.valor_bruto,
                "valor_liberado": target_offer.valor_liberado,
                "parcela": target_offer.parcela,
                "valor_parcela": target_offer.valor_parcela,
                "taxa_juros": target_offer.taxa_juros,
            },
            created_at=now
        )
        self.db.add(type_history)

        # Registra etapa inicial da proposta digitada na timeline
        initial_stage = SimulationProposalStage(
            simulation_lead_id=lead.id,
            simulation_offer_id=target_offer.id,
            stage_code="typed",
            title="Proposta Enviada para Digitação",
            status="completed",
            description=f"Proposta enviada para digitação por {current_user.name}.",
            custom_fields={
                "offer_id": str(target_offer.id),
                "valor_liberado": target_offer.valor_liberado,
                "parcela": target_offer.parcela,
                "valor_parcela": target_offer.valor_parcela,
            },
            created_at=now,
            updated_at=now,
        )
        self.db.add(initial_stage)

        # Disparo do Webhook externo
        webhook_url = _get_simulation_webhook_url()
        if webhook_url:
            logger.info(f"Disparando webhook de digitação de proposta para {webhook_url} | Payload: {webhook_payload}")
            try:
                headers = {
                    "Content-Type": "application/json",
                    "User-Agent": "CRM-Leads/1.0"
                }
                async with httpx.AsyncClient(timeout=15.0, verify=False) as client:
                    resp = await client.post(webhook_url, json=webhook_payload, headers=headers)
                    logger.info(f"Resposta webhook digitação {lead.id} (offer {target_offer.id}): HTTP {resp.status_code}")
                    if resp.is_success:
                        lead.webhook_sent_at = datetime.now(timezone.utc)
                    else:
                        logger.warning(f"Webhook de digitação retornou status HTTP {resp.status_code}: {resp.text}")
            except Exception as e:
                logger.error(f"Falha ao enviar webhook de digitação para {webhook_url}: {e}", exc_info=True)
        else:
            logger.warning(f"SIMULATION_WEBHOOK_URL não configurada. Webhook de digitação NÃO disparado para lead {lead.id}.")

        await self.db.commit()

        # Recarregar relacionamentos
        res_reloaded = await self.db.execute(query)
        lead_loaded = res_reloaded.scalar_one()

        response = self._to_response(lead_loaded)

        # Notificar via WebSocket em tempo real
        try:
            from app.core.socket_manager import sio
            await sio.emit("simulation:updated", {
                "id": str(lead_loaded.id),
                "name": lead_loaded.name,
                "cpf": lead_loaded.cpf,
                "phone": lead_loaded.phone,
                "notes": lead_loaded.notes,
                "simulation_status": lead_loaded.simulation_status,
                "total_offers": response.total_offers,
                "offers": [o.model_dump(mode="json") for o in response.offers],
                "products": [p.model_dump(mode="json") for p in response.products],
                "cadastral_data": response.cadastral_data.model_dump(mode="json") if response.cadastral_data else None,
                "current_attendant_id": str(lead_loaded.current_attendant_id) if lead_loaded.current_attendant_id else None
            })
        except Exception as e:
            logger.warning(f"Falha ao emitir socket simulation:updated: {e}")

        return response

    async def add_proposal_stage(
        self,
        lead_id: UUID,
        data: SimulationProposalStageCreate
    ) -> SimulationResponse:
        """
        Registra uma nova etapa/atualização de proposta recebida via webhook externo
        após a digitação da proposta.
        """
        query = (
            select(SimulationLead)
            .options(
                selectinload(SimulationLead.current_attendant),
                selectinload(SimulationLead.unit),
                selectinload(SimulationLead.cadastral_data),
                selectinload(SimulationLead.products),
                selectinload(SimulationLead.offers).selectinload(SimulationOffer.attendant),
                selectinload(SimulationLead.proposal_stages)
            )
            .where(SimulationLead.id == lead_id)
        )
        result = await self.db.execute(query)
        lead = result.scalars().first()
        if not lead:
            raise LookupError("Lead de simulação não encontrado.")

        offer_id = data.offer_id or data.simulation_offer_id
        if offer_id is not None and lead.offers:
            if not any(str(o.id) == str(offer_id) for o in lead.offers):
                raise LookupError("Cotação informada não pertence a este lead de simulação.")

        title = (
            data.title
            or data.etapa
            or data.titulo
            or data.stage
            or data.nome
            or "Atualização da Proposta"
        )
        stage_code = data.stage_code or data.code or data.etapa_codigo
        description = (
            data.description
            or data.descricao
            or data.mensagem
            or data.message
            or data.observacao
        )
        proposal_number = data.proposal_number or data.numero_proposta or data.proposta_id
        stage_status = (data.status or "in_progress").strip().lower()
        event_time = data.timestamp or datetime.now(timezone.utc)
        if event_time.tzinfo is None:
            event_time = event_time.replace(tzinfo=timezone.utc)

        stage = SimulationProposalStage(
            simulation_lead_id=lead.id,
            simulation_offer_id=offer_id,
            stage_code=str(stage_code).strip() if stage_code else None,
            title=str(title).strip(),
            status=stage_status,
            description=str(description).strip() if description else None,
            proposal_number=str(proposal_number).strip() if proposal_number else None,
            custom_fields=data.custom_fields or {},
            created_at=event_time,
            updated_at=datetime.now(timezone.utc),
        )
        self.db.add(stage)
        lead.updated_at = datetime.now(timezone.utc)
        await self.db.commit()

        res_reloaded = await self.db.execute(query)
        lead_loaded = res_reloaded.scalar_one()
        response = self._to_response(lead_loaded)

        try:
            from app.core.socket_manager import sio
            await sio.emit("simulation:updated", {
                "id": str(lead_loaded.id),
                "name": lead_loaded.name,
                "cpf": lead_loaded.cpf,
                "phone": lead_loaded.phone,
                "notes": lead_loaded.notes,
                "simulation_status": lead_loaded.simulation_status,
                "total_offers": response.total_offers,
                "offers": [o.model_dump(mode="json") for o in response.offers],
                "products": [p.model_dump(mode="json") for p in response.products],
                "proposal_stages": [s.model_dump(mode="json") for s in response.proposal_stages],
                "current_attendant_id": str(lead_loaded.current_attendant_id) if lead_loaded.current_attendant_id else None
            })
        except Exception as e:
            logger.warning(f"Falha ao emitir socket simulation:updated em add_proposal_stage: {e}")

        return response

    async def get_offer_history(
        self,
        lead_id: UUID,
        offer_id: UUID
    ) -> List[SimulationOfferHistoryResponse]:
        query = (
            select(SimulationOfferHistory)
            .where(
                SimulationOfferHistory.simulation_lead_id == lead_id,
                SimulationOfferHistory.simulation_offer_id == offer_id
            )
            .order_by(desc(SimulationOfferHistory.created_at))
        )
        res = await self.db.execute(query)
        items = res.scalars().all()
        return [
            SimulationOfferHistoryResponse(
                id=h.id,
                simulation_offer_id=h.simulation_offer_id,
                simulation_lead_id=h.simulation_lead_id,
                action=h.action,
                user_id=h.user_id,
                user_name=h.user_name,
                custom_fields=h.custom_fields,
                created_at=h.created_at,
            )
            for h in items
        ]

    async def list_simulations(
        self,
        current_user: User,
        page: int = 1,
        limit: int = 20,
        search: Optional[str] = None,
        status: Optional[str] = None
    ) -> Tuple[List[SimulationResponse], int]:
        query = (
            select(SimulationLead)
            .options(
                selectinload(SimulationLead.current_attendant),
                selectinload(SimulationLead.unit),
                selectinload(SimulationLead.cadastral_data),
                selectinload(SimulationLead.products),
                selectinload(SimulationLead.offers).selectinload(SimulationOffer.attendant),
                selectinload(SimulationLead.proposal_stages)
            )
        )

        # Regras de visualização por perfil:
        # Quando há busca (ex.: consulta de CPF), o atendente pode localizar o lead para ver os dados já existentes!
        has_search = bool(search and search.strip())

        if current_user.role == "attendant":
            if not has_search:
                # Na listagem padrão sem busca, exibe os leads atribuídos, cotados por ele ou da mesma unidade
                unit_cond = [SimulationLead.unit_id == current_user.unit_id] if current_user.unit_id else []
                query = query.where(
                    or_(
                        SimulationLead.current_attendant_id == current_user.id,
                        SimulationLead.offers.any(SimulationOffer.attendant_id == current_user.id),
                        *unit_cond
                    )
                )
        elif current_user.role == "supervisor" and current_user.unit_id:
            query = query.where(SimulationLead.unit_id == current_user.unit_id)
        elif current_user.role == "manager":
            managed_ids = current_user.managed_unit_ids or ([current_user.unit_id] if current_user.unit_id else [])
            if managed_ids:
                query = query.where(SimulationLead.unit_id.in_(managed_ids))

        if status and status.lower() != "all":
            # Filtra por status do lead ou de qualquer uma de suas ofertas
            query = query.where(
                or_(
                    SimulationLead.simulation_status == status.lower(),
                    SimulationLead.offers.any(SimulationOffer.status == status.lower())
                )
            )

        if has_search:
            s = search.strip()
            clean_s = _clean_cpf(s)
            conditions = [SimulationLead.name.ilike(f"%{s}%"), SimulationLead.notes.ilike(f"%{s}%")]
            if clean_s:
                conditions.append(SimulationLead.cpf.ilike(f"%{clean_s}%"))
                conditions.append(SimulationLead.cpf.ilike(f"%{_format_cpf(clean_s)}%"))
                conditions.append(SimulationLead.phone.ilike(f"%{clean_s}%"))
            else:
                conditions.append(SimulationLead.phone.ilike(f"%{s}%"))
            query = query.where(or_(*conditions))

        # Contagem total
        count_query = select(func.count()).select_from(query.subquery())
        total_res = await self.db.execute(count_query)
        total = total_res.scalar() or 0

        # Paginação e ordenação
        offset = (page - 1) * limit
        query = query.order_by(desc(SimulationLead.created_at)).offset(offset).limit(limit)

        result = await self.db.execute(query)
        leads = list(result.scalars().all())

        items = [self._to_response(l) for l in leads]
        return items, total

    async def update_simulation_from_api(
        self,
        lead_id: Optional[UUID],
        cpf: Optional[str],
        data: SimulationUpdate
    ) -> SimulationResponse:
        query = (
            select(SimulationLead)
            .options(
                selectinload(SimulationLead.current_attendant),
                selectinload(SimulationLead.unit),
                selectinload(SimulationLead.cadastral_data),
                selectinload(SimulationLead.products),
                selectinload(SimulationLead.offers).selectinload(SimulationOffer.attendant),
                selectinload(SimulationLead.proposal_stages)
            )
        )

        lead: Optional[SimulationLead] = None

        if lead_id:
            lead_query = query.where(SimulationLead.id == lead_id)
            res = await self.db.execute(lead_query)
            lead = res.scalars().first()

            # Se não encontrou por lead_id, verifica se o UUID informado é o ID da cotação (offer_id)
            if not lead:
                off_query = select(SimulationOffer).where(SimulationOffer.id == lead_id)
                off_res = await self.db.execute(off_query)
                found_offer = off_res.scalars().first()
                if found_offer:
                    lead_query2 = query.where(SimulationLead.id == found_offer.simulation_lead_id)
                    res2 = await self.db.execute(lead_query2)
                    lead = res2.scalars().first()
                    if not data.offer_id:
                        data.offer_id = found_offer.id

        # Se ainda não encontrou e foi informado data.offer_id no payload
        if not lead and data.offer_id:
            off_query = select(SimulationOffer).where(SimulationOffer.id == data.offer_id)
            off_res = await self.db.execute(off_query)
            found_offer = off_res.scalars().first()
            if found_offer:
                lead_query3 = query.where(SimulationLead.id == found_offer.simulation_lead_id)
                res3 = await self.db.execute(lead_query3)
                lead = res3.scalars().first()

        # Fallback por CPF caso ainda não encontrado
        target_cpf = cpf or data.cpf
        if not lead and target_cpf:
            clean_cpf = _clean_cpf(target_cpf)
            cpf_query = query.where(
                or_(SimulationLead.cpf == clean_cpf, SimulationLead.cpf == _format_cpf(clean_cpf))
            ).order_by(desc(SimulationLead.created_at))
            cpf_res = await self.db.execute(cpf_query)
            lead = cpf_res.scalars().first()

        if not lead:
            if not lead_id and not target_cpf and not data.offer_id:
                raise ValueError("É necessário informar lead_id, offer_id ou cpf para atualizar a simulação.")
            raise LookupError("Simulação não encontrada.")

        now = datetime.now(timezone.utc)

        # Atualização dos dados do cliente no Lead
        if data.nome:
            lead.name = data.nome.strip()
        if data.phone:
            clean_p = _clean_phone(data.phone)
            lead.phone = _format_phone(clean_p) if clean_p else data.phone.strip()

        prop_id = data.proposta_prospect_id if data.proposta_prospect_id is not None else data.PropostaProspectId
        if prop_id is not None:
            lead.proposta_prospect_id = str(prop_id).strip()

        prod_id = data.produto_id if data.produto_id is not None else data.ProdutoId
        prod_name = data.nome_produto if data.nome_produto is not None else data.NomeProduto

        # Processamento e atualização dos Dados Cadastrais do Cliente (SimulationLeadData)
        cad_payload = data.dados_cadastrais or {}
        end_payload = data.endereco or {}
        cont_payload = data.contato or {}
        doc_payload = data.documento or {}
        bank_payload = data.dados_bancarios or {}
        if isinstance(data.banco, dict):
            bank_payload = {**bank_payload, **data.banco}

        def _get_cad(*keys, default=None):
            for k in keys:
                val = getattr(data, k, None)
                if val is not None and val != "":
                    return val
                for d in (cad_payload, end_payload, cont_payload, doc_payload, bank_payload):
                    if isinstance(d, dict) and k in d and d[k] is not None and d[k] != "":
                        return d[k]
            return default

        dt_nasc = _get_cad("dataNascimento", "data_nascimento")
        sexo_val = _get_cad("sexo")
        est_civil = _get_cad("estadoCivil", "estado_civil")
        mae_val = _get_cad("nomeMae", "nome_mae")
        ipc_val = _get_cad("numeroReferencialIpc", "numero_referencial_ipc")
        renda_val = _get_cad("valorRenda", "valor_renda")
        cep_val = _get_cad("cep")
        tipo_logr = _get_cad("tipoLogradouro", "tipo_logradouro")
        logr_val = _get_cad("logradouro")
        num_end = _get_cad("numero", "numeroEndereco", "numero_endereco")
        bairro_val = _get_cad("bairro")
        cidade_val = _get_cad("cidade")
        uf_val = _get_cad("uf")
        ddd_cel = _get_cad("dddCelular", "ddd_celular", "ddd")
        num_cel = _get_cad("numeroCelular", "numero_celular", "celular")
        email_val = _get_cad("email")
        tipo_doc = _get_cad("tipoDocumento", "tipo_documento")
        num_doc = _get_cad("numeroDocumento", "numero_documento")
        if not num_doc and isinstance(doc_payload, dict) and "numero" in doc_payload:
            num_doc = doc_payload["numero"]
        org_emiss = _get_cad("orgaoEmissor", "orgao_emissor")
        uf_emiss = _get_cad("ufOrgaoEmissor", "uf_orgao_emissor")
        dt_emiss = _get_cad("dataEmissao", "data_emissao")

        banco_num = _get_cad("banco_numero", "numeroBanco", "numero_banco", "bancoNumero")
        if not banco_num and isinstance(data.banco, str) and data.banco.isdigit():
            banco_num = data.banco
        banco_nm = _get_cad("banco_nome", "nomeBanco", "nome_banco", "bancoNome")
        if not banco_nm and isinstance(data.banco, str) and not data.banco.isdigit():
            banco_nm = data.banco
        agencia_val = _get_cad("agencia")
        conta_val = _get_cad("conta")
        conta_dig = _get_cad("contaDigito", "conta_digito")

        has_cadastral = any(v is not None for v in [
            dt_nasc, sexo_val, est_civil, mae_val, ipc_val, renda_val,
            cep_val, tipo_logr, logr_val, num_end, bairro_val, cidade_val, uf_val,
            ddd_cel, num_cel, email_val, tipo_doc, num_doc, org_emiss, uf_emiss, dt_emiss,
            banco_num, banco_nm, agencia_val, conta_val, conta_dig
        ])

        if has_cadastral:
            cad_record = lead.cadastral_data
            if not cad_record:
                cad_record = SimulationLeadData(
                    simulation_lead_id=lead.id,
                    created_at=now,
                    updated_at=now
                )
                self.db.add(cad_record)

            if dt_nasc is not None:
                cad_record.data_nascimento = str(dt_nasc).strip()
            if sexo_val is not None:
                cad_record.sexo = str(sexo_val).strip()
            if est_civil is not None:
                cad_record.estado_civil = str(est_civil).strip()
            if mae_val is not None:
                cad_record.nome_mae = str(mae_val).strip()
            if ipc_val is not None:
                try:
                    cad_record.numero_referencial_ipc = int(ipc_val)
                except (ValueError, TypeError):
                    pass
            if renda_val is not None:
                try:
                    cad_record.valor_renda = float(renda_val)
                except (ValueError, TypeError):
                    pass

            if cep_val is not None:
                cad_record.cep = str(cep_val).strip()
            if tipo_logr is not None:
                cad_record.tipo_logradouro = str(tipo_logr).strip()
            if logr_val is not None:
                cad_record.logradouro = str(logr_val).strip()
            if num_end is not None:
                cad_record.numero = str(num_end).strip()
            if bairro_val is not None:
                cad_record.bairro = str(bairro_val).strip()
            if cidade_val is not None:
                cad_record.cidade = str(cidade_val).strip()
            if uf_val is not None:
                cad_record.uf = str(uf_val).strip()

            if ddd_cel is not None:
                cad_record.ddd_celular = str(ddd_cel).strip()
            if num_cel is not None:
                cad_record.numero_celular = str(num_cel).strip()
            if email_val is not None:
                cad_record.email = str(email_val).strip()

            if not lead.phone and ddd_cel and num_cel:
                clean_full_phone = f"{ddd_cel}{num_cel}"
                lead.phone = _format_phone(clean_full_phone)

            if tipo_doc is not None:
                cad_record.tipo_documento = str(tipo_doc).strip()
            if num_doc is not None:
                cad_record.numero_documento = str(num_doc).strip()
            if org_emiss is not None:
                cad_record.orgao_emissor = str(org_emiss).strip()
            if uf_emiss is not None:
                cad_record.uf_orgao_emissor = str(uf_emiss).strip()
            if dt_emiss is not None:
                cad_record.data_emissao = str(dt_emiss).strip()

            if banco_num is not None:
                cad_record.banco_numero = str(banco_num).strip()
            if banco_nm is not None:
                cad_record.banco_nome = str(banco_nm).strip()
            if agencia_val is not None:
                cad_record.agencia = str(agencia_val).strip()
            if conta_val is not None:
                cad_record.conta = str(conta_val).strip()
            if conta_dig is not None:
                cad_record.conta_digito = str(conta_dig).strip()

            cad_record.updated_at = now

        notes_val = data.notes if data.notes is not None else data.observacoes
        if notes_val is not None:
            lead.notes = notes_val.strip() if notes_val else None

        status_val = data.simulation_status or data.status
        normalized_status = status_val.strip().lower() if status_val else "completed"

        products_payload = data.products if data.products is not None else data.produtos

        # Atualização ou inserção por array de produtos (cada produto com seus limites e cotações)
        if products_payload is not None and isinstance(products_payload, list):
            any_completed = False
            last_product_status = normalized_status
            for p_item in products_payload:
                if not isinstance(p_item, dict):
                    continue

                p_prop_id = p_item.get("proposta_prospect_id") or p_item.get("PropostaProspectId")
                if p_prop_id is not None:
                    lead.proposta_prospect_id = str(p_prop_id).strip()

                p_prod_id = (
                    p_item.get("produto_id")
                    or p_item.get("ProdutoId")
                    or p_item.get("id_produto")
                    or p_item.get("product_id")
                    or prod_id
                    or (lead.products[0].produto_id if lead.products else None)
                    or "default"
                )
                p_nome_prod = (
                    p_item.get("nome_produto")
                    or p_item.get("NomeProduto")
                    or p_item.get("product_name")
                    or p_item.get("nome")
                )

                p_v_bruto_max = p_item.get("valor_bruto_maximo") if p_item.get("valor_bruto_maximo") is not None else p_item.get("margem")
                p_v_lib_max = p_item.get("valor_liberado_maximo")
                p_prazo_max = p_item.get("prazo_maximo") if p_item.get("prazo_maximo") is not None else p_item.get("prazo")
                p_v_parc_max = p_item.get("valor_parcela_maximo")
                p_obs = (
                    p_item.get("observacao")
                    if p_item.get("observacao") is not None
                    else (p_item.get("observacoes") if p_item.get("observacoes") is not None else p_item.get("notes"))
                )
                p_num_ben = (
                    p_item.get("NumeroBeneficio")
                    if p_item.get("NumeroBeneficio") is not None
                    else (p_item.get("numeroBeneficio") if p_item.get("numeroBeneficio") is not None else p_item.get("numero_beneficio"))
                )
                p_esp_ben = (
                    p_item.get("EspecieBeneficio")
                    if p_item.get("EspecieBeneficio") is not None
                    else (p_item.get("especieBeneficio") if p_item.get("especieBeneficio") is not None else p_item.get("especie_beneficio"))
                )

                prod_obj = await self._upsert_product(
                    lead=lead,
                    produto_id=str(p_prod_id),
                    now=now,
                    nome_produto=str(p_nome_prod) if p_nome_prod is not None else None,
                    valor_bruto_maximo=float(p_v_bruto_max) if p_v_bruto_max is not None else None,
                    valor_liberado_maximo=float(p_v_lib_max) if p_v_lib_max is not None else None,
                    prazo_maximo=int(p_prazo_max) if p_prazo_max is not None else None,
                    valor_parcela_maximo=float(p_v_parc_max) if p_v_parc_max is not None else None,
                    numero_beneficio=str(p_num_ben) if p_num_ben is not None else None,
                    especie_beneficio=str(p_esp_ben) if p_esp_ben is not None else None,
                    observacao=str(p_obs) if p_obs is not None else None,
                )

                p_status_raw = p_item.get("simulation_status") or p_item.get("status")
                p_norm_status = str(p_status_raw).strip().lower() if p_status_raw else normalized_status
                last_product_status = p_norm_status
                if p_norm_status in ("completed", "aprovado", "concluido", "concluído"):
                    any_completed = True

                p_offers = p_item.get("offers") if isinstance(p_item.get("offers"), list) else p_item.get("cotacoes")
                if isinstance(p_offers, list):
                    for item in p_offers:
                        if not isinstance(item, dict):
                            continue
                        cond_id_item = (
                            item.get("id_condicao_financiamento")
                            or item.get("IdCondicaoFinanciamento")
                            or item.get("idCondicaoFinanciamento")
                            or item.get("condicao_financiamento_id")
                        )
                        o_status = str(item.get("status") or p_norm_status).strip().lower()
                        if o_status in ("completed", "aprovado", "concluido", "concluído"):
                            any_completed = True
                        o_parcela = item.get("parcela") if item.get("parcela") is not None else item.get("quantidade_parcelas")
                        if item.get("prazo") is not None and o_parcela is None:
                            o_parcela = item.get("prazo")
                        o_val_parcela = item.get("valor_parcela")
                        off = SimulationOffer(
                            simulation_lead_id=lead.id,
                            simulation_product_id=prod_obj.id,
                            attendant_id=lead.current_attendant_id,
                            id_condicao_financiamento=str(cond_id_item).strip() if cond_id_item is not None else None,
                            valor_bruto=float(item.get("valor_bruto")) if item.get("valor_bruto") is not None else None,
                            valor_liberado=float(item.get("valor_liberado")) if item.get("valor_liberado") is not None else None,
                            parcela=int(o_parcela) if o_parcela is not None else None,
                            valor_parcela=float(o_val_parcela) if o_val_parcela is not None else None,
                            taxa_juros=float(item.get("taxa_juros")) if item.get("taxa_juros") is not None else None,
                            status=o_status,
                            custom_fields={**(item.get("custom_fields") or {}), "produto_id": prod_obj.produto_id},
                            created_at=now,
                            updated_at=now
                        )
                        self.db.add(off)
                else:
                    # Verifica se o próprio objeto do produto trouxe campos de uma cotação
                    has_single_offer = any(
                        p_item.get(k) is not None
                        for k in (
                            "offer_id", "valor_bruto", "valor_liberado", "valor_parcela",
                            "parcela", "quantidade_parcelas", "taxa_juros",
                            "id_condicao_financiamento", "IdCondicaoFinanciamento", "idCondicaoFinanciamento"
                        )
                    )
                    if has_single_offer:
                        target_offer: Optional[SimulationOffer] = None
                        p_offer_id = p_item.get("offer_id")
                        p_create_new = bool(p_item.get("create_new") or data.create_new)
                        if not p_create_new and lead.offers:
                            if p_offer_id:
                                for o in lead.offers:
                                    if str(o.id) == str(p_offer_id):
                                        target_offer = o
                                        break
                            if not target_offer:
                                for o in lead.offers:
                                    if str(o.simulation_product_id) == str(prod_obj.id) and o.status == "pending":
                                        target_offer = o
                                        break
                            if not target_offer:
                                for o in lead.offers:
                                    if str(o.simulation_product_id) == str(prod_obj.id):
                                        target_offer = o
                                        break

                        if not target_offer:
                            target_offer = SimulationOffer(
                                simulation_lead_id=lead.id,
                                simulation_product_id=prod_obj.id,
                                attendant_id=data.attendant_id or lead.current_attendant_id,
                                created_at=now,
                                updated_at=now
                            )
                            self.db.add(target_offer)
                        else:
                            target_offer.simulation_product_id = prod_obj.id

                        cond_id_item = (
                            p_item.get("id_condicao_financiamento")
                            or p_item.get("IdCondicaoFinanciamento")
                            or p_item.get("idCondicaoFinanciamento")
                            or p_item.get("condicao_financiamento_id")
                        )
                        if cond_id_item is not None:
                            target_offer.id_condicao_financiamento = str(cond_id_item).strip()
                        if p_item.get("valor_bruto") is not None:
                            target_offer.valor_bruto = float(p_item.get("valor_bruto"))
                        if p_item.get("valor_liberado") is not None:
                            target_offer.valor_liberado = float(p_item.get("valor_liberado"))
                        p_qtd_parc = p_item.get("quantidade_parcelas") if p_item.get("quantidade_parcelas") is not None else p_item.get("prazo")
                        if p_qtd_parc is not None:
                            target_offer.parcela = int(p_qtd_parc)
                        p_val_p = p_item.get("valor_parcela") if p_item.get("valor_parcela") is not None else p_item.get("parcela")
                        if p_val_p is not None:
                            target_offer.valor_parcela = float(p_val_p)
                        if p_item.get("taxa_juros") is not None:
                            target_offer.taxa_juros = float(p_item.get("taxa_juros"))
                        target_offer.status = p_norm_status
                        target_offer.updated_at = now
                        target_offer.custom_fields = {**(target_offer.custom_fields or {}), "produto_id": prod_obj.produto_id}

            lead.simulation_status = "completed" if any_completed else last_product_status
        else:
            # Fluxo legado de produto único na raiz do JSON (só executa se houver dados de produto, limites ou oferta)
            cond_id_root = (
                data.id_condicao_financiamento
                or data.IdCondicaoFinanciamento
                or data.idCondicaoFinanciamento
                or data.condicao_financiamento_id
            )
            has_root_product_data = any(v is not None for v in (
                prod_id, prod_name, data.valor_bruto_maximo, data.margem,
                data.valor_liberado_maximo, data.prazo_maximo, data.prazo, data.valor_parcela_maximo
            ))
            has_root_offer_data = bool(data.offers and isinstance(data.offers, list)) or any(v is not None for v in (
                data.offer_id, cond_id_root, data.valor_bruto, data.valor_liberado,
                data.quantidade_parcelas, data.prazo, data.valor_parcela, data.parcela, data.taxa_juros
            ))

            if has_root_product_data or has_root_offer_data:
                root_prod_id = prod_id or (lead.products[0].produto_id if lead.products else None) or "default"
                root_product = await self._upsert_product(
                    lead=lead,
                    produto_id=str(root_prod_id),
                    now=now,
                    nome_produto=str(prod_name).strip() if prod_name is not None else None,
                    valor_bruto_maximo=float(data.valor_bruto_maximo) if data.valor_bruto_maximo is not None else (float(data.margem) if data.margem is not None else None),
                    valor_liberado_maximo=float(data.valor_liberado_maximo) if data.valor_liberado_maximo is not None else None,
                    prazo_maximo=int(data.prazo_maximo) if data.prazo_maximo is not None else (int(data.prazo) if data.prazo is not None else None),
                    valor_parcela_maximo=float(data.valor_parcela_maximo) if data.valor_parcela_maximo is not None else None,
                    observacao=notes_val,
                )

                # Atualização ou inserção das ofertas no histórico
                if data.offers and isinstance(data.offers, list):
                    # Robô enviou múltiplas opções de parcelamento
                    for item in data.offers:
                        cond_id_item = (
                            item.get("id_condicao_financiamento")
                            or item.get("IdCondicaoFinanciamento")
                            or item.get("idCondicaoFinanciamento")
                            or item.get("condicao_financiamento_id")
                        )
                        off = SimulationOffer(
                            simulation_lead_id=lead.id,
                            simulation_product_id=root_product.id,
                            attendant_id=lead.current_attendant_id,
                            id_condicao_financiamento=str(cond_id_item).strip() if cond_id_item is not None else None,
                            valor_bruto=float(item.get("valor_bruto")) if item.get("valor_bruto") is not None else None,
                            valor_liberado=float(item.get("valor_liberado")) if item.get("valor_liberado") is not None else None,
                            parcela=int(item.get("parcela") or item.get("quantidade_parcelas")) if (item.get("parcela") or item.get("quantidade_parcelas")) is not None else None,
                            valor_parcela=float(item.get("valor_parcela")) if item.get("valor_parcela") is not None else None,
                            taxa_juros=float(item.get("taxa_juros")) if item.get("taxa_juros") is not None else None,
                            status=str(item.get("status") or normalized_status).strip().lower(),
                            custom_fields={**(item.get("custom_fields") or {}), "produto_id": root_product.produto_id},
                            created_at=now,
                            updated_at=now
                        )
                        self.db.add(off)
                    lead.simulation_status = normalized_status
                elif has_root_offer_data:
                    # Atualização de oferta única ou inserção de nova cotação
                    target_offer: Optional[SimulationOffer] = None
                    offer_attendant_id = data.attendant_id or lead.current_attendant_id

                    if not data.create_new:
                        if data.offer_id and lead.offers:
                            for o in lead.offers:
                                if str(o.id) == str(data.offer_id):
                                    target_offer = o
                                    break

                        if not target_offer and lead.offers:
                            # Procura a oferta pendente mais recente
                            for o in lead.offers:
                                if o.status == "pending":
                                    target_offer = o
                                    break
                            # Se não houver pendente, usa a mais recente
                            if not target_offer:
                                target_offer = lead.offers[0]

                    if not target_offer:
                        target_offer = SimulationOffer(
                            simulation_lead_id=lead.id,
                            simulation_product_id=root_product.id,
                            attendant_id=offer_attendant_id,
                            created_at=now,
                            updated_at=now
                        )
                        self.db.add(target_offer)
                    else:
                        if not target_offer.simulation_product_id:
                            target_offer.simulation_product_id = root_product.id
                        if data.attendant_id:
                            target_offer.attendant_id = data.attendant_id

                    if cond_id_root is not None:
                        target_offer.id_condicao_financiamento = str(cond_id_root).strip()

                    # Atualizar os campos da oferta
                    if data.valor_bruto is not None:
                        target_offer.valor_bruto = float(data.valor_bruto)
                    if data.valor_liberado is not None:
                        target_offer.valor_liberado = float(data.valor_liberado)
                    if data.quantidade_parcelas is not None:
                        target_offer.parcela = int(data.quantidade_parcelas)
                    elif data.prazo is not None:
                        target_offer.parcela = int(data.prazo)

                    val_p = data.valor_parcela if data.valor_parcela is not None else data.parcela
                    if val_p is not None:
                        target_offer.valor_parcela = float(val_p)
                    if data.taxa_juros is not None:
                        target_offer.taxa_juros = float(data.taxa_juros)
                    target_offer.status = normalized_status
                    target_offer.updated_at = now

                    if data.custom_fields:
                        current_cf = target_offer.custom_fields or {}
                        target_offer.custom_fields = {**current_cf, **data.custom_fields}

                    lead.simulation_status = normalized_status
                elif status_val is not None:
                    lead.simulation_status = normalized_status
            elif status_val is not None:
                lead.simulation_status = normalized_status

        lead.updated_at = now
        await self.db.commit()

        # Recarregar
        lead_res = await self.db.execute(query.where(SimulationLead.id == lead.id))
        lead_reloaded = lead_res.scalar_one()

        response = self._to_response(lead_reloaded)

        # Emissão WebSocket em tempo real para os consultores
        try:
            from app.core.socket_manager import sio
            await sio.emit("simulation:updated", {
                "id": str(lead_reloaded.id),
                "name": lead_reloaded.name,
                "cpf": lead_reloaded.cpf,
                "phone": lead_reloaded.phone,
                "notes": lead_reloaded.notes,
                "simulation_status": lead_reloaded.simulation_status,
                "total_offers": response.total_offers,
                "offers": [o.model_dump(mode="json") for o in response.offers],
                "products": [p.model_dump(mode="json") for p in response.products],
                "current_attendant_id": str(lead_reloaded.current_attendant_id) if lead_reloaded.current_attendant_id else None
            })
        except Exception as e:
            logger.warning(f"Falha ao emitir socket simulation:updated: {e}")

        return response


