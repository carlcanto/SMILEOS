from dataclasses import fields
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.agenda.infrastructure.orm import AppointmentRecord
from app.modules.imaging.domain.entities import Image, ImageKind
from app.modules.imaging.infrastructure.orm import ImageRecord

_FIELDS = [f.name for f in fields(Image) if f.name != "kind"]


def _to_entity(record: ImageRecord) -> Image:
    values: dict[str, Any] = {name: getattr(record, name) for name in _FIELDS}
    values["teeth"] = list(record.teeth or [])
    return Image(kind=ImageKind(record.kind), **values)


def _apply(image: Image, record: ImageRecord) -> None:
    for name in _FIELDS:
        setattr(record, name, getattr(image, name))
    record.teeth = list(image.teeth)
    record.kind = image.kind.value


class SqlImageRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, image: Image) -> None:
        record = ImageRecord()
        _apply(image, record)
        self._session.add(record)
        await self._session.flush()

    async def get(self, image_id: UUID) -> Image | None:
        record = await self._session.get(ImageRecord, image_id)
        return _to_entity(record) if record else None

    async def save(self, image: Image) -> None:
        record = await self._session.get(ImageRecord, image.id)
        assert record is not None
        _apply(image, record)
        await self._session.flush()

    async def list_for_patient(
        self, patient_id: UUID, *, kind: ImageKind | None, include_deleted: bool
    ) -> list[Image]:
        query = (
            select(ImageRecord)
            .where(ImageRecord.patient_id == patient_id)
            .order_by(ImageRecord.uploaded_at.desc(), ImageRecord.id)
        )
        if kind is not None:
            query = query.where(ImageRecord.kind == kind.value)
        if not include_deleted:
            query = query.where(ImageRecord.deleted_at.is_(None))
        return [_to_entity(r) for r in await self._session.scalars(query)]


class SqlAppointmentOwner:
    """Lectura mínima de la agenda: de quién es una cita."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def patient_of(self, appointment_id: UUID) -> UUID | None:
        patient_id: UUID | None = await self._session.scalar(
            select(AppointmentRecord.patient_id).where(AppointmentRecord.id == appointment_id)
        )
        return patient_id
