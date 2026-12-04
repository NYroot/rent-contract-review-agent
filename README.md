# 基于大模型的安徽租房合同条款审查智能体 Agent

用户粘贴或上传租房合同（文本 / PDF），系统逐条审查押金、期限与续约、单方权利、责任划分、
违约与赔偿、模糊表述六类条款，输出风险点清单、等级、法条依据与示范措辞，并保存报告供回看。

> AI 辅助风险提示，可能遗漏或误判，不构成法律意见。

## 功能

- **输入**：文本粘贴 / PDF 上传（仅文本型 PDF，扫描件提示改粘贴）
- **审查**：规则召回（41 条规则 + 15 条缺失条款，含反证 counterevidence）+ DeepSeek 模型「确认 + 浮动一级 + 生成建议」
- **异步**：提交后返回处理页，后台线程审查，前端轮询状态接口，完成后自动跳转报告
- **报告**：两档结论、风险分布图（ECharts）、原文高亮、证件/手机号脱敏、法条依据、示范措辞
- **数据**：MySQL 落库（Contract 1:1 Report，Report 1:N 条款块/风险点），删除以「一次审查」为单位

## 快速开始

1. 装依赖：

    pip install -r requirements.txt

2. 建 `.env`（项目根目录，含密钥，已被 .gitignore 忽略）：

    DEEPSEEK_API_KEY=sk-xxxx
    DEEPSEEK_BASE_URL=https://api.deepseek.com
    DEEPSEEK_MODEL=deepseek-chat
    DATABASE_URL=mysql+pymysql://user:pass@127.0.0.1:3306/rent_contract?charset=utf8mb4

3. 建数据库（首次）：

    mysql -u root -p -e "CREATE DATABASE IF NOT EXISTS rent_contract CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"

4. 启动：

    python run.py

浏览器打开 http://127.0.0.1:5000 。表结构启动时自动创建。

不配 DeepSeek 密钥时自动退回纯规则审查，离线也能演示。

## 目录

    app/
      __init__.py        应用工厂：建 app、连库、注册路由
      config.py          配置（.env + 环境变量覆盖）
      models.py          数据表：Contract / Report / ClauseBlock / Finding
      routes.py          路由：上传、异步审查、报告、删除、状态接口
      highlight.py       条款块渲染成带高亮的 HTML（等长脱敏，偏移不错位）
      textmask.py        展示层脱敏：身份证 / 手机号 / 银行卡
      pipeline/
        parse.py         解析：文本 / PDF（PyMuPDF）
        segment.py       切分：按编号或空行切条款块，保留 char span
        rules.py         规则召回：匹配 + 反证（同块内判定）
        llm.py           模型层：DeepSeek 确认 + 浮动一级 + 生成建议
        review.py        编排：串起全流程，产出两档结论
      templates/         Jinja 页面（含 processing 处理页）
      static/style.css   样式
    rules/
      rent-anhui.v1.yaml 规则表 v1.4.0
    scripts/
      validate_rules.py  规则表校验
      rule_smoke.py      规则表离线自检（不启服务器）
      smoke_app.py       端到端冒烟测试
    tests/samples/       演示用样例合同
    DESIGN.md            界面设计约定

## 自检

    python scripts/validate_rules.py rules/rent-anhui.v1.yaml
    python scripts/smoke_app.py

## 规则表

规则结构与示范措辞基线参考 https://github.com/zhbehx/contract-redflag （MIT）；
发现分类、缺失条款强制清单、版本追溯字段参考 https://github.com/oydxxx/tenant-contract-review-cn （MIT）。
地方规则（安徽 / 合肥）为自行整理，未核验项在规则表 gaps 段标注。
