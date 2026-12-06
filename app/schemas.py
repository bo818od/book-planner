"""Validation for saved reading plans."""
from datetime import date, datetime, time
from pydantic import BaseModel, Field, model_validator


class PlanIn(BaseModel):
    title: str = Field(min_length=1, max_length=500, pattern=r"\S")
    isbn: str | None = Field(default=None, pattern=r"^[0-9]{13}$")
    start_date: date
    end_date: date
    total_pages: int = Field(ge=1, le=99999)
    daily_pages: int | None = Field(default=None, ge=1, le=199998)
    start_time: time | None = None
    end_time: time | None = None

    @model_validator(mode="after")
    def validate_period(self):
        if self.start_date > self.end_date:
            raise ValueError("종료일은 시작일 이후여야 합니다.")
        if (self.start_time is None) != (self.end_time is None):
            raise ValueError("시작과 종료 시각을 함께 입력해주세요.")
        if self.start_time and self.end_time and self.start_time >= self.end_time:
            raise ValueError("종료 시각은 시작 시각보다 늦어야 합니다.")
        if any(value and value.tzinfo for value in (self.start_time, self.end_time)):
            raise ValueError("한국 기준 시각을 입력해주세요.")
        return self


class PlanOut(PlanIn):
    plan_id: int
    created_at: datetime


class PlanSaveResult(PlanOut):
    overlapping_plan_ids: list[int]
