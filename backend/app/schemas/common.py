"""Shared base classes for request schemas."""

from typing import ClassVar

from pydantic import BaseModel, ConfigDict, model_validator


class UpdateModel(BaseModel):
    """Base class for partial-update request bodies.

    The PUT endpoints implement partial-update semantics, so an update body
    may contain any subset of the resource's mutable fields. This base class
    centralises the rules that apply to all of them:

    * unknown fields are rejected with 422 instead of being silently ignored;
    * at least one field must be provided (an empty body is not an update);
    * a field listed in ``NON_NULLABLE_FIELDS`` may be omitted, but supplying
      an explicit ``null`` for it is rejected. Nullable fields (for example a
      lap sector time) may be cleared by sending an explicit ``null``.

    Field presence is read from ``model_fields_set`` so that omitted fields and
    explicit nulls are not conflated.
    """

    model_config = ConfigDict(extra="forbid")

    NON_NULLABLE_FIELDS: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="after")
    def validate_partial_update(self) -> "UpdateModel":
        if not self.model_fields_set:
            raise ValueError("at least one field must be provided")

        null_fields = sorted(
            field
            for field in self.NON_NULLABLE_FIELDS & self.model_fields_set
            if getattr(self, field) is None
        )

        if null_fields:
            raise ValueError(
                "field(s) cannot be null: " + ", ".join(null_fields)
            )

        return self
