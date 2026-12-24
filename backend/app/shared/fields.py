"""Nombres en español de los campos que aparecen en los mensajes de error.

El mensaje de un error se muestra tal cual en la web, así que no debe decir ``first_name``.
"""

from app.shared.domain import DomainError

FIELD_LABELS: dict[str, str] = {
    "active": "activo",
    "birth_date": "fecha de nacimiento",
    "category": "categoría",
    "cedula": "cédula",
    "dentist_id": "odontólogo",
    "description": "descripción",
    "ends_at": "hora de fin",
    "estimated_cost": "costo estimado",
    "first_name": "nombre",
    "kind": "tipo",
    "last_name": "apellido",
    "minimum": "existencia mínima",
    "name": "nombre",
    "patient_type": "tipo de paciente",
    "phase": "fase",
    "reasons": "motivo",
    "sku": "código",
    "starts_at": "hora de inicio",
    "status": "estado",
    "teeth": "dientes",
    "title": "título",
    "unit": "unidad",
    "unit_cost": "costo unitario",
}


def field_label(name: str) -> str:
    return FIELD_LABELS.get(name, name.replace("_", " "))


def required_field(name: str) -> DomainError:
    """Error 422 de un campo obligatorio que llegó vacío al crear o editar."""
    return DomainError("required_field", f"El campo «{field_label(name)}» no puede quedar vacío.")
