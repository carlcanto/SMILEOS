from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, Field, StringConstraints, field_validator

from app.modules.patients.application.use_cases import (
    ConsentInput,
    PatientDetail,
    current_consents,
)
from app.modules.patients.domain.entities import (
    Consent,
    ConsentType,
    MaritalStatus,
    MedicalCondition,
    MedicalHistory,
    Patient,
    PatientStatus,
    PatientType,
    Sex,
    normalize_cedula,
)
from app.shared.domain import DomainError


def _blank_to_none(value: Any) -> Any:
    """El frontend envía "" en los campos vacíos: se guardan como ``None``."""
    if isinstance(value, str) and not value.strip():
        return None
    return value


Text32 = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] | None,
    BeforeValidator(_blank_to_none),
]
Text60 = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None,
    BeforeValidator(_blank_to_none),
]
Text80 = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None,
    BeforeValidator(_blank_to_none),
]
Text120 = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None,
    BeforeValidator(_blank_to_none),
]
Text254 = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=254)] | None,
    BeforeValidator(_blank_to_none),
]
Text300 = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None,
    BeforeValidator(_blank_to_none),
]
Text500 = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None,
    BeforeValidator(_blank_to_none),
]
Text2000 = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None,
    BeforeValidator(_blank_to_none),
]
Text4000 = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] | None,
    BeforeValidator(_blank_to_none),
]

Required = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


def _cedula(value: Any) -> Any:
    return normalize_cedula(value) if isinstance(value, str) else value


Cedula = Annotated[
    str,
    BeforeValidator(_cedula),
    StringConstraints(strip_whitespace=True, min_length=1, max_length=32),
]
Phone = Text32
OptEnum = BeforeValidator(_blank_to_none)


class PatientFields(BaseModel):
    """Campos opcionales comunes al alta y a la edición."""

    sex: Annotated[Sex | None, OptEnum] = None
    nationality: Text60 = None
    marital_status: Annotated[MaritalStatus | None, OptEnum] = None
    occupation: Text80 = None
    phone: Phone = None
    phone_secondary: Phone = None
    email: Text254 = None
    province: Text60 = None
    district: Text80 = None
    township: Text80 = None
    address: Text300 = None
    emergency_name: Text120 = None
    emergency_relationship: Text60 = None
    emergency_phone: Phone = None
    emergency_phone_alt: Phone = None
    admin_notes: Text2000 = None


class HistoryIn(BaseModel):
    """Antecedentes. En ``PUT`` solo cambian los campos enviados."""

    conditions: list[MedicalCondition] = Field(default_factory=list, max_length=20)
    has_disease: bool | None = None
    has_allergies: bool | None = None
    allergy_description: Text2000 = None
    takes_medication: bool | None = None
    medications: Text2000 = None
    had_surgery: bool | None = None
    surgeries: Text2000 = None
    had_hospitalization: bool | None = None
    hospitalizations: Text2000 = None
    has_other_condition: bool | None = None
    medical_notes: Text4000 = None
    had_dental_treatment: bool | None = None
    dental_treatments: Text2000 = None
    last_dental_visit: Text60 = None
    had_extractions: bool | None = None
    used_orthodontics: bool | None = None
    has_dental_pain: bool | None = None
    has_sensitivity: bool | None = None
    has_gum_bleeding: bool | None = None
    has_oral_problem: bool | None = None
    oral_problems: Text2000 = None
    dental_notes: Text4000 = None

    @field_validator("conditions")
    @classmethod
    def unique_conditions(cls, value: list[MedicalCondition]) -> list[MedicalCondition]:
        return list(dict.fromkeys(value))


class ConsentIn(BaseModel):
    consent_type: ConsentType
    accepted: bool
    accepted_on: date | None = None
    notes: Text500 = None

    def to_input(self) -> ConsentInput:
        return ConsentInput(self.consent_type, self.accepted, self.accepted_on, self.notes)


def _no_repeated_types(items: list[ConsentIn]) -> list[ConsentIn]:
    kinds = [item.consent_type for item in items]
    if len(kinds) != len(set(kinds)):
        raise ValueError("cada tipo de consentimiento va una sola vez por envío")
    return items


class CreatePatientRequest(PatientFields):
    cedula: Cedula
    first_name: Required
    last_name: Required
    birth_date: date
    status: PatientStatus = PatientStatus.ACTIVO
    patient_type: PatientType = PatientType.NUEVO
    history: HistoryIn | None = None
    consents: Annotated[list[ConsentIn], Field(max_length=3)] = Field(default_factory=list)

    _consents_ok = field_validator("consents")(_no_repeated_types)

    def patient_data(self) -> dict[str, Any]:
        return self.model_dump(exclude={"history", "consents"})


_REQUIRED_ON_UPDATE = (
    "cedula",
    "first_name",
    "last_name",
    "birth_date",
    "status",
    "patient_type",
)


class UpdatePatientRequest(PatientFields):
    cedula: Cedula | None = None
    first_name: Required | None = None
    last_name: Required | None = None
    birth_date: date | None = None
    status: PatientStatus | None = None
    patient_type: PatientType | None = None

    def changes(self) -> dict[str, Any]:
        values = self.model_dump(exclude_unset=True)
        for name in _REQUIRED_ON_UPDATE:
            if name in values and values[name] is None:
                raise DomainError("required_field", f"El campo {name} no puede quedar vacío.")
        return values


class RecordConsentsRequest(BaseModel):
    consents: Annotated[list[ConsentIn], Field(min_length=1, max_length=3)]

    _consents_ok = field_validator("consents")(_no_repeated_types)


class PatientSummaryOut(BaseModel):
    id: UUID
    record_number: int | None
    cedula: str
    first_name: str
    last_name: str
    full_name: str
    birth_date: date
    phone: str | None
    phone_secondary: str | None
    status: PatientStatus
    patient_type: PatientType
    created_at: datetime
    deleted_at: datetime | None

    @classmethod
    def from_patient(cls, patient: Patient) -> "PatientSummaryOut":
        return cls(
            id=patient.id,
            record_number=patient.record_number,
            cedula=patient.cedula,
            first_name=patient.first_name,
            last_name=patient.last_name,
            full_name=patient.full_name,
            birth_date=patient.birth_date,
            phone=patient.phone,
            phone_secondary=patient.phone_secondary,
            status=patient.status,
            patient_type=patient.patient_type,
            created_at=patient.created_at,
            deleted_at=patient.deleted_at,
        )


class PatientOut(PatientSummaryOut):
    sex: Sex | None
    nationality: str | None
    marital_status: MaritalStatus | None
    occupation: str | None
    email: str | None
    province: str | None
    district: str | None
    township: str | None
    address: str | None
    emergency_name: str | None
    emergency_relationship: str | None
    emergency_phone: str | None
    emergency_phone_alt: str | None
    admin_notes: str | None
    registered_by: UUID | None
    updated_at: datetime | None

    @classmethod
    def from_patient(cls, patient: Patient) -> "PatientOut":
        summary = PatientSummaryOut.from_patient(patient).model_dump()
        return cls(
            **summary,
            sex=patient.sex,
            nationality=patient.nationality,
            marital_status=patient.marital_status,
            occupation=patient.occupation,
            email=patient.email,
            province=patient.province,
            district=patient.district,
            township=patient.township,
            address=patient.address,
            emergency_name=patient.emergency_name,
            emergency_relationship=patient.emergency_relationship,
            emergency_phone=patient.emergency_phone,
            emergency_phone_alt=patient.emergency_phone_alt,
            admin_notes=patient.admin_notes,
            registered_by=patient.registered_by,
            updated_at=patient.updated_at,
        )


class HistoryOut(HistoryIn):
    updated_at: datetime | None
    updated_by: UUID | None

    @classmethod
    def from_history(cls, history: MedicalHistory) -> "HistoryOut":
        return cls.model_validate(history, from_attributes=True)


class ConsentOut(BaseModel):
    id: UUID
    consent_type: ConsentType
    accepted: bool
    accepted_on: date
    notes: str | None
    recorded_by: UUID | None
    recorded_at: datetime

    @classmethod
    def from_consent(cls, consent: Consent) -> "ConsentOut":
        return cls.model_validate(consent, from_attributes=True)


class ConsentsOut(BaseModel):
    current: dict[ConsentType, ConsentOut]
    history: list[ConsentOut]

    @classmethod
    def from_consents(cls, consents: list[Consent]) -> "ConsentsOut":
        return cls(
            current={
                kind: ConsentOut.from_consent(c) for kind, c in current_consents(consents).items()
            },
            history=[ConsentOut.from_consent(c) for c in consents],
        )


class PatientDetailOut(BaseModel):
    patient: PatientOut
    history: HistoryOut | None
    consents: ConsentsOut
    is_minor: bool

    @classmethod
    def from_detail(cls, detail: PatientDetail, today: date) -> "PatientDetailOut":
        return cls(
            patient=PatientOut.from_patient(detail.patient),
            history=HistoryOut.from_history(detail.history) if detail.history else None,
            consents=ConsentsOut.from_consents(detail.consents),
            is_minor=detail.patient.is_minor(today),
        )
