"""Flask 应用工厂。

这一层的职责只有三件事：
1. 建 app、读配置
2. 建数据库连接与表
3. 注册路由
业务逻辑不写在这里，放在 app/pipeline/ 下。
"""
import os

from flask import Flask
from flask_sqlalchemy import SQLAlchemy

from .config import Config

db = SQLAlchemy()


def create_app(config_object=Config):
    app = Flask(__name__)
    app.config.from_object(config_object)

    # 让 sqlite:///dev.db 落在 instance/ 下，避免污染项目根目录
    url = app.config["DATABASE_URL"]
    if url.startswith("sqlite:///") and not url.startswith("sqlite:////"):
        os.makedirs(app.instance_path, exist_ok=True)
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(
            app.instance_path, url[len("sqlite:///"):]
        )
    else:
        app.config["SQLALCHEMY_DATABASE_URI"] = url

    db.init_app(app)

    # 表不存在就建（毕设规模够用；正式项目应换成迁移脚本）
    with app.app_context():
        from . import models  # noqa: F401  确保模型已注册
        db.create_all()

    from .textmask import mask_pii
    app.jinja_env.filters["mask_pii"] = mask_pii

    from .routes import bp
    app.register_blueprint(bp)

    return app
