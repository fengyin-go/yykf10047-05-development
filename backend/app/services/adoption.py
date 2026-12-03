"""标定采用凭证领域服务。

每一笔凭证对应方法验证对某条已确认标定记录的一次“领取/采用”。凭证在生成
时即快照标定的原始数值与原单位，并附基准口径（mg/L）换算值，随后冻结。
方法验证签发结论后，可随时凭原凭证按原单位复算回收率；标定记录之后的单位
更正不会回溯修改已签发凭证。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.units import BASE_UNIT, convert_to_mg_per_l, normalize_unit


class AdoptionService(BaseModuleService):
    MODULE = "adoption"
    ENTITY = "标定采用凭证"
    OPERATION_TERM = "凭证确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "凭证编号", "验证记录", "标定记录", "溶液名称",
        "标定浓度", "浓度单位", "基准浓度", "基准单位", "采用日期", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["凭证编号", "验证记录", "标定记录"]
    STATUS_ORDER = ["已采用", "已撤回"]
    ACTION_RULES = {"撤回凭证": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回凭证"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        # 凭证只能由方法验证服务在领取标定时生成，不开放通用登记。
        return None, ["标定采用凭证由方法验证领取标定时自动生成，不支持手工登记"]

    def issue(
        self,
        *,
        validation_id: int,
        solution_row: dict[str, Any],
        owner: str,
        issued_on: str,
    ) -> tuple[dict[str, Any] | None, str]:
        """基于已确认标定记录生成一笔冻结的采用凭证（独立事务入口）。"""
        with store.edit(self.MODULE):
            return self.issue_locked(
                validation_id=validation_id,
                solution_row=solution_row,
                owner=owner,
                issued_on=issued_on,
            )

    def issue_locked(
        self,
        *,
        validation_id: int,
        solution_row: dict[str, Any],
        owner: str,
        issued_on: str,
    ) -> tuple[dict[str, Any] | None, str]:
        """在调用方事务内生成凭证；跨模块改动随调用方事务一起原子提交。"""
        rows = store.rows(self.MODULE)
        # 同一验证对同一标定记录只能生效一份采用结果（幂等）。
        for row in rows:
            if (
                row.get("验证记录") == validation_id
                and row.get("标定记录") == solution_row.get("id")
                and row.get("status") == "已采用"
            ):
                return None, (
                    f"验证记录 {validation_id} 已领取标定记录 "
                    f"{solution_row.get('id')}，采用凭证 {row.get('凭证编号')} 已生效"
                )
        base_value = convert_to_mg_per_l(
            solution_row.get("标定浓度"), solution_row.get("浓度单位"),
        )
        if base_value is None:
            return None, "标定记录单位或数值来源不明确，无法生成采用凭证"
        next_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        serial = max(
            (int(str(row.get("凭证编号", "")).removeprefix("ADOPT-"))
             for row in rows if str(row.get("凭证编号", "")).removeprefix("ADOPT-").isdigit()),
            default=0,
        ) + 1
        entry: dict[str, Any] = {
            "id": next_id,
            "status": "已采用",
            "pending": False,
            "abnormal": False,
            "frozen": True,
            "凭证编号": f"ADOPT-{serial:04d}",
            "验证记录": validation_id,
            "标定记录": solution_row.get("id"),
            "溶液名称": solution_row.get("溶液名称", ""),
            # 原值与原单位原样快照，后续标定更正不得回写。
            "标定浓度": solution_row.get("标定浓度"),
            "浓度单位": normalize_unit(solution_row.get("浓度单位")),
            "基准浓度": base_value,
            "基准单位": BASE_UNIT,
            "采用日期": issued_on,
            "负责人": owner,
            "附注": f"来源标定记录 {solution_row.get('id')}，按原单位快照冻结",
        }
        rows.append(entry)
        # 若运行在其他模块的事务里，把凭证模块的改动一并登记到同一事务。
        active = store.active.get()
        if active is not None and active[1] != self.MODULE:
            store.save_module(self.MODULE, rows)
        return entry, "采用凭证已生成"

    def adopted_for(self, validation_id: int) -> list[dict[str, Any]]:
        return [
            row for row in store.rows(self.MODULE)
            if row.get("验证记录") == validation_id and row.get("status") == "已采用"
        ]
