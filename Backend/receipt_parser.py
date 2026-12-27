from typing import Optional

from google import genai
from google.genai import types
from pydantic import BaseModel, Field


class ReceiptItem(BaseModel):
    name: str = Field(description="Item name as printed on the receipt")
    price: float = Field(description="Total line price in dollars, excluding tax/tip")
    quantity: float = Field(default=1.0, description="Quantity ordered")


class ParsedReceipt(BaseModel):
    items: list[ReceiptItem] = Field(default_factory=list)
    subtotal: Optional[float] = Field(default=None)
    tax: float = Field(default=0.0)
    tip: float = Field(default=0.0)


client = genai.Client()  # Reads GEMINI_API_KEY from the environment


def parse_receipt_bytes(image_bytes: bytes, mime_type: str) -> ParsedReceipt:
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[
            types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
            (
                "Extract all purchased quantity, line items, subtotal, tax, and tip from this receipt. "
                "Do not include tax, tip, or subtotal rows inside items. "
                "If tax or tip is missing or blank, use 0.0."
                "For Items with Quantities higher than 1 create a new entry for each item with a equal share of that item's price"
            ),
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ParsedReceipt,
            temperature=0,
        ),
    )
    if response.parsed is not None:
        return ParsedReceipt.model_validate(response.parsed)
    return ParsedReceipt.model_validate_json(response.text)