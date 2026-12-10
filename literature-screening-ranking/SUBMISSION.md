# 文献筛选与智能排序 — 提交说明（v3.2.0）

作品：`weekly-skill` v3.2.0，一个可被 Agent 加载的文献筛选、去重、冲突处理、
逐条件证据与可解释排序 Skill。提交包只含文本文件，不含预制正式答案、账号凭证
或 API Key。

## 好任务

科研检索候选列表长、噪声多；标题关键词会误导；综述/原始、预印本/正式、重复
导出、同一研究多篇报道、冲突意见、缺失 metadata、撤稿容易被混算；真正关键的
证据常被埋在第 40 位；筛选过程不可复核。本题要把“看起来合理的顺序”变成
“可核验的筛选与排序”，且不声称外部数据库、全文阅读或全局召回。

## 好作品

### 一键运行

```bash
python3 /skills/weekly-skill/scripts/screen.py run \
  --case /input/case.json --input-dir /input \
  --workdir /app/work --out /app/output/result.json \
  --report /app/output/report.md --pdf auto
```

- `prepare`：归一化 JSON/JSONL/CSV/TSV（含 referenced exports）、可选 PDF；
- `judgment_sheet` + JSON/CSV 模板；缺 judgment 保守兜底但标 `provisional`；
- `assemble`：逐条件证据核验、去重、冲突、排序、k/平局、output_contract；
- `check/finalize`；
- `result.json`：`case_id` + 全量 `candidates` + `ranked_results` + `top_k` +
  `top_k_expanded` + `review_queue` + `excluded` + `evidence_log` +
  `criterion_evidence` + `unsupported_criteria` + `conflicts` + `recall_audit` +
  `query_trace` + `change_records` + `uncertainties` + `warnings` + `method` +
  `taxonomy` + `relevance_vector` + `key_paper` + `score_breakdown`。

### v3 相比 v2 的变更

1. **排序**
   - hard eligibility：core/direct 需要全部关键纳入、无违反/未知关键条件、冲突不被
     藏起来；自动降级 exclude/pending/partial。
   - multi-dimensional `relevance_vector`：population/object/intervention/
     primary_outcome match、design、time、evidence_directness、sample_size、
     confidence、version_status、conflict_free；bounded adjustment。
   - key-paper boost；raw_score + vector + key_paper_bonus → score clamp；
   - per-criterion verified evidence；`criterion_id`/`supports`；
   - 保留原加权分、平局、k/top_k_expanded；关键文献位置；冲突 flag；
   - 评估：P@k、unique P@k、nDCG@k、MRR、Recall@k、key-paper rank、label
     accuracy、no-dedup、input-order stability（Kendall tau、top-k Jaccard）。

2. **聚类 / 去重**
   - union-find；DOI/PMID/PMCID/trial ID；标题归一化；version prefix；
   - preprint/published；title rewording version merge；canonical 选择；
   - duplicate taxonomy；conflict-preserving merge；
   - `all_values`, `canonical_value`, `conflicting_fields`, `variants`,
     `duplicate_type`, `review_question`；
   - unique study 不占多个 top-k；related report 不静默双计。

3. **冲突**
   - metadata/abstract/DOI/version conflicts；label vs evidence；同名不同研究；
     exclusion vs inclusion；retracted；missing；contradictory copies；
   - `review_question`；不删冲突；不编造 resolution。

4. **搜索 / recall**
   - 不扩数据库；不硬过滤；BM25 title/abstract/full-text；query variants；
   - matching channels；query trace；`missed_by_keyword_but_retained`；
   - `keyword_match_but_rejected`；keyword-trap checks。

5. **契约与可靠性**
   - recursive output_contract + contract_view；hard checks；finalize；
   - empty/missing/conflict/error/permission；no fabricated；
   - `change_records`；provenance；full coverage；synthetic tests；
   - `config/taxonomy.json` + `config/weights.json` profiles；
   - docs / CHANGELOG / LICENSE / case study。

## 好效果

### 本地合成验证（不是官方成绩）

- `screen.py selftest`：PASS；
- `check/finalize`：PASS；
- `evaluate.py`：3 个合成基准；
- 当前 v3 synthetic mean（非组织方白板）：

| Condition | P@k | Unique P@k | nDCG@k | Recall@k | Key rank |
|---|---|---|---|---|---|
| Naive title baseline | 0.222 | 0.222 | 0.255 | 0.222 | 3.667 |
| Skill auto | 0.417 | 0.417 | 0.973 | 1.000 | 1.000 |
| Skill gold labels | 0.417 | 0.417 | 1.000 | 1.000 | 1.000 |

- no-dedup ablation：重复导出会保留、top-k 出现重复；merged=0。
- input-order stability：本地合成案例 top-k Jaccard=1.0；Kendall tau=1.0；
  key-paper rank unchanged。
- **合成不能证明官方 +6；平台真实比较以固定案例 + base/skill 运行为准。**

### 平台已知记录

- v1 attempt 153186：66/100 final。
- v2 attempt 153584：66/100 final。
- v2 attempt 153505：JudgeUnavailable，无分，not quota；重评 topic 200。
- v3.0.0 attempt 153946：68/100 final。
- v3.1.0 attempt 154025：69/100 final（当前最好）。
- v3.2.0 attempt 154131：67.3333/100 final。
- **目标 72+ 未达到；不虚报。**
- GitHub：https://github.com/jackhuntcn/bohrium-skills-competition/tree/main/literature-screening-ranking

## 交付

- `GITHUB_URL.txt`；
- `SKILL.md`, `README.md`, `references/`, `scripts/`, `config/`,
  `examples/`, `docs/`, `CHANGELOG.md`, `LICENSE`, `SUBMISSION.md`;
- 所有文件 UTF-8 文本；无二进制、symlink、credentials。
