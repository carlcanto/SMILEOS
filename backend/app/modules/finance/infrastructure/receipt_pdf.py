"""Comprobante de pago en PDF (fpdf2, sin servicios externos).

Usa las fuentes base del PDF (Helvetica, Latin-1): cubren el español. Cualquier carácter
fuera de Latin-1 se reemplaza por ``?`` en lugar de fallar.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from fpdf import FPDF

from app.modules.finance.domain.entities import PaymentMethod, ReceiptView

METHOD_LABELS = {
    PaymentMethod.EFECTIVO: "Efectivo",
    PaymentMethod.TARJETA_CREDITO: "Tarjeta de crédito",
    PaymentMethod.TARJETA_DEBITO: "Tarjeta de débito",
    PaymentMethod.TRANSFERENCIA: "Transferencia",
    PaymentMethod.YAPPY: "Yappy",
    PaymentMethod.CHEQUE: "Cheque",
    PaymentMethod.OTRO: "Otro",
}


def _latin1(value: str) -> str:
    return value.encode("latin-1", "replace").decode("latin-1")


def money(amount: Decimal) -> str:
    """``B/. 1,234.50`` [POR CONFIRMAR, D-32]."""
    return f"B/. {amount:,.2f}"


@dataclass(frozen=True)
class ClinicHeader:
    name: str
    tax_id: str | None = None
    address: str | None = None
    phone: str | None = None


class PdfReceiptRenderer:
    def __init__(self, clinic: ClinicHeader, timezone: str) -> None:
        self._clinic = clinic
        self._zone = ZoneInfo(timezone)

    def _local(self, moment: datetime) -> str:
        return moment.astimezone(self._zone).strftime("%d/%m/%Y %H:%M")

    def render(self, view: ReceiptView) -> bytes:
        payment = view.payment
        pdf = FPDF(format="A5")
        pdf.set_compression(False)
        pdf.set_creation_date(payment.received_at)
        pdf.set_title(_latin1(f"Comprobante {payment.receipt_code}"))
        pdf.set_author(_latin1(self._clinic.name))
        pdf.set_auto_page_break(auto=True, margin=12)
        pdf.add_page()

        pdf.set_font("Helvetica", "B", 14)
        pdf.cell(0, 8, _latin1(self._clinic.name), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        for line in (
            f"RUC {self._clinic.tax_id}" if self._clinic.tax_id else None,
            self._clinic.address,
            f"Tel. {self._clinic.phone}" if self._clinic.phone else None,
        ):
            if line:
                pdf.cell(0, 5, _latin1(line), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)

        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 7, _latin1(f"Comprobante de pago {payment.receipt_code}"))
        pdf.ln(9)
        pdf.set_font("Helvetica", "", 10)
        rows = [
            ("Fecha", self._local(payment.received_at)),
            ("Paciente", view.patient_name),
            ("Cédula", view.patient_cedula),
            ("Concepto", payment.concept),
            ("Forma de pago", METHOD_LABELS[payment.method]),
        ]
        if payment.reference:
            rows.append(("Referencia", payment.reference))
        rows.append(("Recibido por", view.received_by_name))
        for label, value in rows:
            pdf.set_font("Helvetica", "B", 10)
            pdf.cell(32, 6, _latin1(f"{label}:"))
            pdf.set_font("Helvetica", "", 10)
            pdf.multi_cell(0, 6, _latin1(value), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 13)
        pdf.cell(0, 9, _latin1(f"Total pagado: {money(payment.amount)}"), border="TB")
        pdf.ln(12)

        if payment.voided_at is not None:
            pdf.set_text_color(200, 0, 0)
            pdf.set_font("Helvetica", "B", 16)
            pdf.cell(0, 9, "ANULADO", align="C", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 9)
            pdf.cell(
                0,
                5,
                _latin1(f"Anulado el {self._local(payment.voided_at)}"),
                align="C",
                new_x="LMARGIN",
                new_y="NEXT",
            )
            pdf.set_text_color(0, 0, 0)

        pdf.set_y(-22)
        pdf.set_font("Helvetica", "I", 8)
        pdf.multi_cell(
            0,
            4,
            _latin1(
                "Comprobante interno de pago. No es una factura fiscal. Conserve este documento."
            ),
            align="C",
        )
        return bytes(pdf.output())
