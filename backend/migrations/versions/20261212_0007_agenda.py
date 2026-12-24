"""Agenda: consultorios, horario de los odontólogos, citas y cola de notificaciones.

Tres restricciones de exclusión (``btree_gist``) impiden que un odontólogo, un consultorio
o un paciente tengan dos citas activas (pendiente o confirmada) que se solapen. Es la base
la que lo garantiza, también con peticiones simultáneas. Los intervalos son ``[inicio,
fin)``: una cita puede empezar justo cuando termina otra.

``notification_outbox`` es la cola de ADR-0003: la escribe la API en la misma
transacción que la cita y la consume el worker (S7).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


TABLES = ("notification_outbox", "rooms", "dentist_schedules", "appointments")
ACTIVE = "status IN ('pendiente', 'confirmada')"
PERIOD = "tstzrange(starts_at, ends_at, '[)')"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.create_table(
        "notification_outbox",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=48), nullable=False),
        sa.Column("aggregate_type", sa.String(length=32), nullable=False),
        sa.Column("aggregate_id", sa.Uuid(), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "status", sa.String(length=16), server_default=sa.text("'pending'"), nullable=False
        ),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_error", sa.String(length=200), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'dead', 'cancelled')",
            name=op.f("ck_notification_outbox_status_valid"),
        ),
        sa.CheckConstraint(
            "attempts >= 0", name=op.f("ck_notification_outbox_attempts_not_negative")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notification_outbox")),
    )
    op.create_index(
        "ix_notification_outbox_aggregate",
        "notification_outbox",
        ["aggregate_type", "aggregate_id"],
        unique=False,
    )
    op.create_index(
        "ix_notification_outbox_por_enviar",
        "notification_outbox",
        ["available_at"],
        unique=False,
        postgresql_where=sa.text("status IN ('pending', 'failed')"),
    )
    op.create_table(
        "rooms",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_rooms_name_not_blank")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rooms")),
        sa.UniqueConstraint("name", name=op.f("uq_rooms_name")),
    )
    op.create_table(
        "dentist_schedules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dentist_id", sa.Uuid(), nullable=False),
        sa.Column("weekday", sa.SmallInteger(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.CheckConstraint("end_time > start_time", name=op.f("ck_dentist_schedules_period_valid")),
        sa.CheckConstraint(
            "weekday BETWEEN 0 AND 6", name=op.f("ck_dentist_schedules_weekday_valid")
        ),
        sa.ForeignKeyConstraint(
            ["dentist_id"],
            ["users.id"],
            name=op.f("fk_dentist_schedules_dentist_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dentist_schedules")),
        sa.UniqueConstraint(
            "dentist_id", "weekday", "start_time", name="uq_dentist_schedules_block"
        ),
    )
    op.create_index(
        op.f("ix_dentist_schedules_dentist_id"), "dentist_schedules", ["dentist_id"], unique=False
    )
    op.create_table(
        "appointments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("dentist_id", sa.Uuid(), nullable=False),
        sa.Column("room_id", sa.Uuid(), nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "reasons",
            postgresql.ARRAY(sa.String(length=60)),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("other_reason", sa.String(length=200), nullable=True),
        sa.Column("treatment_type", sa.String(length=120), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("observations", sa.Text(), nullable=True),
        sa.Column("cancel_reason", sa.String(length=500), nullable=True),
        sa.Column("reschedule_reason", sa.String(length=500), nullable=True),
        sa.Column("rescheduled_from_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status <> 'cancelada' OR cancel_reason IS NOT NULL",
            name=op.f("ck_appointments_cancel_reason_required"),
        ),
        sa.CheckConstraint(
            "status IN ('pendiente', 'confirmada', 'atendida', 'no_asistio', "
            "'cancelada', 'reprogramada')",
            name=op.f("ck_appointments_status_valid"),
        ),
        sa.CheckConstraint("ends_at > starts_at", name=op.f("ck_appointments_period_valid")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_appointments_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["dentist_id"],
            ["users.id"],
            name=op.f("fk_appointments_dentist_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_appointments_patient_id_patients"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["rescheduled_from_id"],
            ["appointments.id"],
            name=op.f("fk_appointments_rescheduled_from_id_appointments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["room_id"],
            ["rooms.id"],
            name=op.f("fk_appointments_room_id_rooms"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_appointments")),
        sa.UniqueConstraint("rescheduled_from_id", name="uq_appointments_rescheduled_from_id"),
    )
    op.create_index(
        "ix_appointments_dentist_starts", "appointments", ["dentist_id", "starts_at"], unique=False
    )
    op.create_index(
        "ix_appointments_patient_starts", "appointments", ["patient_id", "starts_at"], unique=False
    )
    op.create_index(op.f("ix_appointments_room_id"), "appointments", ["room_id"], unique=False)
    op.create_index(op.f("ix_appointments_starts_at"), "appointments", ["starts_at"], unique=False)
    op.execute(
        "ALTER TABLE appointments ADD CONSTRAINT ex_appointments_dentist_overlap "
        f"EXCLUDE USING gist (dentist_id WITH =, {PERIOD} WITH &&) WHERE ({ACTIVE})"
    )
    op.execute(
        "ALTER TABLE appointments ADD CONSTRAINT ex_appointments_room_overlap "
        f"EXCLUDE USING gist (room_id WITH =, {PERIOD} WITH &&) "
        f"WHERE ({ACTIVE} AND room_id IS NOT NULL)"
    )
    op.execute(
        "ALTER TABLE appointments ADD CONSTRAINT ex_appointments_patient_overlap "
        f"EXCLUDE USING gist (patient_id WITH =, {PERIOD} WITH &&) WHERE ({ACTIVE})"
    )
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index(op.f("ix_appointments_starts_at"), table_name="appointments")
    op.drop_index(op.f("ix_appointments_room_id"), table_name="appointments")
    op.drop_index("ix_appointments_patient_starts", table_name="appointments")
    op.drop_index("ix_appointments_dentist_starts", table_name="appointments")
    op.drop_table("appointments")
    op.drop_index(op.f("ix_dentist_schedules_dentist_id"), table_name="dentist_schedules")
    op.drop_table("dentist_schedules")
    op.drop_table("rooms")
    op.drop_index(
        "ix_notification_outbox_por_enviar",
        table_name="notification_outbox",
        postgresql_where=sa.text("status IN ('pending', 'failed')"),
    )
    op.drop_index("ix_notification_outbox_aggregate", table_name="notification_outbox")
    op.drop_table("notification_outbox")
