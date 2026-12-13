"""The payslip PDF. Built from the saved payroll line, so it always shows exactly the figures that were finalised.

The built-in PDF fonts cover Latin-1 only: a character outside it (for example a name in Devanagari) is printed as '?'. Bundling a Unicode font is a later improvement."""

from __future__ import annotations

import calendar
from decimal import Decimal

from fpdf import FPDF


def _t(text: str) -> str:
    return (text or "").encode("latin-1", "replace").decode("latin-1")


def _money(x: Decimal) -> str:
    return f"INR {Decimal(x):,.2f}"


def _days(x: float) -> str:
    return f"{x:g}"


def month_title(month: str) -> str:
    y, m = (int(p) for p in month.split("-"))
    return f"{calendar.month_name[m]} {y}"


def build_payslip(company: str, month: str, line, month_working_days: int) -> bytes:
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 9, _t(company or "Payslip"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 7, f"Payslip for {month_title(month)}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    def row(label: str, value: str, bold: bool = False) -> None:
        pdf.set_font("Helvetica", "B" if bold else "", 10)
        pdf.cell(70, 7, _t(label), border="B")
        pdf.cell(0, 7, _t(value), border="B", align="R", new_x="LMARGIN", new_y="NEXT")

    def heading(text: str) -> None:
        pdf.ln(4)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 8, text, new_x="LMARGIN", new_y="NEXT")

    heading("Employee")
    row("Name", line.name)
    row("Employee ID", line.employee_code)
    if line.designation:
        row("Designation", line.designation)
    heading("Days")
    row("Working days in the month", _days(month_working_days))
    row("Working days in your employment", _days(line.employed_working_days))
    row("Present", _days(line.present))
    row("Half days", _days(line.half_day))
    row("Absent", _days(line.absent))
    row("Paid leave", _days(line.leave_paid))
    row("Unpaid leave", _days(line.leave_unpaid))
    row("Not marked (counted as unpaid)", _days(line.unmarked))
    row("Unpaid days", _days(line.unpaid_days))
    row("Payable days", _days(line.employed_working_days - line.unpaid_days), bold=True)
    heading("Pay")
    row("Monthly base salary", _money(line.monthly_base))
    row("Cost of unpaid days", _money(line.loss_of_pay))
    row("Net pay", _money(line.net_pay), bold=True)
    pdf.ln(6)
    pdf.set_font("Helvetica", "I", 8)
    pdf.multi_cell(0, 4, "Pay = monthly base salary x payable days / working days in the month, worked out from attendance and approved leave. "
                         "No statutory deductions (PF, ESI, professional tax, TDS) are included. This is a computer-generated payslip.")
    return bytes(pdf.output())
