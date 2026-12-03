"""溶液标定领域服务。

标定记录在「标定确认」后即冻结：浓度值与单位构成采用凭证的来源，任何更正
都不得改写已签发记录（否则会把原值与新单位混用）。单位更正通过
``correct_record`` 完成：原记录标注为已更正并冻结，另建一笔关联的新版本
记录，已签发的方法验证仍按原凭证复算。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.units import is_known_unit, normalize_unit, parse_concentration

# 确认后冻结的字段：已确认记录是采用凭证的来源，不允许再被改写。
FROZEN_FIELDS = ["标定浓度", "浓度单位", "溶液名称", "标定日期"]


class SolutionService(BaseModuleService):
    MODULE = "solution"
    ENTITY = "溶液标定"
    OPERATION_TERM = "标定确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "溶液名称", "标定日期", "标定浓度", "浓度单位",
        "有效期限", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["溶液名称", "标定日期", "标定浓度", "浓度单位"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"标定确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "标定确认":
            number = parse_concentration(entry.get("标定浓度"))
            unit = normalize_unit(entry.get("浓度单位"))
            problems: list[str] = []
            if number is None:
                problems.append("标定浓度不是可解析的数值")
            if not unit:
                problems.append("缺少浓度单位")
            elif not is_known_unit(unit):
                problems.append(f"浓度单位「{unit}」不在本批可换算范围内")
            if problems:
                return None, f"无法确认标定记录：{'；'.join(problems)}"
        return super()._run_action(entry_id, action)

    def after_action(self, entry, action):
        if action == "标定确认" and entry.get("status") == "已确认":
            entry["frozen"] = True

    def correct_record(
        self, entry_id: int, *, new_value: Any, new_unit: Any, remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """单位更正：冻结并标注原记录，另建一笔新版本记录，两者关联留痕。"""
        new_value = "" if new_value is None else str(new_value).strip()
        new_unit = normalize_unit(new_unit)
        if not new_value:
            return None, "更正后的标定浓度不能为空"
        if parse_concentration(new_value) is None:
            return None, "更正后的标定浓度不是可解析的数值"
        if not new_unit:
            return None, "更正后的浓度单位不能为空"
        if not is_known_unit(new_unit):
            return None, f"浓度单位「{new_unit}」不在本批可换算范围内，无法更正"
        with store.edit(self.MODULE):
            original = store.find(self.MODULE, entry_id)
            if original is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            if original.get("status") != "已确认":
                return None, "只有已确认的标定记录才能补交单位更正"
            if original.get("corrected"):
                return None, "该记录已办理过单位更正，请对最新版本记录发起更正"
            rows = store.rows(self.MODULE)
            next_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
            version = int(original.get("version") or 1) + 1
            # 原记录只追加更正留痕，冻结字段（原值、原单位）一律不动。
            original["corrected"] = True
            original["frozen"] = True
            original["superseded_by"] = next_id
            original["correction_remark"] = (remark or "").strip()
            new_entry: dict[str, Any] = {
                "id": next_id,
                "status": "草稿",
                "pending": True,
                "abnormal": False,
                "frozen": False,
                "version": version,
                "replaces": entry_id,
                "correction_of": entry_id,
                "溶液名称": original.get("溶液名称", ""),
                "标定日期": original.get("标定日期", ""),
                "标定浓度": new_value,
                "浓度单位": new_unit,
                "有效期限": original.get("有效期限", ""),
                "负责人": original.get("负责人", ""),
                "附注": (remark or "").strip() or f"由标定记录 {entry_id} 单位更正生成",
            }
            rows.append(new_entry)
            return new_entry, f"标定记录 {entry_id} 已标注更正，新版本记录 {next_id} 已建立"
