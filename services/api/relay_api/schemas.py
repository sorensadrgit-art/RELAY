"""Public API contracts. Exported to packages/contracts/openapi.json."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, HttpUrl

from relay_api.domain.states import TaskState
from relay_api.sensitive import SensitiveContent, reject_sensitive


def _storable(value: str) -> str:
    if "\x00" in value:  # Postgres has no way to store it
        raise ValueError("null characters are not allowed")
    return value


# Free text the user typed: never a password, card or ID number, never a key.
Clean = Annotated[str, AfterValidator(_storable), AfterValidator(reject_sensitive)]


def _clean_url(u: HttpUrl) -> HttpUrl:
    if u.username or u.password:
        raise SensitiveContent(["secret"])
    reject_sensitive(str(u))
    return u


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    objective: Clean = Field(min_length=1, max_length=2000)
    context_url: Annotated[HttpUrl, AfterValidator(_clean_url)] | None = None
    context_artifact_ids: list[UUID] = Field(default_factory=list, max_length=5)


class ContextArtifactRead(BaseModel):
    """A stored screenshot: metadata only, never the bytes (audit G-2)."""

    id: UUID
    media_type: Literal["image/png", "image/jpeg", "image/webp"]
    byte_size: int
    width: int
    height: int
    created_at: datetime
    expires_at: datetime


class TaskInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: Clean = Field(min_length=1, max_length=2000)


class CancellationRead(BaseModel):
    state: TaskState  # CANCEL_REQUESTED while a worker holds the task, else CANCELLED
    acknowledged_at: datetime


class TaskRead(BaseModel):
    id: UUID
    state: TaskState
    objective: str
    revision: int
    created_at: datetime
    updated_at: datetime
    saved: bool = False


class ReceiptRead(BaseModel):
    """The stored receipt; claim shapes mirror relay_worker.verification.verifier."""

    task_id: UUID
    status: Literal["VERIFIED", "PARTIAL", "BLOCKED"]
    confirmed: list[dict[str, Any]]
    uncertain: list[dict[str, Any]]
    missing: list[dict[str, str]]
    next_action: dict[str, str] | None
    created_at: datetime


class SavedRead(BaseModel):
    task_id: UUID
    objective: str
    status: Literal["VERIFIED", "PARTIAL", "BLOCKED"]
    saved_at: datetime


class SavedList(BaseModel):
    items: list[SavedRead]
    next_cursor: str | None = None


class PreferencesRead(BaseModel):
    model_config = ConfigDict(extra="ignore")  # unknown stored keys never break a read

    reduced_motion: bool = False
    high_contrast: bool = False
    large_text: bool = False


class FlagsRead(BaseModel):
    flags: dict[str, bool]


class FlagWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class PreferencesPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reduced_motion: bool | None = None
    high_contrast: bool | None = None
    large_text: bool | None = None


class UsageLimits(BaseModel):
    active_tasks: int
    tool_actions: int
    cost_cap_cents: int
    daily_tasks: int | None  # None: no daily limit


class UsageRead(BaseModel):
    period_start: datetime
    tasks_created: int
    tasks_verified: int
    tool_actions: int
    est_cost_cents: int
    tasks_today: int  # counted for the daily limit; deleting a task does not lower it
    limits: UsageLimits


class TaskList(BaseModel):
    items: list[TaskRead]
    next_cursor: str | None = None


class TaskEventRead(BaseModel):
    seq: int
    type: str
    at: datetime
    payload: dict[str, Any]


class TaskEventList(BaseModel):
    items: list[TaskEventRead]
    next_after: int


class ProfileExport(BaseModel):
    owner_id: UUID
    created_at: datetime
    preferences: dict[str, Any]


class TaskExport(BaseModel):
    task: TaskRead
    intent: dict[str, Any] | None
    events: list[TaskEventRead]
    tool_actions: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    receipt: ReceiptRead | None
    usage: dict[str, Any] | None
    saved_at: datetime | None
    context_artifacts: list[ContextArtifactRead]


class ExportRead(BaseModel):
    """Everything RELAY holds for one owner; screenshot bytes are never included."""

    exported_at: datetime
    profile: ProfileExport
    tasks: list[TaskExport]
    context_artifacts: list[ContextArtifactRead]  # uploaded, not yet attached
    tasks_today: int  # kept until the UTC day ends, also after a deletion


class DeletionRead(BaseModel):
    status: Literal["completed"]
    deleted: dict[str, int]


class ErrorResponse(BaseModel):
    code: str
    message: str
    requestId: str  # noqa: N815 - wire format fixed by spec
    details: dict[str, Any] = Field(default_factory=dict)
