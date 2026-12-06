from fastapi import APIRouter, HTTPException, Response

from agent import MAX_REPLANS
from reading_anomaly import diagnose, evaluate_logs
from reading_logging import logging_agent

router = APIRouter(prefix="/api/logs", tags=["실행 로그"])


@router.get("")
def list_sessions():
    return logging_agent.sessions()


def load_session(session_id: str):
    events = logging_agent.session(session_id)
    if not events:
        raise HTTPException(404, "실행 로그가 없습니다.")
    return events


@router.get("/{session_id}")
def get_session(session_id: str):
    events = load_session(session_id)
    return {"session_id": session_id, "events": events, "assessment": evaluate_logs(events, MAX_REPLANS)}


@router.delete("/{session_id}", status_code=204)
def delete_session(session_id: str):
    if not logging_agent.delete(session_id):
        raise HTTPException(404, "실행 로그가 없습니다.")
    return Response(status_code=204)


@router.post("/{session_id}/diagnosis")
def diagnose_session(session_id: str):
    return diagnose(evaluate_logs(load_session(session_id), MAX_REPLANS))
