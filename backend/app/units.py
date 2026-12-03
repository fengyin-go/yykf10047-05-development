"""浓度单位换算口径。

方法验证只采用来源明确、且能按同一口径换算的标定值。所有受支持的浓度单位
统一换算到 mg/L 这一基准口径；不在表内的单位一律视为“不明确”，由调用方按
本批范围说明不合格原因，而不是猜测换算关系。
"""
from __future__ import annotations

import re
from typing import Any

# 基准口径：mg/L。表内系数表示 1 个该单位等于多少 mg/L。
UNIT_TO_MG_PER_L: dict[str, float] = {
    "ng/L": 1e-6,
    "μg/L": 1e-3,
    "ug/L": 1e-3,
    "µg/L": 1e-3,
    "mg/L": 1.0,
    "g/L": 1000.0,
    "mg/mL": 1000.0,
    "g/mL": 1_000_000.0,
}

# 页面对外展示的规范单位（去重，保留常见写法）。
CANONICAL_UNITS: list[str] = ["ng/L", "μg/L", "mg/L", "g/L", "mg/mL", "g/mL"]

BASE_UNIT = "mg/L"

_NUMBER_RE = re.compile(r"^[+-]?(\d+(\.\d+)?|\.\d+)([eE][+-]?\d+)?$")


def normalize_unit(unit: Any) -> str:
    """归一化单位写法：去空白，希腊字母 mu 统一成 μg/L 的写法。"""
    if unit is None:
        return ""
    text = str(unit).strip()
    text = text.replace("μ", "μ")
    return re.sub(r"\s+", "", text)


def is_known_unit(unit: Any) -> bool:
    return normalize_unit(unit) in UNIT_TO_MG_PER_L


def parse_concentration(value: Any) -> float | None:
    """解析标定浓度数值；无法解析时返回 None，由调用方判定为来源不明确。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value if value is not None else "").strip()
    if not text or not _NUMBER_RE.match(text):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def convert_to_mg_per_l(value: Any, unit: Any) -> float | None:
    """把给定单位下的浓度换算到基准口径 mg/L；单位不明或数值不可解析时返回 None。"""
    number = parse_concentration(value)
    factor = UNIT_TO_MG_PER_L.get(normalize_unit(unit))
    if number is None or factor is None:
        return None
    return number * factor


def unit_scope_text() -> str:
    """本批可换算单位范围的说明文案，用于不合格原因。"""
    return "、".join(CANONICAL_UNITS)
