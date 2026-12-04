"""解析层：把上传内容变成纯文本。

D14：只支持文本型 PDF。扫描件抽不出文字时返回 ok=False，
由路由层提示用户改用粘贴，而不是硬塞一份空气给后面的阶段。
"""
from dataclasses import dataclass


@dataclass
class ParseResult:
    text: str
    ok: bool
    message: str
    source_type: str  # text / pdf


def parse_text(raw: str) -> ParseResult:
    text = (raw or "").replace("\r\n", "\n").strip()
    if not text:
        return ParseResult("", False, "粘贴内容为空", "text")
    return ParseResult(text, True, "", "text")


def parse_pdf(path: str) -> ParseResult:
    """用 PyMuPDF 抽取文本。抽不出足够文字 → 判定疑似扫描件。"""
    try:
        import pymupdf as fitz  # 新版包名
    except ImportError:
        try:
            import fitz  # 旧版包名
        except ImportError:
            return ParseResult("", False, "未安装 PyMuPDF（pip install pymupdf）", "pdf")

    try:
        chunks = []
        with fitz.open(path) as doc:
            for page in doc:
                # sort=True 按版面位置重排，缓解跨行错序
                chunks.append(page.get_text("text", sort=True))
        text = "\n".join(chunks).strip()
    except Exception as exc:  # noqa: BLE001  解析失败不该让整站 500
        return ParseResult("", False, f"PDF 解析失败：{exc}", "pdf")

    # 中文合同正文极少短于 200 字；明显过短就当作没抽出来
    if len(text) < 200:
        return ParseResult(
            text,
            False,
            "PDF 中没有抽取到足够的文字，疑似扫描件或图片型 PDF。"
            "请把合同正文复制成文本粘贴提交。",
            "pdf",
        )
    return ParseResult(text, True, "", "pdf")
