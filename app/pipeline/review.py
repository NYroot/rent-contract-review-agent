"""编排层：把解析结果跑完整条流水线，产出可落库的结果对象。

规则层先召回 + 给基线等级；模型层再「确认 + 浮动一级 + 生成建议」（D16），
每 10 块一组调用，模型只能在基线上下浮动一级（D10）。模型层失败自动回退规则基线。
"""
from dataclasses import dataclass, field

from ..config import Config
from .llm import judge
from .parse import ParseResult
from .rules import RawFinding, check_missing, load_ruleset, match_blocks
from .segment import Block, split_blocks

LEVEL_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass
class ReviewResult:
    parse_ok: bool
    message: str
    blocks: list[Block] = field(default_factory=list)
    findings: list[RawFinding] = field(default_factory=list)
    ruleset_version: str = ""
    counts: dict[str, int] = field(default_factory=lambda: {"high": 0, "medium": 0, "low": 0})
    prompt_version: str = ""   # 模型层提示词版本（D10 可追溯）
    model_used: bool = False    # 本轮是否真正用了模型（至少一个风险点被模型确认）

    @property
    def conclusion(self) -> str:
        """D33：只两档。"""
        h, m, l = self.counts["high"], self.counts["medium"], self.counts["low"]
        if h == 0 and m == 0:
            return "未发现重大风险"
        return f"发现风险：{h} 个高风险、{m} 个中风险、{l} 个低风险"


def _apply_model(findings: list[RawFinding], blocks: list[Block]) -> tuple[list[RawFinding], bool]:
    """模型层：确认 + 浮动 + 精炼。返回 (过滤后的 findings, 是否真正用到了模型)。

    - 模型未启用 / 无 key / 全部失败 → 原样返回，纯规则基线。
    - 缺失条款是确定性检查，不走模型，保留规则基线。
    - confirm=False 的候选被丢弃（模型判定为误报）。
    """
    verdicts = judge(findings, blocks)
    if not verdicts:
        for f in findings:
            f.baseline_level = f.level
        return findings, False

    refined: list[RawFinding] = []
    model_used = False
    for f in findings:
        if f.is_missing:
            f.baseline_level = f.level
            refined.append(f)
            continue
        v = verdicts.get((f.rule_id, f.block_index))
        if v is None:
            # 这一组没跑成 → 保留规则基线
            f.baseline_level = f.level
            refined.append(f)
            continue
        if not v.confirmed:
            continue  # 模型判定为误报，丢弃
        f.baseline_level = f.level
        f.level = v.level
        f.float_reason = v.float_reason
        f.risk = v.risk or f.risk
        f.suggestion = v.suggestion or f.suggestion
        f.model_used = True
        model_used = True
        refined.append(f)
    return refined, model_used


def run_review(parsed: ParseResult, rules_path: str | None = None) -> ReviewResult:
    rules_path = rules_path or Config.RULES_PATH
    ruleset = load_ruleset(rules_path)
    version = str(ruleset.get("ruleset_version", ""))

    if not parsed.ok:
        # 解析失败：不出报告，交给路由层提示（D33 推论）
        return ReviewResult(parse_ok=False, message=parsed.message, ruleset_version=version)

    blocks = split_blocks(parsed.text)
    findings = match_blocks(blocks, ruleset)
    # 超短文本（只贴了一句两句）不是完整合同，缺失检测会全部误报为「缺失」，跳过
    if len(parsed.text) >= Config.MIN_TEXT_LENGTH:
        findings += check_missing(parsed.text, ruleset)

    # 模型层：确认 + 浮动一级 + 生成建议（失败自动回退规则基线）
    findings, model_used = _apply_model(findings, blocks)

    findings.sort(key=lambda f: (LEVEL_ORDER.get(f.level, 9), f.rule_id))

    counts = {"high": 0, "medium": 0, "low": 0}
    for f in findings:
        counts[f.level] = counts.get(f.level, 0) + 1

    return ReviewResult(
        parse_ok=True,
        message="",
        blocks=blocks,
        findings=findings,
        ruleset_version=version,
        counts=counts,
        prompt_version=Config.PROMPT_VERSION if model_used else "rules-only",
        model_used=model_used,
    )
