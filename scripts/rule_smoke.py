#!/usr/bin/env python3
"""用规则表扫描一段纯文本，打印命中的风险点（开发期自检工具，不调用模型）。

用法：
    python scripts/rule_smoke.py rules/rent-anhui.v1.yaml 合同.txt

注意：反证（counterevidence）目前按整篇文本判断，属于开发期近似。
接入产品后必须按条款块作用域判定（D9 的 char span），否则别处写了正确条款
会把本处的真实风险一起压掉。
"""
from __future__ import annotations

import re
import sys

import yaml


def scan(text: str, data: dict) -> tuple[list[dict], list[dict]]:
    hits, suppressed = [], []
    for r in data["rules"]:
        m = re.search(r["pattern"], text)
        if not m:
            continue
        ce = r.get("counterevidence")
        if ce and re.search(ce, text):
            suppressed.append({"id": r["id"], "reason": ce})
            continue
        hits.append({
            "id": r["id"], "level": r["level"], "category": r["category"],
            "span": (m.start(), m.end()), "quote": m.group(0),
            "risk": r["risk"], "suggestion": r["suggestion"],
        })
    for mc in data["missing_clauses"]:
        if not re.search(mc["detect"], text):
            hits.append({
                "id": mc["id"], "level": mc["level"], "category": "missing",
                "span": None, "quote": None,
                "risk": mc["risk"], "suggestion": mc["suggestion"],
            })
    order = {"high": 0, "medium": 1, "low": 2}
    hits.sort(key=lambda h: order.get(h["level"], 9))
    return hits, suppressed


def main() -> int:
    rules_path, text_path = sys.argv[1], sys.argv[2]
    data = yaml.safe_load(open(rules_path, encoding="utf-8"))
    text = open(text_path, encoding="utf-8").read()
    hits, suppressed = scan(text, data)
    counts = {"high": 0, "medium": 0, "low": 0}
    for h in hits:
        counts[h["level"]] += 1
    print(f"文本 {len(text)} 字 | 命中 {len(hits)} 条 "
          f"(高 {counts['high']} / 中 {counts['medium']} / 低 {counts['low']}) | 反证压下 {len(suppressed)} 条")
    if counts["high"] == 0 and counts["medium"] == 0:
        print("总体结论：未发现重大风险")
    else:
        print(f"总体结论：发现风险：{counts['high']} 个高风险、"
              f"{counts['medium']} 个中风险、{counts['low']} 个低风险")
    print()
    for h in hits:
        mark = "缺失" if h["span"] is None else "命中"
        print(f"[{h['level']:6}] {h['id']:10} {h['category']:18} {mark}  {h['risk'][:38]}")
    for s in suppressed:
        print(f"[suppressed] {s['id']:10} 因反证成立而排除")
    return 0


if __name__ == "__main__":
    sys.exit(main())
