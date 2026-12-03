"""溶液标定采用凭证与方法验证浓度核对口径的端到端测试。"""
from __future__ import annotations

import threading

import pytest

from app.services import SERVICES
from app.store import store


@pytest.fixture()
def clean_ledger():
    """清空本次测试涉及的三个模块，id 从 1 重新排起。"""
    for module in ("solution", "validation", "adoption"):
        with store.edit(module):
            store.rows(module).clear()
    yield


def make_solution(values: dict):
    service = SERVICES["solution"]
    base = {
        "溶液名称": "质控溶液",
        "标定日期": "2026-12-01",
        "有效期限": "2027-12-01",
        "负责人": "标定员甲",
        "附注": "",
    }
    base.update(values)
    entry, missing = service.create_entry(base)
    assert not missing, missing
    entry, message = service.run_action(entry["id"], "标定确认")
    assert entry is not None, message
    assert entry["status"] == "已确认" and entry.get("frozen") is True
    return entry


def make_validation(measured: str = "0.9"):
    service = SERVICES["validation"]
    entry, missing = service.create_entry({
        "验证方法": "加标回收法",
        "验证参数": "回收率",
        "实测浓度(mg/L)": measured,
        "验证结论": "",
        "负责人": "验证负责人乙",
        "附注": "",
    })
    assert not missing, missing
    return entry


class TestUnitConversion:
    def test_equivalent_units_give_identical_recovery(self, clean_ledger):
        """1 g/L 与 1000 mg/L 在同一口径下回收率必须相同。"""
        sol_g = make_solution({"标定浓度": "1", "浓度单位": "g/L"})
        sol_mg = make_solution({"标定浓度": "1000", "浓度单位": "mg/L"})

        validation_svc = SERVICES["validation"]
        v1 = make_validation()
        ok, msg = validation_svc.add_reference(v1["id"], sol_g["id"])
        assert ok, msg
        issued1, msg = validation_svc.run_action(v1["id"], "验证确认")
        assert issued1 is not None, msg

        v2 = make_validation()
        ok, msg = validation_svc.add_reference(v2["id"], sol_mg["id"])
        assert ok, msg
        issued2, msg = validation_svc.run_action(v2["id"], "验证确认")
        assert issued2 is not None, msg

        r1 = issued1["adoption_snapshot"][0]["回收率"]
        r2 = issued2["adoption_snapshot"][0]["回收率"]
        assert r1 == pytest.approx(r2)
        # 0.9 mg/L 实测值对 1000 mg/L 基准浓度，回收率 0.09%
        assert r1 == pytest.approx(0.09)

        report1, _ = validation_svc.recompute(v1["id"])
        report2, _ = validation_svc.recompute(v2["id"])
        assert report1["consistent"] and report2["consistent"]
        assert report1["items"][0]["复算回收率"] == pytest.approx(
            report2["items"][0]["复算回收率"])

    def test_unknown_unit_blocks_confirmation(self, clean_ledger):
        """单位不明的标定无法确认；混入验证时整批驳回并保留问题参考项。"""
        solution_svc = SERVICES["solution"]
        entry, missing = solution_svc.create_entry({
            "溶液名称": "来路不明溶液",
            "标定日期": "2026-12-01",
            "标定浓度": "1",
            "浓度单位": "桶/缸",
            "有效期限": "2027-12-01",
            "负责人": "标定员甲",
            "附注": "",
        })
        assert not missing
        confirmed, message = solution_svc.run_action(entry["id"], "标定确认")
        assert confirmed is None
        assert "本批可换算范围" in message

        validation_svc = SERVICES["validation"]
        v = make_validation()
        ok, msg = validation_svc.add_reference(v["id"], entry["id"])
        assert ok, msg
        issued, message = validation_svc.run_action(v["id"], "验证确认")
        assert issued is None
        assert "无法确认本次验证" in message
        assert "桶/缸" in message and "本批" in message

        refs = validation_svc.list_references(v["id"])
        # 有问题的参考项必须保留在页面数据里，而不是被静默丢弃。
        assert len(refs) == 1
        assert refs[0]["status"] == "不合格"
        assert "本批支持" in refs[0]["reason"]
        assert store.find("validation", v["id"])["status"] != "已确认"
        assert store.rows("adoption") == []

    def test_correction_rejects_unknown_unit(self, clean_ledger):
        sol = make_solution({"标定浓度": "1", "浓度单位": "g/L"})
        new_entry, message = SERVICES["solution"].correct_record(
            sol["id"], new_value="1", new_unit="桶/缸")
        assert new_entry is None
        assert "本批可换算范围" in message


class TestCorrectionAndFreeze:
    def test_correction_never_mixes_old_value_with_new_unit(self, clean_ledger):
        """验证签发途中更正标定：原凭证冻结原值原单位，新版本另建记录。"""
        sol = make_solution({"标定浓度": "1", "浓度单位": "g/L"})

        validation_svc = SERVICES["validation"]
        v = make_validation()
        ok, _ = validation_svc.add_reference(v["id"], sol["id"])
        assert ok
        issued, message = validation_svc.run_action(v["id"], "验证确认")
        assert issued is not None, message

        adoption_svc = SERVICES["adoption"]
        vouchers_before = adoption_svc.adopted_for(v["id"])
        assert len(vouchers_before) == 1
        voucher = vouchers_before[0]
        assert voucher["标定浓度"] == "1"
        assert voucher["浓度单位"] == "g/L"
        assert voucher["基准浓度"] == pytest.approx(1000.0)

        # 标定员补交单位更正：1 g/L 实际应为 1 mg/L，另建一笔新版本。
        new_sol, message = SERVICES["solution"].correct_record(
            sol["id"], new_value="1", new_unit="mg/L", remark="单位登记更正")
        assert new_sol is not None, message
        assert new_sol["id"] != sol["id"]
        assert new_sol["replaces"] == sol["id"]

        original = store.find("solution", sol["id"])
        assert original["corrected"] is True
        assert original["superseded_by"] == new_sol["id"]
        # 原值原单位没有被改写，杜绝“原值 + 新单位”混用。
        assert original["标定浓度"] == "1"
        assert original["浓度单位"] == "g/L"

        # 已签发验证仍按原凭证复算，结果不变。
        report, message = validation_svc.recompute(v["id"])
        assert report is not None, message
        assert report["consistent"] is True
        assert report["items"][0]["原始浓度"] == "1"
        assert report["items"][0]["原始单位"] == "g/L"
        assert report["items"][0]["复算回收率"] == pytest.approx(0.09)

        # 原记录已被取代，不能再被新验证领取采用。
        v2 = make_validation()
        ok, _ = validation_svc.add_reference(v2["id"], sol["id"])
        assert ok
        blocked, message = validation_svc.run_action(v2["id"], "验证确认")
        assert blocked is None
        assert "最新版本" in message

        # 新版本确认后可被后续验证采用；旧验证依旧按原凭证复算。
        confirmed_new, message = SERVICES["solution"].run_action(
            new_sol["id"], "标定确认")
        assert confirmed_new is not None, message
        v3 = make_validation()
        ok, _ = validation_svc.add_reference(v3["id"], new_sol["id"])
        assert ok
        issued3, message = validation_svc.run_action(v3["id"], "验证确认")
        assert issued3 is not None, message
        assert issued3["adoption_snapshot"][0]["基准浓度"] == pytest.approx(1.0)

        old_report, _ = validation_svc.recompute(v["id"])
        assert old_report["consistent"] is True

    def test_correction_requires_confirmed_record(self, clean_ledger):
        entry, _ = SERVICES["solution"].create_entry({
            "溶液名称": "草稿溶液", "标定日期": "2026-12-01",
            "标定浓度": "1", "浓度单位": "g/L",
            "有效期限": "", "负责人": "", "附注": "",
        })
        result, message = SERVICES["solution"].correct_record(
            entry["id"], new_value="1", new_unit="mg/L")
        assert result is None
        assert "已确认" in message


class TestDoubleSubmit:
    def test_concurrent_confirm_only_one_result(self, clean_ledger):
        """一稿同时提交两次，只能生效一份计算结果与一份采用凭证。"""
        sol = make_solution({"标定浓度": "1000", "浓度单位": "mg/L"})
        v = make_validation(measured="0.8")
        ok, _ = SERVICES["validation"].add_reference(v["id"], sol["id"])
        assert ok

        results: list = []
        messages: list = []
        barrier = threading.Barrier(2)

        def worker():
            barrier.wait()
            entry, message = SERVICES["validation"].run_action(v["id"], "验证确认")
            results.append(entry)
            messages.append(message)

        t1 = threading.Thread(target=worker)
        t2 = threading.Thread(target=worker)
        t1.start(); t2.start()
        t1.join(); t2.join()

        success = [r for r in results if r is not None]
        assert len(success) == 1
        assert store.find("validation", v["id"])["status"] == "已确认"
        assert len(store.rows("adoption")) == 1
        assert any("已签发" in m or "重复提交" in m for m in messages)

    def test_serial_duplicate_confirm_is_idempotent(self, clean_ledger):
        sol = make_solution({"标定浓度": "1000", "浓度单位": "mg/L"})
        v = make_validation()
        ok, _ = SERVICES["validation"].add_reference(v["id"], sol["id"])
        assert ok
        first, msg = SERVICES["validation"].run_action(v["id"], "验证确认")
        assert first is not None, msg
        second, msg = SERVICES["validation"].run_action(v["id"], "验证确认")
        assert second is None
        assert "重复确认" in msg or "已签发" in msg
        assert len(store.rows("adoption")) == 1


class TestAdoptionLedger:
    def test_adoption_synced_to_ledger_and_recompute(self, clean_ledger):
        """采用结果同步到方法验证台账，签发后可凭原凭证复算。"""
        sol = make_solution({"标定浓度": "500", "浓度单位": "mg/L"})
        v = make_validation(measured="450")
        ok, _ = SERVICES["validation"].add_reference(v["id"], sol["id"])
        assert ok
        issued, msg = SERVICES["validation"].run_action(v["id"], "验证确认")
        assert issued is not None, msg

        adoption_svc = SERVICES["adoption"]
        items, total = adoption_svc.list_entries(page=1, size=10)
        assert total == 1
        voucher = items[0]
        assert voucher["status"] == "已采用"
        assert voucher["验证记录"] == v["id"]
        assert voucher["标定记录"] == sol["id"]
        assert voucher["基准单位"] == "mg/L"

        report, _ = SERVICES["validation"].recompute(v["id"])
        assert report["consistent"] is True
        assert report["items"][0]["凭证一致"] is True
        # 450 / 500 * 100 = 90%
        assert report["items"][0]["复算回收率"] == pytest.approx(90.0)

    def test_cannot_issue_without_reference(self, clean_ledger):
        v = make_validation()
        issued, message = SERVICES["validation"].run_action(v["id"], "验证确认")
        assert issued is None
        assert "未领取" in message

    def test_recompute_before_issuance_rejected(self, clean_ledger):
        v = make_validation()
        report, message = SERVICES["validation"].recompute(v["id"])
        assert report is None
        assert "已签发" in message

    def test_batch_one_bad_reference_keeps_all_and_issues_nothing(self, clean_ledger):
        """多条参考项中一条单位不明：整批驳回，问题项保留且不产生任何凭证。"""
        good = make_solution({"标定浓度": "500", "浓度单位": "mg/L"})
        bad, _ = SERVICES["solution"].create_entry({
            "溶液名称": "问题溶液", "标定日期": "2026-12-01",
            "标定浓度": "1", "浓度单位": "桶/缸",
            "有效期限": "", "负责人": "甲", "附注": "",
        })
        v = make_validation(measured="450")
        ok, _ = SERVICES["validation"].add_reference(v["id"], good["id"])
        assert ok
        ok, _ = SERVICES["validation"].add_reference(v["id"], bad["id"])
        assert ok

        issued, message = SERVICES["validation"].run_action(v["id"], "验证确认")
        assert issued is None
        assert "问题参考项已保留" in message
        # 好的参考项没有被静默删除，问题项保留并标注原因。
        refs = SERVICES["validation"].list_references(v["id"])
        statuses = {r["solution_id"]: r["status"] for r in refs}
        assert statuses[good["id"]] == "待核对"
        assert statuses[bad["id"]] == "不合格"
        # 整批驳回不允许产生任何采用凭证。
        assert store.rows("adoption") == []
        assert store.find("validation", v["id"])["status"] != "已确认"
        assert len(refs) == 2

    def test_multi_reference_recovery_per_voucher(self, clean_ledger):
        """多条合格参考项：每条各出一份凭证与回收率，统一在 mg/L 口径。"""
        s1 = make_solution({"标定浓度": "1", "浓度单位": "g/L"})
        s2 = make_solution({"标定浓度": "1000", "浓度单位": "mg/L"})
        v = make_validation(measured="0.9")
        assert SERVICES["validation"].add_reference(v["id"], s1["id"])[0]
        assert SERVICES["validation"].add_reference(v["id"], s2["id"])[0]
        issued, message = SERVICES["validation"].run_action(v["id"], "验证确认")
        assert issued is not None, message
        assert len(issued["adoption_snapshot"]) == 2
        assert len(store.rows("adoption")) == 2
        # 两条参考项在同一口径下基准浓度相同，回收率一致。
        recoveries = {item["solution_id"]: item["回收率"] for item in issued["adoption_snapshot"]}
        assert recoveries[s1["id"]] == pytest.approx(recoveries[s2["id"]])
        report, _ = SERVICES["validation"].recompute(v["id"])
        assert report["consistent"] is True
        assert len(report["items"]) == 2


class TestStoreAtomicity:
    def test_save_module_only_inside_transaction(self):
        with pytest.raises(RuntimeError):
            store.save_module("adoption", [])

    def test_cross_module_rollback_leaves_no_orphan_voucher(self, clean_ledger):
        """事务内异常回滚：验证未签发，凭证也不得残留。"""
        sol = make_solution({"标定浓度": "1000", "浓度单位": "mg/L"})
        v = make_validation(measured="0.8")
        assert SERVICES["validation"].add_reference(v["id"], sol["id"])[0]

        original = SERVICES["validation"].adoptions.issue_locked

        def boom(**kwargs):
            raise RuntimeError("模拟签发中段失败")

        SERVICES["validation"].adoptions.issue_locked = boom  # type: ignore[method-assign]
        try:
            with pytest.raises(RuntimeError, match="模拟签发中段失败"):
                SERVICES["validation"].run_action(v["id"], "验证确认")
        finally:
            SERVICES["validation"].adoptions.issue_locked = original  # type: ignore[method-assign]

        assert store.rows("adoption") == []
        assert store.find("validation", v["id"])["status"] != "已确认"
        # 回滚后重新签发可以正常成功，且只有一份凭证。
        issued, message = SERVICES["validation"].run_action(v["id"], "验证确认")
        assert issued is not None, message
        assert len(store.rows("adoption")) == 1
