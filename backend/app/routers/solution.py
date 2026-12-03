"""溶液标定专用接口：单位更正走独立的留痕流程，不复用通用登记。"""
from __future__ import annotations

from fastapi import APIRouter

from app.schemas import ActionResult, CorrectionPayload
from app.services import service_for

router = APIRouter(prefix="/api/solution", tags=["溶液标定"])


@router.post("/{entry_id}/correction", response_model=ActionResult)
def correct_solution(entry_id: int, payload: CorrectionPayload) -> ActionResult:
    service = service_for("solution")
    entry, message = service.correct_record(
        entry_id,
        new_value=payload.new_value,
        new_unit=payload.new_unit,
        remark=payload.remark,
    )
    return ActionResult(ok=entry is not None, message=message, entry=entry)
