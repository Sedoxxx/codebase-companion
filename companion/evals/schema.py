"""Version 1 metadata contracts. Unknown observations remain nullable."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

VERSION = 1


class Record(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False, strict=True)
    schema_version: Literal[1] = VERSION
    synthetic: bool = False


class Experiment(Record):
    id: str
    code_sha: str | None = None
    source_hash: str | None = None
    prompt_hash: str | None = None
    config_hash: str | None = None
    task_hash: str | None = None
    snapshot_hash: str | None = None
    split: str | None = None
    model: str | None = None
    provider: str | None = None
    system: str | None = None
    pricing_version: str | None = None
    rubric_version: str | None = None
    seed: int | None = None


class Attempt(Record):
    id: str
    experiment_id: str
    task_id: str | None = None
    repetition_id: str | None = None
    attempt_number: int | None = Field(default=None, ge=1)
    retry_of: str | None = None
    started_at: float | None = None
    ended_at: float | None = None
    status: str | None = None
    stop_reason: str | None = None

    @model_validator(mode='after')
    def check_times(self):
        if self.started_at is not None and self.ended_at is not None and self.ended_at < self.started_at:
            raise ValueError('end precedes start')
        if self.retry_of == self.id:
            raise ValueError('attempt cannot retry itself')
        return self


class Usage(Record):
    input_total: int | None = Field(default=None, ge=0)
    cached_input: int | None = Field(default=None, ge=0)
    output_total: int | None = Field(default=None, ge=0)
    reasoning_output: int | None = Field(default=None, ge=0)
    cache_write: int | None = Field(default=None, ge=0)
    provenance: Literal['observed', 'synthetic', 'unknown'] = 'unknown'
    completeness: Literal['complete', 'partial', 'unknown'] = 'unknown'

    @model_validator(mode='after')
    def check_subsets(self):
        for subset, total in ((self.cached_input, self.input_total), (self.reasoning_output, self.output_total)):
            if subset is not None and total is not None and subset > total:
                raise ValueError('token subset exceeds total')
        if self.completeness == 'complete' and any(x is None for x in (self.input_total, self.output_total)):
            raise ValueError('complete usage requires totals')
        return self


class ModelCall(Record):
    id: str
    attempt_id: str
    ordinal: int = Field(ge=1)
    started_at: float | None = None
    duration_s: float | None = Field(default=None, ge=0)
    ttft_s: float | None = Field(default=None, ge=0)
    usage: Usage = Field(default_factory=Usage)
    recomputed_cost_usd: str | None = Field(default=None, pattern=r"^\d+(?:\.\d+)?$")
    pricing_version: str | None = None
    unknown_reason: str | None = None


class ToolCall(Record):
    id: str
    attempt_id: str
    parent_model_call_id: str | None = None
    tool: str
    argument_hash: str | None = None
    status: str | None = None
    error_kind: str | None = None
    duration_s: float | None = Field(default=None, ge=0)
    result_chars: int | None = Field(default=None, ge=0)
    result_token_estimate: int | None = Field(default=None, ge=0)
    snapshot_hash: str | None = None
    content_hash: str | None = None
    evidence_delta: int | None = Field(default=None, ge=0)
    unknown_reason: str | None = None


class Evidence(Record):
    id: str
    attempt_id: str
    tool_call_id: str | None = None
    snapshot: str | None = None
    relative_path: str | None = None
    start_line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    fully_observed: bool | None = None
    truncated: bool | None = None
    content_hash: str | None = None

    @model_validator(mode='after')
    def check_range(self):
        if self.start_line is not None and self.end_line is not None and self.end_line < self.start_line:
            raise ValueError('invalid evidence range')
        if self.fully_observed is True and self.truncated is True:
            raise ValueError('truncated evidence cannot be fully observed')
        return self


class Outcome(Record):
    id: str
    attempt_id: str
    answer_status: str | None = None
    citation_validity: float | None = Field(default=None, ge=0, le=1)
    fully_observed_citations: float | None = Field(default=None, ge=0, le=1)
    checklist_coverage: float | None = Field(default=None, ge=0, le=1)
    recommendation_completeness: float | None = Field(default=None, ge=0, le=1)
    semantic_claim_support: float | None = Field(default=None, ge=0, le=1)
    clarification: str | None = None
    abstention: bool | None = None
    critical_errors: list[str] = Field(default_factory=list)
    provenance: str | None = None
    task_success: bool | None = None
    legacy_success: bool | None = None


class JudgeCall(ModelCall):
    outcome_id: str
    model: str | None = None
    rubric_version: str | None = None


class IngestionReject(Record):
    source_hash: str
    line: int = Field(ge=1)
    reason: Literal['malformed_json', 'invalid_event', 'unsupported_version']


class NativeEvent(Record):
    attempt_id: str
    event_id: str
    seq: int = Field(ge=1)
    ts: float | None = None
    event: Literal['run_start', 'model_call', 'tool_call', 'tool_result', 'controller', 'gate', 'final', 'run_end']
    metadata: dict = Field(default_factory=dict)
    legacy_fields: list[str] = Field(default_factory=list)
    redacted_payload: dict | None = None
