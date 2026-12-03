"""方法验证领域服务。

验证结论的签发以“标定采用凭证”为唯一浓度来源：

- 验证记录先领取一条或多条已确认的溶液标定记录（参考项）；
- 签发「验证确认」时逐条核对来源：标定记录存在、已确认、未被更正、数值与
  单位明确且能换算到同一口径（mg/L）。任一条不合格即整批驳回，问题参考项
  保留在记录上并注明本批范围说明，不会被静默丢弃；
- 全部合格时为每条参考项生成/复用采用凭证（原值、原单位快照冻结），按同一
  口径计算回收率，并把计算快照写入验证记录。已签发结论此后只能按快照复算，
  标定后续更正不影响原结论；
- 签发过程在事务内二次校验状态，重复提交只有一份计算结果生效。
"""
from __future__ import annotations

from typing import Any

from app.services.adoption import AdoptionService
from app.services.base import BaseModuleService
from app.store import store
from app.units import (
    BASE_UNIT,
    convert_to_mg_per_l,
    is_known_unit,
    normalize_unit,
    parse_concentration,
    unit_scope_text,
)

MEASURED_FIELD = "实测浓度(mg/L)"


class ValidationService(BaseModuleService):
    MODULE = "validation"
    ENTITY = "方法验证"
    OPERATION_TERM = "验证确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "验证方法", "验证参数", MEASURED_FIELD, "回收率值",
        "验证结论", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["验证方法", "验证参数", MEASURED_FIELD]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"验证确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def __init__(self) -> None:
        self.adoptions = AdoptionService()

    # ------------------------------------------------------------------ 参考项
    def add_reference(self, validation_id: int, solution_id: int) -> tuple[dict[str, Any] | None, str]:
        """领取一条标定记录作为本次验证的参考项。"""
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, validation_id)
            if entry is None:
                return None, f"{self.ENTITY} {validation_id} 不存在或已归档"
            if entry.get("status") == "已确认":
                return None, "验证结论已签发，参考项已随凭证冻结，不能再领取标定记录"
            solution = store.find("solution", solution_id)
            if solution is None:
                return None, f"标定记录 {solution_id} 不存在或已归档，无法领取"
            refs = entry.setdefault("references", [])
            if any(ref.get("solution_id") == solution_id for ref in refs):
                return None, f"标定记录 {solution_id} 已在本次验证的参考项中"
            refs.append({"solution_id": solution_id, "status": "待核对", "reason": ""})
            return entry, f"已领取标定记录 {solution_id}，待验证确认时核对"

    def remove_reference(self, validation_id: int, solution_id: int) -> tuple[dict[str, Any] | None, str]:
        """移除一条参考项；已随凭证采用的参考项不允许删除。"""
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, validation_id)
            if entry is None:
                return None, f"{self.ENTITY} {validation_id} 不存在或已归档"
            if entry.get("status") == "已确认":
                return None, "验证结论已签发，采用凭证与参考项均已冻结"
            refs = entry.get("references") or []
            target = next((ref for ref in refs if ref.get("solution_id") == solution_id), None)
            if target is None:
                return None, f"参考项中没有标定记录 {solution_id}"
            if target.get("status") == "已采用":
                return None, f"标定记录 {solution_id} 已生成采用凭证，不能移除"
            entry["references"] = [ref for ref in refs if ref.get("solution_id") != solution_id]
            return entry, f"已移除参考项 {solution_id}"

    def list_references(self, validation_id: int) -> list[dict[str, Any]]:
        entry = store.find(self.MODULE, validation_id)
        if entry is None:
            return []
        result = []
        for ref in entry.get("references") or []:
            item = dict(ref)
            solution = store.find("solution", ref.get("solution_id"))
            item["solution"] = solution
            result.append(item)
        return result

    # ------------------------------------------------------------- 动作（签发）
    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action != "验证确认":
            return super().run_action(entry_id, action)
        return self._confirm(entry_id)

    def _confirm(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        # 事务前的快速只读校验，给出可读的前置错误，不产生任何写入。
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("status") == "已确认":
            # 一稿同时提交两次只能生效一份计算结果。
            return None, f"验证记录 {entry_id} 已签发，不能重复确认；原结果可按采用凭证复算"
        measured = parse_concentration(entry.get(MEASURED_FIELD))
        if measured is None or measured <= 0:
            return None, f"{MEASURED_FIELD} 必须为大于 0 的数值，无法计算回收率"
        if not entry.get("references"):
            return None, "本次验证未领取任何标定记录，缺少浓度核对口径，无法确认"

        # 全部写入（问题留痕、采用凭证、计算快照、签发）放进同一事务，
        # 任一步失败整体回滚，不会留下孤儿凭证或半成品结论。
        with store.edit(self.MODULE):
            locked = store.find(self.MODULE, entry_id)
            if locked is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            if locked.get("status") == "已确认":
                return None, f"验证记录 {entry_id} 已签发，重复提交只保留首份计算结果"

            problems: list[dict[str, Any]] = []
            qualified: list[dict[str, Any]] = []
            for ref in locked.get("references") or []:
                solution = store.find("solution", ref.get("solution_id"))
                reason = self._check_reference(solution)
                if reason:
                    problems.append({"solution_id": ref.get("solution_id"), "reason": reason})
                else:
                    qualified.append(solution)  # type: ignore[arg-type]

            # 第一道关：任一参考项不合格即整批驳回，问题项保留并注明本批范围。
            if problems:
                locked["abnormal"] = True
                reason_map = {p["solution_id"]: p["reason"] for p in problems}
                for ref in locked.get("references") or []:
                    if ref.get("solution_id") in reason_map:
                        ref["status"] = "不合格"
                        ref["reason"] = reason_map[ref["solution_id"]]
                detail = "；".join(
                    f"标定记录 {p['solution_id']}：{p['reason']}" for p in problems
                )
                return None, f"无法确认本次验证，问题参考项已保留（{detail}）"

            # 第二道关：同一事务内逐条领取采用凭证，按“验证+标定”幂等。
            owner = str(locked.get("负责人") or "").strip() or "验证负责人"
            issued_on = "2026-12-03"
            vouchers: list[dict[str, Any]] = []
            for solution in qualified:
                voucher, message = self.adoptions.issue_locked(
                    validation_id=entry_id, solution_row=solution,
                    owner=owner, issued_on=issued_on,
                )
                if voucher is None:
                    existing = next(
                        (row for row in self.adoptions.adopted_for(entry_id)
                         if row.get("标定记录") == solution.get("id")),
                        None,
                    )
                    if existing is None:
                        # 抛出会让整个 edit 事务回滚，已生成的凭证一并撤销。
                        raise RuntimeError(message)
                    voucher = existing
                vouchers.append(voucher)

            # 第三道关：写入计算快照并签发。
            snapshot = []
            for voucher in vouchers:
                base_value = float(voucher["基准浓度"])
                recovery = measured / base_value * 100.0
                snapshot.append({
                    "solution_id": voucher["标定记录"],
                    "adoption_id": voucher["id"],
                    "凭证编号": voucher["凭证编号"],
                    "溶液名称": voucher.get("溶液名称", ""),
                    "原始浓度": voucher["标定浓度"],
                    "原始单位": voucher["浓度单位"],
                    "基准浓度": base_value,
                    "基准单位": BASE_UNIT,
                    "实测浓度": measured,
                    "回收率": recovery,
                })

            locked["references"] = [
                {
                    "solution_id": item["solution_id"],
                    "status": "已采用",
                    "reason": "",
                    "adoption_id": item["adoption_id"],
                    "凭证编号": item["凭证编号"],
                }
                for item in snapshot
            ]
            locked["adoption_snapshot"] = snapshot
            locked["签发口径"] = BASE_UNIT
            locked["回收率值"] = self._format_recovery(snapshot)
            locked["验证结论"] = (
                str(locked.get("验证结论") or "").strip()
                or f"按{BASE_UNIT}同一口径核对 {len(snapshot)} 条标定采用凭证，回收率见台账"
            )
            locked["status"] = "已确认"
            locked["pending"] = False
            locked["abnormal"] = False
            locked["frozen"] = True
            return locked, f"验证记录 {entry_id} 已签发，{len(snapshot)} 份采用凭证同步至方法验证台账"

    @staticmethod
    def _check_reference(solution: dict[str, Any] | None) -> str:
        if solution is None:
            return "标定记录不存在或已归档"
        # 数据来源问题（数值/单位不明确）优先于状态说明，确保按本批范围
        # 给出不合格原因，而不是只看到“尚未确认”。
        reasons: list[str] = []
        if parse_concentration(solution.get("标定浓度")) is None:
            reasons.append("标定浓度不是可解析的数值，来源不明确")
        unit = normalize_unit(solution.get("浓度单位"))
        if not unit:
            reasons.append(f"浓度单位缺失，超出本批可换算范围（本批支持：{unit_scope_text()}）")
        elif not is_known_unit(unit):
            reasons.append(
                f"浓度单位「{unit}」不明确，超出本批可换算范围"
                f"（本批支持：{unit_scope_text()}），按本批范围判定不合格"
            )
        elif convert_to_mg_per_l(solution.get("标定浓度"), unit) is None:
            reasons.append("浓度值与单位无法按同一口径换算")
        if solution.get("status") != "已确认":
            reasons.append(f"标定记录尚未确认（当前状态：{solution.get('status', '未知')}）")
        if solution.get("corrected"):
            reasons.append(
                f"该标定记录已办理单位更正并被新版本 {solution.get('superseded_by')} 取代，"
                "请领取最新版本记录"
            )
        return "；".join(reasons)

    @staticmethod
    def _format_recovery(snapshot: list[dict[str, Any]]) -> str:
        parts = [f"{item['凭证编号']}：{item['回收率']:.2f}%" for item in snapshot]
        return "；".join(parts)

    # ---------------------------------------------------------------- 复算
    def recompute(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        """凭原采用凭证按原单位复算已签发验证的回收率。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("status") != "已确认":
            return None, "只有已签发的验证结论才能复算"
        snapshot = entry.get("adoption_snapshot") or []
        if not snapshot:
            return None, "缺少签发时冻结的采用快照，无法复算"

        items = []
        consistent = True
        for snap in snapshot:
            voucher = store.find("adoption", snap.get("adoption_id"))
            voucher_ok = (
                voucher is not None
                and voucher.get("status") == "已采用"
                and str(voucher.get("标定浓度")) == str(snap.get("原始浓度"))
                and normalize_unit(voucher.get("浓度单位")) == normalize_unit(snap.get("原始单位"))
            )
            recovery = float(snap["实测浓度"]) / float(snap["基准浓度"]) * 100.0
            matches = abs(recovery - float(snap["回收率"])) < 1e-9
            consistent = consistent and voucher_ok and matches
            # 同时演示按原单位换算回基准口径的路径与快照一致。
            rebase = convert_to_mg_per_l(snap.get("原始浓度"), snap.get("原始单位"))
            items.append({
                "凭证编号": snap.get("凭证编号"),
                "标定记录": snap.get("solution_id"),
                "原始浓度": snap.get("原始浓度"),
                "原始单位": snap.get("原始单位"),
                "换算基准浓度": rebase,
                "基准单位": snap.get("基准单位"),
                "实测浓度": snap.get("实测浓度"),
                "复算回收率": round(recovery, 6),
                "签发回收率": round(float(snap["回收率"]), 6),
                "凭证一致": voucher_ok,
                "复算一致": matches,
            })
        return {
            "validation_id": entry_id,
            "口径": entry.get("签发口径", BASE_UNIT),
            "consistent": consistent,
            "items": items,
        }, "复算完成"
