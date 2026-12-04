# 参考资料（设计依据）

这个目录放的是**规则表的设计来源**，不是运行时数据。

| 文件 | 作用 |
|---|---|
| clause-lexicon.md | 条款词典：原文写法 → 风险点 → 建议措辞 |
| missing-clauses.md | 缺失条款清单：该写而没写的 12 项 |
| example-report.md | 参考2 的完整报告样例，用作报告页信息密度参照 |

来源均为 [contract-redflag](https://github.com/zhbehx/contract-redflag)（MIT）。
另有 [tenant-contract-review-cn](https://github.com/oydxxx/tenant-contract-review-cn)（MIT）
提供了五类风险发现分类、四档结论与法源版本追溯字段的设计思路。

## 为什么不把这些文件喂给模型

同一件事写成两份（YAML 一份、markdown 一份），改一处忘一处，模型就会按旧版给出与规则表基线矛盾的等级。
规则表 `rules/rent-anhui.v1.yaml` 是单一真相源，本目录仅作留档与论文引用。
