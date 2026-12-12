"""Imágenes del paciente: radiografías y fotos que exporta el software de cada equipo.

SmileOS no captura las imágenes (la doctora pidió no fusionar el software de captura):
las recibe ya exportadas. El tipo real del archivo se reconoce por su contenido, no por
el nombre ni por lo que declara el navegador.
"""

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID, uuid4


class ImageKind(StrEnum):
    PERIAPICAL = "radiografia_periapical"
    BITEWING = "radiografia_bitewing"
    PANORAMICA = "radiografia_panoramica"
    CEFALOMETRICA = "radiografia_cefalometrica"
    OCLUSAL = "radiografia_oclusal"
    TOMOGRAFIA = "tomografia"
    FOTO_INTRAORAL = "foto_intraoral"
    FOTO_EXTRAORAL = "foto_extraoral"
    OTRO = "otro"


# Tipo de contenido → extensión con la que se guarda.
EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/tiff": ".tif",
    "application/dicom": ".dcm",
}


def detect_content_type(data: bytes) -> str | None:
    """Reconoce el formato por sus primeros bytes («números mágicos»)."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "image/tiff"
    if data[128:132] == b"DICM":
        return "application/dicom"
    return None


_UNSAFE = re.compile(r"[\x00-\x1f\x7f\\/]+")


def clean_filename(name: str | None) -> str | None:
    """Nombre original para mostrarlo: sin ruta ni caracteres de control, 200 como máximo."""
    if not name:
        return None
    base = _UNSAFE.sub("_", name.replace("\\", "/").rsplit("/", 1)[-1]).strip(" ._")
    return base[:200] or None


@dataclass
class Image:
    patient_id: UUID
    kind: ImageKind
    content_type: str
    size_bytes: int
    sha256: str
    storage_key: str
    uploaded_by: UUID
    uploaded_at: datetime
    original_name: str | None = None
    taken_on: date | None = None
    teeth: list[int] = field(default_factory=list)
    notes: str | None = None
    appointment_id: UUID | None = None
    deleted_at: datetime | None = None
    delete_reason: str | None = None
    id: UUID = field(default_factory=uuid4)

    @property
    def download_name(self) -> str:
        return f"{self.id}{EXTENSIONS.get(self.content_type, '')}"


IMAGE_EDITABLE = ("kind", "taken_on", "teeth", "notes")
