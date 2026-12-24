from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db import Base


class OutboxRecord(Base):
    """Cola de notificaciones. La escribe la API (S3) y la consume el worker (S7)."""

    __tablename__ = "notification_outbox"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'dead', 'cancelled')", name="status_valid"
        ),
        CheckConstraint("attempts >= 0", name="attempts_not_negative"),
        Index(
            "ix_notification_outbox_por_enviar",
            "available_at",
            postgresql_where=text("status IN ('pending', 'failed')"),
        ),
        Index("ix_notification_outbox_aggregate", "aggregate_type", "aggregate_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[str] = mapped_column(String(48))
    aggregate_type: Mapped[str] = mapped_column(String(32))
    aggregate_id: Mapped[UUID]
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb"), default=dict
    )
    status: Mapped[str] = mapped_column(String(16), server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(server_default=text("0"), default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Código o descripción técnica del último fallo; nunca datos personales.
    last_error: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Resultado por canal del último intento ({"in_app": "ok", "email": "smtp_unreachable"}).
    result: Mapped[dict[str, Any]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb"), default=dict
    )


class StaffAlertRecord(Base):
    """Alerta en pantalla para el personal. Guarda solo identificadores: el texto se arma
    al leerla con los datos vigentes."""

    __tablename__ = "staff_alerts"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('appointment_reminder', 'notification_failed')", name="kind_valid"
        ),
        # Un mensaje de la cola genera a lo sumo una alerta de cada tipo, aunque se
        # reintente.
        UniqueConstraint("outbox_id", "kind", name="uq_staff_alerts_outbox_kind"),
        Index("ix_staff_alerts_created", "created_at"),
        Index("ix_staff_alerts_unread", "created_at", postgresql_where=text("read_at IS NULL")),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[str] = mapped_column(String(32))
    outbox_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("notification_outbox.id", ondelete="SET NULL")
    )
    appointment_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("appointments.id", ondelete="CASCADE")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
