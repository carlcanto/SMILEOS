"""Raíz de composición de imágenes. El almacenamiento llega desde el arranque de la API
(``app.state.storage``), elegido por ``STORAGE_BACKEND``."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.infrastructure.recorder import SqlAuditRecorder
from app.modules.imaging.application.use_cases import (
    DeleteImage,
    GetImage,
    ImagingDeps,
    ListImages,
    ReadImageContent,
    UpdateImage,
    UploadImage,
)
from app.modules.imaging.infrastructure.repositories import (
    SqlAppointmentOwner,
    SqlImageRepository,
)
from app.modules.patients.composition import make_ensure_patient
from app.shared.infrastructure import SqlUnitOfWork, SystemClock
from app.shared.ports import FileStorage

_CLOCK = SystemClock()


def make_deps(session: AsyncSession, storage: FileStorage, max_bytes: int) -> ImagingDeps:
    return ImagingDeps(
        images=SqlImageRepository(session),
        patients=make_ensure_patient(session),
        appointments=SqlAppointmentOwner(session),
        storage=storage,
        audit=SqlAuditRecorder(session),
        uow=SqlUnitOfWork(session),
        clock=_CLOCK,
        max_bytes=max_bytes,
    )


class Imaging:
    """Fábrica de los casos de uso de una petición."""

    def __init__(self, session: AsyncSession, storage: FileStorage, max_bytes: int) -> None:
        self._deps = make_deps(session, storage, max_bytes)

    def upload(self) -> UploadImage:
        return UploadImage(self._deps)

    def list(self) -> ListImages:
        return ListImages(self._deps)

    def get(self) -> GetImage:
        return GetImage(self._deps)

    def content(self) -> ReadImageContent:
        return ReadImageContent(self._deps)

    def update(self) -> UpdateImage:
        return UpdateImage(self._deps)

    def delete(self) -> DeleteImage:
        return DeleteImage(self._deps)
