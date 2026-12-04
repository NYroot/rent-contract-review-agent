"""把条款块渲染成带高亮的 HTML 片段。

两条容易出错的地方：
1. 必须逐段 escape，不能先 escape 再按原文偏移插标签（偏移会乱）。
2. 脱敏必须等长替换（textmask 已保证），否则高亮框会错位。
"""
import html
from dataclasses import dataclass

from markupsafe import Markup

from .textmask import mask_pii


@dataclass
class Span:
    start: int   # 相对全文
    end: int
    level: str
    title: str


def render_block(block_text: str, block_start: int, spans: list[Span]) -> Markup:
    pieces: list[str] = []
    cursor = 0
    for span in sorted(spans, key=lambda s: s.start):
        s = max(0, span.start - block_start)
        e = min(len(block_text), span.end - block_start)
        if e <= s:
            continue
        pieces.append(html.escape(mask_pii(block_text[cursor:s])))
        quoted = html.escape(mask_pii(block_text[s:e]))
        pieces.append(
            f'<mark class="lv-{span.level}" title="{html.escape(span.title)}">{quoted}</mark>'
        )
        cursor = e
    pieces.append(html.escape(mask_pii(block_text[cursor:])))
    return Markup("".join(pieces))
