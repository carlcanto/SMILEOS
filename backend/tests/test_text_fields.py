"""Los textos que llegan a la API se guardan sin espacios al principio ni al final."""

import importlib
import inspect
import pkgutil

from pydantic import BaseModel

import app.modules

# Las contraseñas y los tokens se comparan tal como se escribieron.
SECRETS = {"password", "current_password", "new_password", "refresh_token"}


def _request_models() -> list[type[BaseModel]]:
    models: list[type[BaseModel]] = []
    for info in pkgutil.walk_packages(app.modules.__path__, "app.modules."):
        if ".api" not in info.name:
            continue
        module = importlib.import_module(info.name)
        for name, cls in inspect.getmembers(module, inspect.isclass):
            if (
                issubclass(cls, BaseModel)
                and cls.__module__ == module.__name__
                and not name.endswith(("Out", "Row", "Response"))
            ):
                models.append(cls)
    return models


def test_los_textos_de_las_peticiones_recortan_espacios() -> None:
    models = _request_models()
    assert len(models) > 20
    sin_recorte = []
    for model in models:
        for field, info in model.model_fields.items():
            annotation = repr(info.annotation)
            if "str" not in annotation or "Literal" in annotation or field in SECRETS:
                continue
            if "strip_whitespace=True" not in repr(info.metadata) + annotation:
                sin_recorte.append(f"{model.__name__}.{field}")
    assert sin_recorte == []
