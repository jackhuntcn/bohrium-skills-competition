# 文献筛选与智能排序 — 提交说明（v2.0.0）

作品：`weekly-skill` v2.0.0，一个可被 Agent 加载的文献筛选/相关性判断/去重/
可解释排序 Skill。提交包只含文本文件，不含预制正式答案、账号凭证或 API Key。

## 好任务：解决什么真实问题

科研检索的候选列表通常很长，标题命中关键词并不等于文章相关：研究对象、
人群、研究设计、结局、时间范围或撤稿状态可能不匹配；综述与原始研究混排；
预印本与正式发表版本被当成两篇；同一研究的重复导出被重复计数；真正关键的
证据被埋在几十条近似结果之后。更严重的是筛选过程不可解释，用户看不到某篇
为什么被排除、为什么排在前面，也无法判断换一批候选后顺序是否稳定。

本题要求把“看起来合理的顺序”变成“可复核的筛选与排序”。本作品聚焦：
1. 对给定候选集逐条（按研究聚类）完成相关性判断与分层；
2. 把真正相关的证据放到用户会先看的位置，并给出稳定、可解释的优先级；
3. 让每一条保留/待定/排除决定都能被他人按证据片段和规则复核；
4. 对缺摘要、版本冲突、冲突意见、同名不同研究、撤稿等异常明确处置。

不做底层数据库接入、全文阅读、写作或系统综述纳排全流程，也不声称有限快照
之外的全局召回。

## 好作品：Skill 怎么用、关键流程与输入输出

**输入**：运行时 `/input/case.json`（研究问题、纳入/排除标准、候选文献、
`k`、`output_contract`，可含被引用的 JSON/JSONL/CSV/TSV 检索导出或 PDF）与
`/input/task.md`。**输出**：`/app/output/result.json`（及可读的 `report.md`），
包含 `case_id`、全部候选记录审计、分层标签（同时给出 `decision`/
`relevance_class`/`evidence_role`）、排序、逐条证据、去重/版本合并、冲突、
复核队列、排除理由、不确定性与方法记录，并保留案例 `output_contract` 要求的
原始字段名，另生成同形的 `contract_view`。

**一键调用**（先保证完整可交付）：

```bash
python3 /skills/weekly-skill/scripts/screen.py run \
  --case /input/case.json --input-dir /input \
  --workdir /app/work --out /app/output/result.json \
  --report /app/output/report.md --pdf auto
```

`run` 会完成 prepare → 读取已有 judgments（若有）→ 对缺失聚类做保守的
provisional 兜底 → assemble/排序 → 契约适配 → 自检；自动兜底会明确标记
`auto_generated/provisional`、写入 `auto_filled` 并强制 `status: partial`，
不会冒充人工确认标签。

**手工高质量路径**：

```bash
python3 /skills/weekly-skill/scripts/screen.py prepare \
  --case /input/case.json --input-dir /input --workdir /app/work --pdf auto
# 阅读 judgment_sheet.md / worklist.md，填 judgments.json 或
# judgments_template.csv（每个聚类一行）
python3 /skills/weekly-skill/scripts/screen.py assemble \
  --case /input/case.json --worklist /app/work/worklist.json \
  --judgments /app/work/judgments.json \
  --out /app/output/result.json --report /app/output/report.md
python3 /skills/weekly-skill/scripts/screen.py check \
  --case /input/case.json --input-dir /input --result /app/output/result.json
python3 /skills/weekly-skill/scripts/screen.py finalize \
  --case /input/case.json --input-dir /input --result /app/output/result.json
```

**关键方法**：
- 先做身份与版本归并（DOI、PMID/PMCID、试验/注册号、版本前缀归一化、规范标题、
  作者/年份/摘要佐证；预印本与正式版本保留双 ID 但只计一个研究），再判断相关性；
- 六层标签 + 三维术语（decision/relevance_class/evidence_role），可配置
  `config/taxonomy.json`；
- 强制关键词陷阱检查（对象/人群、设计、结局、时间、版本、撤稿），逐条给出
  命中/违反条件与摘要/全文原文证据；
- 评分 0–100，分项透明，权重可配置 `config/weights.json`（balanced/
  evidence_first/conservative_review）；平局按固定顺序打破，`top_k` 精确 k，
  `top_k_expanded` 单独报告边界并列组；
- 自动冲突检测：同聚类元数据冲突、预印本/正式版差异、标签与关键条件矛盾、
  同名不同研究、撤稿、缺失关键元数据；每个冲突带 `review_question`；
- 证据片段必须能在给定标题/摘要/全文中逐字定位，组装器自动校正近似片段、
  丢弃无法验证的片段并降级为 `partial`；
- 可选 PDF/OCR 接入（`pdftotext` + `pdftoppm`/`tesseract`），保留文件/页码
  locator；抽取失败明确 `pending`；
- 异常处理：空候选集、缺摘要/年份、标准冲突、重复导出、不可读输入、未知
  `output_contract` 字段均有明确状态和降级策略，不补造文献或人工复核。

**适用条件与限制**：适用于已有候选集/检索导出的初筛、排序与复核准备；只使用
输入快照和标题/摘要/全文证据，不访问数据库、不替代人工最终纳排。脚本为
Python 3.8+ 标准库，无第三方依赖、无网络、无模型密钥。

**资源与版本**：`SKILL.md`（入口与工作流）、`README.md`（使用与方法说明）、
`config/`（标签/权重）、`scripts/`（screen/auto_judge/contract_adapter/
conflicts/pdf_ingest/evaluate/skill_config）、`references/`（判定手册、输出
schema、自查清单）、`examples/`（合成接口示例 + 3 个合成基准 + 评估结果）、
`docs/case_study.md`（合成案例复盘）。

## 好效果：可复现的合成对照与平台评测

说明：以下数字来自本作品的**合成基准**（`examples/benchmark/`，全部虚构并
明确标注），不是组织方固定案例或官方成绩；官方对照由平台运行基础 Agent 与
Skill Agent 生成。

`python3 scripts/evaluate.py` 的结果（3 个合成案例，k 分别为 3/3/4）：

| 条件 | P@k | Unique P@k | Recall@k | 关键文献平均排名 |
|---|---|---|---|---|
| 朴素标题关键词基线 | 0.222 | 0.222 | 0.222 | 3.667 |
| Skill（自动兜底） | 0.417 | 0.417 | 1.000 | 1.000 |
| Skill（金标签，仅评排序） | 0.417 | 0.417 | 1.000 | 1.000 |

- 标题基线会把“标题含全部关键词但对象/设计不符”的陷阱排到前面；本 Skill
  通过摘要/全文判据把真正核心研究排到第 1，关键文献平均排名从 3.667 提升到 1。
- 去重消融（去掉 DOI/PMID/版本前缀合并）会保留重复导出：合成案例中 top-k
  出现重复记录、`records_merged=0`；本 Skill 会合并版本并把原始 ID 保留在
  审计中。
- 自动兜底与金标签的排序指标一致，说明排序层稳定；标签准确率、复核队列和
  冲突数量在 `examples/evaluation.md` 中逐案例列出。自动兜底是安全网，正式
  质量仍以 Agent 的真实判断和平台对照为准。
- `selftest` 覆盖：7 条→5 聚类、预印本+重复导出合并、核心 RCT 第一、关键词
  陷阱排除、缺摘要 pending、空集、全平局、契约视图、自动兜底、标签/证据冲突
  降级、版本前缀+PMID 合并、嵌套 output_contract。

## 其他

- 公开 GitHub 作品链接：
  https://github.com/jackhuntcn/bohrium-skills-competition/tree/main/literature-screening-ranking
  （提交目录根路径的 `GITHUB_URL.txt` 第一行亦为该链接，第二行为 `SKILL.md`）。
- 所有文件均为 UTF-8 文本；无二进制文档、无符号链接、无账号凭证或 API Key。
- 运行必需依赖：Python 3.8+ 标准库；PDF 可选依赖预装 `pdftotext`/
  `pdftoppm`/`tesseract`。无网络、无模型密钥。
