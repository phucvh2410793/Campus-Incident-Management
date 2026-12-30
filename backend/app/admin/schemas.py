"""Contracts for the small W6 administrator API."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.auth.router import LoginRequest

Role = Literal["reporter", "handler", "department_manager", "administrator"]
Category = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$")]


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str
    display_name: str = Field(min_length=1, max_length=120)
    role: Role
    department_id: UUID | None = None
    password: str = Field(min_length=12, max_length=128, repr=False)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        return LoginRequest.validate_login_email(value).lower()


class UserPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    is_active: bool | None = None
    role: Role | None = None
    department_id: UUID | None = None
    password: str | None = Field(default=None, min_length=12, max_length=128, repr=False)

    @model_validator(mode="after")
    def must_change_something(self):
        if not self.model_fields_set:
            raise ValueError("At least one field is required")
        if (
            ("is_active" in self.model_fields_set and self.is_active is None)
            or ("role" in self.model_fields_set and self.role is None)
            or ("display_name" in self.model_fields_set and self.display_name is None)
            or ("password" in self.model_fields_set and self.password is None)
        ):
            raise ValueError("display_name, is_active, role, and password cannot be null")
        return self


class UserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    display_name: str
    role: Role
    department_id: UUID | None
    is_active: bool


class UserPage(BaseModel):
    items: list[UserSummary]
    next_cursor: UUID | None


class DepartmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)


class DepartmentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=120)
    is_active: bool | None = None

    @model_validator(mode="after")
    def must_change_something(self):
        if not self.model_fields_set:
            raise ValueError("At least one field is required")
        if ("name" in self.model_fields_set and self.name is None) or (
            "is_active" in self.model_fields_set and self.is_active is None
        ):
            raise ValueError("name and is_active cannot be null")
        return self


class DepartmentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    is_active: bool = True


LocationType = Literal["building", "area", "room"]


class CategoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    code: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    default_department_id: UUID | None = None
    sort_order: int = Field(default=0, ge=0, le=10000)


class CategoryPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    default_department_id: UUID | None = None
    is_active: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10000)

    @model_validator(mode="after")
    def must_change_something(self):
        if not self.model_fields_set:
            raise ValueError("At least one field is required")
        if (
            ("name" in self.model_fields_set and self.name is None)
            or ("is_active" in self.model_fields_set and self.is_active is None)
            or ("sort_order" in self.model_fields_set and self.sort_order is None)
        ):
            raise ValueError("name, is_active, and sort_order cannot be null")
        return self


class CategorySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    description: str | None
    default_department_id: UUID | None
    is_active: bool
    sort_order: int


class LocationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    code: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    name: str = Field(min_length=1, max_length=120)
    location_type: LocationType
    parent_id: UUID | None = None


class LocationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=120)
    parent_id: UUID | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def must_change_something(self):
        if not self.model_fields_set:
            raise ValueError("At least one field is required")
        if ("name" in self.model_fields_set and self.name is None) or (
            "is_active" in self.model_fields_set and self.is_active is None
        ):
            raise ValueError("name and is_active cannot be null")
        return self


class LocationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    location_type: LocationType
    parent_id: UUID | None
    is_active: bool


class AdminAuditLogSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_id: UUID
    action: str
    target_type: str
    target_id: UUID
    request_id: UUID
    before: dict
    after: dict
    created_at: datetime


class RuleDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    rule_id: str = Field(min_length=1, max_length=16)
    category: Category
    condition: dict[str, str] = Field(min_length=1)
    severity: Literal["low", "medium", "high", "critical"]
    priority: Literal["p1", "p2", "p3"]
    department: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=1, max_length=500)
    safety_flags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_condition(self):
        fields = {
            "water_leak": {
                "leak_amount": {"small", "large", "unknown"},
                "near_electricity": {"yes", "no", "unknown"},
            },
            "electrical_hazard": {
                "exposed_wire": {"yes", "no", "unknown"},
                "smoke_or_sparks": {"yes", "no", "unknown"},
            },
            "phishing": {
                "interaction": {"none", "clicked_link", "entered_information", "unknown"},
            },
        }
        allowed = fields.get(self.category)
        if allowed is not None and any(
            key not in allowed or value not in allowed[key] for key, value in self.condition.items()
        ):
            raise ValueError("Condition does not match the category answers")
        return self


class RuleVersionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    version: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    rules: list[RuleDefinition] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_rule_ids(self):
        ids = [rule.rule_id for rule in self.rules]
        if len(ids) != len(set(ids)):
            raise ValueError("rule_id values must be unique within a version")
        return self


class RuleVersionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version: str
    rules: list[dict]
    is_active: bool
    created_at: datetime
