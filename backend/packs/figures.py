"""Key figures of a plan, formatted in one place so that nobody else has to do arithmetic."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class Figure(BaseModel):
    label: str
    value: float | str
    unit: Literal["text", "count", "money", "percent", "hours"] = "count"
    currency: str = "EUR"

    @property
    def text(self) -> str:
        return show(self.value, self.unit, self.currency)


def show(value: float | str, unit: str, currency: str = "EUR", sign: bool = False) -> str:
    """Money is given in cents and percentages as shares of 1."""
    if isinstance(value, str):
        return value
    plus = "+" if sign and value > 0 else ""
    if unit == "money":
        return f"{plus}{value / 100:,.2f} {currency}"
    if unit == "percent":
        return f"{plus}{value * 100:.0f}{' percentage points' if sign else '%'}"
    if unit == "hours":
        return f"{plus}{value:,.1f} hours"
    return f"{plus}{value:,.0f}"
