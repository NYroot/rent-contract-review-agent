"""展示层脱敏（D15）。

关键约束：**替换必须等长**——用同样长度的 * 覆盖，
这样字符偏移不变，报告页的高亮范围不会错位。
"""
import re

PATTERNS = [
    # 18 位身份证（末位可能是 X）
    re.compile(r"(?<![0-9])[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?![0-9])"),
    # 手机号
    re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    # 银行卡（16–19 位）
    re.compile(r"(?<!\d)\d{16,19}(?!\d)"),
]


def mask_pii(text: str) -> str:
    """把敏感数字等长替换成 *，偏移不变。"""
    def _sub(m: re.Match) -> str:
        return "*" * len(m.group(0))

    for pat in PATTERNS:
        text = pat.sub(_sub, text)
    return text
