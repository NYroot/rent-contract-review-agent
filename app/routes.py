"""路由层：上传 → 审查 → 报告 → 删除。

按 D21，这里只做「接参数、调 pipeline、存结果、渲染」，
判定逻辑一行都不写在这儿。
"""
import os
import tempfile
from datetime import datetime
from threading import Thread

from flask import (
    Blueprint, abort, current_app, flash, jsonify, redirect,
    render_template, request, url_for,
)

from . import db
from .highlight import Span, render_block
from .models import ClauseBlock, Contract, Finding, Report
from .pipeline.parse import ParseResult, parse_pdf, parse_text
from .pipeline.review import run_review
from .textmask import mask_pii

bp = Blueprint("main", __name__)

CATEGORY_LABELS = {
    "deposit": "押金",
    "term_renewal": "期限与续约",
    "unilateral_right": "单方权利",
    "liability": "责任划分",
    "default_penalty": "违约与赔偿",
    "vague_wording": "模糊表述",
    "missing": "缺失条款",
}
LEVEL_LABELS = {"high": "高风险", "medium": "中风险", "low": "低风险"}


def _unique_filename(base: str) -> str:
    """D22：同名不覆盖，依次加 (1)(2)(3)。"""
    existing = {name for (name,) in db.session.query(Contract.filename).all()}
    if base not in existing:
        return base
    stem, ext = os.path.splitext(base)
    n = 1
    while f"{stem}({n}){ext}" in existing:
        n += 1
    return f"{stem}({n}){ext}"


def _save_review_result(report, result):
    """把审查结果（条款块快照 + 风险点）落库，供异步线程复用。"""
    block_rows = {}
    for block in result.blocks:
        row = ClauseBlock(
            report_id=report.id,
            idx=block.idx,
            start=block.start,
            end=block.end,
            text=block.text,
        )
        db.session.add(row)
        block_rows[block.idx] = row
    db.session.flush()

    for f in result.findings:
        block_row = block_rows.get(f.block_index) if f.block_index else None
        db.session.add(Finding(
            report_id=report.id,
            block_id=block_row.id if block_row else None,
            rule_id=f.rule_id,
            category=f.category,
            level=f.level,
            baseline_level=f.baseline_level,
            float_reason=f.float_reason,
            model_used=f.model_used,
            quote=f.quote,
            start=f.start,
            end=f.end,
            risk=f.risk,
            suggestion=f.suggestion,
            legal_basis=f.legal_basis,
            is_missing=f.is_missing,
        ))


def _run_review_async(app, report_id, parsed_text, rules_path, source_type):
    """后台线程（D18）：跑完整条审查流水线，落库，更新报告状态。

    Flask-SQLAlchemy 的 db.session 是线程级 scoped，线程里用
    app.app_context() 打开独立上下文与会话，结束后 remove() 释放连接。
    """
    with app.app_context():
        try:
            report = db.session.get(Report, report_id)
            report.status = "running"
            report.progress = "审查中（规则 + 模型）"
            db.session.commit()

            parsed = ParseResult(parsed_text, True, "", source_type)
            result = run_review(parsed, rules_path)

            report = db.session.get(Report, report_id)
            _save_review_result(report, result)
            report.status = "done"
            report.progress = "完成"
            report.conclusion = result.conclusion
            report.high_count = result.counts["high"]
            report.medium_count = result.counts["medium"]
            report.low_count = result.counts["low"]
            report.ruleset_version = result.ruleset_version
            report.prompt_version = result.prompt_version
            report.finished_at = datetime.now()
            db.session.commit()
        except Exception as exc:  # noqa: BLE001  后台任务失败不能崩进程
            db.session.rollback()
            failed = db.session.get(Report, report_id)
            if failed is not None:
                failed.status = "failed"
                failed.progress = "失败"
                failed.error = str(exc)
                db.session.commit()
        finally:
            db.session.remove()


@bp.route("/")
def index():
    reports = Report.query.order_by(Report.created_at.desc()).limit(10).all()
    return render_template("index.html", reports=reports)


@bp.post("/submit")
def submit():
    agreed = request.form.get("agree") == "on"
    if not agreed:
        flash("请先勾选确认：本工具输出为 AI 辅助风险提示，不构成法律意见。")
        return redirect(url_for("main.index"))

    raw_text = request.form.get("contract_text", "")
    upload = request.files.get("pdf_file")
    temp_path = None

    if upload and upload.filename:
        suffix = os.path.splitext(upload.filename)[1].lower()
        if suffix != ".pdf":
            flash("目前只支持 .pdf 文件；其他格式请把正文粘贴到文本框。")
            return redirect(url_for("main.index"))
        fd, temp_path = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        upload.save(temp_path)
        parsed = parse_pdf(temp_path)
        filename = os.path.basename(upload.filename)
    elif raw_text.strip():
        parsed = parse_text(raw_text)
        filename = "粘贴文本.txt"
    else:
        flash("请粘贴合同正文，或上传一份 PDF。")
        return redirect(url_for("main.index"))

    # D15：不留 PDF 原始文件，只留解析文本（解析完立刻删，后台只用文本）
    if temp_path and os.path.exists(temp_path):
        os.remove(temp_path)

    if not parsed.ok:
        flash(parsed.message or "解析失败，请改用粘贴文本。")
        return redirect(url_for("main.index"))

    # 先落 pending 报告，再开后台线程异步审查（D18）
    contract = Contract(
        filename=_unique_filename(filename),
        source_type=parsed.source_type,
        raw_text=parsed.text,
    )
    db.session.add(contract)
    db.session.flush()

    report = Report(contract_id=contract.id, status="pending", progress="排队中")
    db.session.add(report)
    db.session.commit()

    app = current_app._get_current_object()
    rules_path = current_app.config["RULES_PATH"]
    Thread(
        target=_run_review_async,
        args=(app, report.id, parsed.text, rules_path, parsed.source_type),
        daemon=True,
    ).start()

    return redirect(url_for("main.processing", report_id=report.id))


@bp.get("/report/<int:report_id>")
def report_detail(report_id: int):
    report = db.session.get(Report, report_id) or abort(404)
    findings = sorted(
        report.findings,
        key=lambda f: ({"high": 0, "medium": 1, "low": 2}.get(f.level, 9), f.rule_id),
    )

    # 每个条款块要高亮哪些片段 + 该块命中的风险点（用于左右对照）
    spans_by_block: dict[int, list[Span]] = {}
    findings_by_block: dict[int, list] = {}
    missing_findings = []
    for f in findings:
        if f.block_id is None:
            missing_findings.append(f)  # 缺失条款，不定位到具体块
            continue
        spans_by_block.setdefault(f.block_id, []).append(
            Span(start=f.start, end=f.end, level=f.level, title=f.risk)
        )
        findings_by_block.setdefault(f.block_id, []).append(f)

    rendered_blocks = []
    for block in report.blocks:
        rendered_blocks.append({
            "idx": block.idx,
            "html": render_block(block.text, block.start, spans_by_block.get(block.id, [])),
            "findings": findings_by_block.get(block.id, []),
        })

    category_counts: dict[str, int] = {}
    for f in findings:
        label = CATEGORY_LABELS.get(f.category, f.category)
        category_counts[label] = category_counts.get(label, 0) + 1

    return render_template(
        "report.html",
        report=report,
        contract=report.contract,
        findings=findings,
        blocks=rendered_blocks,
        missing_findings=missing_findings,
        category_counts=category_counts,
        level_counts={"高风险": report.high_count, "中风险": report.medium_count, "低风险": report.low_count},
        level_labels=LEVEL_LABELS,
        category_labels=CATEGORY_LABELS,
        filename_masked=mask_pii(report.contract.filename),
    )


@bp.get("/processing/<int:report_id>")
def processing(report_id: int):
    """审查进行中页：前端轮询状态接口，完成后跳报告。"""
    report = db.session.get(Report, report_id) or abort(404)
    if report.status == "done":
        return redirect(url_for("main.report_detail", report_id=report.id))
    return render_template("processing.html", report=report)


@bp.post("/report/<int:report_id>/delete")
def report_delete(report_id: int):
    report = db.session.get(Report, report_id) or abort(404)
    # D19：删除单位 = 一次审查（合同 + 快照 + 风险点 + 报告）
    db.session.delete(report.contract)
    db.session.commit()
    flash("该次审查记录已删除。")
    return redirect(url_for("main.index"))


@bp.get("/api/reports/<int:report_id>/status")
def report_status(report_id: int):
    """D18：异步轮询接口，处理页用它拿状态/进度/错误。"""
    report = db.session.get(Report, report_id) or abort(404)
    return jsonify({
        "id": report.id,
        "status": report.status,
        "progress": report.progress,
        "error": report.error,
        "url": url_for("main.report_detail", report_id=report.id),
    })
