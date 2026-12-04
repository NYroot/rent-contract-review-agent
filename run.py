"""开发入口：python run.py

默认用 SQLite（instance/dev.db）方便零配置跑起来；
要切 MySQL，设环境变量 DATABASE_URL 即可（见 README）。
"""
from app import create_app

app = create_app()

if __name__ == "__main__":
    # debug=True 时改代码会自动重载，适合边写边看
    app.run(host="127.0.0.1", port=5000, debug=True)
