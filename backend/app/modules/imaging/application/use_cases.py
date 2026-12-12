"""Casos de uso de imágenes. El archivo va al ``FileStorage``; la base guarda sus datos.

Al subir, primero se guarda el archivo y luego la fila. Si la fila falla, el archivo se
borra: no quedan archivos huérfanos ni filas sin archivo.
"""

import hashlib
import logging
from dataclasses import dataclass, replace
from datetime import date
from typing import Any
from uuid import UUID, uuid4

from app.modules.audit.application.ports import AuditRecorder
from app.modules.audit.domain.events import AuditEvent
from app.modules.imaging.application.ports import AppointmentOwner, ImageRepository, PatientChecker
from app.modules.imaging.domain.entities import (
    EXTENSIONS,
    IMAGE_EDITABLE,
    Image,
    ImageKind,
    clean_filename,
    detect_content_type,
)
from app.shared.dental import ALL_TEETH
from app.shared.domain import DomainError, RequestContext
from app.shared.ports import Clock, FileStorage, UnitOfWork

logger = logging.getLogger("app.imaging")


@dataclass(frozen=True)
class ImagingDeps:
    images: ImageRepository
    patients: PatientChecker
    appointments: AppointmentOwner
    storage: FileStorage
    audit: AuditRecorder
    uow: UnitOfWork
    clock: Clock
    max_bytes: int


@dataclass(frozen=True)
class UploadInput:
    patient_id: UUID
    kind: ImageKind
    content: bytes
    original_name: str | None = None
    taken_on: date | None = None
    teeth: tuple[int, ...] = ()
    notes: str | None = None
    appointment_id: UUID | None = None


def image_not_found() -> DomainError:
    return DomainError("image_not_found", "No existe una imagen con ese identificador.")


def _check_teeth(teeth: list[int] | tuple[int, ...]) -> None:
    if len(set(teeth)) != len(teeth) or not set(teeth) <= ALL_TEETH:
        raise DomainError("invalid_teeth", "Hay dientes repetidos o fuera de la notación FDI.")


class _ImagingUseCase:
    def __init__(self, deps: ImagingDeps) -> None:
        self._d = deps

    async def _audit(
        self,
        action: str,
        actor_id: UUID,
        image_id: UUID,
        ctx: RequestContext,
        details: dict[str, object],
    ) -> None:
        await self._d.audit.record(
            AuditEvent(
                action=action,
                actor_user_id=actor_id,
                entity_type="image",
                entity_id=str(image_id),
                details=details,
                ip=ctx.ip,
                request_id=ctx.request_id,
            )
        )

    async def _load(self, image_id: UUID, *, include_deleted: bool = False) -> Image:
        image = await self._d.images.get(image_id)
        if image is None or (image.deleted_at is not None and not include_deleted):
            raise image_not_found()
        return image


class UploadImage(_ImagingUseCase):
    async def execute(self, actor_id: UUID, data: UploadInput, ctx: RequestContext) -> Image:
        await self._d.patients.execute(data.patient_id)
        if not data.content:
            raise DomainError("empty_file", "El archivo está vacío.")
        if len(data.content) > self._d.max_bytes:
            raise DomainError("file_too_large", "El archivo supera el tamaño permitido.")
        content_type = detect_content_type(data.content)
        if content_type is None:
            raise DomainError(
                "unsupported_file_type",
                "Solo se aceptan imágenes JPEG, PNG, WebP, TIFF o DICOM.",
            )
        _check_teeth(data.teeth)
        if data.appointment_id is not None:
            owner = await self._d.appointments.patient_of(data.appointment_id)
            if owner is None:
                raise DomainError(
                    "appointment_not_found", "No existe una cita con ese identificador."
                )
            if owner != data.patient_id:
                raise DomainError(
                    "appointment_patient_mismatch", "La cita no corresponde a ese paciente."
                )
        image_id = uuid4()
        image = Image(
            id=image_id,
            patient_id=data.patient_id,
            kind=data.kind,
            content_type=content_type,
            size_bytes=len(data.content),
            sha256=hashlib.sha256(data.content).hexdigest(),
            storage_key=f"patients/{data.patient_id}/{image_id}{EXTENSIONS[content_type]}",
            uploaded_by=actor_id,
            uploaded_at=self._d.clock.now(),
            original_name=clean_filename(data.original_name),
            taken_on=data.taken_on,
            teeth=list(data.teeth),
            notes=data.notes,
            appointment_id=data.appointment_id,
        )
        await self._d.storage.save(image.storage_key, data.content, content_type)
        try:
            await self._d.images.add(image)
            await self._audit(
                "image_uploaded",
                actor_id,
                image.id,
                ctx,
                {
                    "patient_id": str(image.patient_id),
                    "kind": image.kind.value,
                    "content_type": content_type,
                    "size_bytes": image.size_bytes,
                },
            )
            await self._d.uow.commit()
        except BaseException:
            await self._discard(image.storage_key)
            raise
        return image

    async def _discard(self, key: str) -> None:
        try:
            await self._d.storage.delete(key)
        except DomainError:  # pragma: no cover - se registra y se sigue con el error original
            logger.error("orphan_file_not_removed")


class ListImages(_ImagingUseCase):
    async def execute(
        self, patient_id: UUID, *, kind: ImageKind | None, include_deleted: bool
    ) -> list[Image]:
        await self._d.patients.execute(patient_id)
        return await self._d.images.list_for_patient(
            patient_id, kind=kind, include_deleted=include_deleted
        )


class GetImage(_ImagingUseCase):
    async def execute(self, image_id: UUID) -> Image:
        return await self._load(image_id)


class ReadImageContent(_ImagingUseCase):
    async def execute(self, image_id: UUID) -> tuple[Image, bytes]:
        image = await self._load(image_id)
        return image, await self._d.storage.read(image.storage_key)


class UpdateImage(_ImagingUseCase):
    async def execute(
        self, actor_id: UUID, image_id: UUID, changes: dict[str, Any], ctx: RequestContext
    ) -> Image:
        image = await self._load(image_id)
        unknown = set(changes) - set(IMAGE_EDITABLE)
        if unknown:  # pragma: no cover - el esquema de la API ya lo impide
            raise DomainError("validation_error", "Hay campos que no se pueden editar.")
        changed = sorted(k for k, v in changes.items() if getattr(image, k) != v)
        if not changed:
            return image
        updated = replace(image, **{k: changes[k] for k in changed})
        _check_teeth(updated.teeth)
        await self._d.images.save(updated)
        await self._audit("image_updated", actor_id, image.id, ctx, {"fields": changed})
        await self._d.uow.commit()
        return updated


class DeleteImage(_ImagingUseCase):
    """Borrado lógico con motivo: la fila y el archivo se conservan como historia
    clínica; la imagen deja de aparecer y de descargarse."""

    async def execute(
        self, actor_id: UUID, image_id: UUID, reason: str, ctx: RequestContext
    ) -> None:
        image = await self._load(image_id)
        await self._d.images.save(
            replace(image, deleted_at=self._d.clock.now(), delete_reason=reason)
        )
        await self._audit(
            "image_deleted", actor_id, image.id, ctx, {"patient_id": str(image.patient_id)}
        )
        await self._d.uow.commit()
