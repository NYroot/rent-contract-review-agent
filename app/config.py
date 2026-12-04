"""配置。全部可用环境变量覆盖，便于从 SQLite 切到 MySQL、开关模型层。

敏感配置（如 DeepSeek 密钥）放在项目根目录的 .env 文件里，本文件用
python-dotenv 加载；真实环境变量优先于 .env，这样部署时不用改代码。
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# 定位到项目根目录的 .env（不管从哪个 cwd 启动都找得到）
load_dotenv(Path(__file__).resolve().parent.parent / ".env")


class Config:
    # 默认 SQLite：零配置、单文件、删掉就重置
    DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///dev.db")
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")

    # 上传限制：单份合同 8 MB 足够
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024

    # 规则表路径
    RULES_PATH = os.environ.get("RULES_PATH", "rules/rent-anhui.v1.yaml")

    # 正文太短就当作解析失败（D14：疑似扫描件 → 提示改粘贴）
    MIN_TEXT_LENGTH = 200

    # ---------- 模型层（DeepSeek，D16/D24） ----------
    # 环境变量用 LLM_ 前缀：DEEPSEEK_* 是 DSH 启动环境保留的命名空间，
    # 项目 .env 里写 DEEPSEEK_* 会导致 DSH 启动报错，故此处用 LLM_* 读取。
    # 密钥：没有 key 时模型层自动关闭，退回纯规则（保证离线也能演示）
    DEEPSEEK_API_KEY = os.environ.get("LLM_API_KEY", "")
    # 接口地址：DeepSeek 走 OpenAI 兼容协议，结尾不带 /v1 之类的后缀，
    # 代码里拼 /chat/completions
    DEEPSEEK_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com")
    DEEPSEEK_MODEL = os.environ.get("LLM_MODEL", "deepseek-chat")

    # 显式总开关：MODEL_ENABLED=0 强制关闭模型层（自检脚本用它保持确定性）
    MODEL_ENABLED = os.environ.get("MODEL_ENABLED", "1") == "1"
    # 每几个条款块合成一次模型请求（D16）；缺失条款不占分组
    MODEL_GROUP_SIZE = int(os.environ.get("MODEL_GROUP_SIZE", "10"))
    # 单次模型请求超时（秒）；超时就回退到规则基线
    MODEL_TIMEOUT = int(os.environ.get("MODEL_TIMEOUT", "60"))

    # 模型层提示词版本，写进报告（D10：prompt 版本与规则版本都要可追溯）
    PROMPT_VERSION = os.environ.get("PROMPT_VERSION", "deepseek-v1")
