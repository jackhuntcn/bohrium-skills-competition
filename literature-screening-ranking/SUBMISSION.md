# 文献筛选与智能排序 — 提交说明

作品：`weekly-skill` v1.0.0，一个可被 Agent 加载的文献筛选/相关性判断/去重/
可解释排序 Skill。提交包只含文本文件，不含预制正式答案、账号凭证或 API Key。

## 好任务：解决什么真实问题

科研检索的候选列表通常很长，标题命中关键词并不等于文章相关：研究对象、
人群、研究设计、结局或时间范围可能不匹配；综述与原始研究混排；预印本与
正式发表版本被当成两篇；真正关键的证据被埋在几十条近似结果之后。更严重的是
筛选过程不可解释，用户看不到某篇为什么被排除、为什么排在前面，也无法判断
换一批候选后顺序是否稳定。

本题要求把“看起来合理的顺序”变成“可复核的筛选与排序”。本作品聚焦三件事：
1. 对给定候选集逐条（按研究聚类）完成相关性判断与分层；
2. 把真正相关的证据放到用户会先看的位置，并给出稳定、可解释的优先级；
3. 让每一条保留/待定/排除决定都能被他人按证据片段和规则复核。

不做底层数据库接入、全文阅读、写作或系统综述纳排全流程，也不声称有限快照
之外的全局召回。

## 好作品：Skill 怎么用、关键流程与输入输出

**输入**：运行时 `/input/case.json`（研究问题、纳入/排除标准、候选文献、
`k`、`output_contract`，可含被引用的 JSON/JSONL/CSV/TSV 检索导出）与
`/input/task.md`。**输出**：`/app/output/result.json`（及可读的
`report.md`），包含 `case_id`、全部候选记录审计、分层标签、排序、逐条证据、
去重/版本合并、复核队列、排除理由、不确定性与方法记录，并保留案例
`output_contract` 要求的原始字段名。

**调用流程**（详见 `README.md` 与 `SKILL.md`）：

```bash
python3 /skills/weekly-skill/scripts/screen.py prepare \
  --case /input/case.json --input-dir /input --workdir /app/work
# 按 worklist.md / judgments_template.json 逐聚类填写 judgments.json
python3 /skills/weekly-skill/scripts/screen.py assemble \
  --case /input/case.json --worklist /app/work/worklist.json \
  --judgments /app/work/judgments.json \
  --out /app/output/result.json --report /app/output/report.md
python3 /skills/weekly-skill/scripts/screen.py check \
  --case /input/case.json --result /app/output/result.json
```

**关键方法**：
- 先做身份与版本归并（DOI、规范标题、作者/年份/摘要佐证；预印本与正式版本
  保留双 ID 但只计一个研究），再做相关性判断，避免重复计数；
- 六层标签：`core` / `direct` / `partial` / `background` / `pending` /
  `exclude`，每一层有明确判定边界；缺失摘要或元数据不直接排除，而是进入
  复核队列；
- 强制关键词陷阱检查（对象/人群、设计、结局、时间、版本），逐条给出
  命中的纳入/排除条件与摘要原文证据；
- 评分 0–100，分项透明（相关性层级、关键条件、证据强度、设计匹配、时间窗、
  元数据完整度）；平局按固定顺序打破并记录 `tie_group`，k 边界并列整体保留；
- 证据片段必须能在给定标题/摘要中逐字定位，组装器会自动校正近似片段、丢弃
  无法验证的片段并降级为 `partial`；
- 异常处理：空候选集、缺摘要/年份、标准冲突、重复导出、不可读输入、未知
  `output_contract` 字段均有明确状态和降级策略，不补造文献或人工复核。

**适用条件与限制**：适用于已有候选集/检索导出的初筛、排序与复核准备；只使用
输入快照和标题/摘要证据，不解析 PDF 全文、不访问数据库、不替代人工最终纳排。
脚本为 Python 3.8+ 标准库，无第三方依赖、无网络、无模型密钥。

**资源与版本**：`SKILL.md`（入口与工作流）、`README.md`（使用与方法说明）、
`scripts/screen.py` v1.0.0（prepare/assemble/check/selftest）、
`references/`（判定手册、输出 schema、自查清单）、`examples/`（明确标注的
合成接口示例，非正式答案）。

## 好效果：对比与可核验证据

- **可复现自测**：`python3 scripts/screen.py selftest` 通过。合成示例中
  7 条记录归并为 5 个研究聚类（预印本 + 正式版 + 重复导出合并），核心 RCT
  排第 1，标题关键词陷阱（小鼠模型）被排除，缺摘要记录进入待定复核，空候选集
  返回 `empty`，全平局场景仍输出唯一顺序并在 k 边界扩展并列组。`check`
  对覆盖率、排序、证据验证和 `output_contract` 字段给出 `PASS`。
- **相对基础 Agent 的设计增益**：基础流程容易按标题词面排序；本 Skill 强制
  先归并版本、再按对象/人群/设计/结局/时间逐条核对，并用固定权重和平局规则
  生成可重复顺序。质量上减少“标题命中但对象/设计不符”的误保留和重复计数；
  效率上把人工初筛压缩为“主排序 + 带明确问题的复核队列”，并保留全部原始
  记录审计；可验证性上每条决定都有条件 ID、原文证据和来源定位。
- **公平对照声明**：正式的基础 Agent / Skill Agent 对照、白板和评分由平台
  固定案例与外部 Harbor 验证器生成；本提交不伪造基准分数，也不把合成示例
  当作官方案例结果。上述自测只证明接口、覆盖、去重、排序和异常处理可运行，
  正式效果以平台运行记录为准。

## 其他

- 公开 GitHub 作品链接：
  https://github.com/jackhuntcn/bohrium-skills-competition/tree/main/literature-screening-ranking
  （提交目录根路径的 `GITHUB_URL.txt` 第一行亦为该链接，第二行为 `SKILL.md`）。
- 所有文件均为 UTF-8 文本；无二进制文档、无符号链接、无账号凭证或 API Key。
