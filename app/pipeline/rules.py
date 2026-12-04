"""规则召回层（D31）：加载规则表，按条款块匹配，输出风险点候选。

两条纪律：
1. 反证必须在**同一条款块**内判定（D34），不能整篇判——否则别处的正确条款
   会把本处的真实风险一起压掉。
2. 规则层只给基线等级；模型层只能在这之上浮动一级（D10）。
"""
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .segment import Block

_cache: dict[str, Any] = {}


@dataclass
class RawFinding:
    rule_id: str
    category: str
    level: str
    risk: str
    suggestion: str
    legal_basis: str
    quote: str = ""
    start: int = 0
    end: int = 0
    is_missing: bool = False
    block_index: int | None = None
    tags: dict[str, str] = field(default_factory=dict)
    # 模型层回填：规则基线等级（浮动前）、浮动理由、是否经模型确认
    baseline_level: str = ""
    float_reason: str = ""
    model_used: bool = False


def load_ruleset(path: str | Path) -> dict:
    """按文件修改时间缓存，改完规则表刷新页面即生效。"""
    p = Path(path)
    key = str(p.resolve())
    mtime = p.stat().st_mtime
    cached = _cache.get(key)
    if cached and cached[0] == mtime:
        return cached[1]
    with p.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    _cache[key] = (mtime, data)
    return data


def _legal(rule: dict) -> str:
    ids = rule.get("legal_basis") or []
    article = rule.get("article")
    if not ids:
        return ""
    text = "、".join(ids)
    return f"{text}（{article}）" if article else text


def match_blocks(blocks: list[Block], ruleset: dict) -> list[RawFinding]:
    """逐块匹配规则。同一规则在同一块内只记一次，取第一个命中。"""
    out: list[RawFinding] = []
    compiled = [
        (
            rule,
            re.compile(rule["pattern"]),
            re.compile(rule["counterevidence"]) if rule.get("counterevidence") else None,
        )
        for rule in ruleset.get("rules", [])
    ]
    for block in blocks:
        for rule, pattern, counter in compiled:
            m = pattern.search(block.text)
            if not m:
                continue
            if counter and counter.search(block.text):
                continue  # 反证成立，这条规则在本块不成立
            if rule.get("status") == "coverage_gap":
                # 缺地方规则：只提示，不判违法
                continue
            out.append(
                RawFinding(
                    rule_id=rule["id"],
                    category=rule["category"],
                    level=rule["level"],
                    risk=rule.get("risk", ""),
                    suggestion=rule.get("suggestion", ""),
                    legal_basis=_legal(rule),
                    quote=m.group(0),
                    start=block.start + m.start(),
                    end=block.start + m.end(),
                    block_index=block.idx,
                )
            )
    return out


def check_missing(full_text: str, ruleset: dict) -> list[RawFinding]:
    """缺失条款检查（D10：缺失法定必备条款 → 高）。

    前提：全文已完整解析。解析失败时不要调用本函数（否则全是假的「缺失」）。
    """
    out: list[RawFinding] = []
    for mc in ruleset.get("missing_clauses", []):
        if re.search(mc["detect"], full_text):
            continue
        out.append(
            RawFinding(
                rule_id=mc["id"],
                category="missing",
                level=mc["level"],
                risk=mc.get("risk", ""),
                suggestion=mc.get("suggestion", ""),
                legal_basis=_legal(mc),
                is_missing=True,
            )
        )
    return out
