"""Manage saved reading plans."""
from fastapi import APIRouter, HTTPException, Response
from ..schemas import PlanIn, PlanOut, PlanSaveResult
from ..store import plan_database, read_plans, store_plan

router = APIRouter(prefix="/api/plans", tags=["독서 계획"])
NOT_FOUND = "저장한 독서 계획이 없어요."


@router.post("", response_model=PlanSaveResult, status_code=201)
def create_plan(plan: PlanIn):
    with plan_database(write=True) as connection:
        return store_plan(connection, plan)


@router.get("", response_model=list[PlanOut])
def list_plans():
    with plan_database() as connection:
        return read_plans(connection)


@router.get("/{plan_id}", response_model=PlanOut)
def get_plan(plan_id: int):
    with plan_database() as connection:
        result = read_plans(connection, plan_id)
        if not result:
            raise HTTPException(404, NOT_FOUND)
        return result[0]


@router.put("/{plan_id}", response_model=PlanSaveResult)
def update_plan(plan_id: int, plan: PlanIn):
    with plan_database(write=True) as connection:
        result = store_plan(connection, plan, plan_id)
        if result is None:
            raise HTTPException(404, NOT_FOUND)
        return result


@router.delete("/{plan_id}", status_code=204)
def delete_plan(plan_id: int):
    with plan_database(write=True) as connection:
        if not connection.execute("DELETE FROM plans WHERE plan_id=?", (plan_id,)).rowcount:
            raise HTTPException(404, NOT_FOUND)
    return Response(status_code=204)
