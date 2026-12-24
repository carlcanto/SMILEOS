"""API de imágenes del paciente.

Permisos [POR CONFIRMAR, D-25]: todo el personal clínico (admin, odontólogo y recepción)
sube y ve imágenes, porque recepción suele recibir las que exporta el equipo de rayos X;
solo `admin` las borra. `soporte` no entra.
"""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile

from app.modules.audit.api.reads import ReadAuditDep
from app.modules.identity.api.dependencies import AdminUser, ClinicalStaff, ContextDep, SessionDep
from app.modules.imaging.api.schemas import DeleteImageIn, ImageOut, ImagePatch
from app.modules.imaging.application.use_cases import UploadInput
from app.modules.imaging.composition import Imaging
from app.modules.imaging.domain.entities import ImageKind
from app.shared.config import Settings
from app.shared.ports import FileStorage

router = APIRouter(prefix="/api/v1", tags=["imagenes"])


def get_imaging(request: Request, session: SessionDep) -> Imaging:
    settings: Settings = request.app.state.settings
    storage: FileStorage = request.app.state.storage
    return Imaging(session, storage, settings.max_upload_mb * 1024 * 1024)


ImagingDep = Annotated[Imaging, Depends(get_imaging)]


@router.post(
    "/patients/{patient_id}/images", summary="Subir una imagen de un paciente", status_code=201
)
async def upload_image(
    patient_id: UUID,
    user: ClinicalStaff,
    imaging: ImagingDep,
    ctx: ContextDep,
    request: Request,
    file: Annotated[UploadFile, File(description="JPEG, PNG, WebP, TIFF o DICOM")],
    kind: Annotated[ImageKind, Form()],
    taken_on: Annotated[date | None, Form()] = None,
    teeth: Annotated[list[int] | None, Form(max_length=52)] = None,
    notes: Annotated[str | None, Form(max_length=2000)] = None,
    appointment_id: Annotated[UUID | None, Form()] = None,
) -> ImageOut:
    """Sube una imagen (multipart/form-data). El tipo se reconoce por el contenido del
    archivo; el tamaño máximo lo fija ``MAX_UPLOAD_MB``."""
    settings: Settings = request.app.state.settings
    # Se lee un byte más del máximo para saber si lo supera sin cargar todo el archivo.
    content = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    image = await imaging.upload().execute(
        user.id,
        UploadInput(
            patient_id=patient_id,
            kind=kind,
            content=content,
            original_name=file.filename,
            taken_on=taken_on,
            teeth=tuple(teeth or ()),
            notes=(notes or "").strip() or None,
            appointment_id=appointment_id,
        ),
        ctx,
    )
    return ImageOut.build(image)


@router.get("/patients/{patient_id}/images", summary="Listar las imágenes de un paciente")
async def list_images(
    patient_id: UUID,
    _: ClinicalStaff,
    imaging: ImagingDep,
    audit: ReadAuditDep,
    kind: ImageKind | None = None,
    include_deleted: bool = False,
) -> list[ImageOut]:
    images = await imaging.list().execute(patient_id, kind=kind, include_deleted=include_deleted)
    await audit(patient_id, "images")
    return [ImageOut.build(i) for i in images]


@router.get("/images/{image_id}", summary="Consultar los datos de una imagen")
async def get_image(
    image_id: UUID, _: ClinicalStaff, imaging: ImagingDep, audit: ReadAuditDep
) -> ImageOut:
    image = await imaging.get().execute(image_id)
    await audit(image.patient_id, "image", image_id)
    return ImageOut.build(image)


@router.get(
    "/images/{image_id}/content",
    summary="Descargar una imagen",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}, "application/dicom": {}}}},
)
async def image_content(
    image_id: UUID, _: ClinicalStaff, imaging: ImagingDep, audit: ReadAuditDep
) -> Response:
    """El archivo, solo con sesión iniciada. No se guarda en cachés compartidas."""
    image, content = await imaging.content().execute(image_id)
    await audit(image.patient_id, "image_content", image_id)
    disposition = "attachment" if image.content_type == "application/dicom" else "inline"
    return Response(
        content=content,
        media_type=image.content_type,
        headers={
            "Content-Disposition": f'{disposition}; filename="{image.download_name}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "ETag": f'"{image.sha256}"',
        },
    )


@router.patch("/images/{image_id}", summary="Editar los datos de una imagen")
async def update_image(
    image_id: UUID, body: ImagePatch, user: ClinicalStaff, imaging: ImagingDep, ctx: ContextDep
) -> ImageOut:
    image = await imaging.update().execute(user.id, image_id, body.changes(), ctx)
    return ImageOut.build(image)


@router.post(
    "/images/{image_id}/delete", summary="Eliminar una imagen (borrado lógico)", status_code=204
)
async def delete_image(
    image_id: UUID, body: DeleteImageIn, admin: AdminUser, imaging: ImagingDep, ctx: ContextDep
) -> None:
    """Borrado lógico con motivo; el archivo se conserva como historia clínica."""
    await imaging.delete().execute(admin.id, image_id, body.reason, ctx)
