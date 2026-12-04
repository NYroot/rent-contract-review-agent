"""模型层（D16/D24）：规则召回候选后，调 DeepSeek 做「确认 + 浮动一级 + 生成建议」。

职责边界（对应决策记录）：
- 规则层负责召回 + 给基线等级；模型层只在此之上判定候选是否成立，并且
  **只能在基线上下浮动一级**、必须给理由（D10）。
- temperature=0 保证可复现；prompt 版本与规则版本一起写进报告（D10）。
- 只处理「规则命中的条款块」——规则没命中的块不调模型（D5 召回→判定）。
- 任何失败（无 key / 网络 / 解析失败）都回退到规则基线，绝不让整站 500（D26）。

调用协议：DeepSeek 走 OpenAI 兼容的 /chat/completions 非流式接口。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

import requests
from flask import current_app, has_app_context

from .rules import RawFinding
from .segment import Block

# 等级顺序：用于「浮动一级」的边界钳制
_LEVELS = ("high", "medium", "low")
_RANK = {"high": 0, "medium": 1, "low": 2}


@dataclass
class ModelVerdict:
    """模型对一个风险点候选的最终判定。"""
    rule_id: str
    block_index: int
    confirmed: bool      # 是否认定是真实风险
    level: str           # 最终等级（已被钳制在 baseline ±1）
    float_reason: str    # 浮动理由（未浮动为空串）
    risk: str            # 精炼后的问题说明
    suggestion: str      # 精炼后的示范措辞


def _cfg(key: str, default):
    """读配置：优先 Flask app 配置（尊重 TestConfig 覆盖），无 app 上下文时回落 Config。"""
    if has_app_context():
        return current_app.config.get(key, default)
    from ..config import Config
    return getattr(Config, key, default)


def _chat(messages: list[dict]) -> str:
    """一次非流式对话调用，返回 assistant 的文本内容。"""
    base = str(_cfg("DEEPSEEK_BASE_URL", "https://api.deepseek.com")).rstrip("/")
    resp = requests.post(
        base + "/chat/completions",
        headers={
            "Authorization": f"Bearer {_cfg('DEEPSEEK_API_KEY', '')}",
            "Content-Type": "application/json",
        },
        json={
            "model": _cfg("DEEPSEEK_MODEL", "deepseek-chat"),
            "messages": messages,
            "temperature": 0,
            "stream": False,
        },
        timeout=int(_cfg("MODEL_TIMEOUT", 60)),
    )
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"]


def _extract_json(text: str) -> list:
    """从模型输出里抠出 JSON 数组；抠不出就抛错，让上层回退。"""
    text = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("模型输出中没有 JSON 数组")
    return json.loads(text[start : end + 1])


def _clamp_level(level, baseline: str) -> str:
    """把模型给的等级钳制在基线 ±1 内（D10 的硬约束）。"""
    rank = _RANK.get(level)
    if rank is None:
        return baseline
    lo = max(0, _RANK[baseline] - 1)
    hi = min(2, _RANK[baseline] + 1)
    if rank < lo:
        return _LEVELS[lo]
    if rank > hi:
        return _LEVELS[hi]
    return level


def judge(findings: list[RawFinding], blocks: list[Block]) -> dict[tuple, ModelVerdict]:
    """对规则命中的条款块分组调用模型，返回每个候选的判定。

    返回值 key 为 (rule_id, block_index)，与 RawFinding 一一对应。
    - 模型未启用 / 无 key：返回空 dict，全部走规则基线。
    - 缺失条款（block_index=None）不参与模型判定，原样保留。
    """
    if not _cfg("MODEL_ENABLED", True) or not _cfg("DEEPSEEK_API_KEY", ""):
        return {}

    by_block: dict[int, list[RawFinding]] = {}
    for f in findings:
        if f.block_index is not None:
            by_block.setdefault(f.block_index, []).append(f)
    if not by_block:
        return {}

    block_by_idx = {b.idx: b for b in blocks}
    block_ids = sorted(by_block)
    group_size = int(_cfg("MODEL_GROUP_SIZE", 10))
    verdicts: dict[tuple, ModelVerdict] = {}

    for i in range(0, len(block_ids), group_size):
        chunk = block_ids[i : i + group_size]
        try:
            verdicts.update(_judge_group(chunk, by_block, block_by_idx))
        except Exception:
            # 这一组失败（网络/解析）→ 该组退回规则基线，不抛到上层
            continue
    return verdicts


def _judge_group(
    chunk: list[int],
    by_block: dict[int, list[RawFinding]],
    block_by_idx: dict[int, Block],
) -> dict[tuple, ModelVerdict]:
    """对一组（最多 group_size 个）条款块做一次模型调用并解析结果。"""
    parts: list[str] = []
    for bidx in chunk:
        block = block_by_idx[bidx]
        parts.append(f"【条款块 {bidx}】\n{block.text.strip()}\n风险点候选：")
        for f in by_block[bidx]:
            parts.append(
                f"- rule_id={f.rule_id} 类别={f.category} 基线等级={f.level} "
                f"问题={f.risk} 建议={f.suggestion}"
            )
    user = "\n".join(parts)

    system = (
        "你是租房合同条款审查助手。我会给你若干条款块及其「规则命中的风险点候选」。"
        "请逐一判定并只输出 JSON 数组，不要输出任何其他文字。每个候选一项，格式：\n"
        '[{"block":条款块编号,"rule_id":"...","confirm":true/false,"level":"high/medium/low",'
        '"float_reason":"...","risk":"...","suggestion":"..."}]\n'
        "判定规则：\n"
        "1. confirm：该风险是否真实成立；规则撞词但上下文不成立（误报）判 false。\n"
        "2. level：最终等级，只能在给定「基线等级」上浮动一级，不浮动就填基线值。\n"
        "3. float_reason：若 level 与基线不同，写一句理由；相同则留空字符串。\n"
        "4. risk：精炼后的问题说明（一句话，说清对承租人不利在哪）。\n"
        "5. suggestion：精炼后的示范措辞（可直接写进合同的一句或两句）。"
    )

    content = _chat([
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ])
    items = _extract_json(content)

    out: dict[tuple, ModelVerdict] = {}
    for it in items:
        if not isinstance(it, dict):
            continue
        bidx = it.get("block")
        rid = it.get("rule_id")
        if not isinstance(bidx, int) or not rid:
            continue
        if bidx not in by_block:
            continue
        baseline = next((f.level for f in by_block[bidx] if f.rule_id == rid), None)
        if baseline is None:
            continue
        out[(rid, bidx)] = ModelVerdict(
            rule_id=str(rid),
            block_index=bidx,
            confirmed=bool(it.get("confirm", True)),
            level=_clamp_level(str(it.get("level", baseline)), baseline),
            float_reason=str(it.get("float_reason", "") or ""),
            risk=str(it.get("risk", "") or ""),
            suggestion=str(it.get("suggestion", "") or ""),
        )
    return out
