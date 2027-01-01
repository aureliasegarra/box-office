import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, Field

from app.models import MAX_SEATS_PER_CONCERT

Email = Annotated[EmailStr, AfterValidator(str.lower)]
DbId = Annotated[int, Field(ge=1, le=2**31 - 1)]
Cents = Annotated[int, Field(description="Montant en centimes", examples=[4500])]
Currency = Literal["EUR"]


class Registration(BaseModel):
    email: Email
    password: str = Field(min_length=8, max_length=128)


class LoginForm(BaseModel):
    """Format OAuth2 « password » : le champ username contient l'email."""

    username: Email
    password: str = Field(max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int = Field(description="Durée de validité en secondes")


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    created_at: datetime


class ConcertOut(BaseModel):
    id: int
    title: str
    venue: str
    starts_at: datetime


class CategoryOut(BaseModel):
    id: int
    name: str
    price_cents: Cents
    currency: Currency = "EUR"
    capacity: int
    available: int = Field(description="Places restantes")


class ConcertDetailOut(ConcertOut):
    categories: list[CategoryOut]


class ReservationIn(BaseModel):
    category_id: DbId
    quantity: int = Field(ge=1, le=MAX_SEATS_PER_CONCERT, strict=True)


class ReservationStatus(StrEnum):
    PENDING = "pending"
    PAID = "paid"
    EXPIRED = "expired"


class ReservationOut(BaseModel):
    id: uuid.UUID
    status: ReservationStatus
    concert: ConcertOut
    category: str
    quantity: int
    unit_price_cents: Cents
    total_cents: Cents
    currency: Currency = "EUR"
    created_at: datetime
    expires_at: datetime = Field(description="Date limite de paiement")
    paid_at: datetime | None


class TicketOut(BaseModel):
    id: uuid.UUID
    code: str = Field(examples=["7K2M-Q9XD-41TV-B8RN"])
    reservation_id: uuid.UUID
    concert: ConcertOut
    category: str


class PaymentOut(BaseModel):
    id: uuid.UUID
    reservation_id: uuid.UUID
    amount_cents: Cents
    currency: Currency = "EUR"
    paid_at: datetime
    tickets: list[TicketOut]
