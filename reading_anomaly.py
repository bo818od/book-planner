"""Evaluate recorded runs before optionally asking OpenAI for a diagnosis."""

import json
import os
from collections import defaultdict

import requests


def evaluate_logs(records: list[dict], replan_limit: int):
    if not records:
        return [{"run_id": None, "status": "insufficient", "findings": []}]
    runs = defaultdict(list)
    for record in records:
        runs[record["run_id"]].append(record)
    assessments = []
    for run_id, records in runs.items():
        findings = []
        planned = set()
        seen = set()
        previous_failure = None
        replans = 0
        has_end = False
        has_evidence = False
        for record in records:
            name, payload = record["event"], record["payload"]
            has_evidence |= name in {"stage.started", "stage.finished", "stage.failed",
                                     "plan.created", "tool.started", "tool.finished"}
            if name == "plan.created":
                planned.update(payload["tools"])
                replans += int(payload.get("replan", False))
            elif name == "tool.started":
                tool = payload["tool"]
                signature = (tool, json.dumps(payload.get("arguments", {}), sort_keys=True))
                if tool not in planned:
                    findings.append({"code": "UNPLANNED_TOOL", "tool": tool})
                if signature in seen:
                    findings.append({"code": "REPEATED_CALL", "tool": tool})
                seen.add(signature)
            elif name == "tool.finished":
                tool = payload["tool"]
                if not payload["ok"] and previous_failure == tool:
                    findings.append({"code": "CONSECUTIVE_FAILURE", "tool": tool})
                previous_failure = None if payload["ok"] else tool
            elif name == "stage.failed":
                findings.append({"code": "STAGE_FAILED", "stage": payload["stage"]})
            elif name in {"session.end", "session.failed"}:
                has_end = True
        if replans >= replan_limit:
            findings.append({"code": "REPLAN_LIMIT", "count": replans})
        status = "warning" if findings else "ok" if has_end and has_evidence else "insufficient"
        assessments.append({"run_id": run_id, "status": status, "findings": findings})
    return assessments


def diagnose(assessment: list[dict]):
    warnings = [run for run in assessment if run["status"] == "warning"]
    if not warnings:
        return {"status": "not_needed", "diagnosis": None}
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        return {"status": "not_configured", "diagnosis": None}
    try:
        response = requests.post(
            ((os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"),
            headers={"Authorization": f"Bearer {key}"},
            json={"model": (os.getenv("OPENAI_MODEL") or "gpt-5.4-nano"), "messages": [
                {"role": "system", "content": "독서 플래너 실행 진단을 한국어로 작성하세요. 판정 근거와 개선점을 3문장 이내로 설명하고, 주어진 기록에 없는 원인을 단정하지 마세요."},
                {"role": "user", "content": json.dumps(warnings[-5:], ensure_ascii=False)},
            ]},
            timeout=15,
        )
        response.raise_for_status()
        diagnosis = response.json()["choices"][0]["message"]["content"]
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        return {"status": "unavailable", "diagnosis": None}
    return {"status": "ok", "diagnosis": diagnosis}
