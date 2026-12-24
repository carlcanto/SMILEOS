"""Búsqueda por texto libre, compartida por pacientes e inventario.

Cada palabra buscada debe aparecer en el texto de búsqueda guardado, en cualquier orden.
Se compara sin tildes ni mayúsculas y, además, sin guiones, puntos, espacios ni apóstrofos:
"8123456" encuentra la cédula "8-123-456", "61234567" el teléfono "6123-4567", "gua001" el
código "GUA-001" y "o'neil" a "O’Neil". Sin SQL: la consulta está en
``app.shared.search_sql``.
"""

import unicodedata

# Expresión regular de Postgres que quita del texto guardado los mismos signos que
# ``compact_search_term`` quita de la palabra buscada.
COMPACT_PATTERN = "[[:punct:][:space:]\u2018\u2019\u201a\u201c\u201d\u201e\u00b4\u2013\u2014]"


def normalize_search_text(*parts: str | None) -> str:
    """Texto de búsqueda: minúsculas y sin tildes, como lo normaliza el frontend.

    "José Pérez" y "jose perez" deben encontrar al mismo paciente.
    """
    joined = " ".join(part for part in parts if part)
    decomposed = unicodedata.normalize("NFD", joined)
    without_marks = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(without_marks.lower().split())


def compact_search_term(term: str) -> str:
    """La palabra buscada sin guiones, puntos, apóstrofos ni otros signos."""
    return "".join(ch for ch in term if not unicodedata.category(ch).startswith(("P", "Z", "Sk")))
