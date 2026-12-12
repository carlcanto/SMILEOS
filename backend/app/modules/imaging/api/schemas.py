from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.imaging.domain.entities import Image, ImageKind
from app.shared.domain import DomainError
from app.shared.schemas import OptText2000, Reason500


class ImageOut(BaseModel):
    id: UUID
    patient_id: UUID
    appointment_id: UUID | None
    kind: ImageKind
    content_type: str
    size_bytes: int
    sha256: str
    original_name: str | None
    taken_on: date | None
    teeth: list[int]
    notes: str | None
    uploaded_by: UUID
    uploaded_at: datetime
    deleted_at: datetime | None
    delete_reason: str | None
    content_url: str

    @classmethod
    def build(cls, image: Image) -> "ImageOut":
        return cls(
            id=image.id,
            patient_id=image.patient_id,
            appointment_id=image.appointment_id,
            kind=image.kind,
            content_type=image.content_type,
            size_bytes=image.size_bytes,
            sha256=image.sha256,
            original_name=image.original_name,
            taken_on=image.taken_on,
            teeth=image.teeth,
            notes=image.notes,
            uploaded_by=image.uploaded_by,
            uploaded_at=image.uploaded_at,
            deleted_at=image.deleted_at,
            delete_reason=image.delete_reason,
            content_url=f"/api/v1/images/{image.id}/content",
        )


class ImagePatch(BaseModel):
    kind: ImageKind | None = None
    taken_on: date | None = None
    teeth: Annotated[list[int], Field(max_length=52)] | None = None
    notes: OptText2000 = None

    def changes(self) -> dict[str, Any]:
        values = self.model_dump(exclude_unset=True)
        for name in ("kind", "teeth"):
            if name in values and values[name] is None:
                raise DomainError("required_field", f"El campo {name} no puede quedar vacío.")
        return values


class DeleteImageIn(BaseModel):
    reason: Reason500
