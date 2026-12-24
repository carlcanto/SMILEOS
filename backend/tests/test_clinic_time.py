from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from app.shared.clinic_time import clinic_date, set_clinic_timezone
from app.shared.config import Settings

# 9 de la noche del 11 de diciembre en Panamá; en UTC ya es el 12.
NIGHT_IN_PANAMA = datetime(2026, 12, 12, 2, 0, tzinfo=UTC)


class NightClock:
    def now(self) -> datetime:
        return NIGHT_IN_PANAMA


def test_la_fecha_de_hoy_es_la_de_la_clinica_y_no_la_de_utc() -> None:
    assert clinic_date(NIGHT_IN_PANAMA) == date(2026, 12, 11)
    assert clinic_date(datetime(2026, 12, 12, 5, 0, tzinfo=UTC)) == date(2026, 12, 12)
    try:
        set_clinic_timezone("Asia/Tokyo")
        assert clinic_date(NIGHT_IN_PANAMA) == date(2026, 12, 12)
    finally:
        set_clinic_timezone("America/Panama")


def test_una_zona_horaria_inexistente_no_arranca() -> None:
    with pytest.raises(ValidationError, match="CLINIC_TIMEZONE"):
        Settings(
            database_url="postgresql://x:y@localhost/z",
            jwt_secret="x" * 32,
            clinic_timezone="America/Ciudad_Inventada",
            _env_file=None,
        )
