# 多数据库联合检索 — 提交说明（v1.0.0）

作品：`weekly-skill` v1.0.0，一个可被 Agent 调用的多源联合检索 Skill。提交包
只含 UTF-8 文本，不含预制正式答案、账号凭证或 API Key。

## 好任务：这道题解决什么真实问题

同一科研问题要查多个数据库。不同库的字段、标识、格式和覆盖不一致：同篇论文
在 Crossref、EuropePMC、publisher、本地导入中可能出现多次，作者/期刊写法不同，
年份语义不同；直接拼接会重复计数、字段缺失、来源不可追溯。基础 Agent 常把同一条
查询机械复制到每个库，再拼接响应，既说不清有多少篇不同的论文，也说不清哪条记录
来自哪个库、哪个字段被哪一库覆盖。

本作品不绕过服务限制、不搜外部数据库、不声称全局召回；它把给定多源响应变成
一份可复核的联合记录集：**身份可合并、字段有来源、冲突不隐藏、缺口明确报告**。

## 好作品：怎么用，关键流程、输入输出

### 一键运行

```bash
python3 /skills/weekly-skill/scripts/multi_search.py run \
  --case /input/case.json --input-dir /input \
  --workdir /app/work --out /app/output/result.json \
  --report /app/output/report.md --pdf auto
```

### 流程

1. **来源与查询编排**：识别 Crossref、EuropePMC、PubMed、publisher、本地导入；
   记录每个来源的 query/语法适配、状态、计数和原始文件。没有响应就明确标为 gap，
   不冒充已检索。
2. **字段归一**：DOI、PMID、PMCID、trial ID、作者、期刊、年份/日期、类型、关键词、
   references；区分 missing / unknown / not applicable。支持嵌套 JSON、JSONL、
   CSV/TSV、RIS、BibTeX 和可选 PDF。
3. **身份解析**：强 ID 精确匹配 + 标题/作者/年份/摘要模糊匹配；Union-Find 聚类；
   预印本/正式版、重复导出、同一研究多篇报道、冲突副本分别处理。
4. **冲突保留合并**：按字段来源优先级选 canonical；同时保留 `all_values`、
   `conflicting_fields`、`variants`、`duplicate_type`、`review_question`。
5. **覆盖与引用图**：每源贡献、单源独有、字段完整度、identifier coverage；
   supplied references 只做一次显式迭代，不声称实时扩展。
6. **可选筛选**：若案例给了纳入/排除标准，用 hard eligibility、per-criterion
   evidence、确定性排序；无标准时只做联合，不编造相关性。
7. **契约与审计**：`output_contract` 递归适配、`contract_view`、
   `field_provenance`、`queries`、`gaps`、`conflicts`、`change_records`、
   `uncertainties`、`warnings`。

### 输出

`/app/output/result.json`：
- `works`：合并后的唯一工作（含 canonical 字段、provenance、variants、refs）
- `source_records`：每条原始行恰好一次
- `queries` / `query_trace` / `coverage` / `reference_graph` / `iterations`
- `gaps` / `conflicts` / `duplicate_clusters` / `change_records`
- `case_id`、`status`、`method` 与全部 `output_contract` 字段

## 好效果：本地合成对照

以下均为**合成基准**（`examples/benchmark/`，全部虚构），不是官方成绩：

| 条件 | Pairwise F1 | B-cubed F1 | Provenance | DOI complete | Abstract complete |
|---|---|---|---|---|---|
| Naive concatenation | 0.000 | 0.874 | 0.000 | 0.888 | 0.888 |
| Skill（auto） | 1.000 | 1.000 | 1.000 | 0.897 | 0.855 |
| Skill（gold labels） | 1.000 | 1.000 | 1.000 | 0.897 | 0.855 |

- 输入顺序稳定性：3 个合成案例分区一致（`partition_equal=true`，Jaccard 1.0）。
- 无去重消融会保留重复导出：`records_merged=0`；本 Skill 合并重复/版本并保留
  全部原始 ID。
- `selftest` PASS：Crossref/EuropePMC 嵌套响应发现、重复合并、字段溯源、
  reference graph、coverage/gaps。
- 官方真实效果以平台固定案例与基础 Agent 对照为准；本作品不虚报本地分数为
  官方成绩，不声称实时覆盖或全局召回。

## 交付与公开链接

- GitHub：
  https://github.com/jackhuntcn/bohrium-skills-competition/tree/main/multi-database-joint-search
- `GITHUB_URL.txt` 与官方真实效果：本轮为待官方评测版本（**不**声称分数达到阈值）。
- 所有文件均为 UTF-8 文本；超过 2MB 的文本文件不存在；无二进制、无 symlink、
  无凭证。
