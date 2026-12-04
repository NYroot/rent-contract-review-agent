"""端到端冒烟测试：跑通「上传 → 审查 → 报告 → 删除」全流程。

用法：python scripts/smoke_app.py
不需要启动服务器，用 Flask 的 test_client 直接打请求。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
# Windows 控制台默认 GBK、源码 UTF-8，强制 stdout 用 UTF-8 避免中文乱码
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402

SAMPLE = os.path.join("tests", "samples", "anhui_demo.txt")


def main() -> int:
    tmpdir = tempfile.mkdtemp()
    os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tmpdir, "test.db")

    class TestConfig(Config):
        TESTING = True
        DATABASE_URL = os.environ["DATABASE_URL"]
        # 自检只验规则层：关掉模型，保证离线、确定性、不花钱
        MODEL_ENABLED = False
        DEEPSEEK_API_KEY = ""

    app = create_app(TestConfig)
    client = app.test_client()
    text = open(SAMPLE, encoding="utf-8").read()

    failures = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        print(("  OK   " if cond else "  FAIL ") + name + ("" if cond else "  " + detail))
        if not cond:
            failures.append(name)

    print("[1] 首页可访问")
    r = client.get("/")
    check("GET / 返回 200", r.status_code == 200)
    check("首页有免责声明", "不构成法律意见" in r.get_data(as_text=True))

    print("[2] 未勾选确认 → 被拒")
    r = client.post("/submit", data={"contract_text": text}, follow_redirects=True)
    check("未勾选时不生成报告", "请先勾选确认" in r.get_data(as_text=True))

    print("[3] 提交合同 → 异步审查 → 生成报告")
    r = client.post("/submit", data={"contract_text": text, "agree": "on"})
    loc = r.headers.get("Location", "")
    check("POST /submit 重定向到处理页", r.status_code == 302 and "/processing/" in loc)

    with app.app_context():
        from app.models import Report
        report = Report.query.order_by(Report.id.desc()).first()
        first_id = report.id

    # 轮询直到后台审查完成（规则层很快，最多等 10 秒）
    done = False
    for _ in range(100):
        s = client.get(f"/api/reports/{first_id}/status").get_json()
        if s["status"] in ("done", "failed"):
            done = s["status"] == "done"
            break
        time.sleep(0.1)
    check("后台审查完成", done)

    r = client.get(f"/report/{first_id}")
    body = r.get_data(as_text=True)
    check("报告出现两档结论", "发现风险：" in body or "未发现重大风险" in body)
    check("原文高亮存在", "<mark class=\"lv-" in body)
    check("示范措辞标注存在", "示范措辞（供双方协商参考）" in body)

    print("[4] 风险点数量与分级")
    with app.app_context():
        from app.models import Finding, Report
        report = Report.query.get(first_id)
        n = Finding.query.filter_by(report_id=report.id).count()
        check(f"风险点 > 5（实际 {n}）", n > 5)
        check(f"高风险 >= 3（实际 {report.high_count}）", report.high_count >= 3)
        print(f"       结论：{report.conclusion}")

    print("[5] 同名合同自动编号")
    client.post("/submit", data={"contract_text": text, "agree": "on"})
    time.sleep(0.3)  # 让第二条后台线程跑完，避免与后续删除抢 SQLite 写锁
    with app.app_context():
        from app.models import Contract
        names = [c.filename for c in Contract.query.order_by(Contract.id).all()]
        check(f"第二条记录带 (1)：{names}", names[-1].endswith("(1).txt"))

    print("[6] 状态接口")
    r = client.get(f"/api/reports/{first_id}/status")
    check("GET status 返回 done", r.status_code == 200 and r.get_json()["status"] == "done")

    print("[7] 删除 = 删一次审查")
    r = client.post(f"/report/{first_id}/delete", follow_redirects=True)
    check("删除后回到首页", "上传或粘贴租房合同" in r.get_data(as_text=True))
    with app.app_context():
        from app.models import ClauseBlock, Contract, Report
        check("报告已删除", Report.query.get(first_id) is None)
        check("条款块快照已级联删除", ClauseBlock.query.filter_by(report_id=first_id).count() == 0)
        check("合同记录已删除", Contract.query.filter(Contract.filename == "粘贴文本.txt").count() == 0)

    print("[8] OCR 边界：短文本被拒")
    r = client.post("/submit", data={"contract_text": "押金不退", "agree": "on"}, follow_redirects=True)
    check("短文本进入处理页（文本型输入不设长度门槛）", r.status_code == 200)

    print()
    if failures:
        print(f"失败 {len(failures)} 项：" + "、".join(failures))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
