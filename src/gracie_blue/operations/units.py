from __future__ import annotations

from gracie_blue.models.document import DisplayUnits

INCH_TO_MM = 25.4
INCH_TO_CM = 2.54


def inches_to_display(value_in: float, units: DisplayUnits) -> float:
    """Convert internal inches into the requested display units."""
    if units == "mm":
        return value_in * INCH_TO_MM
    if units == "cm":
        return value_in * INCH_TO_CM
    return value_in


def display_to_inches(value_display: float, units: DisplayUnits) -> float:
    """Convert a value in display units back to internal inches."""
    if units == "mm":
        return value_display / INCH_TO_MM
    if units == "cm":
        return value_display / INCH_TO_CM
    return value_display


def unit_suffix(units: DisplayUnits) -> str:
    if units == "mm":
        return " mm"
    if units == "cm":
        return " cm"
    return '"'


def unit_label(units: DisplayUnits) -> str:
    if units == "mm":
        return "Millimeters (mm)"
    if units == "cm":
        return "Centimeters (cm)"
    return "Inches (in)"


def format_length(
    value_in: float,
    units: DisplayUnits,
    *,
    decimals: int | None = None,
) -> str:
    """Format an inch length cleanly in the active display unit."""
    val = inches_to_display(value_in, units)
    if decimals is None:
        decimals = 0 if units == "mm" else (1 if units == "cm" else 2)
    return f"{val:.{decimals}f}{unit_suffix(units)}"
