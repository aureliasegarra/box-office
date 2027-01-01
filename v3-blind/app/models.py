import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    LargeBinary,
    MetaData,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

MAX_SEATS_PER_CONCERT = 4


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {datetime: DateTime(timezone=True)}


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True)  # toujours en minuscules
    password_hash: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class UserSession(Base):
    __tablename__ = "user_sessions"

    # Seule l'empreinte du jeton est stockée : une fuite de la base ne donne aucun accès.
    token_hash: Mapped[bytes] = mapped_column(LargeBinary(32), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime]


class LoginFailure(Base):
    __tablename__ = "login_failures"
    __table_args__ = (Index(None, "email", "ip"),)

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    email: Mapped[str] = mapped_column(String(320))
    ip: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


class Concert(Base):
    __tablename__ = "concerts"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    venue: Mapped[str] = mapped_column(String(200))
    starts_at: Mapped[datetime] = mapped_column(index=True)

    categories: Mapped[list[Category]] = relationship(
        back_populates="concert", order_by="Category.id"
    )


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("concert_id", "name"),
        CheckConstraint("capacity > 0", name="capacity_positive"),
        CheckConstraint("price_cents >= 0", name="price_not_negative"),
    )

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    concert_id: Mapped[int] = mapped_column(ForeignKey("concerts.id"))
    name: Mapped[str] = mapped_column(String(100))
    price_cents: Mapped[int]
    capacity: Mapped[int]

    concert: Mapped[Concert] = relationship(back_populates="categories")


class Reservation(Base):
    """Des places bloquées (jusqu'à expires_at) puis vendues (dès que paid_at est rempli).

    L'état est déduit de ces deux dates : aucune tâche de fond n'est nécessaire pour
    libérer les places, elles sont de nouveau disponibles à l'instant de l'expiration.
    """

    __tablename__ = "reservations"
    __table_args__ = (
        CheckConstraint(f"quantity BETWEEN 1 AND {MAX_SEATS_PER_CONCERT}", name="quantity_range"),
        Index(None, "user_id", "created_at"),
        # Ces deux index partiels rendent rapide le calcul des places prises.
        Index(
            "ix_reservations_paid",
            "category_id",
            postgresql_include=["quantity"],
            postgresql_where=text("paid_at IS NOT NULL"),
        ),
        Index(
            "ix_reservations_unpaid",
            "category_id",
            "expires_at",
            postgresql_include=["quantity"],
            postgresql_where=text("paid_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    quantity: Mapped[int]
    unit_price_cents: Mapped[int]  # prix figé au moment de la réservation
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    paid_at: Mapped[datetime | None]

    category: Mapped[Category] = relationship()
    tickets: Mapped[list[Ticket]] = relationship(back_populates="reservation")

    @property
    def total_cents(self) -> int:
        return self.quantity * self.unit_price_cents


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Unique : une réservation ne peut pas être payée deux fois.
    reservation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reservations.id"), unique=True)
    amount_cents: Mapped[int]
    created_at: Mapped[datetime]


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    reservation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reservations.id"), index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)

    reservation: Mapped[Reservation] = relationship(back_populates="tickets")
