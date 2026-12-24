"""La fecha "de hoy" de la clínica.

El reloj del sistema da instantes en UTC. En Panamá, desde las 7 de la noche UTC ya es el
día siguiente, así que tomar ``.date()`` de ese instante fecharía un consentimiento o el
cierre de una fase con la fecha de mañana. Cada instalación atiende una sola clínica, así
que su zona horaria se fija una vez al arrancar (``CLINIC_TIMEZONE``).
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

DEFAULT_CLINIC_TIMEZONE = "America/Panama"

_zone = ZoneInfo(DEFAULT_CLINIC_TIMEZONE)


def set_clinic_timezone(name: str) -> None:
    global _zone
    _zone = ZoneInfo(name)


def clinic_date(moment: datetime) -> date:
    """Fecha local de la clínica en ese instante."""
    return moment.astimezone(_zone).date()
