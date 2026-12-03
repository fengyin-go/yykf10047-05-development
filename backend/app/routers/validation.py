"""方法验证专用接口：参考项领取/移除、按原凭证复算回收率。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.schemas import ActionResult, ReferencePayload
from app.services import service_for

router = APIRouter(prefix="/api/validation", tags=["方法验证"])


def _service():
    return service_for("validation")


@router.get("/{entry_id}/references")
def list_references(entry_id: int) -> dict[str, Any]:
    service = _service()
    if service.get_entry(entry_id) is None:
        raise HTTPException(status_code=404, detail=f"{service.ENTITY} {entry_id} 不存在或已归档")
    return {"validation_id": entry_id, "items": service.list_references(entry_id)}


@router.post("/{entry_id}/references", response_model=ActionResult)
def add_reference(entry_id: int, payload: ReferencePayload) -> ActionResult:
    service = _service()
    entry, message = service.add_reference(entry_id, payload.solution_id)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.delete("/{entry_id}/references/{solution_id}", response_model=ActionResult)
def remove_reference(entry_id: int, solution_id: int) -> ActionResult:
    service = _service()
    entry, message = service.remove_reference(entry_id, solution_id)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/{entry_id}/recompute")
def recompute(entry_id: int) -> dict[str, Any]:
    service = _service()
    result, message = service.recompute(entry_id)
    if result is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "result": result}
