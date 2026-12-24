"""Condiciones SQL de la búsqueda por texto libre (ver ``app.shared.search``).

Con el volumen de una clínica (D-59) la comparación sin signos no necesita índice propio.
"""

from sqlalchemy import ColumnElement, SQLColumnExpression, func, or_

from app.shared.search import COMPACT_PATTERN, compact_search_term, normalize_search_text


def escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_conditions(
    column: SQLColumnExpression[str], query: str | None
) -> list[ColumnElement[bool]]:
    """Una condición por palabra de ``query``, para unir con AND."""
    compact_column = func.regexp_replace(column, COMPACT_PATTERN, "", "g")
    conditions: list[ColumnElement[bool]] = []
    for term in normalize_search_text(query).split():
        condition: ColumnElement[bool] = column.like(f"%{escape_like(term)}%", escape="\\")
        compact = compact_search_term(term)
        if compact:
            pattern = f"%{escape_like(compact)}%"
            condition = or_(condition, compact_column.like(pattern, escape="\\"))
        conditions.append(condition)
    return conditions
