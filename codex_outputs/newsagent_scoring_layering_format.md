# NewsAgent 评分、分层与 Report 输出格式说明

## 1. 当前日报分层结果

当前日报日期：2026-07-07

- 浅层｜新闻：5 条
- 中层｜行业 know-how / 优秀论文：3 条
- 深层｜值得实践的工程 / 奠基性论文 / 书籍：2 条

## 2. 总评分规则

每条候选新闻先计算 6 个正向分和 1 个风险扣分，最后得到 `final_score`。

总分公式：

```text
final_score =
  importance_score   * 0.30
+ source_score       * 0.20
+ freshness_score    * 0.15
+ relevance_score    * 0.15
+ actionability_score* 0.10
+ novelty_score      * 0.10
- risk_penalty
```

分值限制在 0–100 之间。

### 2.1 importance_score

衡量事件重要性。

主要依据：

- 事件类型基础分，例如模型发布、产品发布、政策、硬件、研究等。
- 多来源报道会加分。
- 高影响类型且置信度高会加分。
- 同一事件成员数较多会加分。
- 战略关注方向会加分：AI 算力芯片、生物医药/科研自动化。

### 2.2 source_score

衡量来源质量。

主要依据：

- 官方源优先，例如 OpenAI、Google DeepMind、NVIDIA、Hugging Face 等。
- 权威媒体次之。
- 中文媒体和社区源权重较低。
- 多平台交叉来源会加分。

### 2.3 freshness_score

衡量时效性。

规则：

- 24 小时内：100
- 72 小时内：82
- 7 天内：62
- 30 天内：34
- 更旧：12
- 缺发布时间：20

### 2.4 relevance_score

衡量与 AI 主题的相关度。

主要依据：

- 标题、摘要、事件类型、实体中是否出现 AI 相关关键词。
- 命中战略关注方向会提高相关性。

### 2.5 actionability_score

衡量是否值得团队后续行动。

加分项包括：

- API、SDK、GitHub、开源、benchmark、dataset、release、deploy 等关键词。
- 类型属于开源、工具、框架、模型发布、政策、硬件、基础设施等。
- 有可点击来源链接。

### 2.6 novelty_score

衡量新颖度。

加分项包括：

- first、new、launch、release、introduce、open source 等关键词。
- 类型属于模型发布、产品发布、开源、研究、评测。

扣分项：

- follow-up、recap、summary、rumor 等“二次整理/传闻/汇总”信号。

### 2.7 risk_penalty

风险扣分。

主要扣分场景：

- 单一来源且非官方。
- 只有社区源。
- 置信度低。
- 缺少发布时间。
- 事件标题与来源标题明显不匹配。

## 3. 三层分层规则

系统先用 `content_layer` 判断内容类型，再按栏目分排序筛选。

### 3.1 浅层｜新闻

目标：解决“今天发生了什么”。

入选要求：

- 内容层为 `news`。
- 优先选 `verified` 且总分较高的内容。
- 数量目标：每天 5–8 条。
- 当前配置：至少 5 条，最多 8 条。

排序公式：

```text
shallow_score =
  importance_score * 0.36
+ source_score     * 0.24
+ freshness_score  * 0.22
+ relevance_score  * 0.10
+ novelty_score    * 0.08
- risk_penalty     * 0.60
+ strategic_bonus
```

多样性限制：

- 同一事件类型有限制。
- 同一主体最多出现 2 次。
- 同一平台最多出现 3 次。

### 3.2 中层｜行业 know-how / 优秀论文

目标：解决“哪些内容值得学习和借鉴”。

入选要求：

- 内容层为 `insight`。
- 包含研究、评测、benchmark、method、paper 等信号。
- 总分不低于 60。
- 风险扣分不高于 18。
- 当前配置：每天 1–3 条。

排序公式：

```text
middle_score =
  novelty_score    * 0.30
+ relevance_score  * 0.24
+ source_score     * 0.18
+ importance_score * 0.16
+ freshness_score  * 0.12
- risk_penalty     * 0.45
+ strategic_bonus  * 0.80
```

### 3.3 深层｜值得实践的工程 / 奠基性论文 / 书籍

目标：解决“什么值得长期沉淀和反复实践”。

入选要求：

- 类型或内容中包含 open source、tooling、framework、library、paper、benchmark、research 等资产信号。
- 有可用链接或明确资源属性。
- actionability_score 较高，或 novelty_score 较高。
- 总分不低于 60。
- 当前配置：最多 4 条；若没有足够高质量内容，不强行推送。

排序公式：

```text
deep_score =
  actionability_score * 0.34
+ novelty_score       * 0.24
+ source_score        * 0.18
+ relevance_score     * 0.14
+ importance_score    * 0.10
- risk_penalty        * 0.35
+ strategic_bonus     * 0.65
```

## 4. 当前入选条目与分数

| 层级 | 标题 | 总分 | 栏目分 |
|---|---|---:|---:|
| 浅层 | OpenAI and Broadcom unveil LLM-optimized inference chip | 71.0 | 72.68 |
| 浅层 | From Materials Simulation to Experimental Astronomy, New NVIDIA AI Software Unlocks Scientific Discoveries | 66.8 | 67.64 |
| 浅层 | A near-autonomous AI chemist improves a challenging reaction in medicinal chemistry | 65.6 | 66.72 |
| 浅层 | Samsung Electronics brings ChatGPT and Codex to employees | 65.2 | 66.36 |
| 浅层 | Introducing computer use in Gemini 3.5 Flash | 65.2 | 66.36 |
| 中层 | NAIRR Science Program Reshapes Scientific Research, Powered by NVIDIA AI Infrastructure | 65.2 | 73.42 |
| 中层 | Is it agentic enough? Benchmarking open models on your own tooling | 62.0 | 65.64 |
| 中层 | Investing in multi-agent AI safety research | 60.2 | 65.64 |
| 深层 | Patch the Planet: a Daybreak initiative to support open source maintainers | 63.6 | 73.54 |
| 深层 | The Open Source Community is backing OpenEnv for Agentic RL | 63.6 | 73.54 |

## 5. Report 输出格式

用户版 `daily_report.md` 当前格式如下：

```text
AI 情报早报 | YYYY-MM-DD

一、浅层｜新闻

1. 新闻标题
简报：...
发布时间：YYYY-MM-DD HH:mm（北京时间）
作者/机构：...（研究/评测类优先显示；没有个人作者时回退机构）
来源：[source](url), [source](url)
为什么重要：...
后续关注：...

二、中层｜行业 know-how / 优秀论文

1. ...

三、深层｜值得实践的工程 / 奠基性论文 / 书籍

1. ...

说明：本报告面向群内阅读；评分、栏目分和标签等调试信息已单独写入 daily_report_debug.md 和 report_candidates.json。
```

说明：

- 用户版不显示 `已核验`、`状态`、`证据强度`、`系统已读取` 等内部字段。
- 调试信息只写入 `daily_report_debug.md` 和 `report_candidates.json`。
- 飞书卡片沿用同样三层结构，不再有“头条”“版面 A/B/C”“今日要闻”等包装。

## 6. 原始文件确认

没有修改原始输入快照：

```text
output/combined_news_from_snapshots.json
修改时间：Jul 3 23:44:27 2026
大小：197752 bytes
```

本次改动主要发生在：

- 代码逻辑：评分后分层、作者提取、缓存关闭、推送历史、归档流程、飞书展示格式。
- 生成输出：`data/output/`。
- 每日归档：`data/archive/2026-07-07/`。

当前归档目录：

```text
data/archive/2026-07-07/
```

其中包含完整日报、飞书卡片 JSON、证据文件、候选文件、推送历史、新闻图片和归档清单。
