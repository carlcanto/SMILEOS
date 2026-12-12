"""Notación dental FDI (dos dígitos: cuadrante y diente), compartida por los módulos."""

PERMANENT_TEETH = frozenset(q * 10 + n for q in (1, 2, 3, 4) for n in range(1, 9))
PRIMARY_TEETH = frozenset(q * 10 + n for q in (5, 6, 7, 8) for n in range(1, 6))
ALL_TEETH = PERMANENT_TEETH | PRIMARY_TEETH
