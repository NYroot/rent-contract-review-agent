"""切分层：把全文切成条款块，并保留每块在全文中的字符起止位置（D9）。

策略：
1. 有条款编号 → 按编号切（「第一条」「一、」「1.」「（一）」都认）
2. 没编号 → 按空行切段落
3. 切下来的碎块（<15 字）并回上一块，避免产生一堆「甲方：」这种无意义块

start/end 是相对全文的绝对偏移，后面所有高亮都依赖它，不能重算。
"""
import re
from dataclasses import dataclass

# 行首的编号形式，尽可能宽松：合同模板五花八门
HEADING_RE = re.compile(
    r"(?m)^[ \t]*(?:"
    r"第[一二三四五六七八九十百零]{1,4}条"
    r"|[一二三四五六七八九十]{1,3}[、.．]"
    r"|\d{1,2}[、.．)）]"
    r"|[（(][一二三四五六七八九十]{1,3}[)）]"
    r")"
)

MIN_BLOCK_CHARS = 15


@dataclass
class Block:
    idx: int
    start: int
    end: int
    text: str


def _heading_spans(text: str) -> list[tuple[int, int]]:
    starts = [m.start() for m in HEADING_RE.finditer(text)]
    if len(starts) < 2:
        return []
    spans = []
    if starts[0] > 0:                      # 编号之前可能还有抬头，单独成块
        spans.append((0, starts[0]))
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else len(text)
        spans.append((s, e))
    return spans


def _paragraph_spans(text: str) -> list[tuple[int, int]]:
    spans, cursor = [], 0
    for m in re.finditer(r"\n[ \t]*\n+", text):
        spans.append((cursor, m.start()))
        cursor = m.end()
    spans.append((cursor, len(text)))
    return [(s, e) for s, e in spans if text[s:e].strip()]


def _merge_tiny(text: str, spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for s, e in spans:
        if merged and len(text[s:e].strip()) < MIN_BLOCK_CHARS:
            merged[-1] = (merged[-1][0], e)   # 并回上一块
        else:
            merged.append((s, e))
    return merged


def split_blocks(text: str) -> list[Block]:
    spans = _heading_spans(text) or _paragraph_spans(text)
    if not spans:
        spans = [(0, len(text))] if text.strip() else []
    spans = _merge_tiny(text, spans)
    blocks = []
    for i, (s, e) in enumerate(spans, start=1):
        blocks.append(Block(idx=i, start=s, end=e, text=text[s:e]))
    return blocks
