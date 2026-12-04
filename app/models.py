"""数据模型。

表关系（对应决策记录）：
    Contract 1 --- 1 Report      # D19：一份合同一份报告，互不覆盖
    Report   1 --- N ClauseBlock # D17：条款块快照，报告可独立还原原文
    Report   1 --- N Finding     # 风险点

删除单位 = 一次审查：删 Report 会级联删快照与风险点；
删 Contract 会级联删 Report（因为 1:1，一并清理，不留孤儿数据）。
"""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from . import db


class Contract(db.Model):
    __tablename__ = "contracts"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 用户看到的文件名，同名时自动加 (1)(2)（D22）
    filename: Mapped[str] = mapped_column(String(255), unique=True)
    source_type: Mapped[str] = mapped_column(String(16))  # text / pdf
    raw_text: Mapped[str] = mapped_column(Text)           # 解析后的全文（入库，展示时脱敏）
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    report: Mapped["Report"] = relationship(
        back_populates="contract",
        uselist=False,
        cascade="all, delete-orphan",
    )


class Report(db.Model):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    contract_id: Mapped[int] = mapped_column(
        ForeignKey("contracts.id", ondelete="CASCADE"), unique=True
    )

    # D18：异步任务的三个字段，后台线程跑审查时实时更新（pending/running/done/failed）
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending/running/done/failed
    progress: Mapped[str] = mapped_column(String(64), default="")
    error: Mapped[str] = mapped_column(Text, default="")

    # D33：两档结论
    conclusion: Mapped[str] = mapped_column(Text, default="")
    high_count: Mapped[int] = mapped_column(Integer, default=0)
    medium_count: Mapped[int] = mapped_column(Integer, default=0)
    low_count: Mapped[int] = mapped_column(Integer, default=0)

    # D10：版本写入报告
    ruleset_version: Mapped[str] = mapped_column(String(32), default="")
    prompt_version: Mapped[str] = mapped_column(String(32), default="")

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    contract: Mapped[Contract] = relationship(back_populates="report")
    blocks: Mapped[list["ClauseBlock"]] = relationship(
        back_populates="report", cascade="all, delete-orphan", order_by="ClauseBlock.idx"
    )
    findings: Mapped[list["Finding"]] = relationship(
        back_populates="report", cascade="all, delete-orphan"
    )


class ClauseBlock(db.Model):
    """条款块快照：报告落库那一刻的原文切片，报告页只读它，不再回查合同表。"""

    __tablename__ = "clause_blocks"

    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"))
    idx: Mapped[int] = mapped_column(Integer)          # 第几个条款块，从 1 开始
    start: Mapped[int] = mapped_column(Integer)        # 在全文中的字符起止（D9 的 char span）
    end: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)            # 原始切片

    report: Mapped[Report] = relationship(back_populates="blocks")


class Finding(db.Model):
    """一个风险点。is_missing=True 表示「该写而没写」，此时 block 为 None。"""

    __tablename__ = "findings"

    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"))
    block_id: Mapped[int | None] = mapped_column(
        ForeignKey("clause_blocks.id", ondelete="CASCADE"), nullable=True
    )

    rule_id: Mapped[str] = mapped_column(String(32))
    category: Mapped[str] = mapped_column(String(32))
    level: Mapped[str] = mapped_column(String(8))       # high / medium / low
    baseline_level: Mapped[str] = mapped_column(String(8), default="")  # 模型浮动前的规则基线
    float_reason: Mapped[str] = mapped_column(Text, default="")  # 模型浮动理由
    model_used: Mapped[bool] = mapped_column(default=False)  # 是否经模型确认
    quote: Mapped[str] = mapped_column(Text, default="")  # 命中的原文片段
    start: Mapped[int] = mapped_column(Integer, default=0)   # 全文内的偏移，供高亮
    end: Mapped[int] = mapped_column(Integer, default=0)
    risk: Mapped[str] = mapped_column(Text, default="")
    suggestion: Mapped[str] = mapped_column(Text, default="")  # D11 第三段：示范措辞
    legal_basis: Mapped[str] = mapped_column(String(128), default="")
    is_missing: Mapped[bool] = mapped_column(default=False)

    report: Mapped[Report] = relationship(back_populates="findings")
