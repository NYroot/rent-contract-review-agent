# 基于大模型的安徽租房合同条款审查智能体 Agent

用户粘贴或上传租房合同（文本 / PDF），系统逐条审查押金、期限与续约、单方权利、责任划分、
违约与赔偿、模糊表述六类条款，输出风险点清单、等级、法条依据与示范措辞，并保存报告供回看。

> AI 辅助风险提示，可能遗漏或误判，不构成法律意见。

## 快速开始

    pip install -r requirements.txt
    python run.py

浏览器打开 http://127.0.0.1:5000 。默认用 SQLite（instance/dev.db），零配置。

## 模型层（DeepSeek）

在项目根目录建 `.env`（已加入 .gitignore，含密钥勿提交），写入：

    DEEPSEEK_API_KEY=sk-xxxx
    DEEPSEEK_BASE_URL=https://api.deepseek.com
    DEEPSEEK_MODEL=deepseek-chat

或直接设环境变量（优先级高于 .env）。不配密钥时自动退回纯规则审查，离线也能演示。

## 换成 MySQL

    set DATABASE_URL=mysql+pymysql://user:pass@127.0.0.1:3306/rent?charset=utf8mb4
    pip install pymysql
    python run.py

表结构会自动创建。

## 目录

    app/
      __init__.py        应用工厂：建 app、连库、注册路由
      config.py          配置（全部可用环境变量覆盖）
      models.py          数据表：Contract / Report / ClauseBlock / Finding
      routes.py          路由：上传、审查、报告、删除、状态接口
      highlight.py       条款块渲染成带高亮的 HTML（等长脱敏，偏移不错位）
      textmask.py        展示层脱敏：身份证 / 手机号 / 银行卡
      pipeline/
        parse.py         解析：文本 / PDF（PyMuPDF）
        segment.py       切分：按编号或空行切条款块，保留 char span
        rules.py         规则召回：匹配 + 反证（同块内判定）
        llm.py           模型层：DeepSeek 确认 + 浮动一级 + 生成建议
        review.py        编排：串起全流程，产出两档结论
      templates/         Jinja 页面
      static/style.css   样式
    rules/
      rent-anhui.v1.yaml 规则表 v1.0.0
    scripts/
      validate_rules.py  规则表校验
      rule_smoke.py      规则表离线自检（不启服务器）
      smoke_app.py       端到端冒烟测试
    tests/samples/       演示用样例合同

## 自检

    python scripts/validate_rules.py rules/rent-anhui.v1.yaml
    python scripts/smoke_app.py

## 当前进度

已完成：上传（文本 / PDF）→ 解析 → 切分 → 规则召回 → 分级 → 模型确认/浮动/建议 → 落库 → 报告页（含高亮与分布图）→ 删除。

模型层（DeepSeek）已接入（同步）：规则命中由规则层给出基线等级，模型层做「确认 + 浮动一级 + 生成建议」，
每 10 块一组调用；无密钥或调用失败自动回退纯规则。异步轮询接口已预留（尚未启用，见 D18）。

## 规则表来源

规则结构与示范措辞基线参考 https://github.com/zhbehx/contract-redflag （MIT）；
发现分类、缺失条款强制清单、版本追溯字段参考 https://github.com/oydxxx/tenant-contract-review-cn （MIT）。
地方规则部分为自行整理，覆盖缺口已在规则表 gaps 段标注。
