from __future__ import annotations
from uuid import UUID
from datetime import datetime, timezone
from typing import List, Optional, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, update
from sqlalchemy.orm import selectinload
from app.models.lead import Lead
from app.models.bucket_lead import BucketLead
from app.models.user import User
from app.models.lead_assignment import LeadAssignment
from app.models.sla_breach import SlaBreach
from app.models.lead_tabulation import LeadTabulation
from app.models.lead_event import LeadEvent
from app.models.channel import Channel, UnitChannel
from app.models.unit import Unit
from app.models.disposition import Disposition
from app.schemas.lead import LeadCreate, LeadUpdateStatus
from app.features.leads.events import record_lead_event


from app.core.socket_manager import emit_lead_assigned, emit_lead_reassigned

class LeadService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_and_assign_lead(self, lead_in: LeadCreate):
        assigned_user = None
        primary_unit_id: Optional[UUID] = None
        bucket_reason = "Nenhum atendente online ou disponível no momento da entrada"

        if lead_in.channel_code and lead_in.channel_code.strip():
            code_clean = lead_in.channel_code.strip()
            chan_res = await self.db.execute(
                select(Channel)
                .options(selectinload(Channel.unit_channels).selectinload(UnitChannel.unit))
                .where(func.lower(Channel.code) == func.lower(code_clean))
            )
            chan = chan_res.scalar_one_or_none()
            if chan:
                if chan.unit_channels:
                    eligible_unit_ids = [
                        uc.unit_id
                        for uc in chan.unit_channels
                        if not uc.is_distribution_paused and (uc.unit is None or uc.unit.is_active)
                    ]
                    lead_unit_id = getattr(lead_in, "unit_id", None)
                    if lead_unit_id:
                        if lead_unit_id in eligible_unit_ids:
                            primary_unit_id = lead_unit_id
                            assigned_user = await self._find_eligible_attendant_for_units([lead_unit_id])
                        else:
                            bucket_reason = "Loja de destino está pausada ou inativa neste canal"
                    elif eligible_unit_ids:
                        primary_unit_id = eligible_unit_ids[0]
                        assigned_user = await self._find_eligible_attendant_for_units(eligible_unit_ids)
                    else:
                        bucket_reason = "Distribuição pausada para todas as lojas participantes deste canal"
                else:
                    lead_unit_id = getattr(lead_in, "unit_id", None)
                    if lead_unit_id:
                        primary_unit_id = lead_unit_id
                        assigned_user = await self._find_eligible_attendant_for_units([lead_unit_id])
                    else:
                        assigned_user = await self._find_eligible_attendant_for_units(None)
            else:
                lead_unit_id = getattr(lead_in, "unit_id", None)
                if lead_unit_id:
                    primary_unit_id = lead_unit_id
                    assigned_user = await self._find_eligible_attendant_for_units([lead_unit_id])
                else:
                    assigned_user = await self._find_eligible_attendant_for_units(None)
        elif getattr(lead_in, "unit_id", None):
            lead_unit_id = getattr(lead_in, "unit_id", None)
            primary_unit_id = lead_unit_id
            assigned_user = await self._find_eligible_attendant_for_units([lead_unit_id])
        else:
            assigned_user = await self._find_eligible_attendant_for_units(None)

        if assigned_user:
            now = datetime.now(timezone.utc)
            from app.features.dispositions.service import DispositionService
            from app.core.business_hours import calculate_smart_business_deadline
            target_sla_minutes = await DispositionService(self.db).get_unassigned_sla_minutes()
            first_contact_deadline = await calculate_smart_business_deadline(
                self.db, now, target_sla_minutes
            )

            lead = Lead(
                name=lead_in.name,
                phone=lead_in.phone,
                cpf=lead_in.cpf,
                verified_cpf=lead_in.verified_cpf,
                proposal_number=lead_in.proposal_number,
                notes=lead_in.notes,
                email=lead_in.email,
                meta_lead_id=lead_in.meta_lead_id,
                campaign_name=lead_in.campaign_name,
                product_name=lead_in.product_name or lead_in.product,
                channel_code=lead_in.channel_code,
                prazo=lead_in.prazo,
                margem=lead_in.margem,
                valor_liberado=lead_in.valor_liberado,
                banco=lead_in.banco,
                tabela=lead_in.tabela,
                custom_fields=lead_in.custom_fields or {},
                status="assigned",
                current_attendant_id=assigned_user.id,
                assigned_at=now,
                disposition_timeout_at=first_contact_deadline,
                unit_id=assigned_user.unit_id
            )
            self.db.add(lead)
            await self.db.flush()

            assigned_user.last_assigned_at = now
            assignment = LeadAssignment(
                lead_id=lead.id,
                attendant_id=assigned_user.id,
                status="active",
                assigned_at=now
            )
            self.db.add(assignment)

            # Registrar eventos de linha do tempo
            await record_lead_event(
                db=self.db,
                lead_id=lead.id,
                event_type="lead_created",
                title=f"Lead recebido via canal {lead.channel_code or 'Geral'}",
                description=lead.notes,
                event_metadata={"channel_code": lead.channel_code, "campaign": lead.campaign_name},
                created_at=lead.created_at
            )
            await record_lead_event(
                db=self.db,
                lead_id=lead.id,
                event_type="assigned",
                title=f"Atribuído ao atendente {assigned_user.name}",
                description="Distribuição automática de lead",
                attendant_id=assigned_user.id,
                attendant_name=assigned_user.name,
                created_at=now
            )

            await self.db.commit()

            try:
                from app.core.socket_manager import emit_lead_assigned, emit_lead_created, emit_attendant_esteira_full
                active_count, max_leads, is_full = await self.check_attendant_esteira_capacity(assigned_user.id)
                lead_dict = {
                    "id": str(lead.id),
                    "name": lead.name,
                    "phone": lead.phone,
                    "email": lead.email,
                    "campaign_name": lead.campaign_name,
                    "status": lead.status,
                    "created_at": lead.created_at.isoformat() if lead.created_at else None,
                    "assigned_at": lead.assigned_at.isoformat() if lead.assigned_at else None,
                    "attendant_name": assigned_user.name,
                    "custom_fields": lead.custom_fields,
                    "is_esteira_full": is_full,
                    "active_count": active_count,
                    "max_leads": max_leads,
                }
                await emit_lead_assigned(str(assigned_user.id), lead_dict)
                await emit_lead_created(lead_dict)
                if is_full:
                    await emit_attendant_esteira_full(str(assigned_user.id), {
                        "active_count": active_count,
                        "max_leads": max_leads,
                        "lead_id": str(lead.id),
                        "lead_name": lead.name,
                    })
            except Exception:
                pass

            return await self.get_lead_by_id(lead.id)
        else:
            bucket_lead = BucketLead(
                name=lead_in.name,
                phone=lead_in.phone,
                cpf=lead_in.cpf,
                verified_cpf=lead_in.verified_cpf,
                proposal_number=lead_in.proposal_number,
                notes=lead_in.notes,
                email=lead_in.email,
                meta_lead_id=lead_in.meta_lead_id,
                campaign_name=lead_in.campaign_name,
                product_name=lead_in.product_name or lead_in.product,
                channel_code=lead_in.channel_code,
                prazo=lead_in.prazo,
                margem=lead_in.margem,
                valor_liberado=lead_in.valor_liberado,
                banco=lead_in.banco,
                tabela=lead_in.tabela,
                custom_fields=lead_in.custom_fields or {},
                unit_id=primary_unit_id,
            )
            self.db.add(bucket_lead)
            await self.db.flush()

            # Registrar eventos de linha do tempo
            await record_lead_event(
                db=self.db,
                lead_id=bucket_lead.id,
                event_type="lead_created",
                title=f"Lead recebido via canal {bucket_lead.channel_code or 'Geral'}",
                description=bucket_lead.notes,
                event_metadata={"channel_code": bucket_lead.channel_code, "campaign": bucket_lead.campaign_name},
                created_at=bucket_lead.created_at
            )
            await record_lead_event(
                db=self.db,
                lead_id=bucket_lead.id,
                event_type="sent_to_bucket",
                title="Direcionado ao Balde de Espera",
                description=bucket_reason,
                created_at=bucket_lead.created_at
            )

            await self.db.commit()

            try:
                from app.core.socket_manager import emit_lead_updated, emit_lead_created
                lead_dict = {
                    "id": str(bucket_lead.id),
                    "name": bucket_lead.name,
                    "phone": bucket_lead.phone,
                    "email": bucket_lead.email,
                    "campaign_name": bucket_lead.campaign_name,
                    "status": "new",
                    "created_at": bucket_lead.created_at.isoformat() if bucket_lead.created_at else None,
                    "custom_fields": bucket_lead.custom_fields,
                }
                await emit_lead_updated(lead_dict)
                await emit_lead_created(lead_dict)
            except Exception:
                pass

            return await self.get_lead_by_id(bucket_lead.id)

    async def _find_eligible_attendant_for_units(self, unit_ids: Optional[List[UUID]] = None, exclude_user_id: Optional[UUID] = None) -> Optional[User]:
        from app.core.business_hours import is_night_shift_now
        from app.workers.sla_tasks import check_and_disconnect_inactive_users

        # Garante que atendentes inativos (> 1h sem ação) sejam desconectados antes de distribuir
        try:
            await check_and_disconnect_inactive_users(self.db)
        except Exception:
            pass

        night_shift = await is_night_shift_now(session=self.db)

        conditions = [
            User.is_active.is_(True),
            User.role.in_(["attendant"])
        ]
        # No horário noturno, distribui para todos os atendentes ativos independentemente de estar online;
        # durante o expediente diurno, exige status 'online'
        if not night_shift:
            conditions.append(User.status == "online")

        query = (
            select(User)
            .outerjoin(Unit, User.unit_id == Unit.id)
            .where(*conditions, or_(User.unit_id.is_(None), Unit.is_active.is_(True)))
            .order_by(User.created_at.asc(), User.id.asc())
        )

        if unit_ids:
            query = query.where(User.unit_id.in_(unit_ids))
        if exclude_user_id:
            query = query.where(User.id != exclude_user_id)

        result = await self.db.execute(query)
        candidate_users = list(result.scalars().all())
        if not candidate_users:
            return None

        from app.models.disposition import Disposition
        candidate_user_ids = [u.id for u in candidate_users]
        counts_res = await self.db.execute(
            select(Lead.current_attendant_id, func.count(Lead.id))
            .outerjoin(Disposition, Lead.disposition_id == Disposition.id)
            .where(
                Lead.current_attendant_id.in_(candidate_user_ids),
                Lead.is_simulation.is_(False),
                Lead.status.in_(["assigned", "in_progress"]),
                or_(
                    Lead.disposition_id.is_(None),
                    Disposition.category.ilike("%Sem Tabulação%"),
                    Disposition.name.ilike("%Sem Tabulação%")
                )
            )
            .group_by(Lead.current_attendant_id)
        )
        active_counts = dict(counts_res.all())

        eligible_users = []
        for user in candidate_users:
            count = active_counts.get(user.id, 0)
            if count < user.max_simultaneous_leads:
                last_assigned = user.last_assigned_at or datetime.min.replace(tzinfo=timezone.utc)
                eligible_users.append((last_assigned, user))

        if not eligible_users:
            return None

        # Ordenação sequencial por quem recebeu lead há mais tempo (Round-Robin puro: A -> B -> C -> D -> A...)
        eligible_users.sort(key=lambda x: x[0])
        return eligible_users[0][1]

    async def _validate_user_can_access_channel(self, current_user: User, channel_code: Optional[str]) -> bool:
        """
        Valida se o usuário tem permissão para acessar ou resgatar leads do canal:
        - Administradores têm acesso total a todos os canais.
        - Se o canal não tem unidades configuradas (canal global) ou channel_code é vazio, acesso é liberado.
        - Caso contrário, a unidade do atendente/supervisor (ou uma das unidades do gerente)
          deve fazer parte das unidades vinculadas ao canal.
        """
        if not channel_code or not channel_code.strip():
            return True
        if current_user.role == "admin":
            return True

        chan_res = await self.db.execute(
            select(Channel)
            .options(selectinload(Channel.unit_channels).selectinload(UnitChannel.unit))
            .where(func.lower(Channel.code) == func.lower(channel_code.strip()))
        )
        chan = chan_res.scalar_one_or_none()
        if not chan or not chan.unit_channels:
            return True

        channel_unit_ids = {
            uc.unit_id
            for uc in chan.unit_channels
            if not uc.is_distribution_paused and (uc.unit is None or uc.unit.is_active)
        }

        if current_user.role == "manager":
            managed_ids = set(current_user.managed_unit_ids or [])
            if current_user.unit_id:
                managed_ids.add(current_user.unit_id)
            return bool(managed_ids & channel_unit_ids)

        if current_user.unit_id:
            return current_user.unit_id in channel_unit_ids

        return False

    async def check_attendant_esteira_capacity(self, attendant_id: UUID) -> Tuple[int, int, bool]:
        """
        Calcula a ocupação atual da esteira do atendente e verifica se está cheia:
        - active_count: quantidade de leads em aberto / sem tabulação na esteira
        - max_leads: limite máximo de leads simultâneos do atendente (user.max_simultaneous_leads)
        - is_full: True se active_count >= max_leads
        """
        user = await self.db.get(User, attendant_id)
        if not user or user.role != "attendant":
            return (0, 10, False)

        from app.models.disposition import Disposition
        active_count_res = await self.db.execute(
            select(func.count(Lead.id))
            .outerjoin(Disposition, Lead.disposition_id == Disposition.id)
            .where(
                Lead.current_attendant_id == attendant_id,
                Lead.is_simulation.is_(False),
                Lead.status.in_(["assigned", "in_progress"]),
                or_(
                    Lead.disposition_id.is_(None),
                    Disposition.category.ilike("%Sem Tabulação%"),
                    Disposition.name.ilike("%Sem Tabulação%")
                )
            )
        )
        cnt = active_count_res.scalar() or 0
        max_leads = user.max_simultaneous_leads or 10
        is_full = cnt >= max_leads
        return (cnt, max_leads, is_full)

    async def get_lead_by_id(self, lead_id: UUID, current_user: Optional[User] = None):
        query = select(Lead).options(selectinload(Lead.current_attendant), selectinload(Lead.unit), selectinload(Lead.disposition)).where(Lead.id == lead_id)
        if current_user:
            if current_user.role == "manager":
                managed_unit_ids = [u.id for u in current_user.managed_units] if current_user.managed_units else []
                if managed_unit_ids:
                    query = query.outerjoin(User, Lead.current_attendant_id == User.id).where(
                        or_(
                            Lead.unit_id.in_(managed_unit_ids),
                            User.unit_id.in_(managed_unit_ids)
                        )
                    )
                else:
                    return None
            elif current_user.role == "supervisor":
                if current_user.unit_id:
                    query = query.outerjoin(User, Lead.current_attendant_id == User.id).where(
                        or_(
                            Lead.unit_id == current_user.unit_id,
                            User.unit_id == current_user.unit_id
                        )
                    )
            elif current_user.role == "attendant":
                query = query.where(Lead.current_attendant_id == current_user.id)

        from app.features.dispositions.service import DispositionService
        unassigned_sla = await DispositionService(self.db).get_unassigned_sla_minutes()

        result = await self.db.execute(query)
        lead = result.scalar_one_or_none()
        if lead:
            lead.unassigned_sla_minutes = unassigned_sla
            return lead

        b_res = await self.db.execute(select(BucketLead).options(selectinload(BucketLead.unit)).where(BucketLead.id == lead_id))
        b_lead = b_res.scalar_one_or_none()
        if b_lead:
            b_lead.unassigned_sla_minutes = unassigned_sla
        return b_lead

    async def list_leads(
        self,
        page: int = 1,
        limit: int = 10,
        status_filter: Optional[str] = None,
        search: Optional[str] = None,
        attendant_id: Optional[UUID] = None,
        unit_id: Optional[UUID] = None,
        banco_filter: Optional[str] = None,
        tabela_filter: Optional[str] = None,
        disposition_filter: Optional[str] = None,
        channel_filter: Optional[str] = None,
        current_user: Optional[User] = None
    ) -> Tuple[List, int]:
        from app.features.dispositions.service import DispositionService
        unassigned_sla = await DispositionService(self.db).get_unassigned_sla_minutes()

        is_balde_filter = status_filter and status_filter.lower() in ["new", "balde"]

        if is_balde_filter:
            if disposition_filter and disposition_filter.lower() not in ["all", "none", "sem_tabulacao", "sem tabulação"]:
                return [], 0
            b_query = select(BucketLead).options(selectinload(BucketLead.unit))

            if channel_filter and channel_filter.strip() and channel_filter.strip().lower() != "all":
                chan_code = channel_filter.strip()
                if current_user and not await self._validate_user_can_access_channel(current_user, chan_code):
                    return [], 0

                b_query = b_query.where(
                    BucketLead.channel_code.is_not(None),
                    func.lower(func.trim(BucketLead.channel_code)) == chan_code.lower()
                )
            else:
                # Se não informou canal específico, filtra pelos canais que incluem a unidade do usuário
                if current_user and current_user.role != "admin":
                    user_unit_ids = set()
                    if current_user.role == "manager":
                        user_unit_ids = set(current_user.managed_unit_ids or [])
                        if current_user.unit_id:
                            user_unit_ids.add(current_user.unit_id)
                    elif current_user.unit_id:
                        user_unit_ids.add(current_user.unit_id)

                    all_chans_res = await self.db.execute(
                        select(Channel)
                        .options(selectinload(Channel.unit_channels).selectinload(UnitChannel.unit))
                        .where(Channel.is_active.is_(True))
                    )
                    accessible_codes = []
                    for ch in all_chans_res.scalars().all():
                        if not ch.unit_channels or any(
                            uc.unit_id in user_unit_ids
                            and not uc.is_distribution_paused
                            and (uc.unit is None or uc.unit.is_active)
                            for uc in ch.unit_channels
                        ):
                            accessible_codes.append(ch.code.lower())

                    if accessible_codes:
                        b_query = b_query.where(
                            func.lower(func.trim(BucketLead.channel_code)).in_(accessible_codes)
                        )
                    else:
                        return [], 0

            if banco_filter and banco_filter.lower() != "all":
                b_query = b_query.where(BucketLead.banco.ilike(f"%{banco_filter}%"))

            if unit_id:
                b_query = b_query.where(BucketLead.unit_id == unit_id)

            if tabela_filter and tabela_filter.lower() != "all":
                b_query = b_query.where(BucketLead.tabela.ilike(f"%{tabela_filter}%"))

            if search:
                search_pattern = f"%{search}%"
                b_query = b_query.where(
                    or_(
                        BucketLead.name.ilike(search_pattern),
                        BucketLead.phone.ilike(search_pattern),
                        BucketLead.cpf.ilike(search_pattern),
                        BucketLead.verified_cpf.ilike(search_pattern),
                        BucketLead.email.ilike(search_pattern),
                        BucketLead.campaign_name.ilike(search_pattern),
                        BucketLead.banco.ilike(search_pattern),
                        BucketLead.tabela.ilike(search_pattern)
                    )
                )

            count_b_query = select(func.count()).select_from(b_query.subquery())
            total_res = await self.db.execute(count_b_query)
            total = total_res.scalar() or 0

            offset = (page - 1) * limit
            b_query = b_query.order_by(BucketLead.created_at.desc()).offset(offset).limit(limit)

            result = await self.db.execute(b_query)
            bucket_leads = list(result.scalars().all())
            for bl in bucket_leads:
                bl.unassigned_sla_minutes = unassigned_sla
            return bucket_leads, total

        query = select(Lead).options(
            selectinload(Lead.current_attendant),
            selectinload(Lead.unit),
            selectinload(Lead.disposition),
            selectinload(Lead.assignments)
        ).where(Lead.is_simulation.is_(False))

        is_user_joined = False
        # Role-based filtering
        if current_user:
            if current_user.role == "manager":
                managed_unit_ids = current_user.managed_unit_ids or []
                if not managed_unit_ids and current_user.unit_id:
                    managed_unit_ids = [current_user.unit_id]

                if managed_unit_ids:
                    query = query.outerjoin(User, Lead.current_attendant_id == User.id)
                    is_user_joined = True
                    query = query.where(
                        or_(
                            Lead.unit_id.in_(managed_unit_ids),
                            User.unit_id.in_(managed_unit_ids)
                        )
                    )
            elif current_user.role == "supervisor":
                if current_user.unit_id:
                    query = query.outerjoin(User, Lead.current_attendant_id == User.id)
                    is_user_joined = True
                    query = query.where(
                        or_(
                            Lead.unit_id == current_user.unit_id,
                            User.unit_id == current_user.unit_id
                        )
                    )
            elif current_user.role == "attendant":
                query = query.where(Lead.current_attendant_id == current_user.id)

        if unit_id:
            if not is_user_joined:
                query = query.outerjoin(User, Lead.current_attendant_id == User.id)
                is_user_joined = True
            query = query.where(
                or_(
                    Lead.unit_id == unit_id,
                    User.unit_id == unit_id
                )
            )

        if status_filter and status_filter.lower() != "all":
            query = query.where(Lead.status == status_filter.lower())

        if channel_filter and channel_filter.lower() != "all":
            query = query.where(func.lower(Lead.channel_code) == channel_filter.lower())

        if attendant_id:
            query = query.where(Lead.current_attendant_id == attendant_id)

        if banco_filter and banco_filter.lower() != "all":
            query = query.where(Lead.banco.ilike(f"%{banco_filter}%"))

        if tabela_filter and tabela_filter.lower() != "all":
            query = query.where(Lead.tabela.ilike(f"%{tabela_filter}%"))

        if disposition_filter and disposition_filter.lower() != "all":
            disp_lower = disposition_filter.lower()
            if disp_lower in ["none", "sem_tabulacao", "sem tabulação"]:
                query = query.where(Lead.disposition_id.is_(None))
            else:
                try:
                    disp_uuid = UUID(disposition_filter)
                    query = query.where(Lead.disposition_id == disp_uuid)
                except ValueError:
                    from app.models.disposition import Disposition
                    query = query.join(Lead.disposition).where(
                        or_(
                            Disposition.name.ilike(f"%{disposition_filter}%"),
                            Disposition.category.ilike(f"%{disposition_filter}%")
                        )
                    )

        if search:
            search_pattern = f"%{search}%"
            query = query.where(
                or_(
                    Lead.name.ilike(search_pattern),
                    Lead.phone.ilike(search_pattern),
                    Lead.cpf.ilike(search_pattern),
                    Lead.verified_cpf.ilike(search_pattern),
                    Lead.email.ilike(search_pattern),
                    Lead.campaign_name.ilike(search_pattern),
                    Lead.banco.ilike(search_pattern),
                    Lead.tabela.ilike(search_pattern)
                )
            )

        count_query = select(func.count()).select_from(query.subquery())
        total_res = await self.db.execute(count_query)
        total = total_res.scalar() or 0

        offset = (page - 1) * limit
        query = query.order_by(Lead.created_at.desc()).offset(offset).limit(limit)

        result = await self.db.execute(query)
        leads = list(result.scalars().all())
        for l in leads:
            l.unassigned_sla_minutes = unassigned_sla
        return leads, total

    async def update_status(self, lead_id: UUID, new_status: str, current_user: Optional[User] = None) -> Optional[Lead]:
        lead = await self.get_lead_by_id(lead_id)
        if not lead:
            return None

        old_status = lead.status
        now = datetime.now(timezone.utc)
        lead.status = new_status
        lead.last_interaction_at = now
        if not lead.disposition_id:
            lead.disposition_timeout_at = None

        if old_status != new_status:
            await record_lead_event(
                db=self.db,
                lead_id=lead.id,
                event_type="status_updated",
                title=f"Status alterado: {old_status} → {new_status}",
                description=f"Status do lead alterado de '{old_status}' para '{new_status}'.",
                attendant_id=current_user.id if current_user else lead.current_attendant_id,
                attendant_name=current_user.name if current_user else None,
                event_metadata={"old_status": old_status, "new_status": new_status},
                created_at=now,
            )

        await self.db.commit()

        return await self.get_lead_by_id(lead_id)

    async def update_details(self, lead_id: UUID, details, current_user: Optional[User] = None) -> Optional[Lead]:
        lead = await self.get_lead_by_id(lead_id)
        if not lead:
            return None

        readonly_keys: set[str] = set()
        custom_labels: dict[str, str] = {}
        if getattr(lead, "channel_code", None):
            chan_res = await self.db.execute(
                select(Channel).where(func.lower(Channel.code) == func.lower(lead.channel_code.strip()))
            )
            chan = chan_res.scalar_one_or_none()
            if chan and isinstance(chan.allowed_fields, list):
                for item in chan.allowed_fields:
                    if isinstance(item, dict) and item.get("key"):
                        k_str = str(item["key"])
                        if item.get("label"):
                            custom_labels[k_str] = str(item["label"])
                        if item.get("isReadOnly") is True:
                            readonly_keys.add(k_str)

        fields_set = getattr(details, "model_fields_set", set())

        standard_labels = {
            "name": "Nome",
            "phone": "Telefone",
            "cpf": "CPF",
            "verified_cpf": "CPF Verificado",
            "email": "E-mail",
            "product_name": "Produto",
            "campaign_name": "Campanha",
            "proposal_number": "Nº Proposta",
            "notes": "Observações",
            "prazo": "Prazo",
            "margem": "Margem",
            "valor_liberado": "Valor Liberado",
            "banco": "Banco",
            "tabela": "Tabela",
        }

        standard_updatable = list(standard_labels.keys())
        changes = []

        def _norm(v):
            return None if v == "" else v

        for field_name in standard_updatable:
            if field_name in readonly_keys:
                continue
            if field_name in fields_set or getattr(details, field_name, None) is not None:
                val = getattr(details, field_name, None)
                if field_name == "name" and not val:
                    continue
                old_val = getattr(lead, field_name, None)
                if _norm(old_val) != _norm(val):
                    changes.append({
                        "field": field_name,
                        "label": standard_labels[field_name],
                        "old": old_val,
                        "new": val,
                    })
                setattr(lead, field_name, val)

        if hasattr(details, "custom_fields") and details.custom_fields is not None:
            current = dict(lead.custom_fields or {})
            for k, v in details.custom_fields.items():
                if k not in readonly_keys:
                    old_cf = current.get(k)
                    if _norm(old_cf) != _norm(v):
                        changes.append({
                            "field": f"custom_fields.{k}",
                            "label": custom_labels.get(k, k),
                            "old": old_cf,
                            "new": v,
                        })
                    current[k] = v
            lead.custom_fields = current

        now = datetime.now(timezone.utc)
        lead.last_interaction_at = now
        if not lead.disposition_id:
            lead.disposition_timeout_at = None

        if changes:
            changed_names = ", ".join(c["label"] for c in changes)
            await record_lead_event(
                db=self.db,
                lead_id=lead.id,
                event_type="details_updated",
                title="Alteração na ficha do lead",
                description=f"Campos atualizados: {changed_names}",
                attendant_id=current_user.id if current_user else lead.current_attendant_id,
                attendant_name=current_user.name if current_user else None,
                event_metadata={"changes": changes},
                created_at=now,
            )

        await self.db.commit()
        return await self.get_lead_by_id(lead_id)

    async def get_default_reveal_disposition(self, channel_code: Optional[str] = None) -> Optional[Disposition]:
        from app.models.disposition import Disposition
        from app.models.channel import Channel
        from sqlalchemy import case, not_, func

        # 1. Se o canal estiver presente, buscar se tem tabulação ativa vinculada com is_default_on_reveal=True
        if channel_code and channel_code.strip():
            chan_res = await self.db.execute(
                select(Channel).options(selectinload(Channel.dispositions)).where(
                    func.lower(Channel.code) == func.lower(channel_code.strip())
                )
            )
            chan = chan_res.scalar_one_or_none()
            if chan and chan.dispositions:
                for d in chan.dispositions:
                    if d.is_active and getattr(d, "is_default_on_reveal", False):
                        return d

        # 2. Busca pela tabulação ativa do sistema marcada explicitamente com is_default_on_reveal=True
        query = (
            select(Disposition)
            .where(
                Disposition.is_active.is_(True),
                Disposition.is_default_on_reveal.is_(True),
            )
            .order_by(Disposition.id.asc())
        )
        res = await self.db.execute(query)
        disp = res.scalars().first()
        if disp:
            return disp

        # 3. Se nenhuma tabulação estiver marcada como padrão ainda, fallback seguro procurando "Em Contato"
        fb_query = (
            select(Disposition)
            .where(
                Disposition.is_active.is_(True),
                Disposition.name.ilike("%Em Contato%"),
                not_(Disposition.name.ilike("%Sem Contato%")),
                not_(Disposition.name.ilike("%Sem Tabulação%")),
                not_(Disposition.category.ilike("%Perda%")),
                not_(Disposition.category.ilike("%Sem Tabulação%")),
            )
            .order_by(
                case((func.lower(func.trim(Disposition.name)) == "em contato", 1), else_=2),
                Disposition.id.asc()
            )
        )
        res_fb = await self.db.execute(fb_query)
        return res_fb.scalars().first()

    get_em_contato_disposition = get_default_reveal_disposition

    async def reveal_lead(self, lead_id: UUID) -> Optional[Lead]:
        from app.models.disposition import Disposition
        from datetime import timedelta

        query = select(Lead).options(
            selectinload(Lead.current_attendant),
            selectinload(Lead.unit),
            selectinload(Lead.disposition)
        ).where(Lead.id == lead_id)
        result = await self.db.execute(query)
        lead = result.scalar_one_or_none()

        if not lead:
            return None

        now = datetime.now(timezone.utc)
        lead.is_revealed = True
        lead.revealed_at = now

        # Tabular com a tabulação padrão de revelação caso ainda não esteja tabulado ou em estado inicial
        current_disp_name = (lead.disposition.name or "").lower() if lead.disposition else ""
        should_tabulate_on_reveal = (
            not lead.disposition_id or
            "sem contato" in current_disp_name or
            "sem tabula" in current_disp_name
        )

        if should_tabulate_on_reveal:
            disp = await self.get_default_reveal_disposition(lead.channel_code)

            if disp:
                lead.disposition_id = disp.id
                lead.dispositioned_at = now
                if disp.has_timeout and disp.timeout_minutes and disp.timeout_minutes > 0:
                    from app.core.business_hours import calculate_smart_business_deadline
                    lead.disposition_timeout_at = await calculate_smart_business_deadline(
                        self.db, now, disp.timeout_minutes
                    )
                else:
                    lead.disposition_timeout_at = None

                # Registrar evento no histórico de tabulações
                tabulation_entry = LeadTabulation(
                    lead_id=lead.id,
                    attendant_id=lead.current_attendant_id,
                    disposition_id=disp.id,
                    disposition_name=disp.name,
                    disposition_notes="Tabulação inicial (ao revelar lead)",
                    created_at=now
                )
                self.db.add(tabulation_entry)

                await record_lead_event(
                    db=self.db,
                    lead_id=lead.id,
                    event_type="tabulated",
                    title=f"Tabulação: {disp.name}",
                    description="Tabulação automática ao revelar lead",
                    attendant_id=lead.current_attendant_id,
                    attendant_name=lead.current_attendant.name if lead.current_attendant else None,
                    event_metadata={"disposition_id": str(disp.id), "disposition_name": disp.name},
                    created_at=now
                )

                if lead.current_attendant_id:
                    await self.db.execute(
                        update(LeadAssignment)
                        .where(
                            LeadAssignment.lead_id == lead.id,
                            LeadAssignment.attendant_id == lead.current_attendant_id,
                            LeadAssignment.status == "active"
                        )
                        .values(
                            disposition_name=disp.name,
                            disposition_notes="Tabulação inicial (ao revelar lead)"
                        )
                    )

        # Registrar evento de revelação do lead
        await record_lead_event(
            db=self.db,
            lead_id=lead.id,
            event_type="revealed",
            title="Dados de contato revelados",
            description=f"Atendente visualizou o telefone e dados sensíveis do lead",
            attendant_id=lead.current_attendant_id,
            attendant_name=lead.current_attendant.name if lead.current_attendant else None,
            created_at=now
        )

        if lead.status == "new":
            lead.status = "assigned"

        lead.last_interaction_at = now
        await self.db.commit()

        try:
            from app.core.socket_manager import emit_lead_updated
            lead_dict = {
                "id": str(lead.id),
                "name": lead.name,
                "phone": lead.phone,
                "status": lead.status,
                "is_revealed": lead.is_revealed,
                "disposition_name": lead.disposition.name if lead.disposition else "",
                "assigned_at": lead.assigned_at.isoformat() if lead.assigned_at else None,
                "attendant_name": lead.current_attendant.name if lead.current_attendant else ""
            }
            await emit_lead_updated(lead_dict)
        except Exception:
            pass

        return await self.get_lead_by_id(lead_id)

    async def reassign_lead(
        self,
        lead_id: UUID,
        new_attendant_id: UUID,
        reason: str = "manually_reassigned",
        assigned_by: Optional[User] = None,
    ) -> Optional[Lead]:
        lead = await self.get_lead_by_id(lead_id)
        if not lead:
            return None

        target_user = await self.db.get(User, new_attendant_id)
        if not target_user:
            raise HTTPException(status_code=404, detail="Atendente destino não encontrado")
        if not target_user.is_active:
            raise HTTPException(status_code=400, detail="Não é permitido reatribuir leads para atendentes inativos")
        if target_user.role != "attendant":
            raise HTTPException(status_code=400, detail="Não é permitido reatribuir leads para gerentes ou supervisores")

        old_attendant_id = lead.current_attendant_id
        now = datetime.now(timezone.utc)

        # Invalidate old active assignment
        if old_attendant_id:
            await self.db.execute(
                update(LeadAssignment)
                .where(
                    LeadAssignment.lead_id == lead_id,
                    LeadAssignment.attendant_id == old_attendant_id,
                    LeadAssignment.status == "active"
                )
                .values(status=reason, unassigned_at=now)
            )

        # Assign to new attendant
        from app.features.dispositions.service import DispositionService
        from app.core.business_hours import calculate_smart_business_deadline
        target_sla_minutes = await DispositionService(self.db).get_unassigned_sla_minutes()
        lead.current_attendant_id = new_attendant_id
        lead.status = "assigned"
        lead.assigned_at = now
        if not lead.disposition_id:
            lead.disposition_timeout_at = await calculate_smart_business_deadline(
                self.db, now, target_sla_minutes
            )

        new_assignment = LeadAssignment(
            lead_id=lead.id,
            attendant_id=new_attendant_id,
            status="active",
            assigned_at=now
        )
        self.db.add(new_assignment)

        # Registrar evento de reatribuição na timeline
        desc_parts = []
        if assigned_by:
            desc_parts.append(f"Atribuído por {assigned_by.name}")
        desc_parts.append(f"Motivo: {reason}")

        await record_lead_event(
            db=self.db,
            lead_id=lead.id,
            event_type="reassigned",
            title=f"Reatribuído para {target_user.name}",
            description=" • ".join(desc_parts),
            attendant_id=new_attendant_id,
            attendant_name=target_user.name,
            event_metadata={
                "reason": reason,
                "previous_attendant_id": str(old_attendant_id) if old_attendant_id else None,
                "reassigned_by_id": str(assigned_by.id) if assigned_by else None,
                "reassigned_by_name": assigned_by.name if assigned_by else None,
            },
            created_at=now
        )

        await self.db.commit()

        # Fetch attendant for notification
        new_attendant_res = await self.db.execute(select(User).where(User.id == new_attendant_id))
        new_attendant = new_attendant_res.scalar_one_or_none()

        active_count, max_leads, is_full = await self.check_attendant_esteira_capacity(new_attendant_id)

        lead_dict = {
            "id": str(lead.id),
            "name": lead.name,
            "phone": lead.phone,
            "email": lead.email,
            "status": lead.status,
            "assigned_at": lead.assigned_at.isoformat() if lead.assigned_at else None,
            "attendant_name": new_attendant.name if new_attendant else "",
            "is_esteira_full": is_full,
            "active_count": active_count,
            "max_leads": max_leads,
        }
        await emit_lead_reassigned(str(old_attendant_id) if old_attendant_id else "", str(new_attendant_id), lead_dict)
        if is_full:
            from app.core.socket_manager import emit_attendant_esteira_full
            await emit_attendant_esteira_full(str(new_attendant_id), {
                "active_count": active_count,
                "max_leads": max_leads,
                "lead_id": str(lead.id),
                "lead_name": lead.name,
            })

        return await self.get_lead_by_id(lead_id)

    async def claim_lead(self, lead_id: UUID, current_user: User) -> Lead:
        from fastapi import HTTPException

        bucket_lead = await self.db.get(BucketLead, lead_id)
        if bucket_lead:
            # Valida se o usuário pertence a uma das unidades participantes do canal do lead
            if not await self._validate_user_can_access_channel(current_user, bucket_lead.channel_code):
                raise HTTPException(
                    status_code=403,
                    detail="Sua unidade não tem permissão ou está com a distribuição pausada para pegar leads deste canal."
                )

            if current_user.role == "attendant":
                from app.models.disposition import Disposition
                active_count_res = await self.db.execute(
                    select(func.count(Lead.id))
                    .outerjoin(Disposition, Lead.disposition_id == Disposition.id)
                    .where(
                        Lead.current_attendant_id == current_user.id,
                        Lead.is_simulation.is_(False),
                        Lead.status.in_(["assigned", "in_progress"]),
                        or_(
                            Lead.disposition_id.is_(None),
                            Disposition.category.ilike("%Sem Tabulação%"),
                            Disposition.name.ilike("%Sem Tabulação%")
                        )
                    )
                )
                cnt = active_count_res.scalar() or 0
                if cnt >= current_user.max_simultaneous_leads:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Você já atingiu seu limite máximo de leads sem tabulação ({current_user.max_simultaneous_leads}). Tabule um atendimento pendente antes de pegar novos leads."
                    )

            now = datetime.now(timezone.utc)
            from app.features.dispositions.service import DispositionService
            from app.core.business_hours import calculate_smart_business_deadline
            target_sla_minutes = await DispositionService(self.db).get_unassigned_sla_minutes()
            first_contact_deadline = await calculate_smart_business_deadline(
                self.db, now, target_sla_minutes
            )

            disp = await self.get_default_reveal_disposition(bucket_lead.channel_code)
            disp_timeout = None
            if disp and disp.has_timeout and disp.timeout_minutes and disp.timeout_minutes > 0:
                disp_timeout = await calculate_smart_business_deadline(
                    self.db, now, disp.timeout_minutes
                )
            else:
                disp_timeout = first_contact_deadline

            lead = Lead(
                id=bucket_lead.id,
                name=bucket_lead.name,
                phone=bucket_lead.phone,
                cpf=bucket_lead.cpf,
                verified_cpf=bucket_lead.verified_cpf,
                proposal_number=bucket_lead.proposal_number,
                notes=bucket_lead.notes,
                email=bucket_lead.email,
                meta_lead_id=bucket_lead.meta_lead_id,
                campaign_name=bucket_lead.campaign_name,
                product_name=bucket_lead.product_name,
                channel_code=bucket_lead.channel_code,
                prazo=bucket_lead.prazo,
                margem=bucket_lead.margem,
                valor_liberado=bucket_lead.valor_liberado,
                banco=bucket_lead.banco,
                tabela=bucket_lead.tabela,
                custom_fields=bucket_lead.custom_fields or {},
                status="assigned",
                current_attendant_id=current_user.id,
                assigned_at=now,
                disposition_id=disp.id if disp else None,
                dispositioned_at=now if disp else None,
                disposition_timeout_at=disp_timeout,
                unit_id=current_user.unit_id or bucket_lead.unit_id,
                created_at=bucket_lead.created_at
            )

            await self.db.delete(bucket_lead)
            self.db.add(lead)

            current_user.last_assigned_at = now
            new_assignment = LeadAssignment(
                lead_id=lead.id,
                attendant_id=current_user.id,
                status="active",
                disposition_name=disp.name if disp else None,
                disposition_notes="Tabulação automática ao assumir lead" if disp else None,
                assigned_at=now
            )
            self.db.add(new_assignment)

            if disp:
                tabulation_entry = LeadTabulation(
                    lead_id=lead.id,
                    attendant_id=current_user.id,
                    disposition_id=disp.id,
                    disposition_name=disp.name,
                    disposition_notes="Tabulação automática ao assumir lead",
                    created_at=now
                )
                self.db.add(tabulation_entry)

            # Registrar evento de captura do balde na timeline
            await record_lead_event(
                db=self.db,
                lead_id=lead.id,
                event_type="claimed_from_bucket",
                title=f"Capturado do Balde por {current_user.name}",
                description="Lead retirado da fila do balde e assumido para atendimento",
                attendant_id=current_user.id,
                attendant_name=current_user.name,
                created_at=now
            )

            await self.db.commit()

            try:
                from app.core.socket_manager import emit_attendant_esteira_full
                active_count, max_leads, is_full = await self.check_attendant_esteira_capacity(current_user.id)
                lead_dict = {
                    "id": str(lead.id),
                    "name": lead.name,
                    "phone": lead.phone,
                    "email": lead.email,
                    "status": lead.status,
                    "assigned_at": lead.assigned_at.isoformat() if lead.assigned_at else None,
                    "attendant_name": current_user.name,
                    "is_esteira_full": is_full,
                    "active_count": active_count,
                    "max_leads": max_leads,
                }
                await emit_lead_assigned(str(current_user.id), lead_dict)
                if is_full:
                    await emit_attendant_esteira_full(str(current_user.id), {
                        "active_count": active_count,
                        "max_leads": max_leads,
                        "lead_id": str(lead.id),
                        "lead_name": lead.name,
                    })
            except Exception:
                pass

            return await self.get_lead_by_id(lead.id)

        lead = await self.db.get(Lead, lead_id)
        if not lead:
            raise HTTPException(status_code=404, detail="Lead não encontrado")

        if lead.current_attendant_id is not None and lead.status not in ["new", "expired"]:
            raise HTTPException(status_code=400, detail="Este lead já está atribuído a outro atendente")

        # Valida se o usuário pertence a uma das unidades participantes do canal do lead
        if not await self._validate_user_can_access_channel(current_user, lead.channel_code):
            raise HTTPException(
                status_code=403,
                detail="Sua unidade não tem permissão para pegar leads deste canal."
            )

        # Checagem de capacidade caso o usuário seja atendente
        if current_user.role == "attendant":
            from app.models.disposition import Disposition
            active_count_res = await self.db.execute(
                select(func.count(Lead.id))
                .outerjoin(Disposition, Lead.disposition_id == Disposition.id)
                .where(
                    Lead.current_attendant_id == current_user.id,
                    Lead.status.in_(["assigned", "in_progress"]),
                    or_(
                        Lead.disposition_id.is_(None),
                        Disposition.category.ilike("%Sem Tabulação%"),
                        Disposition.name.ilike("%Sem Tabulação%")
                    )
                )
            )
            cnt = active_count_res.scalar() or 0
            if cnt >= current_user.max_simultaneous_leads:
                raise HTTPException(
                    status_code=400,
                    detail=f"Você já atingiu seu limite máximo de leads sem tabulação ({current_user.max_simultaneous_leads}). Tabule um atendimento pendente antes de pegar novos leads."
                )

        now = datetime.now(timezone.utc)
        from app.features.dispositions.service import DispositionService
        from app.core.business_hours import calculate_smart_business_deadline
        target_sla_minutes = await DispositionService(self.db).get_unassigned_sla_minutes()
        lead.current_attendant_id = current_user.id
        lead.status = "assigned"
        lead.assigned_at = now
        lead.unit_id = current_user.unit_id or lead.unit_id

        disp = await self.get_default_reveal_disposition(lead.channel_code)
        current_disp_name = (lead.disposition.name or "").lower() if lead.disposition else ""
        if not lead.disposition_id or "sem contato" in current_disp_name or "sem tabula" in current_disp_name:
            if disp:
                lead.disposition_id = disp.id
                lead.dispositioned_at = now
                if disp.has_timeout and disp.timeout_minutes and disp.timeout_minutes > 0:
                    lead.disposition_timeout_at = await calculate_smart_business_deadline(
                        self.db, now, disp.timeout_minutes
                    )
                else:
                    lead.disposition_timeout_at = None
            else:
                lead.disposition_timeout_at = await calculate_smart_business_deadline(
                    self.db, now, target_sla_minutes
                )
        current_user.last_assigned_at = now

        new_assignment = LeadAssignment(
            lead_id=lead.id,
            attendant_id=current_user.id,
            status="active",
            disposition_name=disp.name if disp else None,
            disposition_notes="Tabulação inicial ao pegar lead" if disp else None,
            assigned_at=now
        )
        self.db.add(new_assignment)

        if disp:
            tabulation_entry = LeadTabulation(
                lead_id=lead.id,
                attendant_id=current_user.id,
                disposition_id=disp.id,
                disposition_name=disp.name,
                disposition_notes="Tabulação inicial ao pegar lead",
                created_at=now
            )
            self.db.add(tabulation_entry)

        # Registrar evento de alocação da esteira
        await record_lead_event(
            db=self.db,
            lead_id=lead.id,
            event_type="assigned",
            title=f"Assumido da esteira por {current_user.name}",
            description="Atendente capturou o lead da esteira para atendimento",
            attendant_id=current_user.id,
            attendant_name=current_user.name,
            created_at=now
        )

        await self.db.commit()

        # Dispara notificação via Socket
        try:
            from app.core.socket_manager import emit_attendant_esteira_full
            active_count, max_leads, is_full = await self.check_attendant_esteira_capacity(current_user.id)
            lead_dict = {
                "id": str(lead.id),
                "name": lead.name,
                "phone": lead.phone,
                "email": lead.email,
                "status": lead.status,
                "assigned_at": lead.assigned_at.isoformat() if lead.assigned_at else None,
                "attendant_name": current_user.name,
                "is_esteira_full": is_full,
                "active_count": active_count,
                "max_leads": max_leads,
            }
            await emit_lead_assigned(str(current_user.id), lead_dict)
            if is_full:
                await emit_attendant_esteira_full(str(current_user.id), {
                    "active_count": active_count,
                    "max_leads": max_leads,
                    "lead_id": str(lead.id),
                    "lead_name": lead.name,
                })
        except Exception:
            pass

        return await self.get_lead_by_id(lead.id)

    async def list_sla_breaches(
        self,
        page: int = 1,
        limit: int = 10,
        attendant_id: Optional[UUID] = None,
        unit_id: Optional[UUID] = None,
        breach_type: Optional[str] = None
    ) -> Tuple[List[SlaBreach], int]:
        query = select(SlaBreach).options(
            selectinload(SlaBreach.attendant),
            selectinload(SlaBreach.unit)
        )

        if attendant_id:
            query = query.where(SlaBreach.attendant_id == attendant_id)
        if unit_id:
            query = query.where(SlaBreach.unit_id == unit_id)
        if breach_type:
            query = query.where(SlaBreach.breach_type == breach_type)

        count_query = select(func.count()).select_from(query.subquery())
        total_res = await self.db.execute(count_query)
        total = total_res.scalar() or 0

        query = query.order_by(SlaBreach.breached_at.desc()).offset((page - 1) * limit).limit(limit)
        result = await self.db.execute(query)
        items = list(result.scalars().all())

        return items, total

    async def get_lead_history(self, lead_id: UUID) -> List[dict]:
        # 1. Tentar buscar da tabela unificada de eventos (LeadEvent)
        events_query = (
            select(LeadEvent)
            .options(selectinload(LeadEvent.attendant))
            .where(LeadEvent.lead_id == lead_id)
            .order_by(LeadEvent.created_at.asc())
        )
        events_res = await self.db.execute(events_query)
        events = events_res.scalars().all()

        if events:
            result_list = []
            for ev in events:
                result_list.append({
                    "id": ev.id,
                    "lead_id": ev.lead_id,
                    "event_type": ev.event_type,
                    "title": ev.title,
                    "description": ev.description,
                    "attendant_id": ev.attendant_id,
                    "attendant_name": ev.attendant_name or (ev.attendant.name if ev.attendant else "Sistema"),
                    "attendant_email": ev.attendant.email if ev.attendant else "",
                    "status": ev.event_type,
                    "created_at": ev.created_at,
                    "event_metadata": ev.event_metadata or {},
                    # Compatibilidade retroativa para UI
                    "assigned_at": ev.created_at,
                    "unassigned_at": None,
                    "duration_seconds": None,
                    "disposition_name": (ev.event_metadata.get("disposition_name") if ev.event_metadata else None) or (ev.title if ev.event_type == "tabulated" else None),
                    "disposition_notes": ev.description if ev.event_type == "tabulated" else None,
                })
            return result_list

        # 2. Fallback legado se ainda não houver eventos na nova tabela
        assign_query = (
            select(LeadAssignment)
            .options(selectinload(LeadAssignment.attendant))
            .where(LeadAssignment.lead_id == lead_id)
            .order_by(LeadAssignment.assigned_at.asc())
        )
        assign_res = await self.db.execute(assign_query)
        assignments = assign_res.scalars().all()

        tab_query = (
            select(LeadTabulation)
            .options(selectinload(LeadTabulation.attendant))
            .where(LeadTabulation.lead_id == lead_id)
            .order_by(LeadTabulation.created_at.asc())
        )
        tab_res = await self.db.execute(tab_query)
        tabulations = tab_res.scalars().all()

        events_list = []
        now = datetime.now(timezone.utc)
        tabulated_attendant_ids = {t.attendant_id for t in tabulations if t.attendant_id}

        for assign in assignments:
            if assign.status == "active" and assign.attendant_id in tabulated_attendant_ids:
                continue

            end_time = assign.unassigned_at or (now if assign.status == "active" else None)
            duration = None
            if assign.assigned_at and end_time:
                duration = int((end_time - assign.assigned_at).total_seconds())

            events_list.append({
                "id": assign.id,
                "lead_id": assign.lead_id,
                "event_type": "assignment",
                "title": f"Atribuído a {assign.attendant.name if assign.attendant else 'Atendente'}",
                "description": assign.disposition_notes,
                "attendant_id": assign.attendant_id,
                "attendant_name": assign.attendant.name if assign.attendant else "Desconhecido",
                "attendant_email": assign.attendant.email if assign.attendant else "",
                "status": assign.status,
                "created_at": assign.assigned_at,
                "assigned_at": assign.assigned_at,
                "unassigned_at": assign.unassigned_at,
                "duration_seconds": duration,
                "disposition_name": None,
                "disposition_notes": None,
                "_timestamp": assign.assigned_at or now
            })

        for tab in tabulations:
            events_list.append({
                "id": tab.id,
                "lead_id": tab.lead_id,
                "event_type": "tabulation",
                "title": f"Tabulação: {tab.disposition_name}",
                "description": tab.disposition_notes,
                "attendant_id": tab.attendant_id,
                "attendant_name": tab.attendant.name if tab.attendant else "Desconhecido",
                "attendant_email": tab.attendant.email if tab.attendant else "",
                "status": "tabulated",
                "created_at": tab.created_at,
                "assigned_at": tab.created_at,
                "unassigned_at": None,
                "duration_seconds": None,
                "disposition_name": tab.disposition_name,
                "disposition_notes": tab.disposition_notes,
                "_timestamp": tab.created_at or now
            })

        events_list.sort(key=lambda x: x["_timestamp"])
        for e in events_list:
            e.pop("_timestamp", None)

        return events_list

    async def get_attendant_performance(
        self,
        year: Optional[int] = None,
        month: Optional[int] = None,
        current_user: Optional[User] = None
    ) -> List[dict]:
        from app.models.disposition import Disposition
        from sqlalchemy import extract, func, case, or_

        u_query = select(User).where(User.role == "attendant")
        if current_user:
            if current_user.role == "manager":
                managed_unit_ids = current_user.managed_unit_ids or []
                if not managed_unit_ids and current_user.unit_id:
                    managed_unit_ids = [current_user.unit_id]
                if managed_unit_ids:
                    u_query = u_query.where(User.unit_id.in_(managed_unit_ids))
            elif current_user.role == "supervisor":
                if current_user.unit_id:
                    u_query = u_query.where(User.unit_id == current_user.unit_id)
            elif current_user.role == "attendant":
                u_query = u_query.where(User.id == current_user.id)

        user_res = await self.db.execute(u_query)
        attendants = list(user_res.scalars().all())

        if not attendants:
            return []

        attendant_ids = [u.id for u in attendants]
        lead_date = func.coalesce(Lead.dispositioned_at, Lead.assigned_at, Lead.created_at)

        is_venda_cond = or_(
            func.lower(Lead.status) == "converted",
            func.lower(Disposition.category).like("%venda%"),
            func.lower(Disposition.category).like("%vendido%"),
            func.lower(Disposition.category).like("%sucesso%"),
            func.lower(Disposition.category).like("%fechado%"),
            func.lower(Disposition.category).like("%ganho%"),
            func.lower(Disposition.category).like("%pago%"),
            func.lower(Disposition.name).like("%venda%"),
            func.lower(Disposition.name).like("%vendido%"),
            func.lower(Disposition.name).like("%fechado%"),
            func.lower(Disposition.name).like("%convertido%"),
            func.lower(Disposition.name).like("%pago%")
        )

        is_perda_cond = or_(
            func.lower(Lead.status) == "lost",
            func.lower(Disposition.category).like("%perda%"),
            func.lower(Disposition.category).like("%perdido%"),
            func.lower(Disposition.category).like("%sem interesse%"),
            func.lower(Disposition.category).like("%recusado%"),
            func.lower(Disposition.category).like("%cancelado%"),
            func.lower(Disposition.category).like("%desistência%"),
            func.lower(Disposition.name).like("%perda%"),
            func.lower(Disposition.name).like("%perdido%"),
            func.lower(Disposition.name).like("%sem interesse%"),
            func.lower(Disposition.name).like("%desistência%")
        )

        agg_query = (
            select(
                Lead.current_attendant_id.label("attendant_id"),
                func.count(Lead.id).label("total_leads"),
                func.sum(case((is_venda_cond, 1), else_=0)).label("vendas"),
                func.sum(case((is_perda_cond, 1), else_=0)).label("perdas"),
                func.sum(case((is_venda_cond, func.coalesce(Lead.valor_liberado, 0.0)), else_=0.0)).label("valor_total_liberado")
            )
            .outerjoin(Disposition, Lead.disposition_id == Disposition.id)
            .where(Lead.current_attendant_id.in_(attendant_ids))
        )

        if year is not None:
            agg_query = agg_query.where(extract("year", lead_date) == year)
        if month is not None:
            agg_query = agg_query.where(extract("month", lead_date) == month)

        agg_query = agg_query.group_by(Lead.current_attendant_id)

        agg_res = await self.db.execute(agg_query)
        stats_map = {}
        for row in agg_res.all():
            att_id = row.attendant_id
            total_l = row.total_leads or 0
            v = row.vendas or 0
            p = row.perdas or 0
            val = float(row.valor_total_liberado or 0.0)
            outros = total_l - v - p
            if outros < 0:
                outros = 0
            stats_map[att_id] = {
                "total_leads": total_l,
                "vendas": v,
                "perdas": p,
                "outros": outros,
                "valor_total_liberado": val
            }

        result_items = []
        for u in attendants:
            st = stats_map.get(u.id, {
                "total_leads": 0,
                "vendas": 0,
                "perdas": 0,
                "outros": 0,
                "valor_total_liberado": 0.0
            })
            result_items.append({
                "id": u.id,
                "name": u.name,
                "email": u.email or "",
                "role": u.role or "attendant",
                "status": u.status or "offline",
                "total_leads": st["total_leads"],
                "vendas": st["vendas"],
                "perdas": st["perdas"],
                "outros": st["outros"],
                "valor_total_liberado": st["valor_total_liberado"]
            })

        result_items.sort(key=lambda x: (x["vendas"], x["valor_total_liberado"]), reverse=True)
        return result_items





