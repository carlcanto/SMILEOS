"""Entidades del módulo de pacientes: la ficha, sus antecedentes y sus consentimientos.

Sin FastAPI ni SQL. Los campos siguen el formulario de registro del frontend
(``frontend/src/pages/dashboard/PatientsPage.vue``).
"""

import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID


def normalize_cedula(value: str) -> str:
    """Una cédula se escribe de muchas formas ("pe-12-345", "PE - 12 - 345"): se guarda sin
    espacios y en mayúsculas para que la misma persona no quede registrada dos veces. Los
    ceros a la izquierda no se tocan [POR CONFIRMAR, D-69]."""
    return "".join(value.split()).upper()


class Sex(StrEnum):
    FEMENINO = "femenino"
    MASCULINO = "masculino"
    OTRO = "otro"
    NO_INDICA = "no_indica"


class MaritalStatus(StrEnum):
    SOLTERO = "soltero"
    CASADO = "casado"
    UNION_LIBRE = "union_libre"
    DIVORCIADO = "divorciado"
    VIUDO = "viudo"
    OTRO = "otro"


class PatientStatus(StrEnum):
    ACTIVO = "activo"
    INACTIVO = "inactivo"


class PatientType(StrEnum):
    NUEVO = "nuevo"
    RECURRENTE = "recurrente"


class MedicalCondition(StrEnum):
    """Catálogo de condiciones del formulario de antecedentes médicos."""

    DIABETES = "diabetes"
    HIPERTENSION = "hipertension"
    CARDIACA = "cardiaca"
    ASMA = "asma"
    EPILEPSIA = "epilepsia"
    COAGULACION = "coagulacion"
    RENAL = "renal"
    HEPATICA = "hepatica"
    OTRAS = "otras"


class ConsentType(StrEnum):
    DATOS = "datos"  # tratamiento de datos personales
    ODONTOLOGICO = "odontologico"  # consentimiento informado de procedimientos
    TUTOR = "tutor"  # autorización del padre, madre o tutor legal


ADULT_AGE = 18


def normalize_search_text(*parts: str | None) -> str:
    """Texto de búsqueda: minúsculas y sin tildes, como lo normaliza el frontend.

    "José Pérez" y "jose perez" deben encontrar al mismo paciente.
    """
    joined = " ".join(part for part in parts if part)
    decomposed = unicodedata.normalize("NFD", joined)
    without_marks = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(without_marks.lower().split())


def compact_search_term(term: str) -> str:
    """La palabra buscada sin guiones, puntos, apóstrofos ni otros signos.

    Así "8123456" encuentra la cédula "8-123-456", "61234567" el teléfono "6123-4567" y
    "o'neil" a "O’Neil". Debe quitar lo mismo que ``COMPACT_PATTERN`` en la base.
    """
    return "".join(ch for ch in term if not unicodedata.category(ch).startswith(("P", "Z", "Sk")))


# Expresión regular de Postgres que quita los mismos signos del texto de búsqueda guardado.
COMPACT_PATTERN = "[[:punct:][:space:]\u2018\u2019\u201a\u201c\u201d\u201e\u00b4\u2013\u2014]"


def age_on(birth_date: date, today: date) -> int:
    years = today.year - birth_date.year
    if (today.month, today.day) < (birth_date.month, birth_date.day):
        years -= 1
    return years


@dataclass
class Patient:
    id: UUID
    cedula: str
    first_name: str
    last_name: str
    birth_date: date
    created_at: datetime
    registered_by: UUID | None = None
    record_number: int | None = None  # número de expediente: lo asigna la base
    sex: Sex | None = None
    nationality: str | None = None
    marital_status: MaritalStatus | None = None
    occupation: str | None = None
    phone: str | None = None
    phone_secondary: str | None = None
    email: str | None = None
    province: str | None = None
    district: str | None = None
    township: str | None = None
    address: str | None = None
    emergency_name: str | None = None
    emergency_relationship: str | None = None
    emergency_phone: str | None = None
    emergency_phone_alt: str | None = None
    status: PatientStatus = PatientStatus.ACTIVO
    patient_type: PatientType = PatientType.NUEVO
    admin_notes: str | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None
    deleted_by: UUID | None = None

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    @property
    def search_text(self) -> str:
        return normalize_search_text(
            self.cedula, self.first_name, self.last_name, self.phone, self.phone_secondary
        )

    def is_minor(self, today: date) -> bool:
        return age_on(self.birth_date, today) < ADULT_AGE


# Campos de la ficha que se pueden editar. La cédula también: un error de digitación
# debe poder corregirse (la llave única de la base sigue impidiendo duplicados).
EDITABLE_FIELDS: tuple[str, ...] = (
    "cedula",
    "first_name",
    "last_name",
    "birth_date",
    "sex",
    "nationality",
    "marital_status",
    "occupation",
    "phone",
    "phone_secondary",
    "email",
    "province",
    "district",
    "township",
    "address",
    "emergency_name",
    "emergency_relationship",
    "emergency_phone",
    "emergency_phone_alt",
    "status",
    "patient_type",
    "admin_notes",
)


@dataclass
class MedicalHistory:
    """Antecedentes médicos y odontológicos: una sola ficha por paciente, que se actualiza.

    ``None`` significa "no se preguntó"; ``False`` es un "No" explícito.
    """

    patient_id: UUID
    conditions: list[MedicalCondition] = field(default_factory=list)
    has_disease: bool | None = None
    has_allergies: bool | None = None
    allergy_description: str | None = None
    takes_medication: bool | None = None
    medications: str | None = None
    had_surgery: bool | None = None
    surgeries: str | None = None
    had_hospitalization: bool | None = None
    hospitalizations: str | None = None
    has_other_condition: bool | None = None
    medical_notes: str | None = None
    had_dental_treatment: bool | None = None
    dental_treatments: str | None = None
    last_dental_visit: str | None = None
    had_extractions: bool | None = None
    used_orthodontics: bool | None = None
    has_dental_pain: bool | None = None
    has_sensitivity: bool | None = None
    has_gum_bleeding: bool | None = None
    has_oral_problem: bool | None = None
    oral_problems: str | None = None
    dental_notes: str | None = None
    updated_at: datetime | None = None
    updated_by: UUID | None = None


HISTORY_FIELDS: tuple[str, ...] = (
    "conditions",
    "has_disease",
    "has_allergies",
    "allergy_description",
    "takes_medication",
    "medications",
    "had_surgery",
    "surgeries",
    "had_hospitalization",
    "hospitalizations",
    "has_other_condition",
    "medical_notes",
    "had_dental_treatment",
    "dental_treatments",
    "last_dental_visit",
    "had_extractions",
    "used_orthodontics",
    "has_dental_pain",
    "has_sensitivity",
    "has_gum_bleeding",
    "has_oral_problem",
    "oral_problems",
    "dental_notes",
)


@dataclass(frozen=True)
class Consent:
    """Un registro de consentimiento. Nunca se edita: revocar es registrar ``accepted=False``.

    El consentimiento vigente de cada tipo es el registro más reciente.
    """

    id: UUID
    patient_id: UUID
    consent_type: ConsentType
    accepted: bool
    accepted_on: date
    recorded_by: UUID | None
    recorded_at: datetime
    notes: str | None = None
