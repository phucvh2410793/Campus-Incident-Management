"""Standalone N2 incident request contracts, independent of database and routes."""

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictStr,
    TypeAdapter,
    field_validator,
    model_validator,
)


class IncidentAnswers(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class WaterLeakAnswers(IncidentAnswers):
    leak_amount: Literal["small", "large", "unknown"]
    near_electricity: Literal["yes", "no", "unknown"]
    slip_risk: StrictBool | None = None


class ElectricalHazardAnswers(IncidentAnswers):
    exposed_wire: Literal["yes", "no", "unknown"]
    smoke_or_sparks: Literal["yes", "no", "unknown"]
    equipment: StrictStr | None = Field(default=None, max_length=200)


class PhishingAnswers(IncidentAnswers):
    interaction: Literal["none", "clicked_link", "entered_information", "unknown"]
    channel: Literal["email", "message", "other"]
    sender_text: StrictStr | None = Field(default=None, max_length=254)


class ReportFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    title: StrictStr = Field(min_length=5, max_length=120)
    description: StrictStr = Field(min_length=20, max_length=2000)
    location_detail: StrictStr | None = Field(default=None, max_length=200)
    observed_at: StrictStr | None = None

    @field_validator("observed_at")
    @classmethod
    def utc_timestamp_not_in_future(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.endswith("Z"):
            raise ValueError("must be an ISO 8601 UTC timestamp ending in Z")
        try:
            observed_at = datetime.fromisoformat(value[:-1] + "+00:00")
        except ValueError as exc:
            raise ValueError("must be a valid ISO 8601 UTC timestamp") from exc
        if observed_at > datetime.now(UTC):
            raise ValueError("must not be in the future")
        return value


class IncidentFields(ReportFields):
    building: StrictStr = Field(min_length=1, max_length=120)


class WaterLeakIncidentCreate(IncidentFields):
    category: Literal["water_leak"]
    answers: WaterLeakAnswers


class ElectricalHazardIncidentCreate(IncidentFields):
    category: Literal["electrical_hazard"]
    answers: ElectricalHazardAnswers


class PhishingIncidentCreate(IncidentFields):
    category: Literal["phishing"]
    answers: PhishingAnswers


IncidentCreateRequest = Annotated[
    WaterLeakIncidentCreate | ElectricalHazardIncidentCreate | PhishingIncidentCreate,
    Field(discriminator="category"),
]

LEGACY_CATEGORIES = frozenset({"water_leak", "electrical_hazard", "phishing"})
CatalogId = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$")]
LocationCode = Annotated[
    str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
]
LocationStatus = Literal["known", "unknown", "not_applicable"]
AnswerKey = Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[a-z0-9_]+$")]
AnswerText = Annotated[str, Field(min_length=1, max_length=500)]


class GeneralReportCreate(ReportFields):
    category_id: CatalogId
    location_status: LocationStatus
    location_id: LocationCode | None = None
    answers: dict[AnswerKey, AnswerText | StrictBool | None] = Field(
        default_factory=dict, max_length=20
    )

    @model_validator(mode="after")
    def validate_location(self):
        if self.location_status == "known":
            if self.location_id is None:
                raise ValueError("location_id is required when location_status is known")
        elif self.location_id is not None or self.location_detail is not None:
            raise ValueError("location_id and location_detail require a known location")
        return self


ReportCreateRequest = IncidentCreateRequest | GeneralReportCreate
_INCIDENT_CREATE_ADAPTER = TypeAdapter(IncidentCreateRequest)


def validate_incident_create(payload: object) -> ReportCreateRequest:
    """Validate a create request without touching auth, database, or API routes."""
    if isinstance(payload, dict) and "category_id" in payload:
        return GeneralReportCreate.model_validate(payload)
    return _INCIDENT_CREATE_ADAPTER.validate_python(payload)


class CatalogEntry(BaseModel):
    id: LocationCode
    label: str


class ReportCategoryEntry(CatalogEntry):
    accepts_general_reports: bool


class ReportCatalog(BaseModel):
    categories: list[ReportCategoryEntry]
    locations: list[CatalogEntry]


class IncidentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version: int
    category: str
    category_id: str | None = None
    category_label: str | None = None
    location_status: LocationStatus | None = None
    location_id: str | None = None
    title: str
    description: str
    building: str
    location_detail: str | None
    observed_at: datetime | None
    answers: dict
    reporter_id: UUID
    status: str
    triage_required: bool
    severity: str | None
    priority: str | None
    department_id: UUID | None
    department_name: str | None = None
    assigned_handler_id: UUID | None
    assigned_handler_name: str | None = None
    rule_evaluation: dict | None
    reported_at: datetime
    assigned_at: datetime | None
    acknowledged_at: datetime | None
    resolved_at: datetime | None
    closed_at: datetime | None
    acknowledgment_deadline_at: datetime | None
    escalation_level: int


class IncidentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version: int
    category: str
    category_id: str | None = None
    category_label: str | None = None
    title: str
    status: str
    priority: str | None
    triage_required: bool
    department_id: UUID | None
    department_name: str | None = None
    reported_at: datetime
    acknowledgment_deadline_at: datetime | None
    overdue: bool = False


class DashboardSummaryResponse(BaseModel):
    total: int
    active: int
    unacknowledged: int
    awaiting_information: int
    overdue: int
    in_progress: int
    resolved_or_closed: int
    urgent_items: list[IncidentSummary]


class ReporterIncidentCounts(BaseModel):
    total: int
    active: int


class IncidentPage(BaseModel):
    items: list[IncidentSummary]
    next_cursor: str | None


class ManualTriageRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    expected_version: int = Field(ge=1)
    department_id: UUID
    severity: Literal["low", "medium", "high", "critical"]
    priority: Literal["p1", "p2", "p3"]
    reason: str = Field(min_length=1, max_length=500)


class RuleEvaluationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_id: UUID
    rule_version_id: UUID
    rule_id: str | None
    severity: str | None
    priority: str | None
    department: str
    reason: str
    triage_required: bool
    safety_flags: list[str]
    evaluated_at: datetime


class ReevaluateIncidentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
