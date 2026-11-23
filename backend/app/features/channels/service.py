from uuid import UUID
from datetime import datetime, timezone
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
from app.models.channel import Channel, UnitChannel
from app.models.unit import Unit
from app.models.disposition import Disposition
from app.schemas.channel import ChannelCreate, ChannelUpdate

class ChannelService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_channels(self, active_only: bool = False) -> List[Channel]:
        query = select(Channel).options(
            selectinload(Channel.units),
            selectinload(Channel.unit_channels),
            selectinload(Channel.dispositions)
        ).order_by(Channel.name.asc())
        if active_only:
            query = query.where(Channel.is_active.is_(True))
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_channel_by_id(self, channel_id: UUID) -> Optional[Channel]:
        query = select(Channel).options(
            selectinload(Channel.units),
            selectinload(Channel.unit_channels),
            selectinload(Channel.dispositions)
        ).where(Channel.id == channel_id)
        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    async def create_channel(self, channel_in: ChannelCreate) -> Channel:
        code = channel_in.code
        if not code or not code.strip():
            count_res = await self.db.execute(select(func.count(Channel.id)))
            count = count_res.scalar() or 0
            code = f"CH_{count + 1}"

        unit_links = []
        if channel_in.unit_ids:
            units_res = await self.db.execute(select(Unit.id).where(Unit.id.in_(channel_in.unit_ids)))
            unit_links = [UnitChannel(unit_id=uid) for uid in units_res.scalars().all()]

        dispositions = []
        if channel_in.disposition_ids:
            disp_res = await self.db.execute(select(Disposition).where(Disposition.id.in_(channel_in.disposition_ids)))
            dispositions = list(disp_res.scalars().all())

        channel = Channel(
            name=channel_in.name.strip(),
            code=code.upper().strip(),
            is_active=channel_in.is_active,
            unit_channels=unit_links,
            dispositions=dispositions,
            allowed_fields=channel_in.allowed_fields
        )
        self.db.add(channel)
        await self.db.commit()
        return await self.get_channel_by_id(channel.id)

    async def update_channel(self, channel_id: UUID, channel_in: ChannelUpdate) -> Optional[Channel]:
        channel = await self.get_channel_by_id(channel_id)
        if not channel:
            return None

        if channel_in.name is not None:
            channel.name = channel_in.name.strip()
        if channel_in.code is not None and channel_in.code.strip():
            channel.code = channel_in.code.upper().strip()
        if channel_in.is_active is not None:
            channel.is_active = channel_in.is_active

        if channel_in.unit_ids is not None:
            units_res = await self.db.execute(select(Unit.id).where(Unit.id.in_(channel_in.unit_ids)))
            valid_unit_ids = list(units_res.scalars().all())
            existing_map = {uc.unit_id: uc for uc in channel.unit_channels}
            channel.unit_channels = [
                existing_map[uid] if uid in existing_map else UnitChannel(unit_id=uid)
                for uid in valid_unit_ids
            ]

        if channel_in.disposition_ids is not None:
            disp_res = await self.db.execute(select(Disposition).where(Disposition.id.in_(channel_in.disposition_ids)))
            channel.dispositions = list(disp_res.scalars().all())

        if channel_in.allowed_fields is not None:
            channel.allowed_fields = channel_in.allowed_fields

        await self.db.commit()
        return await self.get_channel_by_id(channel_id)

    async def set_unit_distribution_pause(
        self,
        channel_id: UUID,
        unit_id: UUID,
        paused: bool,
        admin_user_id: UUID
    ) -> Optional[Channel]:
        res = await self.db.execute(
            select(UnitChannel).where(
                UnitChannel.channel_id == channel_id,
                UnitChannel.unit_id == unit_id
            )
        )
        unit_channel = res.scalar_one_or_none()
        if not unit_channel:
            return None

        unit_channel.is_distribution_paused = paused
        if paused:
            unit_channel.paused_at = datetime.now(timezone.utc)
            unit_channel.paused_by_id = admin_user_id
        else:
            unit_channel.paused_at = None
            unit_channel.paused_by_id = None

        await self.db.commit()
        return await self.get_channel_by_id(channel_id)

    async def toggle_active(self, channel_id: UUID) -> Optional[Channel]:
        channel = await self.get_channel_by_id(channel_id)
        if not channel:
            return None
        channel.is_active = not channel.is_active
        await self.db.commit()
        return await self.get_channel_by_id(channel_id)

    async def delete_channel(self, channel_id: UUID) -> bool:
        channel = await self.get_channel_by_id(channel_id)
        if not channel:
            return False
        await self.db.delete(channel)
        await self.db.commit()
        return True
