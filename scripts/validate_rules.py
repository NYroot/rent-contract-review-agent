#!/usr/bin/env python3
"""校验规则表 YAML：结构完整性、ID 唯一性、正则可编译、等级/类别枚举合法。

用法：
    python scripts/validate_rules.py rules/rent-anhui.v1.yaml
退出码：0 通过；1 有错误。
"""
from __future__ import annotations

import re
import sys
from collections import Counter

# Windows 控制台默认 GBK、源码 UTF-8，强制 stdout 用 UTF-8 避免中文乱码
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

try:
    import yaml
except ImportError:
    print("需要 PyYAML：pip install pyyaml")
    sys.exit(2)

CATEGORIES = {
    "deposit", "term_renewal", "unilateral_right",
    "liability", "default_penalty", "vague_wording",
}
LEVELS = {"high", "medium", "low"}
STATUSES = {"applied", "coverage_gap", "unverified"}


def check(data: dict) -> list[str]:
    errs: list[str] = []
    for key in ("schema_version", "ruleset_id", "ruleset_version", "jurisdiction", "levels"):
        if key not in data:
            errs.append(f"缺少顶层字段: {key}")

    rules = data.get("rules") or []
    missing = data.get("missing_clauses") or []
    if not rules:
        errs.append("rules 为空")
    if not missing:
        errs.append("missing_clauses 为空")

    ids = [r.get("id") for r in rules] + [m.get("id") for m in missing]
    dup = [i for i, n in Counter(ids).items() if n > 1]
    if dup:
        errs.append(f"重复 ID: {dup}")

    for r in rules:
        rid = r.get("id")
        if r.get("category") not in CATEGORIES:
            errs.append(f"{rid}: 非法 category {r.get('category')!r}")
        if r.get("level") not in LEVELS:
            errs.append(f"{rid}: 非法 level {r.get('level')!r}")
        if r.get("status") not in STATUSES:
            errs.append(f"{rid}: 非法 status {r.get('status')!r}")
        if not r.get("suggestion"):
            errs.append(f"{rid}: 缺少 suggestion（D11 要求示范措辞）")
        try:
            re.compile(r.get("pattern", ""))
        except re.error as e:
            errs.append(f"{rid}: 正则无法编译 {e}")
        if r.get("counterevidence"):
            try:
                re.compile(r["counterevidence"])
            except re.error as e:
                errs.append(f"{rid}: counterevidence 无法编译 {e}")
        if r.get("status") == "coverage_gap" and not r.get("todo"):
            errs.append(f"{rid}: coverage_gap 必须写明 todo 待核验内容")

    for m in missing:
        mid = m.get("id")
        if m.get("level") not in LEVELS:
            errs.append(f"{mid}: 非法 level {m.get('level')!r}")
        if not m.get("suggestion"):
            errs.append(f"{mid}: 缺少 suggestion")
        try:
            re.compile(m.get("detect", ""))
        except re.error as e:
            errs.append(f"{mid}: 正则无法编译 {e}")

    return errs


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else "rules/rent-anhui.v1.yaml"
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    errs = check(data)
    rules = data.get("rules") or []
    missing = data.get("missing_clauses") or []
    print(f"规则表版本: {data.get('ruleset_version')}  规则 {len(rules)} 条 / 缺失条款 {len(missing)} 条")
    print("等级分布:", dict(Counter(r["level"] for r in rules)))
    print("类别分布:", dict(Counter(r["category"] for r in rules)))
    print("状态分布:", dict(Counter(r["status"] for r in rules)))
    if errs:
        print(f"\n发现 {len(errs)} 个问题:")
        for e in errs:
            print(" -", e)
        return 1
    print("\n校验通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
