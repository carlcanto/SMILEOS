from datetime import datetime, time
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db import Base

# Estados que ocupan el horario. Debe coincidir con BLOCKING_STATUSES del dominio y con
# las restricciones de exclusión de la migración 0007.
BLOCKING_SQL = "status IN ('pendiente', 'confirmada')"
STATUS_SQL = (
    "status IN ('pendiente', 'confirmada', 'atendida', 'no_asistio', 'cancelada', 'reprogramada')"
)
# Nombres de las restricciones de exclusión (se crean en la migración con SQL, porque
# Alembic no las compara). El repositorio las traduce a errores de negocio.
EXCLUDE_DENTIST = "ex_appointments_dentist_overlap"
EXCLUDE_ROOM = "ex_appointments_room_overlap"
EXCLUDE_PATIENT = "ex_appointments_patient_overlap"
UNIQUE_RESCHEDULE = "uq_appointments_rescheduled_from_id"
UNIQUE_ROOM_NAME = "uq_rooms_name"


class RoomRecord(Base):
    __tablename__ = "rooms"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        # "Sillón 1" y "sillón 1" son el mismo consultorio.
        Index(UNIQUE_ROOM_NAME, text("lower(name)"), unique=True),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(60))
    active: Mapped[bool] = mapped_column(server_default=text("true"), default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class DentistScheduleRecord(Base):
    """Horario semanal: un bloque de atención por fila. ``weekday``: 0 lunes … 6 domingo."""

    __tablename__ = "dentist_schedules"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_valid"),
        CheckConstraint("end_time > start_time", name="period_valid"),
        UniqueConstraint("dentist_id", "weekday", "start_time", name="uq_dentist_schedules_block"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    dentist_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    weekday: Mapped[int] = mapped_column(SmallInteger)
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)


class AppointmentRecord(Base):
    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="period_valid"),
        CheckConstraint(STATUS_SQL, name="status_valid"),
        CheckConstraint(
            "status <> 'cancelada' OR cancel_reason IS NOT NULL", name="cancel_reason_required"
        ),
        UniqueConstraint("rescheduled_from_id", name=UNIQUE_RESCHEDULE),
        Index("ix_appointments_dentist_starts", "dentist_id", "starts_at"),
        Index("ix_appointments_patient_starts", "patient_id", "starts_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))
    dentist_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    room_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("rooms.id", ondelete="RESTRICT"), index=True
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16))
    reasons: Mapped[list[str]] = mapped_column(
        ARRAY(String(60)), server_default=text("'{}'"), default=list
    )
    other_reason: Mapped[str | None] = mapped_column(String(200))
    treatment_type: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    observations: Mapped[str | None] = mapped_column(Text)
    cancel_reason: Mapped[str | None] = mapped_column(String(500))
    reschedule_reason: Mapped[str | None] = mapped_column(String(500))
    rescheduled_from_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("appointments.id", ondelete="RESTRICT")
    )
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
