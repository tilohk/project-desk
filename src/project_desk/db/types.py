"""Column types shared by the models."""

from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import DateTime, Dialect, Enum, TypeDecorator


class UTCDateTime(TypeDecorator[datetime]):
    """Stores UTC timestamps. SQLite drops time zones, so values are stored as naive UTC and
    returned as aware UTC datetimes. Naive input is rejected to avoid local-time mistakes."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:  # noqa: ARG002 (SQLAlchemy signature)
        if value is None:
            return None
        if value.tzinfo is None:
            msg = "naive datetime; use an aware datetime in UTC"
            raise ValueError(msg)
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(
        self,
        value: datetime | None,
        dialect: Dialect,  # noqa: ARG002 (SQLAlchemy signature)
    ) -> datetime | None:
        return None if value is None else value.replace(tzinfo=UTC)


def str_enum[E: StrEnum](enum: type[E]) -> Enum:
    """Store a StrEnum by its value as plain text (no database-specific enum type)."""
    return Enum(
        enum,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


def utc_now() -> datetime:
    return datetime.now(UTC)
