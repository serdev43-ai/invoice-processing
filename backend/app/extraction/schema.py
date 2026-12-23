from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
# Amounts travel as strings: a float cannot hold 0.1 exactly.
Number = Annotated[Decimal, Field(max_digits=16, decimal_places=4, allow_inf_nan=False)]
Quantity = Annotated[Number, PlainSerializer(lambda value: format(value, "f"), return_type=str)]
# At least two decimal places, so 7520 and 7520.00 are not reported as a change.
Amount = Annotated[
    Number,
    PlainSerializer(lambda value: f"{value:.{max(2, -value.as_tuple().exponent)}f}", return_type=str),
]


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: Text
    quantity: Quantity | None
    unit_price: Amount | None
    amount: Amount | None


class InvoiceData(BaseModel):
    """Values as printed in the document. Null means that the document does not contain the value."""

    model_config = ConfigDict(extra="forbid")

    document_type: Literal["invoice", "act"]
    supplier_name: Text | None
    supplier_tax_id: Text | None
    number: Text | None
    issue_date: date | None
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None
    subtotal: Amount | None
    vat_amount: Amount | None
    total: Amount | None
    items: Annotated[list[Item], Field(max_length=300)]

    def as_json(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


HEADER_FIELDS = (
    "supplier_name",
    "supplier_tax_id",
    "number",
    "issue_date",
    "currency",
    "subtotal",
    "vat_amount",
    "total",
)
REQUIRED_FIELDS = ("supplier_name", "number", "issue_date", "currency", "total")


def _nullable(description: str) -> dict[str, Any]:
    return {"type": ["string", "null"], "description": description}


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


# The schema for the model is flatter than InvoiceData: limits and formats are checked by our code.
LLM_SCHEMA = _object(
    {
        "document_type": {"type": "string", "enum": ["invoice", "act"]},
        "supplier_name": _nullable("Company or person who issued the document and receives the money"),
        "supplier_tax_id": _nullable("Tax or VAT number of the supplier, not of the buyer"),
        "number": _nullable("Document number without the word 'number' or the sign №"),
        "issue_date": _nullable("Issue date as YYYY-MM-DD, not the due date"),
        "currency": _nullable("ISO 4217 code, for example UAH"),
        "subtotal": _nullable("Sum without VAT, only if printed"),
        "vat_amount": _nullable("VAT amount, only if printed"),
        "total": _nullable("Final amount to pay"),
        "items": {
            "type": "array",
            "items": _object(
                {
                    "description": {"type": "string"},
                    "quantity": _nullable("Number only, without the unit"),
                    "unit_price": _nullable("Price for one unit"),
                    "amount": _nullable("Row amount as printed"),
                }
            ),
        },
    }
)
