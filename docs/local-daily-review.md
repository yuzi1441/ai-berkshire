# 当前页面每日复盘（无模型 API）

`tools/local_daily_review.py` 仅组装、验证、发布数据；语义判断由当前页面完成。
本路径不会调用旧模型扫描，也不会读取模型密钥。没有有效输入时，不生成
“证据不足”批量占位结果冒充已复盘，更不会修改线上机会结果。

## 输入与生产者边界

VPS 的旧 `vps-generated` 分支目前没有此输入契约。工具存在不等于当天
输入已就绪。`collect_local_review_input.py` 可从明确指定的现有 Dashboard
读取行情与日线、只复用旧情绪中的静态行业映射，并独立采集当天原始新闻。
查询名称采用行情证券名称，避免 BYD 等历史报告别名漏搜。新闻是东方财富
单一发现渠道，不代表穷尽研究；保存响应正文及哈希，不调用旧评分器。
采集文件保持在新运行目录，不自动改生产调度或提交生成分支。
静态行业映射保存在 `data/local-daily-review/industry_mapping.json`，用于保留
被跳过公司的分类和展示标签；仅存分类，不含评分或语义结论。缺项时可用
原行情供应商确定性补取，仍缺失则失败关闭。

```bash
python3 tools/collect_local_review_input.py --repo-root /path/to/repo \
  --output-root /path/to/new-export --dashboard-url http://your-existing-dashboard
```

采集导出以下数据；完整性校验失败时不得继续复盘或发布：

- `quotes.json`：原有行情快照（含 market_snapshots、provider_timestamp）。
- `technical.json`：原有日线结果 `{results:[...]}`，每家 ready/generated、
  publishable=true，截止日为最近有效交易日，不得使用 stale 回退结果。
- `collections.json`：`{companies:{"600000.SH": collection, ...}}`。
- `shared.json`：行业 collection，ticker=`_shared`，每个事件含 industry。
- `industries.json`：ticker 到行业的静态映射。
- `decisions.json` / `state.json`：同次从现有看板读取的决策与状态快照；
  在临时只读证据目录组装事实，不覆盖工作树的正式状态。
- `raw/*.json`：不可用已有评分结果代替的原始采集记录。

collection 包含 ticker、status=`ok`、带时区的 collected_at、events、
raw_path、raw_sha256。raw 文件包含前四个字段，必须逐字哈希匹配；成功
采集但没有事件允许 events=[]，采集失败不能包装成空数组。事件必须包含
id、title、url、published_at、source_grade（A/B/C/D），可包含正文与摘要。
来源等级是可审计采集字段，当前页面仍需逐条核对来源，不凭标题判断权威。
所有公司与行业集合均需当日成功采集，行情则按交易日历接受休市时的上次收盘。

```bash
python3 tools/local_daily_review.py prepare --repo-root /path/to/repo \
  --source-root /path/to/verified-collector-export \
  --input-root /path/to/new-input --cutoff '2026-09-20T13:00:00+08:00'
```

prepare 绑定 canonical path/SHA、当前状态权威哈希与完整 A 股 universe，
使用原有机会事实组装器，不生成判断。仅全部校验成功才输出 ready.json。
主报告与canonical使用原始字节SHA；Checklist绑定全部记录内容，仅排除构建器
会重写的顶层 `generated_at`。记录内的状态、证据、时间戳均不可忽略。
数据日期不得照抄上面的示例。已有输入目录不会被覆盖。

只有用户明确批准时，可重复传入 `--allow-short-history TICKER`。工具必须验证
确实因为有效交易日不足而失败，并核对本次技术采集日期。仅跳过该公司的
复盘，不把它伪造为 ready 或“无机会”；完整93家清单仍需保留，每家行情、
原始采集与canonical均照常验证。输出公开 exclusions / skipped_count。
网络错误、旧行情、SHA不符均不能借此跳过；全部公司被跳过时禁止发布。

生成包经现有数据发布流程写入 vps-generated 的
`data/local-daily-review/input/` 后，技能的 prepare_daily_review.py 可同步，
只 fetch 不 merge。同步验证完整清单和字节哈希，不改报告、持仓或生产 JSON。

## 当前页面复盘

事务目录 `.runtime/local-review/<日期>/`：input、reviews、validated。
每家公司 reviews/<ticker>.json 需 ticker、input_sha256（对应包的文件哈希）、
sentiment 数组、initial。sentiment 每条需 event_id、direction[-1,1]、
impact[1,5]、relevance/confidence[0,1]、event_type、reason。
重要 A/B 事件需 verification={decision:confirm/downgrade/reject, reason}。
downgrade/reject 移出正式评分；C/D 从不计入正式 score_0_100。
有行业事件时 _shared.json 也需 input_sha256 和 sentiment；行业只复核一次。

initial 使用现有机会 assessment schema：opportunity_state、opportunity_summary、
why_now、satisfied_conditions、unmet_conditions、supporting_evidence、
risks_or_counterevidence、evidence_refs、confidence。每个 evidence_ref 使用原有
type + source_id/rule_id/gate/report_path + reason，不得自造证据。
当前/临近机会必须另写 challenge={decision, assessment}，不得升级；当前机会
还需 material_change={event_id, occurred:true, reason} 绑定已复核正式事件。
这些校验不能代替对“已发生正向实质变化”的语义审查。

第一版全量 reevaluate，不宣称实现了增量复用。--force 不绕过任何校验。

## 校验和发布

技能 validate_local_review.py 调用 validate；publish_daily_review.py 调用 apply。
apply 重新检查原包、复核、时效和权威哈希，再逐项核对 validated 结果。
只写两个不可变的 dated component 和最后原子更新的 latest.json 指针。
中途失败不切换指针，同日已发布文件不覆盖。未经批准的partial universe不可发布。

Dashboard 构建器只把经哈希校验的本地结果映射到 site/data 下的研究展示层，
不覆盖 data/investment-dashboard/opportunity_scans.json，更不改变正式决策。
没有 pointer 时保持旧行为；日期或权威变化时，旧复盘标为 stale，退出候选。
损坏指针/组件会阻止构建而不是偷偷回退到另一个“成功”结果。

发布仍需：独立临时副本完整验证、Canonical 229/229、Legacy 0、Parser HIGH 0、
authority changes=0，随后精确提交、正常推送、等待 CI、确认实际 VPS SHA。
工具代码与每日结果分开提交；不能把运行目录或迁移文件提交进去。

## 生产接通边界

采集及 prepare 可本地运行；VPS 自动运行与向生成分支导出仍需单独接通。
不伪造 ready marker，不用旧 sentiment/latest.json 充当新闻采集证明，
不因这个新入口自动停用或改写旧 API 任务。未获得 ready 输入时，复盘和
发布必须停止并报告原因。
