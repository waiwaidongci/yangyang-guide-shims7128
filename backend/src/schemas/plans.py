from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CorrectionRow(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    id: str = Field(min_length=1, max_length=80)
    actual_shims: int = Field(ge=0, le=1_000_000)


class CorrectionCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: str = Field(min_length=1, max_length=80)
    effective_at: datetime
    rows: list[CorrectionRow] = Field(min_length=1, max_length=500)


class CorrectionInfo(BaseModel):
    correction_id: int
    source_dataset_id: int
    dataset_id: int
    run_id: int
    effective_at: str
    replay: bool


class PlanCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    run_id: int = Field(gt=0)
    truck_packs: int = Field(ge=1, le=100_000)


class PlanInfo(BaseModel):
    id: int
    run_id: int
    dataset_id: int
    lineage_id: int
    truck_packs: int
    pack_size: int
    reserve_rate: float
    status: str
    effective_at: str | None
    allocation: dict[str, Any]
    summary: dict[str, Any]
    created_at: str
    signed_at: str | None


class PickupCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: str = Field(min_length=1, max_length=80)
    effective_at: datetime
    packs: int = Field(ge=1, le=100_000)


class OrderInfo(BaseModel):
    id: int
    plan_id: int
    site_id: str
    packs: int
    picked_packs: int
    remaining_packs: int
    status: str
    created_at: str
    voided_at: str | None


class PickupResult(BaseModel):
    event: dict[str, Any]
    order: OrderInfo
    replay: bool
