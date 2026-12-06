"""Convert free-form reading requests into validated planner inputs."""

import os
import re
from datetime import date
from typing import Literal

import requests
from pydantic import BaseModel, Field


class ReadingIntent(BaseModel):
    book_query: str | None = Field(default=None, max_length=200)
    deadline: date | None = None
    duration_days: int | None = Field(default=None, ge=1, le=366)
    clear_deadline: bool = False
    total_pages: int | None = Field(default=None, ge=1, le=99999)
    daily_amount: int | None = Field(default=None, ge=1, le=99999)
    unit: Literal["쪽", "장"] | None = None
    weekdays_only: bool | None = None


def normalize_request(message: str, today: str, current_book: str | None):
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        return None, "not_configured"
    schema = ReadingIntent.model_json_schema()
    instructions = (
        "독서 플래너 입력을 JSON으로 추출한다. JSON Schema: " + str(schema) +
        "\n명시된 변경만 추출하며 기존 조건은 복사하지 않는다. "
        "새 책이 명시되면 book_query에 저자와 제목을 함께 넣는다. "
        "기간 상관없음은 clear_deadline이다. 상대 날짜는 한국 기준 오늘을 사용한다. "
        "N주 안에는 duration_days=N*7이다. "
        "하루 분량 단위는 장 또는 쪽을 그대로 유지한다. 책의 총 분량은 total_pages로 넣고, 총 장수가 명시되면 두 배로 환산한다. 임의로 가정하지 않는다. "
        "불명확한 값과 무관한 대화는 비운다. JSON 외 텍스트를 출력하지 않는다."
    )
    try:
        response = requests.post(
            ((os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"),
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": (os.getenv("OPENAI_MODEL") or "gpt-5.4-nano"),
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": f"오늘: {today}\n현재 도서: {current_book or ''}\n요청: {message}"},
                ],
            },
            timeout=15,
        )
        response.raise_for_status()
        intent = ReadingIntent.model_validate_json(response.json()["choices"][0]["message"]["content"])
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        return None, "failed"

    parts = []
    if intent.book_query:
        title = re.sub(r"[《》\r\n]", " ", intent.book_query).strip()
        if title:
            parts.append(f"《{title}》")
    if intent.deadline:
        parts.append(f"{intent.deadline.isoformat()}까지")
    elif intent.duration_days:
        parts.append(f"{intent.duration_days}일 안에")
    elif intent.clear_deadline:
        parts.append("목표일 없이")
    if intent.total_pages:
        parts.append(f"총 {intent.total_pages}쪽")
    if intent.daily_amount and intent.unit:
        parts.append(f"하루 {intent.daily_amount}{intent.unit}")
    if intent.weekdays_only is not None:
        parts.append("평일만" if intent.weekdays_only else "주말도 포함")
    return (" ".join(parts) if parts else None), "parsed" if parts else "empty"
