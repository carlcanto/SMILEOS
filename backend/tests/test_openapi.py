"""La documentación interactiva (``/docs``) describe cada operación en español."""

from app.main import create_app
from app.shared.config import Settings


def test_cada_operacion_tiene_un_resumen_en_espanol(unreachable_settings: Settings) -> None:
    schema = create_app(unreachable_settings).openapi()
    operaciones = {
        f"{method.upper()} {path}": operation.get("summary") or ""
        for path, operations in schema["paths"].items()
        for method, operation in operations.items()
    }
    assert len(operaciones) >= 100
    # Sin resumen propio, FastAPI usa el nombre de la función en inglés con cada palabra en
    # mayúscula ("Search Patients"); los resúmenes de SmileOS van en español y en minúscula.
    sin_resumen = [
        operacion
        for operacion, resumen in operaciones.items()
        if " " not in resumen or resumen == resumen.title()
    ]
    assert sin_resumen == []
    assert operaciones["GET /api/v1/patients"] == "Buscar pacientes"


def test_los_grupos_de_la_documentacion_estan_en_espanol(unreachable_settings: Settings) -> None:
    schema = create_app(unreachable_settings).openapi()
    grupos = {
        tag
        for operations in schema["paths"].values()
        for op in operations.values()
        for tag in op.get("tags", [])
    }
    assert grupos.isdisjoint({"auth", "users", "directory", "patients", "system"})


def test_la_documentacion_describe_el_formato_real_de_los_errores(
    unreachable_settings: Settings,
) -> None:
    schema = create_app(unreachable_settings).openapi()
    componentes = schema["components"]["schemas"]
    assert "HTTPValidationError" not in componentes
    assert set(componentes["ErrorResponse"]["properties"]) == {"error"}
    referencias = []
    sin_401 = []
    for path, operations in schema["paths"].items():
        for method, operation in operations.items():
            responses = operation["responses"]
            if "422" in responses:
                referencias.append(responses["422"]["content"]["application/json"]["schema"])
            if operation.get("security") and "401" not in responses:
                sin_401.append(f"{method.upper()} {path}")
            assert "Successful Response" not in str(responses)
    assert referencias
    assert all(ref == {"$ref": "#/components/schemas/ErrorResponse"} for ref in referencias)
    assert sin_401 == []
    assert "HTTPValidationError" not in str(schema)
