"""Casos de uso del expediente clínico.

La auditoría guarda qué se hizo y sobre qué registro, nunca el contenido clínico.
"""

from dataclasses import dataclass, replace
from datetime import date
from typing import Any
from uuid import UUID

from app.modules.audit.application.ports import AuditRecorder
from app.modules.audit.domain.events import AuditEvent
from app.modules.clinical.application.ports import (
    AppointmentAttendance,
    AppointmentOwner,
    ChartRepository,
    DocumentRepository,
    EvolutionRepository,
    PatientChecker,
    PlanRepository,
    ProcedureRepository,
)
from app.modules.clinical.domain.entities import (
    ALL_TEETH,
    PLAN_ITEM_EDITABLE,
    Addendum,
    ChartKind,
    ChartVersion,
    ClinicalDocument,
    DocumentType,
    Evolution,
    PlanItem,
    PlanItemStatus,
    Procedure,
    TreatmentPlan,
)
from app.shared.clinic_time import clinic_date
from app.shared.domain import DomainError, RequestContext
from app.shared.ports import Clock, UnitOfWork


@dataclass(frozen=True)
class ClinicalDeps:
    procedures: ProcedureRepository
    plans: PlanRepository
    evolutions: EvolutionRepository
    documents: DocumentRepository
    charts: ChartRepository
    patients: PatientChecker
    attendance: AppointmentAttendance
    appointments: AppointmentOwner
    audit: AuditRecorder
    uow: UnitOfWork
    clock: Clock


def _not_found(code: str, what: str) -> DomainError:
    return DomainError(code, f"No existe {what} con ese identificador.")


class _ClinicalUseCase:
    def __init__(self, deps: ClinicalDeps) -> None:
        self._d = deps

    async def _audit(
        self,
        action: str,
        actor_id: UUID,
        entity_type: str,
        entity_id: UUID,
        ctx: RequestContext,
        details: dict[str, object] | None = None,
    ) -> None:
        await self._d.audit.record(
            AuditEvent(
                action=action,
                actor_user_id=actor_id,
                entity_type=entity_type,
                entity_id=str(entity_id),
                details=details or {},
                ip=ctx.ip,
                request_id=ctx.request_id,
            )
        )

    def _today(self) -> date:
        return clinic_date(self._d.clock.now())


# ---------------------------------------------------------------- catálogo


class CreateProcedure(_ClinicalUseCase):
    async def execute(self, actor_id: UUID, procedure: Procedure, ctx: RequestContext) -> Procedure:
        await self._d.procedures.add(procedure)
        await self._audit("procedure_created", actor_id, "procedure", procedure.id, ctx)
        await self._d.uow.commit()
        return procedure


class UpdateProcedure(_ClinicalUseCase):
    async def execute(
        self, actor_id: UUID, procedure_id: UUID, changes: dict[str, Any], ctx: RequestContext
    ) -> Procedure:
        current = await self._d.procedures.get(procedure_id)
        if current is None:
            raise _not_found("procedure_not_found", "un procedimiento")
        changed = sorted(k for k, v in changes.items() if getattr(current, k) != v)
        if not changed:
            return current
        updated = replace(current, **{k: changes[k] for k in changed})
        await self._d.procedures.save(updated)
        await self._audit(
            "procedure_updated", actor_id, "procedure", updated.id, ctx, {"fields": changed}
        )
        await self._d.uow.commit()
        return updated


class ListProcedures(_ClinicalUseCase):
    async def execute(self, *, only_active: bool) -> list[Procedure]:
        return await self._d.procedures.list_all(only_active=only_active)


# ---------------------------------------------------------------- planes


def _validate_item(item: PlanItem) -> None:
    if len(set(item.teeth)) != len(item.teeth) or not set(item.teeth) <= ALL_TEETH:
        raise DomainError("invalid_teeth", "Hay dientes repetidos o fuera de la notación FDI.")
    if item.start_date and item.end_date and item.end_date < item.start_date:
        raise DomainError("invalid_period", "La fecha final no puede ser anterior a la inicial.")


class _PlanUseCase(_ClinicalUseCase):
    async def _load(self, plan_id: UUID) -> TreatmentPlan:
        plan = await self._d.plans.get(plan_id)
        if plan is None:
            raise _not_found("plan_not_found", "un plan de tratamiento")
        return plan

    async def _check_procedure(self, item: PlanItem) -> None:
        if item.procedure_id is None:
            return
        procedure = await self._d.procedures.get(item.procedure_id)
        if procedure is None or not procedure.active:
            raise _not_found("procedure_not_found", "un procedimiento activo")

    def _complete_dates(self, item: PlanItem) -> PlanItem:
        if item.status is PlanItemStatus.COMPLETADO and item.end_date is None:
            return replace(item, end_date=self._today())
        return item


class CreatePlan(_PlanUseCase):
    async def execute(
        self, actor_id: UUID, plan: TreatmentPlan, ctx: RequestContext
    ) -> TreatmentPlan:
        await self._d.patients.execute(plan.patient_id)
        items = []
        for position, item in enumerate(plan.items, start=1):
            prepared = self._complete_dates(replace(item, plan_id=plan.id, position=position))
            _validate_item(prepared)
            await self._check_procedure(prepared)
            items.append(prepared)
        await self._d.plans.add(replace(plan, items=[]))
        for item in items:
            await self._d.plans.add_item(item)
        await self._audit(
            "treatment_plan_created",
            actor_id,
            "treatment_plan",
            plan.id,
            ctx,
            {"patient_id": str(plan.patient_id), "items": len(items)},
        )
        await self._d.uow.commit()
        return await self._load(plan.id)


class GetPlan(_PlanUseCase):
    async def execute(self, plan_id: UUID) -> TreatmentPlan:
        return await self._load(plan_id)


class ListPlans(_PlanUseCase):
    async def execute(self, patient_id: UUID) -> list[TreatmentPlan]:
        await self._d.patients.execute(patient_id)
        return await self._d.plans.list_for_patient(patient_id)


class UpdatePlan(_PlanUseCase):
    async def execute(
        self, actor_id: UUID, plan_id: UUID, changes: dict[str, Any], ctx: RequestContext
    ) -> TreatmentPlan:
        plan = await self._load(plan_id)
        changed = sorted(k for k, v in changes.items() if getattr(plan, k) != v)
        if changed:
            await self._d.plans.save(replace(plan, **{k: changes[k] for k in changed}))
            await self._audit(
                "treatment_plan_updated",
                actor_id,
                "treatment_plan",
                plan.id,
                ctx,
                {"fields": changed},
            )
            await self._d.uow.commit()
        return await self._load(plan_id)


class AddPlanItem(_PlanUseCase):
    async def execute(
        self, actor_id: UUID, plan_id: UUID, item: PlanItem, ctx: RequestContext
    ) -> TreatmentPlan:
        plan = await self._load(plan_id)
        position = max((i.position for i in plan.items), default=0) + 1
        prepared = self._complete_dates(replace(item, plan_id=plan.id, position=position))
        _validate_item(prepared)
        await self._check_procedure(prepared)
        await self._d.plans.add_item(prepared)
        await self._audit(
            "treatment_plan_item_added",
            actor_id,
            "treatment_plan",
            plan.id,
            ctx,
            {"item_id": str(prepared.id)},
        )
        await self._d.uow.commit()
        return await self._load(plan_id)


class UpdatePlanItem(_PlanUseCase):
    async def execute(
        self,
        actor_id: UUID,
        plan_id: UUID,
        item_id: UUID,
        changes: dict[str, Any],
        ctx: RequestContext,
    ) -> TreatmentPlan:
        current = await self._d.plans.get_item(item_id)
        if current is None or current.plan_id != plan_id:
            raise _not_found("plan_item_not_found", "una fase en ese plan")
        unknown = set(changes) - set(PLAN_ITEM_EDITABLE)
        if unknown:  # pragma: no cover - el esquema de la API ya lo impide
            raise DomainError("validation_error", "Hay campos que no se pueden editar.")
        changed = sorted(k for k, v in changes.items() if getattr(current, k) != v)
        if changed:
            updated = self._complete_dates(replace(current, **{k: changes[k] for k in changed}))
            _validate_item(updated)
            if "procedure_id" in changed:
                await self._check_procedure(updated)
            await self._d.plans.save_item(updated)
            await self._audit(
                "treatment_plan_item_updated",
                actor_id,
                "treatment_plan",
                plan_id,
                ctx,
                {"item_id": str(item_id), "fields": changed},
            )
            await self._d.uow.commit()
        return await self._load(plan_id)


class DeletePlanItem(_PlanUseCase):
    """Solo se borra una fase propuesta; lo aprobado o iniciado queda como historia."""

    async def execute(
        self, actor_id: UUID, plan_id: UUID, item_id: UUID, ctx: RequestContext
    ) -> TreatmentPlan:
        current = await self._d.plans.get_item(item_id)
        if current is None or current.plan_id != plan_id:
            raise _not_found("plan_item_not_found", "una fase en ese plan")
        if current.status is not PlanItemStatus.PROPUESTO:
            raise DomainError(
                "plan_item_locked", "Solo se elimina una fase que sigue en estado propuesto."
            )
        await self._d.plans.delete_item(item_id)
        await self._audit(
            "treatment_plan_item_deleted",
            actor_id,
            "treatment_plan",
            plan_id,
            ctx,
            {"item_id": str(item_id)},
        )
        await self._d.uow.commit()
        return await self._load(plan_id)


# ---------------------------------------------------------------- evoluciones


@dataclass(frozen=True)
class EvolutionInput:
    patient_id: UUID
    findings: str
    procedure: str
    instructions: str
    signature_name: str
    appointment_id: UUID | None = None
    plan_item_id: UUID | None = None
    plan_item_status: PlanItemStatus | None = None


class RecordEvolution(_ClinicalUseCase):
    """Firma la nota de la visita. Si viene de una cita, la cita queda atendida; si se
    relaciona con una fase del plan, la fase avanza. Todo en una transacción."""

    async def execute(self, actor_id: UUID, data: EvolutionInput, ctx: RequestContext) -> Evolution:
        await self._d.patients.execute(data.patient_id)
        if data.plan_item_status is not None and data.plan_item_id is None:
            raise DomainError("required_field", "Indique la fase del plan que avanza.")
        evolution = Evolution(
            patient_id=data.patient_id,
            author_id=actor_id,
            findings=data.findings,
            procedure=data.procedure,
            instructions=data.instructions,
            signature_name=data.signature_name,
            signed_at=self._d.clock.now(),
            appointment_id=data.appointment_id,
            plan_item_id=data.plan_item_id,
        )
        if data.appointment_id is not None:
            await self._d.attendance.execute(actor_id, data.appointment_id, data.patient_id, ctx)
        if data.plan_item_id is not None:
            await self._advance_item(actor_id, data, ctx)
        await self._d.evolutions.add(evolution)
        await self._audit(
            "evolution_signed",
            actor_id,
            "evolution",
            evolution.id,
            ctx,
            {
                "patient_id": str(data.patient_id),
                "appointment_id": str(data.appointment_id) if data.appointment_id else None,
            },
        )
        await self._d.uow.commit()
        return evolution

    async def _advance_item(
        self, actor_id: UUID, data: EvolutionInput, ctx: RequestContext
    ) -> None:
        assert data.plan_item_id is not None
        if await self._d.plans.item_patient(data.plan_item_id) != data.patient_id:
            raise _not_found("plan_item_not_found", "una fase del plan de ese paciente")
        if data.plan_item_status is None:
            return
        item = await self._d.plans.get_item(data.plan_item_id)
        assert item is not None
        if item.status is data.plan_item_status:
            return
        updated = replace(item, status=data.plan_item_status)
        if updated.status is PlanItemStatus.COMPLETADO and updated.end_date is None:
            updated = replace(updated, end_date=self._today())
        if updated.start_date is None:
            updated = replace(updated, start_date=self._today())
        await self._d.plans.save_item(updated)
        await self._audit(
            "treatment_plan_item_updated",
            actor_id,
            "treatment_plan",
            item.plan_id,
            ctx,
            {"item_id": str(item.id), "fields": ["status"]},
        )


class ListEvolutions(_ClinicalUseCase):
    async def execute(self, patient_id: UUID) -> list[Evolution]:
        await self._d.patients.execute(patient_id)
        return await self._d.evolutions.list_for_patient(patient_id)


class GetEvolution(_ClinicalUseCase):
    async def execute(self, evolution_id: UUID) -> Evolution:
        evolution = await self._d.evolutions.get(evolution_id)
        if evolution is None:
            raise _not_found("evolution_not_found", "una evolución")
        return evolution


class AddAddendum(_ClinicalUseCase):
    """La evolución firmada no cambia: la corrección o el agregado queda como adenda."""

    async def execute(
        self, actor_id: UUID, evolution_id: UUID, text: str, ctx: RequestContext
    ) -> Evolution:
        evolution = await self._d.evolutions.get(evolution_id)
        if evolution is None:
            raise _not_found("evolution_not_found", "una evolución")
        addendum = Addendum(
            evolution_id=evolution_id,
            text=text,
            author_id=actor_id,
            created_at=self._d.clock.now(),
        )
        await self._d.evolutions.add_addendum(addendum)
        await self._audit(
            "evolution_addendum_added",
            actor_id,
            "evolution",
            evolution_id,
            ctx,
            {"addendum_id": str(addendum.id)},
        )
        await self._d.uow.commit()
        result = await self._d.evolutions.get(evolution_id)
        assert result is not None
        return result


# ---------------------------------------------------------------- documentos


class IssueDocument(_ClinicalUseCase):
    async def execute(
        self,
        actor_id: UUID,
        *,
        patient_id: UUID,
        document_type: DocumentType,
        title: str,
        content: str,
        appointment_id: UUID | None,
        ctx: RequestContext,
    ) -> ClinicalDocument:
        await self._d.patients.execute(patient_id)
        if appointment_id is not None:
            owner = await self._d.appointments.patient_of(appointment_id)
            if owner is None:
                raise DomainError(
                    "appointment_not_found", "No existe una cita con ese identificador."
                )
            if owner != patient_id:
                raise DomainError(
                    "appointment_patient_mismatch", "La cita no corresponde a ese paciente."
                )
        document = ClinicalDocument(
            patient_id=patient_id,
            document_type=document_type,
            title=title,
            content=content,
            issued_by=actor_id,
            issued_at=self._d.clock.now(),
            appointment_id=appointment_id,
        )
        await self._d.documents.add(document)
        await self._audit(
            "clinical_document_issued",
            actor_id,
            "clinical_document",
            document.id,
            ctx,
            {"patient_id": str(patient_id), "type": document_type.value},
        )
        await self._d.uow.commit()
        return document


class GetDocument(_ClinicalUseCase):
    async def execute(self, document_id: UUID) -> ClinicalDocument:
        document = await self._d.documents.get(document_id)
        if document is None:
            raise _not_found("document_not_found", "un documento")
        return document


class ListDocuments(_ClinicalUseCase):
    async def execute(self, patient_id: UUID) -> list[ClinicalDocument]:
        await self._d.patients.execute(patient_id)
        return await self._d.documents.list_for_patient(patient_id)


class VoidDocument(_ClinicalUseCase):
    """Un documento emitido no se edita: se anula con motivo y se emite otro."""

    async def execute(
        self, actor_id: UUID, document_id: UUID, reason: str, ctx: RequestContext
    ) -> ClinicalDocument:
        # Con bloqueo: dos anulaciones a la vez no pisan el motivo de la primera.
        document = await self._d.documents.get(document_id, for_update=True)
        if document is None:
            raise _not_found("document_not_found", "un documento")
        if document.voided_at is not None:
            raise DomainError("document_already_voided", "El documento ya está anulado.")
        voided = replace(document, voided_at=self._d.clock.now(), void_reason=reason)
        await self._d.documents.save(voided)
        await self._audit(
            "clinical_document_voided", actor_id, "clinical_document", document.id, ctx
        )
        await self._d.uow.commit()
        return voided


# ---------------------------------------------------------------- odontograma y periodontograma


class RecordChart(_ClinicalUseCase):
    async def execute(
        self,
        actor_id: UUID,
        *,
        kind: ChartKind,
        patient_id: UUID,
        data: dict[str, Any],
        notes: str | None,
        ctx: RequestContext,
    ) -> ChartVersion:
        await self._d.patients.execute(patient_id)
        version = ChartVersion(
            kind=kind,
            patient_id=patient_id,
            data=data,
            recorded_by=actor_id,
            recorded_at=self._d.clock.now(),
            notes=notes,
        )
        await self._d.charts.add(version)
        await self._audit(
            f"{kind.value}_recorded",
            actor_id,
            kind.value,
            version.id,
            ctx,
            {"patient_id": str(patient_id)},
        )
        await self._d.uow.commit()
        return version


class LatestChart(_ClinicalUseCase):
    async def execute(self, kind: ChartKind, patient_id: UUID) -> ChartVersion | None:
        await self._d.patients.execute(patient_id)
        return await self._d.charts.latest(kind, patient_id)


class ChartHistory(_ClinicalUseCase):
    async def execute(self, kind: ChartKind, patient_id: UUID) -> list[ChartVersion]:
        await self._d.patients.execute(patient_id)
        return await self._d.charts.history(kind, patient_id)


class GetChartVersion(_ClinicalUseCase):
    async def execute(self, kind: ChartKind, version_id: UUID) -> ChartVersion:
        version = await self._d.charts.get(version_id)
        if version is None or version.kind is not kind:
            raise _not_found("chart_not_found", "un registro")
        return version
