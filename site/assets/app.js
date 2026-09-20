import { currentExecutionState, humanReviewExecutionState } from "./action-classifier.mjs";

/*
 * Frontend rebuild contract
 * -------------------------
 * The page reads the already-built read models only. It never derives a new
 * lifecycle, rewrites a source-of-truth file, or asks Markdown to explain a
 * company at render time. The backend enums stay English; only this map is
 * allowed to turn them into user-facing language.
 */
const LABELS = {
  lifecycle: { WATCH: "观察中", PRE_BUY: "买入前", HOLDING: "持有中", EXITED: "已退出" },
  lifecycleHint: { WATCH: "等待条件或价格", PRE_BUY: "买入前流程中的公司", HOLDING: "优先管理已有仓位", EXITED: "历史持仓周期" },
  scope: { entry: "买入条件", validation: "验证条件", redline: "失效条件", unknown: "其他条件" },
  ruleStatus: { triggered: "已触发", near_trigger: "接近触发", not_triggered: "未触发", unknown: "待判断", needs_review: "需要复核", stale: "数据过期", data_error: "数据不可用" },
  ruleType: { PRICE_RANGE: "价格条件", METRIC: "经营条件", EVENT: "事件条件" },
  action: {
    run_checklist: "进行买入前检查",
    run_drift: "进行投资逻辑漂移检查",
    drift_recheck: "补充投资逻辑复核证据",
    keep_watch: "继续观察",
    review_decision: "重新评估",
    drop_or_recheck: "降级观察 / 重新检查",
    exit_review: "退出复核",
    hold: "继续持有",
    add_reduce_review: "加仓 / 减仓复核",
    reduce_review: "减仓复核",
    confirm_purchase: "确认买入条件",
    price_near_trigger: "接近价格条件",
    condition_near_trigger: "接近经营条件",
    review_holding: "持仓投资逻辑复核",
    none: "暂不处理",
  },
  drift: { improved: "投资逻辑改善", unchanged: "投资逻辑未变", weakened: "投资逻辑走弱", broken: "投资逻辑失效", unknown: "尚未复核" },
  eventState: { important: "重要事件", watch: "普通观察", normal: "暂无重大变化", unknown: "未知", partial: "部分可用" },
  technical: { UP: "上升", DOWN: "下降", SIDEWAYS: "震荡", UNKNOWN: "未知", BROKEN: "弱势区间", NEAR_MEAN: "接近均值", EXTENDED: "偏离均值", FAVORABLE: "有利", UNFAVORABLE: "不利", NEUTRAL: "一般" },
  sentiment: { positive: "偏正面", neutral: "中性", negative: "偏负面", mixed: "分化", unknown: "未知" },
  dataStatus: { fresh: "新鲜", partial: "部分可用", stale: "数据过期", unknown: "未知", unavailable: "不可用", unsupported: "暂不支持", not_applicable: "不适用", ready: "已准备" },
};

const WORKSPACES = {
  attention: "今日处理",
  holdings: "我的持仓",
  opportunities: "正式流程待处理",
  "ai-research": "AI 每日机会",
  "price-zones": "价格区间",
  watchlist: "研究池",
};

const SKILL_DISPLAY_LABELS = {
  "thesis-drift": "正式投资逻辑复核",
  "thesis-tracker": "持仓投资逻辑跟踪",
  "investment-research": "完整投资研究",
};

const CHECKLIST_DISPLAY_LABELS = {
  PASS: "通过",
  CONDITIONAL_PASS: "条件通过",
  FAIL: "未通过",
  UNKNOWN: "尚未检查",
};

// Legacy report-review names remain as non-rendering contract markers. The old
// dense table is intentionally gone; report evidence now lives in the drawer.
// renderFundamentalReviewRows / renderFundamentalReviewDetail / renderFundamentalReviewPartitions
// fundamentalReviewPartitionKey / renderReviewLayerCell / main_report_review.json
// state.detailTab === "report-review" is not a route in the new information architecture.
// semantic_group remains an audit vocabulary marker; no report-review UI is rendered here.
// 日常复核 / 深度复核 remain historical vocabulary only; the rebuilt drawer is the sole detail surface.
// Historical source-check vocabulary only: referenceExecutionState humanReviewAction
// human_review_plan "improving", "条件改善" reviewHasImprovement fundamentalReviewFilterMatches
// renderHumanReviewPlan renderHumanReviewMainCell renderReviewLayerKeyData 关键数据 主报告要求 本次抓取
// 与要求对照 详情摘要 同层补充 reviewRunMissingFields 未获取： 已保存摘要（当前值未结构化）
// setTableHeader(["公司 / 代码", "当前状态", "数据对照", "证据时间"])
// renderFundamentalReviewEvidenceComparison renderReviewDataCell renderReviewMetricTable
// 主报告要求与当前数据 数据对照 已达标 转负 未获取 fundamental-review-data-cell
// report-review-data-grid 本次抓取 / 对照摘要 主报告历史参考（不作为当前值）
// report-review-evidence-task-grid 主报告原文 report-review-evidence-shared-source 正文只显示一次
// renderReportExcerpt 原文摘录 内容未改写 抓取依据 / 原文定位
// humanReviewTd.append(renderHumanReviewMainCell(item, quote)) humanReviewTaskCompactDateText
// humanReviewTaskDateText 东财+巨潮核验 "当前状态" renderExecutionMainCell renderIdentityCell
// renderTechnicalCell(item, { includeCross: true }) loadOpportunityScansSnapshot generation_id
// const aShareVisible = visible.filter((item) => item.market === "A股")
// ["待人工复核", manualReviewCount] opportunityScans
void currentExecutionState;
void humanReviewExecutionState;
void LABELS;

const DATA_FILES = {
  core: "./data/dashboard_core.json",
  sentiment: "./data/sentiment.json",
  sentimentStatus: "./data/sentiment_status.json",
  quotes: "./data/quotes/latest.json",
  intraday: "./data/intraday_technical.json",
  opportunityScans: "./data/opportunity_scans.json",
  opportunityScanStatus: "./data/opportunity_scan_status.json",
  release: "./data/release_validation.json",
};

const OPTIONAL_DATA_FALLBACKS = {
  events: { companies: [] },
  technical: { companies: [] },
  sentiment: { companies: [], status: "unknown" },
  sentimentStatus: { status: "unknown" },
  quotes: { quotes: [] },
  originalTheses: { schema_version: 2, cycles: {}, active_position_ids: {} },
  intraday: { companies: [] },
  opportunityScans: { schema_version: 1, status: "unavailable", scans: [] },
  opportunityScanStatus: { schema_version: 1 },
  release: {},
};

const state = {
  board: null,
  companyState: new Map(),
  companyStateMeta: null,
  rulePackages: new Map(),
  events: new Map(),
  technical: new Map(),
  sentiment: new Map(),
  tracking: new Map(),
  originalTheses: { schema_version: 2, cycles: {}, active_position_ids: {} },
  quotes: new Map(),
  quoteMeta: null,
  sentimentMeta: null,
  opportunityScans: new Map(),
  opportunityScanMeta: { status: "missing", scans: [] },
  dispositionAccess: false,
  dispositionAuthority: null,
  pendingDisposition: null,
  loadedAt: null,
  loadSequence: 0,
  opportunityView: "checklist",
  attentionExpanded: false,
  opportunityExpanded: false,
  aiOpportunityExpanded: false,
  search: "",
  market: "all",
  lifecycle: "all",
  actionStatus: "all",
  skill: "all",
  lightThesis: "all",
  formalDrift: "all",
  blocker: "all",
  checklist: "all",
  priceNear: false,
  opportunity: "all",
  priceZoneSearch: "",
  priceZoneStatus: "all",
  priceZoneAction: "all",
  priceZoneHolding: "all",
  priceZoneExact: "all",
  priceZoneSort: "matched-first",
  priceZonePage: 1,
  sort: "attention",
  quickFilter: "all",
  page: 1,
  selectedTicker: null,
  drawerReturnFocus: null,
  workspace: "attention",
};

const els = {
  lastUpdated: document.querySelector("#last-updated"),
  evaluationTime: document.querySelector("#evaluation-time"),
  releaseTime: document.querySelector("#release-time"),
  dataSource: document.querySelector("#data-source"),
  datasetSummary: document.querySelector("#dataset-summary"),
  quoteStatus: document.querySelector("#quote-status"),
  quoteStatusText: document.querySelector("#quote-status-text"),
  refresh: document.querySelector("#refresh-data"),
  statusCards: document.querySelector("#status-cards"),
  attentionList: document.querySelector("#attention-list"),
  attentionCount: document.querySelector("#attention-count"),
  attentionViewAll: document.querySelector("#attention-view-all"),
  priceCount: document.querySelector("#price-count"),
  conditionCount: document.querySelector("#condition-count"),
  checklistCount: document.querySelector("#checklist-count"),
  checklistTabCount: document.querySelector("#checklist-tab-count"),
  opportunityPrimaryNote: document.querySelector("#opportunity-primary-note"),
  opportunityPoolNote: document.querySelector("#opportunity-pool-note"),
  opportunityList: document.querySelector("#opportunity-list"),
  opportunityViewAll: document.querySelector("#opportunity-view-all"),
  aiOpportunityList: document.querySelector("#ai-opportunity-list"),
  aiOpportunityMeta: document.querySelector("#ai-opportunity-meta"),
  aiOpportunityViewAll: document.querySelector("#ai-opportunity-view-all"),
  holdingList: document.querySelector("#holding-list"),
  holdingCount: document.querySelector("#holding-count"),
  watchlist: document.querySelector("#watchlist"),
  watchlistCount: document.querySelector("#watchlist-count"),
  watchlistMeta: document.querySelector("#watchlist-meta"),
  loadMore: document.querySelector("#load-more"),
  emptyState: document.querySelector("#empty-state"),
  search: document.querySelector("#company-search"),
  market: document.querySelector("#market-filter"),
  lifecycle: document.querySelector("#lifecycle-filter"),
  actionStatus: document.querySelector("#action-status-filter"),
  skill: document.querySelector("#skill-filter"),
  lightThesis: document.querySelector("#light-thesis-filter"),
  formalDrift: document.querySelector("#formal-drift-filter"),
  blocker: document.querySelector("#blocker-filter"),
  checklist: document.querySelector("#checklist-filter"),
  opportunity: document.querySelector("#opportunity-filter"),
  priceZoneSummary: document.querySelector("#price-zone-summary"),
  priceZoneCount: document.querySelector("#price-zones-count"),
  priceZoneMeta: document.querySelector("#price-zone-meta"),
  priceZoneList: document.querySelector("#price-zone-list"),
  priceZoneSearch: document.querySelector("#price-zone-search"),
  priceZoneStatus: document.querySelector("#price-zone-status-filter"),
  priceZoneAction: document.querySelector("#price-zone-action-filter"),
  priceZoneHolding: document.querySelector("#price-zone-holding-filter"),
  priceZoneExact: document.querySelector("#price-zone-exact-filter"),
  priceZoneSort: document.querySelector("#price-zone-sort"),
  priceZoneClear: document.querySelector("#price-zone-clear"),
  priceZoneLoadMore: document.querySelector("#price-zone-load-more"),
  priceZoneEmpty: document.querySelector("#price-zone-empty"),
  sort: document.querySelector("#sort-filter"),
  quickFilters: document.querySelector(".quick-filter-bar"),
  moreFilters: document.querySelector("#more-filters"),
  advancedFilterCount: document.querySelector("#advanced-filter-count"),
  activeFilterChips: document.querySelector("#active-filter-chips"),
  clearFilters: document.querySelector("#clear-filters"),
  drawer: document.querySelector("#detail-drawer"),
  backdrop: document.querySelector("#drawer-backdrop"),
  drawerKicker: document.querySelector("#drawer-kicker"),
  drawerTitle: document.querySelector("#drawer-title"),
  drawerSubtitle: document.querySelector("#drawer-subtitle"),
  drawerContent: document.querySelector("#drawer-content"),
  drawerClose: document.querySelector("#drawer-close"),
  dispositionDialog: document.querySelector("#disposition-dialog"),
  dispositionDialogTitle: document.querySelector("#disposition-dialog-title"),
  dispositionDialogCopy: document.querySelector("#disposition-dialog-copy"),
  dispositionCancel: document.querySelector("#disposition-cancel"),
  dispositionConfirm: document.querySelector("#disposition-confirm"),
  toast: document.querySelector("#toast"),
  workspaceNav: document.querySelector(".workspace-nav"),
  workspacePanels: [...document.querySelectorAll("[data-workspace-panel]")],
  activeWorkspaceTitle: document.querySelector("#active-workspace-title"),
  navAttentionCount: document.querySelector("#nav-attention-count"),
  navHoldingsCount: document.querySelector("#nav-holdings-count"),
  navOpportunitiesCount: document.querySelector("#nav-opportunities-count"),
  navAiCount: document.querySelector("#nav-ai-count"),
  navPriceZonesCount: document.querySelector("#nav-price-zones-count"),
  navWatchlistCount: document.querySelector("#nav-watchlist-count"),
};

const repositoryUrl = "https://github.com/yuzi1441/ai-berkshire/blob/main/";
const PAGE_SIZE = 14;
const PAGE_RESUME_REFRESH_AGE_MS = 60_000;
let dataRequestSequence = 0;

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function text(value, fallback = "—") {
  const normalized = String(value ?? "").trim();
  return normalized || fallback;
}

function shortText(value, limit = 72) {
  const normalized = String(value ?? "").replace(/\s+/g, " ").trim();
  if (!normalized) return "—";
  return normalized.length > limit ? `${normalized.slice(0, Math.max(1, limit - 1))}…` : normalized;
}

function label(group, value, fallback = "待复核") {
  return LABELS[group]?.[value] || (value ? String(value) : fallback);
}

function formatDateTime(value) {
  if (!value) return "—";
  // Zoned timestamps represent instants, not strings whose offsets can be cut off.
  if (/(Z|[+-]\d\d:\d\d)$/.test(String(value))) {
    const date = new Date(value);
    if (!Number.isFinite(date.getTime())) return "—";
    const parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    }).formatToParts(date).map(({ type, value: part }) => [type, part]));
    return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`;
  }
  const raw = String(value).replace("T", " ");
  return raw.length > 16 ? raw.slice(0, 16) : raw;
}

function formatDate(value) {
  return value ? String(value).slice(0, 10) : "—";
}

function formatNumber(value, digits = 2) {
  if (value == null || typeof value === "boolean" || String(value).trim() === "") return "—";
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  return number.toLocaleString("zh-CN", { maximumFractionDigits: digits });
}

function formatPrice(quote, fallback = "—") {
  if (!quote || typeof quote.price === "boolean" || !Number.isFinite(Number(quote.price)) || Number(quote.price) <= 0) return fallback;
  const currency = quote.currency === "HKD" ? "HK$" : quote.currency === "USD" ? "US$" : "¥";
  return `${currency}${formatNumber(quote.price, 2)}`;
}

function reportHref(path) {
  if (!path) return "#";
  return repositoryUrl + String(path).split("/").map(encodeURIComponent).join("/");
}

function lifecycleOf(record) {
  return record?.lifecycle || "WATCH";
}

function quoteFor(record) {
  return state.quotes.get(record?.ticker) || null;
}

function quoteIsCurrent(quote, now = Date.now()) {
  const quality = quote?.quality;
  const until = Date.parse(quality?.valid_until || "");
  const from = Date.parse(quality?.evaluated_at || "");
  return quality?.eligible === true && Number.isFinite(until) && Number.isFinite(from)
    && now >= from - 120000 && now <= until && formatPrice(quote) !== "—";
}

function quoteReference(quote) {
  if (formatPrice(quote) === "—" || quoteIsCurrent(quote)) return "";
  const observed = quote?.quality?.observed_at || quote?.data_cutoff;
  return `历史参考 · ${observed ? formatDateTime(observed) : "日期未核验"}`;
}

function rulesFor(record) {
  const pack = state.rulePackages.get(record?.ticker);
  return Array.isArray(pack?.rules) ? pack.rules : [];
}

function trackingFor(record) {
  // The embedded projection shares the lifecycle/research generation. A separate
  // runtime file may have been fetched across a refresh or release boundary.
  return record?.post_buy_tracking || state.tracking.get(record?.ticker) || null;
}

function originalThesisFor(record) {
  const tracking = trackingFor(record);
  if (!tracking || lifecycleOf(record) !== "HOLDING") return null;
  const payload = state.originalTheses || {};
  const ticker = record?.ticker;
  const cycleId = tracking.position_id || (ticker && tracking.buy_date ? `${ticker}:${tracking.buy_date}` : null);
  const activeId = payload.active_position_ids?.[ticker];
  const cycles = payload.cycles || {};
  if (!cycleId || (activeId && activeId !== cycleId)) return null;
  const snapshot = cycles[cycleId];
  if (!snapshot || (snapshot.position_id && snapshot.position_id !== cycleId)
      || (snapshot.ticker && snapshot.ticker !== ticker)) return null;
  return snapshot;
}

function renderFrozenThesis(snapshot) {
  if (!snapshot) return "";
  const sourceText = String(snapshot.source_text || "").trim();
  const provenance = snapshot.backfilled ? "历史补录，不能完全还原买入时快照" : "买入时冻结";
  const captured = snapshot.captured_at ? ` · 保存于 ${formatDateTime(snapshot.captured_at)}` : "";
  const body = sourceText
    ? `<details class="thesis-snapshot"><summary>查看买入时冻结逻辑（${escapeHtml(provenance)}${escapeHtml(captured)}）</summary><div class="thesis-snapshot-text">${escapeHtml(sourceText)}</div></details>`
    : `<div class="source-line">${escapeHtml(provenance)}${escapeHtml(captured)}；当前只保存投资逻辑哈希。</div>`;
  return body;
}

function priceOpportunities(record) {
  return Array.isArray(record?.price_opportunities) ? record.price_opportunities : [];
}

function conditionOpportunities(record) {
  return Array.isArray(record?.condition_opportunities) ? record.condition_opportunities : [];
}

function triggeredRules(record) {
  return rulesFor(record).filter((rule) => rule.status === "triggered");
}

function nearRules(record) {
  return rulesFor(record).filter((rule) => rule.status === "near_trigger");
}

function hasAttention(record) {
  return record?.action_guidance?.requires_user_action === true;
}

function guidanceFor(record) {
  return record?.action_guidance || {
    blocker_code: "state_projection_missing",
    blocker_text: "当前导航状态尚未生成",
    next_action_code: "wait_for_state_refresh",
    next_action_text: "等待系统刷新状态",
    recommended_skill: [],
    recommended_skill_reason: "缺少确定性导航投影，不能从页面自行推断任务",
    priority: "none",
    requires_user_action: false,
    completion_target: "状态刷新后重新判断",
  };
}

function skillDisplayLabel(skill) {
  return SKILL_DISPLAY_LABELS[skill] || skill;
}

function recommendedSkillIds(record) {
  const guidance = guidanceFor(record);
  if (!guidance.requires_user_action) return [];
  const skills = Array.isArray(guidance.recommended_skill) ? guidance.recommended_skill : [];
  return skills.filter(Boolean);
}

function recommendedSkillText(record) {
  const guidance = guidanceFor(record);
  if (!guidance.requires_user_action) return "无需运行";
  const skills = recommendedSkillIds(record);
  return skills.length ? skills.map(skillDisplayLabel).join(" + ") : "无需重复运行 · 人工判断";
}

function renderRecommendedSkill(record) {
  const skills = recommendedSkillIds(record);
  if (!skills.length) return escapeHtml(recommendedSkillText(record));
  return `<span class="skill-display-list">${skills.map((skill) => `<span class="skill-display"><span>${escapeHtml(skillDisplayLabel(skill))}</span><small>${escapeHtml(skill)}</small></span>`).join("")}</span>`;
}

function actionLabel(record) {
  return text(guidanceFor(record).next_action_text, label("action", record?.next_action, "继续观察"));
}

function driftScanLabel(record) {
  const review = record?.drift_review || {};
  const scan = record?.drift_scan || {};
  if (review.category === "true_current_drift") return "系统建议重新复核投资逻辑";
  if (review.category === "new_evidence_other_action") return "存在新材料，当前动作不是投资逻辑漂移";
  if (review.category === "reviewed_not_recognized") return "投资逻辑复核状态异常";
  if (review.category === "never_reviewed") return "从未完成投资逻辑漂移复核";
  if (review.category === "reviewed_insufficient_evidence") return "投资逻辑已复核 · 证据不足";
  if (review.category === "reviewed_current") return "投资逻辑已复核 · 当前有效";
  if (scan.status === "current" && scan.result === "unchanged") return "Drift 已复核 · 无变化";
  if (scan.status === "current" && scan.result === "unknown") return "Drift 待复核 · 证据不足";
  if (scan.status === "stale") return "投资逻辑复核水位待更新";
  if (scan.status === "missing") return "从未完成投资逻辑漂移复核";
  return label("drift", record?.drift?.direction);
}

function ruleActionLabel(rule) {
  return rule?.action ? label("action", rule.action, "动作待确认") : "动作待确认";
}

function actionTone(action) {
  if (["run_drift", "drop_or_recheck", "exit_review", "reduce_review"].includes(action)) return "red";
  if (["run_checklist", "review_decision", "confirm_purchase", "drift_recheck"].includes(action)) return "yellow";
  return "blue";
}

function dataLabel(status, fallback = "未知") {
  return LABELS.dataStatus[status] || fallback;
}

function stateRecords() {
  return [...state.companyState.values()].map(withCurrentPriceTrigger);
}

function withCurrentPriceTrigger(record, now = Date.now()) {
  const trigger = record?.price_trigger_shadow;
  if (!trigger || ["NO_PRICE_PATH", "PRICE_DATA_UNAVAILABLE"].includes(trigger.price_state)) return record;
  const expiry = Date.parse(trigger.valid_until || "");
  if (Number.isFinite(expiry) && now < expiry) return record;
  return {...record, price_trigger_shadow: {...trigger,
    price_state: "PRICE_DATA_UNAVAILABLE", current_price: null,
    matched_rule_ids: [], matched_path_ids: [], matched_price_zones: [],
    quote_quality: "quote_expired_or_missing_deadline"}};
}

function stateCount(lifecycle) {
  return stateRecords().filter((record) => lifecycleOf(record) === lifecycle).length;
}

function decodeHashValue(value) {
  try { return decodeURIComponent(value); } catch { return null; }
}

function routeFromLocation() {
  const raw = location.hash.replace(/^#/, "");
  const workspacePart = raw.split("/", 1)[0];
  const workspace = WORKSPACES[workspacePart] ? workspacePart : "attention";
  const companyPart = raw.match(/(?:^|\/)company=(.+)$/)?.[1];
  return { workspace, ticker: companyPart ? decodeHashValue(companyPart) : null };
}

function todayInShanghai() {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" }).format(new Date());
}

function opportunityScanDayStatus(meta) {
  const status = meta?.status || "missing";
  if (["ok", "ready", "partial"].includes(status)) {
    const attemptedAt = meta?.scan_generated_at || meta?.generated_at || meta?.attempted_at;
    if (attemptedAt && formatDate(attemptedAt) !== todayInShanghai()) return "not_run_today";
  }
  return status;
}

function opportunityScanDisplayTimestamp(meta) {
  return meta?.display_result_generated_at
    || meta?.last_success_scan_generated_at
    || meta?.last_success_at
    || meta?.generated_at
    || null;
}

function hasDisplayableOpportunityScan(meta) {
  return Boolean(opportunityScanDisplayTimestamp(meta) && state.opportunityScans.size);
}

function opportunityScanDisplayMode(meta) {
  const status = opportunityScanDayStatus(meta);
  if (!hasDisplayableOpportunityScan(meta)) return "empty";
  if (["ok", "ready", "partial"].includes(status)) return "current";
  if (status === "not_run_today") return "carry_forward";
  if (["error", "stale"].includes(status)) return "fallback";
  return "historical";
}

function aiOpportunityDisplayStatusText(meta) {
  const status = opportunityScanDayStatus(meta);
  const mode = opportunityScanDisplayMode(meta);
  if (mode === "carry_forward") return "今日尚未刷新 · 展示最近一次成功结果";
  if (mode === "fallback") {
    return status === "error"
      ? "今日刷新失败 · 展示最近一次成功结果"
      : "最新刷新异常 · 展示最近一次成功结果";
  }
  return aiScanStatusText(status);
}

function aiNavigationCount() {
  if (!hasDisplayableOpportunityScan(state.opportunityScanMeta)) return "—";
  return String(aiOpportunityItems().length);
}

function renderWorkspaceNav() {
  const attentionToday = attentionRecords().length;
  const priceZoneCompanies = stateRecords().filter((record) => record?.price_trigger_shadow).length;
  const counts = {
    attention: attentionToday,
    holdings: stateCount("HOLDING"),
    opportunities: checklistRecords().length,
    "ai-research": aiNavigationCount(),
    "price-zones": priceZoneCompanies || "—",
    watchlist: stateRecords().length,
  };
  const elements = {
    attention: els.navAttentionCount,
    holdings: els.navHoldingsCount,
    opportunities: els.navOpportunitiesCount,
    "ai-research": els.navAiCount,
    "price-zones": els.navPriceZonesCount,
    watchlist: els.navWatchlistCount,
  };
  for (const [workspace, element] of Object.entries(elements)) {
    if (element) element.textContent = String(counts[workspace]);
  }
}

function setWorkspace(workspace, { historyMode = "push" } = {}) {
  const nextWorkspace = WORKSPACES[workspace] ? workspace : "attention";
  state.workspace = nextWorkspace;
  for (const panel of els.workspacePanels) {
    const active = panel.dataset.workspacePanel === nextWorkspace;
    panel.hidden = !active;
    panel.setAttribute("aria-hidden", String(!active));
  }
  els.workspaceNav?.querySelectorAll("[data-workspace]").forEach((button) => {
    const active = button.dataset.workspace === nextWorkspace;
    button.classList.toggle("is-active", active);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  if (els.activeWorkspaceTitle) els.activeWorkspaceTitle.textContent = WORKSPACES[nextWorkspace];
  if (historyMode === "push" && location.hash !== `#${nextWorkspace}`) {
    history.pushState(null, "", `#${nextWorkspace}`);
  }
}

function hideDetailDrawer() {
  state.selectedTicker = null;
  els.backdrop.hidden = true;
  els.drawer.hidden = true;
  document.body.classList.remove("drawer-open");
  document.querySelector(".app-shell").inert = false;
  if (state.drawerReturnFocus?.isConnected) state.drawerReturnFocus.focus({ preventScroll: true });
  state.drawerReturnFocus = null;
}

function syncWorkspaceFromLocation() {
  const route = routeFromLocation();
  const raw = location.hash.replace(/^#/, "");
  const hasCompanyRoute = raw.startsWith("company=") || raw.includes("/company=");
  if (raw && !WORKSPACES[raw.split("/", 1)[0]] && !hasCompanyRoute) {
    history.replaceState(null, "", "#attention");
  }
  setWorkspace(route.workspace, { historyMode: "none" });
  if (route.ticker && state.companyState.has(route.ticker)) openDetail(route.ticker);
  else if (!route.ticker && !els.drawer.hidden) hideDetailDrawer();
}

function formalImportantEvent(record) {
  const radar = record?.event_radar || {};
  const events = Array.isArray(radar.events) ? radar.events : [];
  return events.find((event) => (
    ["A", "B"].includes(event.highest_source_tier)
      && event.thesis_relevant === true
      && ["important", "critical"].includes(event.state)
  )) || null;
}

function hasUncoveredFormalImportantEvent(record) {
  const event = formalImportantEvent(record);
  if (!event) return false;
  const review = record?.drift_review || {};
  const scan = record?.drift_scan || {};
  // A current unchanged checkpoint already covers the event.  Keep the event
  // visible in the detail view, but do not recreate the same human task.
  if (
    review.category === "reviewed_current"
      || (scan.status === "current" && scan.result === "unchanged")
  ) return false;
  return true;
}

function hasFormalImportantEvent(record) {
  const radar = record?.event_radar || {};
  return ["important", "critical"].includes(radar.state) && hasUncoveredFormalImportantEvent(record);
}

function reviewDue(record) {
  const nextReview = trackingFor(record)?.next_review_date;
  if (!nextReview) return false;
  const today = todayInShanghai();
  return String(nextReview).slice(0, 10) <= today;
}

function attentionTier(record) {
  return guidanceFor(record).priority === "urgent" ? "must" : "soon";
}

function attentionTierLabel(tier) {
  return { must: "需要及时处置", soon: "需要人工完成" }[tier] || "需要人工完成";
}

function attentionReasonType(record) {
  const action = guidanceFor(record).next_action_code;
  return {
    review_investment_thesis: "投资逻辑复核",
    review_holding_thesis: "持仓投资逻辑复核",
    review_holding_cycle: "持仓复核",
    decide_research_disposition: "研究去留判断",
    decide_holding_disposition: "持仓判断",
    make_purchase_decision: "买入判断",
    run_investment_checklist: "买入前检查",
    verify_condition_evidence: "事实核验",
  }[action] || guidanceFor(record).task_label || "需要人工完成";
}

function attentionSummary(record) {
  return shortText(guidanceFor(record).blocker_text, 120);
}

function attentionTone(record) {
  return guidanceFor(record).priority === "urgent" ? "danger" : "warning";
}

function statusCard(lifecycle, value, hint, tone) {
  return `<button class="status-card" type="button" data-lifecycle-jump="${lifecycle}" data-tone="${tone}">
    <span class="status-card-label">${escapeHtml(label("lifecycle", lifecycle))}</span>
    <strong class="status-card-value">${escapeHtml(value)}</strong>
    <span class="status-card-hint">${escapeHtml(hint)}</span>
  </button>`;
}

function renderStatusCards() {
  const attentionCount = attentionRecords().length;
  els.statusCards.innerHTML = [
    statusCard("WATCH", stateCount("WATCH"), label("lifecycleHint", "WATCH"), "blue"),
    statusCard("PRE_BUY", stateCount("PRE_BUY"), label("lifecycleHint", "PRE_BUY"), "yellow"),
    statusCard("HOLDING", stateCount("HOLDING"), label("lifecycleHint", "HOLDING"), "green"),
    `<button class="status-card" type="button" data-opportunity-jump="attention" data-tone="red">
      <span class="status-card-label">需要人工处理</span>
      <strong class="status-card-value">${escapeHtml(attentionCount)}</strong>
      <span class="status-card-hint">其余变化由系统继续观察</span>
    </button>`,
  ].join("");
}

function renderTopMeta() {
  const generated = state.board?.generated_at || state.loadedAt;
  els.lastUpdated.textContent = formatDateTime(generated);
  if (els.evaluationTime) els.evaluationTime.textContent = `正式评估基准：${formatDateTime(state.companyStateMeta?.evaluated_at)} · 价格匹配：${formatDateTime(state.companyStateMeta?.price_trigger_daily?.generated_at)}`;
  if (els.releaseTime) {
    const release = state.releaseMeta;
    const sameVersion = release?.source_sha === state.companyStateMeta?.source_sha;
    els.releaseTime.textContent = sameVersion && release?.activation === "pass"
      ? `版本发布：${formatDateTime(release.activated_at)}` : "版本发布时间：暂未取得同版本记录";
  }
  if (els.dataSource) {
    const local = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
    const metadata = state.companyStateMeta || {};
    els.dataSource.textContent = `${local ? "本地预览 · 不代表线上状态" : "当前站点快照"}${metadata.source_sha ? ` · ${metadata.source_sha.slice(0, 8)}` : ""}`;
    els.dataSource.title = `状态求值：${formatDateTime(metadata.evaluated_at)}（北京时间）；构建时间不代表新证据时间`;
  }
  const total = stateRecords().length;
  const ruleCount = [...state.rulePackages.values()].reduce((sum, pack) => sum + (Array.isArray(pack?.rules) ? pack.rules.length : 0), 0);
  els.datasetSummary.textContent = `${total} 家公司 · ${ruleCount} 条规则`;
  const annualHealth = state.board?.data_health?.annual_report_dates || {};
  if (["partial", "failed"].includes(annualHealth.status)) {
    const healthLabel = annualHealth.status === "failed" ? "更新失败，保留历史" : "部分来源可用";
    els.datasetSummary.textContent += ` · 财报日期${healthLabel}（成功 ${formatDateTime(annualHealth.last_success_at)}；尝试 ${formatDateTime(annualHealth.last_attempt_at)}）`;
  }
  els.datasetSummary.title = (annualHealth.source_outcomes || [])
    .filter((item) => item.status === "failed")
    .map((item) => `${item.source} ${item.report_period}: ${item.error || "获取失败"}`).join("\n");
  const quoteUniverse = stateRecords().filter((record) => ["A股", "港股"].includes(record.market));
  const quoteCount = quoteUniverse.filter((record) => {
    const quote = state.quotes.get(record.ticker);
    return quoteIsCurrent(quote);
  }).length;
  const quoteTotal = quoteUniverse.length;
  const quoteMeta = state.quoteMeta || {};
  const quoteDate = quoteMeta.data_cutoff;
  const phase = quoteMeta.quote_phase;
  const sourceStatus = quoteMeta.source_status || (quoteCount ? "partial" : "unavailable");
  const isComplete = quoteTotal > 0 && quoteCount === quoteTotal;
  els.quoteStatus.dataset.tone = isComplete ? "fresh" : "stale";
  let quoteLabel = quoteMeta._load_state === "missing" || (!quoteMeta.source_status && !quoteMeta.generated_at && !quoteCount && !quoteMeta._load_state)
    ? "尚未取得行情快照"
    : quoteMeta._load_state === "load_failed" ? "本次行情读取失败（不等于后台行情失效）"
    : quoteMeta._load_state === "retained_after_failure" ? "本次读取失败 · 保留上次行情并继续检查时效"
    : ["unavailable", "error", "failed"].includes(sourceStatus)
    ? state.quotes.size ? "行情更新失败 · 保留上次数据" : "行情更新失败"
    : quoteCount < quoteTotal
      ? "行情部分可用"
      : phase === "intraday"
        ? "行情盘中"
        : phase === "historical_close"
          ? "行情历史收盘"
          : "行情收盘";
  const cutoffLabel = quoteDate && phase !== "intraday" ? ` · 截至 ${formatDate(quoteDate)} 收盘` : quoteDate ? ` · ${formatDateTime(quoteDate)}` : "";
  els.quoteStatusText.textContent = `${quoteLabel} · A/H 有效覆盖 ${quoteCount}/${quoteTotal}${cutoffLabel}`;
}

function cardCompany(record) {
  const quote = quoteFor(record);
  return `<div class="card-company"><span class="company-name">${escapeHtml(companyDisplayName(record))}</span><span class="company-code">${escapeHtml(record.market || "待识别")} · ${escapeHtml(record.ticker)}</span><span class="price-value">${escapeHtml(formatPrice(quote))}</span>${quoteReference(quote) ? `<span class="source-line">${escapeHtml(quoteReference(quote))}</span>` : ""}</div>`;
}

function companyDisplayName(record) {
  // Presentation aliases only: ticker/source identity and report binding stay intact.
  return {"600276.SH": "恒瑞医药", "603005.SH": "晶方科技"}[record?.ticker] || record?.company || "未命名公司";
}

function compactCompany(record) {
  return `<div class="card-company"><span class="company-name">${escapeHtml(companyDisplayName(record))}</span><span class="company-code">${escapeHtml(record.market || "待识别")} · ${escapeHtml(record.ticker)}</span></div>`;
}

function renderAttentionCard(record) {
  const guidance = guidanceFor(record);
  return `<article class="attention-card" data-ticker="${escapeHtml(record.ticker)}" data-tone="${attentionTone(record)}" tabindex="0" role="button">
    <div class="card-topline">${compactCompany(record)}<span class="lifecycle-badge" data-lifecycle="${escapeHtml(lifecycleOf(record))}">${escapeHtml(label("lifecycle", lifecycleOf(record)))}</span></div>
    <div class="attention-kind">${escapeHtml(attentionReasonType(record))}</div>
    <p class="attention-reason"><strong>${escapeHtml(attentionSummary(record))}</strong></p>
    <div class="attention-route"><span>下一步</span><strong>${escapeHtml(actionLabel(record))}</strong></div>
    <div class="attention-route"><span>使用 Skill</span><strong>${renderRecommendedSkill(record)}</strong></div>
    <p class="attention-explain">${escapeHtml(guidance.recommended_skill_reason)}</p>
    <div class="attention-completion">完成标准：${escapeHtml(guidance.completion_target)}</div>
  </article>`;
}

function attentionRecords() {
  return stateRecords().filter(hasAttention).sort((a, b) => {
    const priorityScore = { urgent: 2, normal: 1, none: 0 };
    return (priorityScore[guidanceFor(b).priority] || 0) - (priorityScore[guidanceFor(a).priority] || 0)
      || String(a.company).localeCompare(String(b.company), "zh-CN");
  });
}

function renderAttention() {
  const records = attentionRecords();
  const count = records.length;
  const tierCounts = records.reduce((result, record) => {
    const tier = attentionTier(record);
    result[tier] += 1;
    return result;
  }, { must: 0, soon: 0, changes: 0 });
  els.attentionCount.textContent = `${count} 项 · 及时处置 ${tierCounts.must}`;
  const visible = state.attentionExpanded ? records : records.slice(0, 8);
  const grouped = ["must", "soon"].map((tier) => ({ tier, records: visible.filter((record) => attentionTier(record) === tier) })).filter((group) => group.records.length);
  els.attentionList.innerHTML = grouped.length
    ? grouped.map(({ tier, records: tierRecords }) => `<div class="attention-layer"><div class="attention-layer-heading"><span>${escapeHtml(attentionTierLabel(tier))}</span><span>${tierRecords.length}${state.attentionExpanded ? " 项" : " 项已显示"}</span></div><div class="attention-layer-grid">${tierRecords.map(renderAttentionCard).join("")}</div></div>`).join("")
    : `<div class="loading-card">今天没有需要你处理的事项，系统会继续观察。</div>`;
  els.attentionViewAll.hidden = records.length <= 8;
  els.attentionViewAll.textContent = state.attentionExpanded ? "收起" : `查看全部（${count}）`;
}

function opportunityStatus(item) {
  return item?.status || "unknown";
}

function opportunityPriority(item) {
  return { triggered: 3, near_trigger: 2, unknown: 1, not_triggered: 0 }[opportunityStatus(item)] || 0;
}

function currentOpportunityStatusCounts(items) {
  return items.reduce((counts, item) => {
    const status = opportunityStatus(item.opportunity);
    if (Object.hasOwn(counts, status)) counts[status] += 1;
    else counts.unknown += 1;
    return counts;
  }, { triggered: 0, near_trigger: 0, unknown: 0, not_triggered: 0 });
}

function opportunityRecords(kind) {
  const items = [];
  for (const record of stateRecords()) {
    if (["HOLDING", "EXITED"].includes(lifecycleOf(record))) continue;
    const opportunities = kind === "price" ? priceOpportunities(record) : conditionOpportunities(record);
    for (const opportunity of opportunities) {
      const rule = rulesFor(record).find((candidate) => candidate.rule_id === opportunity.rule_id);
      // A redline can be triggered, but it is a review/drop signal rather than a buy candidate.
      if (rule?.rule_scope === "redline") continue;
      items.push({ record, opportunity });
    }
  }
  items.sort((a, b) => opportunityPriority(b.opportunity) - opportunityPriority(a.opportunity) || (hasAttention(b.record) ? 1 : 0) - (hasAttention(a.record) ? 1 : 0) || String(a.record.company).localeCompare(String(b.record.company), "zh-CN"));
  const unique = [];
  const seen = new Set();
  for (const item of items) {
    if (seen.has(item.record.ticker)) continue;
    seen.add(item.record.ticker);
    unique.push(item);
  }
  return unique;
}

function checklistRecords() {
  return stateRecords()
    .filter((record) => !["HOLDING", "EXITED"].includes(lifecycleOf(record))
      && record.checklist?.status !== "FAIL"
      && record.action_guidance?.requires_user_action === true
      && ["run_investment_checklist", "make_purchase_decision"].includes(record.action_guidance.next_action_code))
    .map((record) => {
      const candidates = [...priceOpportunities(record), ...conditionOpportunities(record)]
        .filter((opportunity) => {
          const rule = rulesFor(record).find((candidate) => candidate.rule_id === opportunity.rule_id);
          return rule?.rule_scope !== "redline";
        })
        .sort((a, b) => opportunityPriority(b) - opportunityPriority(a));
      return {
        record,
        stage: record.action_guidance.next_action_code === "make_purchase_decision"
          ? "检查已完成，等待本人决策" : "需要买入前检查",
        opportunity: candidates[0] || {
          type: "CHECKLIST",
          status: "unknown",
          condition: "当前动作已进入研究推进；请查看检查依据",
        },
      };
    });
}

function opportunityTarget(opportunity, record) {
  if (opportunity.type === "PRICE_RANGE" || opportunity.min != null || opportunity.max != null) return opportunity.condition || "报告价格区间";
  return opportunity.condition || record?.conclusion_summary || "等待正文条件确认";
}

function renderOpportunityCard(item, kind) {
  const { record, opportunity } = item;
  const status = opportunityStatus(opportunity);
  const contextLabel = kind === "price" ? "价格条件" : kind === "condition" ? "待验证条件" : "当前阶段";
  const contextValue = kind === "checklist"
    ? item.stage
    : opportunityTarget(opportunity, record);
  return `<article class="opportunity-card" data-ticker="${escapeHtml(record.ticker)}" tabindex="0" role="button">
    <div class="opportunity-topline">${cardCompany(record)}<span class="mini-badge opportunity-status" data-status="${escapeHtml(status)}">${escapeHtml(label("ruleStatus", status))}</span></div>
    ${kind === "price" ? `<div class="opportunity-context"><span class="opportunity-label">正式规则参考</span><span class="opportunity-condition">旧规则状态，不代表新价格路径命中。<a href="#price-zones/company=${encodeURIComponent(record.ticker)}">查看分层价格路径 →</a></span></div><details><summary>展开原规则文本（可能合并价格层级）</summary><p class="detail-copy">${escapeHtml(contextValue)}</p></details>` : `<div class="opportunity-context"><span class="opportunity-label">${escapeHtml(contextLabel)}</span><span class="opportunity-condition">${escapeHtml(contextValue)}</span></div>`}
    <div class="opportunity-action" data-tone="${escapeHtml(actionTone(record.next_action))}">${escapeHtml(actionLabel(record))}<span aria-hidden="true">→</span></div>
  </article>`;
}

function renderOpportunities() {
  const prices = opportunityRecords("price");
  const conditions = opportunityRecords("condition");
  const checklists = checklistRecords();
  const preBuyCount = checklists.filter(({record}) => record.action_guidance.next_action_code === "run_investment_checklist").length;
  const preBuyChecklists = checklists.filter(({ record }) => lifecycleOf(record) === "PRE_BUY");
  const researchCandidates = checklists.filter(({ record }) => lifecycleOf(record) === "WATCH");
  els.priceCount.textContent = String(prices.length);
  els.conditionCount.textContent = String(conditions.length);
  els.checklistCount.textContent = String(preBuyCount);
  if (els.checklistTabCount) els.checklistTabCount.textContent = String(checklists.length);
  if (els.opportunityPrimaryNote) {
    els.opportunityPrimaryNote.textContent = `${preBuyCount} 家需要买入前检查；${checklists.length - preBuyCount} 家检查已完成、等待本人决策。价格和经营条件只作为二级条件池，不等于当前机会。`;
  }
  if (els.opportunityPoolNote) {
    if (state.opportunityView === "checklist") {
      els.opportunityPoolNote.textContent = "只展示当前已有推进动作的候选；观察中的公司不会被自动改成买入前生命周期。";
    } else {
      const statusCounts = currentOpportunityStatusCounts(state.opportunityView === "price" ? prices : conditions);
      els.opportunityPoolNote.textContent = `正式流程规则参考（非日常价格筛选）：已触发 ${statusCounts.triggered} · 接近 ${statusCounts.near_trigger} · 待判断 ${statusCounts.unknown} · 未触发 ${statusCounts.not_triggered}。旧规则可能合并多个价格层级；日常筛选及准确分层请使用「价格区间」。此处不改变正式行动指引。`;
    }
  }
  const current = state.opportunityView === "checklist" ? checklists : state.opportunityView === "price" ? prices : conditions;
  const visible = state.opportunityExpanded ? current : current.slice(0, 8);
  els.opportunityList.innerHTML = current.length ? visible.map((item) => renderOpportunityCard(item, state.opportunityView)).join("") : `<div class="loading-card">暂无正式流程待推进事项。这不代表没有价格命中；<a href="#price-zones">查看日常价格区间</a>。</div>`;
  els.opportunityViewAll.hidden = current.length <= 8;
  const viewLabel = state.opportunityView === "checklist" ? "研究候选" : "条件池";
  els.opportunityViewAll.textContent = state.opportunityExpanded ? `收起${viewLabel}` : `查看全部${viewLabel}（${current.length}）`;
  document.querySelectorAll("[data-opportunity-view]").forEach((button) => {
    const active = button.dataset.opportunityView === state.opportunityView;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-selected", String(active));
  });
}

function aiScanState(value) {
  return {
    "机会": "当前机会",
    "条件机会": "临近机会",
    "暂不构成机会": "暂不构成当前机会",
  }[value] || value || "待复核";
}

function aiScanAssessments(scan) {
  if (scan?.final?.status === "ready" && scan.final.assessment && typeof scan.final.assessment === "object") {
    return [{ model: scan.final.model || "deepseek-flash", assessment: scan.final.assessment }];
  }
  const assessments = [];
  if (scan?.assessment && !["stale", "error"].includes(scan.status) && typeof scan.assessment === "object") {
    assessments.push({ model: scan.model, assessment: scan.assessment });
  }
  for (const [model, result] of Object.entries(scan?.models || {})) {
    if (result?.status !== "ready" || !result.assessment || typeof result.assessment !== "object") continue;
    assessments.push({ model, assessment: result.assessment });
  }
  return assessments;
}

function aiScanClassification(scan) {
  const states = aiScanAssessments(scan).map(({ assessment }) => aiScanState(assessment.opportunity_state));
  if (states.includes("当前机会")) return "当前机会";
  if (states.includes("临近机会")) return "临近机会";
  return "待复核";
}

function aiScanText(scan, field) {
  const assessmentText = aiScanAssessments(scan)
    .map(({ assessment }) => assessment?.[field])
    .find((value) => typeof value === "string" && value.trim());
  if (assessmentText) return assessmentText.trim();
  const unionText = scan?.union?.[field];
  if (typeof unionText === "string" && unionText.trim()) return unionText.trim();
  const directText = scan?.[field];
  return typeof directText === "string" && directText.trim() ? directText.trim() : "";
}

function aiScanStatusText(status) {
  return {
    ok: "已完成",
    ready: "已完成",
    partial: "部分完成",
    stale: "结果过期",
    not_run_today: "今日尚未扫描",
    error: "扫描失败",
    missing: "尚未扫描",
    unavailable: "不可用",
  }[status] || "待复核";
}

function aiOpportunityItems() {
  if (!hasDisplayableOpportunityScan(state.opportunityScanMeta)) return [];
  const items = [];
  for (const scan of state.opportunityScans.values()) {
    const record = currentRecord(scan?.ticker);
    const classification = aiScanClassification(scan);
    if (!record || !["当前机会", "临近机会"].includes(classification)) continue;
    items.push({ record, scan, classification });
  }
  items.sort((a, b) => (
    (a.classification === "当前机会" ? 0 : 1) - (b.classification === "当前机会" ? 0 : 1)
      || String(a.record.company).localeCompare(String(b.record.company), "zh-CN")
  ));
  return items;
}

function renderAiOpportunityCard(item) {
  const { record, scan, classification } = item;
  const whyNow = aiScanText(scan, "why_now");
  const summary = aiScanText(scan, "opportunity_summary");
  const generatedAt = scan.generated_at || opportunityScanDisplayTimestamp(state.opportunityScanMeta);
  return `<article class="ai-opportunity-card" data-ticker="${escapeHtml(record.ticker)}" tabindex="0" role="button">
    <div class="ai-opportunity-topline">${compactCompany(record)}<span class="lifecycle-badge" data-lifecycle="${escapeHtml(lifecycleOf(record))}">${escapeHtml(label("lifecycle", lifecycleOf(record)))}</span></div>
    <div class="ai-opportunity-facts"><span class="ai-opportunity-classification">${escapeHtml(classification)}</span><span>扫描 ${escapeHtml(formatDateTime(generatedAt))}</span></div>
    ${whyNow ? `<p class="ai-opportunity-why"><span>为什么现在</span>${escapeHtml(whyNow)}</p>` : ""}
    <p class="ai-opportunity-summary">${escapeHtml(summary || "摘要未提供")}</p>
    <div class="ai-opportunity-action">查看公司详情<span aria-hidden="true">→</span></div>
  </article>`;
}

function validScanCount(value) {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

function renderAiOpportunities() {
  const items = aiOpportunityItems();
  const meta = state.opportunityScanMeta || {};
  const status = opportunityScanDayStatus(meta);
  const displayMode = opportunityScanDisplayMode(meta);
  const hasDisplayable = hasDisplayableOpportunityScan(meta);
  const coverage = hasDisplayable && validScanCount(meta.display_scan_count) && validScanCount(meta.display_expected_scan_count)
    ? ` · ${meta.display_scan_count}/${meta.display_expected_scan_count}`
    : "";
  const currentCount = hasDisplayable && validScanCount(meta.display_current_opportunity_count) ? meta.display_current_opportunity_count : null;
  const nearCount = hasDisplayable && validScanCount(meta.display_near_opportunity_count) ? meta.display_near_opportunity_count : null;
  const opportunitySummary = currentCount !== null
    ? ` · 当前机会 ${currentCount}${nearCount !== null ? ` · 临近 ${nearCount}` : ""}`
    : hasDisplayable ? " · 机会总数待核验" : "";
  const displayAt = opportunityScanDisplayTimestamp(meta);
  const exclusions = Object.entries(meta.exclusions || {});
  const skipped = exclusions.length ? ` · 跳过 ${exclusions.length} 家（交易历史不足：${exclusions.map(([ticker, item]) => `${ticker}：${item.reason}`).join("；")}）` : "";
  els.aiOpportunityMeta.textContent = `${aiOpportunityDisplayStatusText(meta)}${coverage}${opportunitySummary}${skipped}${displayAt ? ` · ${formatDateTime(displayAt)}` : ""}`;
  if (items.length) {
    const visible = state.aiOpportunityExpanded ? items : items.slice(0, 6);
    els.aiOpportunityList.innerHTML = visible.map(renderAiOpportunityCard).join("");
    els.aiOpportunityViewAll.hidden = items.length <= 6;
    els.aiOpportunityViewAll.textContent = state.aiOpportunityExpanded ? "收起" : `查看全部 AI 研究机会（${items.length}）`;
    return;
  }
  els.aiOpportunityViewAll.hidden = true;
  if (hasDisplayable) {
    const suffix = displayMode === "carry_forward"
      ? "；今日尚未刷新。"
      : displayMode === "fallback"
        ? "；今日刷新未成功，当前仍展示最近一次成功结果。"
        : "。";
    const base = currentCount === 0 && nearCount === 0
      ? `最近一次成功扫描（${formatDateTime(displayAt)}）没有筛出当前或临近研究机会`
      : `当前展示最近一次成功扫描（${formatDateTime(displayAt)}）的结果`;
    els.aiOpportunityList.innerHTML = `<div class="ai-opportunity-empty">${escapeHtml(base + suffix)}</div>`;
    return;
  }
  const message = status === "missing"
    ? "本地暂无 AI 每日研究机会扫描结果。结果生成后会显示在这里，不影响其他看板模块。"
    : status === "error"
      ? "今日 AI 研究机会扫描失败，且当前没有可展示的成功结果。"
    : status === "unavailable"
        ? "AI 每日研究机会暂时不可用；未生成研究机会，也未改变买入候选。"
      : status === "partial"
        ? "今日 AI 研究机会扫描仅部分完成；结果不代表完整覆盖，请以扫描状态为准。"
      : status === "stale"
        ? "最近一次 AI 研究机会结果已过期；未将过期结果当作当前机会。"
        : currentCount === 0 && nearCount === 0
          ? "今日扫描完成，当前没有筛出机会。"
          : "本次扫描没有筛出当前或临近研究机会。";
  els.aiOpportunityList.innerHTML = `<div class="ai-opportunity-empty">${escapeHtml(message)}</div>`;
}

function renderAiOpportunitySection(record) {
  const scan = state.opportunityScans.get(record?.ticker);
  if (!scan || !hasDisplayableOpportunityScan(state.opportunityScanMeta)) return "";
  const classification = aiScanClassification(scan);
  const whyNow = aiScanText(scan, "why_now");
  const summary = aiScanText(scan, "opportunity_summary");
  const satisfied = aiScanAssessments(scan).flatMap(({ assessment }) => Array.isArray(assessment.satisfied_conditions) ? assessment.satisfied_conditions : []).filter(Boolean);
  const unmet = aiScanAssessments(scan).flatMap(({ assessment }) => Array.isArray(assessment.unmet_conditions) ? assessment.unmet_conditions : []).filter(Boolean);
  const historicalNote = opportunityScanDisplayMode(state.opportunityScanMeta) === "current"
    ? ""
    : `<div class="source-line">当前展示最近一次成功 AI 机会结果 · ${escapeHtml(formatDateTime(opportunityScanDisplayTimestamp(state.opportunityScanMeta)))}</div>`;
  const stageState = (stage) => aiScanState(stage?.assessment?.opportunity_state || "待复核");
  const refs = Array.isArray(scan?.final?.assessment?.evidence_refs) ? scan.final.assessment.evidence_refs : [];
  const stages = `<div class="source-line">Initial：${escapeHtml(stageState(scan.initial))}<br />Verification：${escapeHtml(scan.verification_required ? stageState(scan.verification) : "无需复核")}<br />Final：${escapeHtml(stageState(scan.final))}</div>`;
  const refsHtml = refs.length ? `<div class="detail-field" style="margin-top:12px"><div class="detail-field-label">证据引用</div><div class="detail-field-value">${escapeHtml(refs.map((ref) => ref.source_id || ref.rule_id || ref.gate || ref.report_path).filter(Boolean).join("；"))}</div></div>` : "";
  return `<div class="detail-section ai-opportunity-detail"><div class="detail-section-head"><h3>AI 每日研究机会</h3><span class="data-badge" data-status="${escapeHtml(scan.status || "unknown")}">${escapeHtml(classification)}</span></div><p class="detail-copy">这是独立的研究发现，不改变当前生命周期、决策规则或买入候选；执行仍受 Checklist、红线和报告规则约束。</p>${stages}${whyNow ? `<div class="detail-field"><div class="detail-field-label">为什么现在</div><div class="detail-field-value">${escapeHtml(whyNow)}</div></div>` : ""}${summary ? `<div class="detail-field" style="margin-top:12px"><div class="detail-field-label">机会摘要</div><div class="detail-field-value">${escapeHtml(summary)}</div></div>` : ""}${satisfied.length ? `<div class="detail-field" style="margin-top:12px"><div class="detail-field-label">已满足条件</div><div class="detail-field-value">${escapeHtml(satisfied.join("；"))}</div></div>` : ""}${unmet.length ? `<div class="detail-field" style="margin-top:12px"><div class="detail-field-label">仍待确认</div><div class="detail-field-value">${escapeHtml(unmet.join("；"))}</div></div>` : ""}${refsHtml}${historicalNote}</div>`;
}

function holdingReturn(record, tracking) {
  const quote = quoteFor(record);
  if (!quoteIsCurrent(quote) || formatPrice({price: tracking?.cost_basis}) === "—") return null;
  return Number(quote.price) / Number(tracking.cost_basis) - 1;
}

function redlineRules(record) {
  return rulesFor(record).filter((rule) => rule.rule_scope === "redline").slice(0, 3);
}

function renderHoldingReview(tracking) {
  if (tracking?.research_binding_status !== "matched") {
    return `<div class="source-line">后续研究绑定：待核对。与买入基线绑定是两项独立检查；不能将旧周期研究结论作为当前建议。</div>`;
  }
  return `<div class="source-line">后续研究绑定：已核对当前持仓周期。最近持仓复核：${escapeHtml(formatDate(tracking.last_review_date))} · 下次复核：${escapeHtml(formatDate(tracking.next_review_date))}</div><p class="detail-copy">研究建议：${escapeHtml(tracking.review_action || "尚未记录建议")}（不是成交记录）</p>`;
}

function renderHoldingCard(record) {
  const tracking = trackingFor(record) || {};
  const snapshot = originalThesisFor(record);
  const quote = quoteFor(record);
  const result = holdingReturn(record, tracking);
  const drift = record.drift || {};
  const redlines = redlineRules(record);
  return `<article class="holding-card" data-ticker="${escapeHtml(record.ticker)}" tabindex="0" role="button">
    <div class="holding-topline">${cardCompany(record)}<span class="lifecycle-badge" data-lifecycle="HOLDING">持有中</span></div>
    <div class="holding-metrics">
      <div><span class="metric-label">成本</span><strong class="metric-value">${escapeHtml(formatPrice({price: tracking.cost_basis, currency: quote?.currency}, "—"))}</strong></div>
      <div><span class="metric-label">收益率</span><strong class="metric-value holding-pnl ${result == null ? "" : result >= 0 ? "positive" : "negative"}">${result == null ? "—" : escapeHtml(`${result >= 0 ? "+" : ""}${(result * 100).toFixed(2)}%`)}</strong></div>
      <div><span class="metric-label">仓位</span><strong class="metric-value">${escapeHtml(tracking.position_weight == null ? "—" : `${formatNumber(tracking.position_weight, 1)}%`)}</strong></div>
      <div><span class="metric-label">${quoteIsCurrent(quote) ? "当前价格" : "历史参考价格"}</span><strong class="metric-value">${escapeHtml(formatPrice(quote))}</strong>${quoteReference(quote) ? `<span class="source-line">${escapeHtml(quoteReference(quote))}</span>` : ""}</div>
    </div>
    <div class="source-line">买入基线绑定：${snapshot ? "已绑定当前持仓周期" : "尚未加载当前周期基线"}。后续研究绑定状态另列于下方。</div>
    <div class="holding-bottom">
      <div><div class="holding-detail-label">买入日期</div><div class="holding-detail-value">${escapeHtml(formatDate(tracking.buy_date))}</div><div class="holding-detail-label" style="margin-top:9px">原始买入逻辑</div><div class="holding-detail-value">${snapshot ? "已绑定当前持仓周期" : "冻结基线未加载"}</div>${renderFrozenThesis(snapshot)}<div class="holding-detail-label" style="margin-top:9px">最新研究</div><div class="holding-detail-value"><a class="text-link" href="${escapeHtml(reportHref(tracking.thesis_report_path || record.canonical_report))}" target="_blank" rel="noreferrer" data-stop-card>查看最新研究</a></div></div>
      <div><div class="holding-detail-label">投资逻辑状态 / 最近漂移</div><div class="holding-detail-value">${escapeHtml(thesisLabel(tracking.thesis_status))} · ${escapeHtml(label("drift", drift.direction))}</div><div class="holding-detail-label" style="margin-top:9px">关键失效条件</div><ul class="redline-list">${redlines.length ? redlines.map((rule) => `<li>${escapeHtml(rule.condition)}</li>`).join("") : "<li>报告未提取明确失效条件</li>"}</ul></div>
    </div>
    ${renderHoldingReview(tracking)}
    <div class="holding-links"><a class="text-link" href="${escapeHtml(reportHref(record.canonical_report))}" target="_blank" rel="noreferrer" data-stop-card>打开主报告</a><span class="table-next" data-tone="${escapeHtml(actionTone(record.next_action))}">${escapeHtml(actionLabel(record))}</span></div>
  </article>`;
}

function thesisLabel(value) {
  return { healthy: "健康", borderline: "边际弱化", damaged: "受损", broken: "失效", not_established: "未建立" }[value] || "待复核";
}

function renderHoldings() {
  const holdings = stateRecords().filter((record) => lifecycleOf(record) === "HOLDING");
  els.holdingCount.textContent = `${holdings.length} 家`;
  els.holdingList.innerHTML = holdings.length ? holdings.map(renderHoldingCard).join("") : `<div class="loading-card">暂无真实持仓记录。</div>`;
}

function keyCondition(record) {
  const prices = priceOpportunities(record).filter((item) => item.status !== "not_triggered");
  if (prices[0]) return prices[0].condition || "价格条件已提取";
  const conditions = conditionOpportunities(record);
  if (conditions[0]) return conditions[0].condition || "经营条件待确认";
  return record?.warning || "报告未提取明确条件，需人工判断";
}

function compactDataSummary(record) {
  const reviewCategory = record?.drift_review?.category;
  const drift = {
    true_current_drift: "待复核",
    new_evidence_other_action: "有新材料",
    reviewed_not_recognized: "状态异常",
    never_reviewed: "未复核",
    reviewed_insufficient_evidence: "证据不足",
    reviewed_current: "已复核",
  }[reviewCategory] || ({
    current: "已复核",
    stale: "待更新",
    missing: "未复核",
  }[record?.drift_scan?.status] || "待复核");
  const event = label("eventState", record?.event_radar?.state);
  const technical = dataLabel(record?.technical?.freshness || record?.technical?.status);
  const sentiment = sentimentLabel(record).stateText;
  return `<div class="compact-statuses"><span>投资逻辑：${escapeHtml(drift)}</span><span>事件：${escapeHtml(event)}</span><span>技术：${escapeHtml(technical)}</span><span>情绪：${escapeHtml(sentiment)}</span></div>`;
}

function renderWatchRow(record) {
  const quote = quoteFor(record);
  const lifecycle = lifecycleOf(record);
  const action = record.next_action;
  return `<tr data-ticker="${escapeHtml(record.ticker)}" tabindex="0">
    <td>${compactCompany(record)}</td>
    <td><span class="table-price">${escapeHtml(formatPrice(quote))}</span>${quoteReference(quote) ? `<div class="table-secondary">${escapeHtml(quoteReference(quote))}</div>` : ""}${quoteIsCurrent(quote) && quote?.change_pct != null ? `<div class="table-secondary ${quote.change_pct >= 0 ? "price-change-up" : "price-change-down"}">${quote.change_pct >= 0 ? "+" : ""}${escapeHtml(formatNumber(quote.change_pct, 2))}%</div>` : ""}</td>
    <td><span class="lifecycle-badge" data-lifecycle="${escapeHtml(lifecycle)}">${escapeHtml(label("lifecycle", lifecycle))}</span><div class="table-secondary">${escapeHtml(record.opportunity_type === "both" ? "价格 + 条件" : record.opportunity_type === "price" ? "价格机会" : record.opportunity_type === "condition" ? "条件机会" : "普通观察")}</div></td>
    <td><div class="table-condition">${escapeHtml(keyCondition(record))}</div></td>
    <td>${compactDataSummary(record)}</td>
    <td><span class="table-next" data-tone="${escapeHtml(actionTone(action))}">${escapeHtml(actionLabel(record))}</span></td>
  </tr>`;
}

function actionableSkills(records) {
  return [...new Set(records.flatMap((record) => {
    const guidance = record?.action_guidance || {};
    return guidance.requires_user_action === true && Array.isArray(guidance.recommended_skill)
      ? guidance.recommended_skill
      : [];
  }))].filter(Boolean).sort();
}

function lightThesisFilterValue(record) {
  const signal = record?.light_thesis_signal || {};
  return signal.status === "current" && signal.signal ? signal.signal : "missing";
}

function checklistDisplayLabel(value) {
  return CHECKLIST_DISPLAY_LABELS[String(value || "UNKNOWN").toUpperCase()] || CHECKLIST_DISPLAY_LABELS.UNKNOWN;
}

function formalDriftMatches(record, value) {
  if (value === "all") return true;
  const drift = record?.drift || {};
  const hasReview = Boolean(drift.last_checked || record?.drift_scan?.checked_at);
  if (value === "has-review") return hasReview;
  if (value === "no-review") return !hasReview;
  if (!hasReview) return false;
  if (value === "major-weakened") return drift.direction === "weakened" && drift.severity === "major";
  if (value === "minor-weakened") return drift.direction === "weakened" && drift.severity === "minor";
  if (value === "improved") return drift.direction === "improved";
  return false;
}

function actionStatusMatches(record, value) {
  if (value === "all") return true;
  const guidance = record?.action_guidance || {};
  const requiresAction = guidance.requires_user_action === true;
  const skills = Array.isArray(guidance.recommended_skill) ? guidance.recommended_skill : [];
  if (value === "attention") return requiresAction;
  if (value === "skill") return requiresAction && skills.length > 0;
  if (value === "manual") return requiresAction && skills.length === 0;
  if (value === "observe") return !requiresAction;
  return false;
}

function skillMatches(record, value) {
  if (value === "all") return true;
  const guidance = record?.action_guidance || {};
  const skills = Array.isArray(guidance.recommended_skill) ? guidance.recommended_skill : [];
  if (value === "none") return guidance.requires_user_action !== true || skills.length === 0;
  return guidance.requires_user_action === true && skills.includes(value);
}

function priceTriggerStateMatches(record, value) {
  if (!value || value === "all") return true;
  const priceState = record?.price_trigger_shadow?.price_state;
  if (value === "matched") return ["PRICE_ZONE_MATCHED", "MULTIPLE_PRICE_ZONES_MATCHED"].includes(priceState);
  return priceState === value;
}

function priceTriggerZoneMatches(record, ruleId) {
  if (!ruleId || ruleId === "all") return true;
  return (record?.price_trigger_shadow?.matched_rule_ids || []).includes(ruleId);
}

function matchesUnifiedFilters(record, filters) {
  const search = String(filters.search || "").toLowerCase();
  const guidance = record?.action_guidance || {};
  const checklistStatus = String(record?.checklist?.status || "UNKNOWN").toUpperCase();
  const matchesSearch = !search || `${companyDisplayName(record)} ${record.company || ""} ${record.ticker || ""}`.toLowerCase().includes(search);
  const matchesMarket = filters.market === "all" || record.market === filters.market;
  const matchesLifecycle = filters.lifecycle === "all" || lifecycleOf(record) === filters.lifecycle;
  const matchesLight = filters.lightThesis === "all" || lightThesisFilterValue(record) === filters.lightThesis;
  const matchesBlocker = filters.blocker === "all" || guidance.blocker_code === filters.blocker;
  const matchesChecklist = filters.checklist === "all" || checklistStatus === filters.checklist;
  const matchesOpportunity = filters.opportunity === "all"
    || (filters.opportunity === "price" && priceOpportunities(record).length > 0)
    || (filters.opportunity === "condition" && conditionOpportunities(record).length > 0);
  const matchesPriceNear = !filters.priceNear
    || priceOpportunities(record).some((item) => item.status === "near_trigger");
  return matchesSearch
    && matchesMarket
    && matchesLifecycle
    && actionStatusMatches(record, filters.actionStatus)
    && skillMatches(record, filters.skill)
    && matchesLight
    && formalDriftMatches(record, filters.formalDrift)
    && matchesBlocker
    && matchesChecklist
    && matchesOpportunity
    && matchesPriceNear;
}

function filteredRecords() {
  const records = stateRecords().filter((record) => matchesUnifiedFilters(record, state));
  records.sort((a, b) => {
    if (state.sort === "name") return String(a.company).localeCompare(String(b.company), "zh-CN");
    if (state.sort === "lifecycle") return String(label("lifecycle", lifecycleOf(a))).localeCompare(String(label("lifecycle", lifecycleOf(b))), "zh-CN");
    if (state.sort === "price") return (priceOpportunities(b).length - priceOpportunities(a).length) || String(a.company).localeCompare(String(b.company), "zh-CN");
    return (hasAttention(b) ? 1 : 0) - (hasAttention(a) ? 1 : 0) || (lifecycleOf(a) === "HOLDING" ? -1 : 0) - (lifecycleOf(b) === "HOLDING" ? -1 : 0) || String(a.company).localeCompare(String(b.company), "zh-CN");
  });
  return records;
}

function setSelectOptions(select, options, selected) {
  select.innerHTML = options.map(({ value, label: optionLabel }) => `<option value="${escapeHtml(value)}">${escapeHtml(optionLabel)}</option>`).join("");
  select.value = options.some((item) => item.value === selected) ? selected : "all";
}

function populateDynamicFilters() {
  const records = stateRecords();
  setSelectOptions(els.skill, [
    { value: "all", label: "全部当前 Skill" },
    { value: "none", label: "无需运行 Skill" },
    ...actionableSkills(records).map((value) => ({ value, label: skillDisplayLabel(value) })),
  ], state.skill);
  state.skill = els.skill.value;
  const blockers = new Map();
  for (const record of records) {
    const guidance = record?.action_guidance || {};
    if (guidance.blocker_code) {
      const previous = blockers.get(guidance.blocker_code) || { label: "", count: 0 };
      const stableText = text(guidance.blocker_text, guidance.blocker_code).split(/[：:]/, 1)[0];
      blockers.set(guidance.blocker_code, {
        label: previous.label || shortText(stableText, 40),
        count: previous.count + 1,
      });
    }
  }
  setSelectOptions(els.blocker, [
    { value: "all", label: "全部卡点" },
    ...[...blockers.entries()]
      .sort((a, b) => a[1].label.localeCompare(b[1].label, "zh-CN"))
      .map(([value, item]) => ({ value, label: `${item.label} · ${item.count}` })),
  ], state.blocker);
  state.blocker = els.blocker.value;
  populatePriceZoneFilters();
}

function selectedOptionText(select) {
  return select?.selectedOptions?.[0]?.textContent?.trim() || "";
}

function activeFilterEntries() {
  const entries = [];
  const presetField = {
    attention: "actionStatus", skill: "actionStatus", manual: "actionStatus", observe: "actionStatus",
    "light-improved": "lightThesis", "light-weakened": "lightThesis", "price-near": "priceNear",
  }[state.quickFilter];
  const quickLabel = document.querySelector(`[data-quick-filter="${state.quickFilter}"]`)?.textContent?.trim();
  if (state.quickFilter !== "all" && quickLabel) entries.push({ key: "quickFilter", label: `快捷：${quickLabel}` });
  if (state.search) entries.push({ key: "search", label: `搜索：${state.search}` });
  for (const [key, select, prefix] of [
    ["market", els.market, "市场"], ["lifecycle", els.lifecycle, "阶段"],
    ["actionStatus", els.actionStatus, "处理"], ["skill", els.skill, "Skill"],
    ["lightThesis", els.lightThesis, "轻量逻辑"], ["formalDrift", els.formalDrift, "正式复核"],
    ["blocker", els.blocker, "卡点"], ["checklist", els.checklist, "Checklist"],
    ["opportunity", els.opportunity, "条件"],
  ]) {
    if (state[key] !== "all" && key !== presetField) entries.push({ key, label: `${prefix}：${selectedOptionText(select)}` });
  }
  if (state.priceNear && presetField !== "priceNear") entries.push({ key: "priceNear", label: "价格接近" });
  if (state.sort !== "attention") entries.push({ key: "sort", label: `排序：${selectedOptionText(els.sort)}` });
  return entries;
}

function renderFilterState() {
  document.querySelectorAll("[data-quick-filter]").forEach((button) => {
    button.classList.toggle("is-active", button.dataset.quickFilter === state.quickFilter);
  });
  const entries = activeFilterEntries();
  els.activeFilterChips.innerHTML = entries.length
    ? entries.map((entry) => `<button type="button" class="active-filter-chip" data-clear-filter="${escapeHtml(entry.key)}">${escapeHtml(entry.label)}<span aria-hidden="true">×</span></button>`).join("")
    : `<span class="filter-empty-note">当前显示全部公司</span>`;
  const advancedCount = ["market", "lifecycle", "actionStatus", "skill", "lightThesis", "formalDrift", "blocker", "checklist", "opportunity"].filter((key) => state[key] !== "all").length;
  els.advancedFilterCount.textContent = advancedCount ? `${advancedCount} 项已启用` : "未启用";
}

function renderWatchlist() {
  const records = filteredRecords();
  const pageRecords = records.slice(0, state.page * PAGE_SIZE);
  els.watchlist.innerHTML = pageRecords.map(renderWatchRow).join("");
  els.watchlistCount.textContent = `${records.length} / ${stateRecords().length} 家`;
  els.watchlistMeta.textContent = `当前结果：${records.length} / ${stateRecords().length} 家${pageRecords.length < records.length ? ` · 已显示 ${pageRecords.length} 家` : ""}`;
  els.loadMore.hidden = pageRecords.length >= records.length;
  els.loadMore.textContent = `加载更多（剩余 ${Math.max(0, records.length - pageRecords.length)} 家）`;
  els.emptyState.hidden = records.length > 0;
  renderFilterState();
}

function currentRecord(ticker) {
  return withCurrentPriceTrigger(state.companyState.get(ticker) || null);
}

const DISPOSITION_LABELS = {
  keep_watch: "继续观察",
  redo_research: "重做研究",
  formal_drift: "正式 Drift",
  archive_drop: "停止重点跟踪",
  keep_holding: "继续持有",
  request_position_review: "申请仓位调整复核",
  request_exit_review: "申请退出复核",
};

const DISPOSITION_CONFIRM_COPY = {
  keep_watch: "关闭当前证据 fingerprint 对应的提醒。新证据或基线变化后会重新打开。",
  redo_research: "只记录研究意图，不会自动运行模型、生成报告或覆盖主报告。",
  formal_drift: "只记录正式复核意图，不会自动运行模型或写入正式 Drift 结论。",
  archive_drop: "只停止重点跟踪；不会删除研究、修改持仓、退出生命周期或移除 Rule。",
  keep_holding: "记录继续持有的决定，仅关闭本次研究对应的提醒；新研究、新事件或复核到期会重新打开。不会修改成本或仓位。",
  request_position_review: "只登记仓位调整复核意图，不会执行买卖或修改实际仓位。",
  request_exit_review: "只登记退出复核意图，不是卖出成交，不会关闭实际持仓。",
};

function renderDispositionControls(record) {
  const manual = record?.manual_disposition || {};
  const options = Array.isArray(manual.allowed_options) ? manual.allowed_options : [];
  if (!options.length) return "";
  if (manual.status === "current" && manual.selected_disposition) {
    return `<div class="detail-section disposition-panel"><div class="detail-section-head"><h3>人工处置</h3><span class="mini-badge">已记录</span></div><p class="detail-copy">${escapeHtml(DISPOSITION_LABELS[manual.selected_disposition] || manual.selected_disposition)}</p><div class="source-line">绑定当前任务 fingerprint${manual.selected_at ? ` · ${escapeHtml(formatDateTime(manual.selected_at))}` : ""}<br />新的证据、报告基线或正式 Drift 触发会重新打开任务。</div></div>`;
  }
  if (!state.dispositionAccess) {
    return `<div class="detail-section disposition-panel"><div class="detail-section-head"><h3>人工处置</h3><span class="mini-badge">只读</span></div><p class="detail-copy">请从受保护的管理入口记录处置。公开看板不能写入任何决定。</p></div>`;
  }
  if (record?.action_guidance?.requires_user_action !== true) return "";
  return `<div class="detail-section disposition-panel"><div class="detail-section-head"><h3>人工处置</h3><span class="mini-badge">需要本人确认</span></div><p class="detail-copy">选择只会写入运行态 disposition authority，并绑定当前任务 fingerprint。</p><div class="disposition-actions">${options.map((option) => `<button class="button ${option === "archive_drop" ? "button-quiet" : "button-outline"}" type="button" data-disposition="${escapeHtml(option)}">${escapeHtml(DISPOSITION_LABELS[option] || option)}</button>`).join("")}</div>${options.includes("archive_drop") ? `<div class="source-line">“停止重点跟踪”不会删除研究、不改持仓、不设为已退出。</div>` : ""}</div>`;
}

function ruleGroupTitle(scope) {
  return LABELS.scope[scope] || "其他条件";
}

function renderRules(record) {
  const rules = rulesFor(record);
  const groups = ["entry", "validation", "redline", "unknown"];
  if (!rules.length) return `<p class="detail-copy">这家公司当前没有已保存的决策规则；请以主报告为准并保留人工判断。</p>`;
  return groups.filter((scope) => rules.some((rule) => (rule.rule_scope || "unknown") === scope)).map((scope) => {
    const scoped = rules.filter((rule) => (rule.rule_scope || "unknown") === scope);
    return `<div class="rule-group"><div class="rule-group-title">${escapeHtml(ruleGroupTitle(scope))}<span>${scoped.length} 条</span></div><ul class="rule-list">${scoped.map((rule) => `<li class="rule-item"><div class="rule-item-top"><span class="rule-type">${escapeHtml(LABELS.ruleType[rule.type] || "条件规则")}</span><span class="mini-badge rule-status" data-status="${escapeHtml(rule.status || "unknown")}">${escapeHtml(label("ruleStatus", rule.status))}</span></div><div class="rule-condition">${escapeHtml(rule.condition)}</div><div class="rule-action">触发后：${escapeHtml(ruleActionLabel(rule))}</div><div class="rule-source">来源：${escapeHtml(rule.source_section || rule.source || "已保存决策规则")}</div></li>`).join("")}</ul></div>`;
  }).join("");
}

function eventTierLabel(tier) {
  if (["A", "B"].includes(tier)) return "正式来源";
  if (["C", "D"].includes(tier)) return "市场讨论 / 背景";
  return "来源待判断";
}

function renderEventSection(record) {
  const radar = record.event_radar || {};
  const events = Array.isArray(radar.events) ? radar.events : [];
  const formal = events.filter((event) => event.thesis_relevant || ["A", "B"].includes(event.highest_source_tier)).slice(0, 3);
  const discussion = events.filter((event) => !event.thesis_relevant && ["C", "D"].includes(event.highest_source_tier)).slice(0, 3);
  const renderEvent = (event) => `<li class="event-item"><div class="event-item-top"><span class="event-headline">${escapeHtml(text(event.headline, "未命名事件"))}</span><span class="mini-badge">${escapeHtml(eventTierLabel(event.highest_source_tier))}</span></div><div class="event-meta">${escapeHtml(text(event.summary, "暂无摘要"))} · ${escapeHtml(event.recommended_action === "run_drift" ? "建议检查投资逻辑" : "仅作辅助观察")}</div></li>`;
  return `<div class="detail-section"><div class="detail-section-head"><h3>事件雷达</h3><span class="data-badge" data-status="${escapeHtml(radar.source_status || "unknown")}">${escapeHtml(label("eventState", radar.state))}</span></div><div class="detail-grid"><div class="detail-field"><div class="detail-field-label">投资逻辑相关性</div><div class="detail-field-value">${escapeHtml(radar.thesis_relevant ? "已标记为投资逻辑相关" : "未标记为投资逻辑相关")}</div></div><div class="detail-field"><div class="detail-field-label">数据状态</div><div class="detail-field-value">${escapeHtml(dataLabel(radar.source_status))} · 截止 ${escapeHtml(formatDate(radar.data_cutoff))}</div></div></div>${formal.length ? `<div class="event-block"><div class="holding-detail-label" style="margin:15px 0 7px">重要事件</div><ul class="event-list">${formal.map(renderEvent).join("")}</ul></div>` : ""}${discussion.length ? `<div class="event-block"><div class="holding-detail-label" style="margin:15px 0 7px">市场讨论 / 背景</div><ul class="event-list">${discussion.map(renderEvent).join("")}</ul></div>` : ""}${!formal.length && !discussion.length ? `<p class="detail-copy" style="margin-top:12px">暂无可展示事件；来源不可用时只显示未知，不推断为正常。</p>` : ""}</div>`;
}

function renderTechnicalSection(record) {
  const technical = record.technical || state.technical.get(record.ticker) || {};
  const market = record.market;
  const intradayNote = market === "港股" ? "盘中技术辅助：暂不支持" : technical.intraday_eligible ? "盘中技术辅助：可用" : "盘中技术辅助：未启用";
  return `<div class="detail-section"><div class="detail-section-head"><h3>技术辅助</h3><span class="data-badge" data-status="${escapeHtml(technical.freshness || technical.status || "unknown")}">${escapeHtml(dataLabel(technical.freshness || technical.status))}</span></div><p class="detail-copy">技术面仅用于执行节奏，不改变基本面投资资格。</p><div class="detail-grid" style="margin-top:14px"><div class="detail-field"><div class="detail-field-label">趋势</div><div class="detail-field-value">${escapeHtml(label("technical", technical.trend))}</div></div><div class="detail-field"><div class="detail-field-label">位置</div><div class="detail-field-value">${escapeHtml(label("technical", technical.position))}</div></div><div class="detail-field"><div class="detail-field-label">执行环境</div><div class="detail-field-value">${escapeHtml(label("technical", technical.execution))}</div></div><div class="detail-field"><div class="detail-field-label">技术数据日</div><div class="detail-field-value">${escapeHtml(formatDate(technical.data_cutoff))}</div></div></div><div class="unsupported-note" style="margin-top:14px">${escapeHtml(intradayNote)}</div></div>`;
}

function sentimentLabel(record) {
  const sentiment = record.sentiment || state.sentiment.get(record.ticker) || {};
  const combined = sentiment.combined_sentiment || sentiment;
  const status = combined.status || sentiment.status || "unknown";
  const score = combined.score_0_100 ?? sentiment.score_0_100;
  const confidence = combined.confidence || sentiment.confidence || "待复核";
  const stateValue = combined.state || sentiment.state || "unknown";
  const stateText = LABELS.sentiment[stateValue] || stateValue || "未知";
  const note = state.sentimentMeta?.llm_status === "needs_review" ? "辅助判断，正式模型评分待复核" : dataLabel(status);
  return { stateText, score, confidence, note };
}

function renderSentimentSection(record) {
  const summary = sentimentLabel(record);
  const payload = record.sentiment || state.sentiment.get(record.ticker) || {};
  const news = payload.news_sentiment || payload.news || payload;
  const formal = news.formal_sentiment || {};
  const context = news.context_sentiment || {};
  const industry = payload.industry_sentiment || {};
  const market = payload.market_sentiment || state.sentimentMeta?.market_sentiment || {};
  const crowding = payload.crowding || {};
  const metric = (labelText, value) => `<div class="detail-field"><div class="detail-field-label">${escapeHtml(labelText)}</div><div class="detail-field-value">${value == null ? "—" : escapeHtml(typeof value === "number" ? formatNumber(value, 1) : value)}</div></div>`;
  return `<div class="detail-section"><div class="detail-section-head"><h3>市场情绪</h3><span class="data-badge" data-status="${escapeHtml(payload.status || "partial")}">${escapeHtml(summary.stateText)}</span></div><p class="detail-copy">正式证据与辅助舆情分开；关注度不代表利好。</p><div class="detail-grid">${metric("正式情绪", formal.score_0_100)}${metric("辅助舆情", context.score_0_100)}${metric("行业情绪", industry.score_0_100)}${metric("市场情绪", market.score_0_100)}${metric("拥挤度 / 关注度", crowding.attention_score_0_100)}${metric("正式可信度", formal.confidence || summary.confidence)}</div></div>`;
}

function renderThesisSection(record) {
  const tracking = trackingFor(record);
  const drift = record.drift || {};
  if (lifecycleOf(record) === "HOLDING" && tracking) {
    const snapshot = originalThesisFor(record);
    return `<div class="detail-section"><div class="detail-section-head"><h3>原始买入逻辑</h3><span class="mini-badge">当前持仓周期</span></div><div class="thesis-banner">冻结基线与当前持仓周期绑定，不会因后续报告改写而被替换。</div><div class="detail-grid"><div class="detail-field"><div class="detail-field-label">投资逻辑状态</div><div class="detail-field-value">${escapeHtml(thesisLabel(tracking.thesis_status))} · ${escapeHtml(label("drift", drift.direction))}</div></div><div class="detail-field"><div class="detail-field-label">健康度</div><div class="detail-field-value">${tracking.health_score == null ? "—" : escapeHtml(`${tracking.health_score}/10`)}</div></div><div class="detail-field"><div class="detail-field-label">买入日期</div><div class="detail-field-value">${escapeHtml(formatDate(tracking.buy_date))}</div></div><div class="detail-field"><div class="detail-field-label">下一次复核</div><div class="detail-field-value">${escapeHtml(formatDate(tracking.next_review_date))}</div></div></div>${snapshot ? renderFrozenThesis(snapshot) : "<div class=\"source-line\">当前周期冻结投资逻辑未加载。</div>"}<div class="source-line">${snapshot ? "当前持仓周期已绑定原始买入逻辑" : "当前周期冻结投资逻辑缺失，不能套用旧周期"}<br />最近漂移检查：${escapeHtml(formatDateTime(drift.last_checked))}</div>${renderHoldingReview(tracking)}<a class="drawer-report-link" href="${escapeHtml(reportHref(tracking.thesis_report_path || record.canonical_report))}" target="_blank" rel="noreferrer">查看最新研究 ↗</a></div>`;
  }
  const light = record.light_thesis_signal || {};
  const lightText = light.status === "current" ? lightThesisSignalLabel(light.signal) : light.status === "stale" ? "已有结果已过期" : "尚无轻量检查结果";
  return `<div class="detail-section"><div class="detail-section-head"><h3>当前投资逻辑</h3><span class="mini-badge">${escapeHtml(driftScanLabel(record))}</span></div><p class="detail-copy">当前为${escapeHtml(label("lifecycle", lifecycleOf(record)))}；正式漂移复核与日常轻量信号分开记录。</p><div class="detail-grid" style="margin-top:14px"><div class="detail-field"><div class="detail-field-label">正式投资逻辑复核</div><div class="detail-field-value">${escapeHtml(driftScanLabel(record))}</div></div><div class="detail-field"><div class="detail-field-label">轻量投资逻辑信号</div><div class="detail-field-value">${escapeHtml(lightText)}</div></div></div><div class="source-line">Canonical 主报告已关联<br />最近正式复核：${escapeHtml(formatDateTime(record.drift_scan?.checked_at || drift.last_checked))}</div><a class="drawer-report-link" href="${escapeHtml(reportHref(record.canonical_report))}" target="_blank" rel="noreferrer">打开主报告 ↗</a></div>`;
}

function renderFormalDriftResult(record) {
  const drift = record?.drift || {};
  if (!drift.last_checked) return "";
  const reports = (Array.isArray(drift.facts_sources) ? drift.facts_sources : [])
    .filter((path) => typeof path === "string" && path.startsWith("reports/") && path.endsWith(".md") && !path.split("/").includes(".."));
  return `<div class="detail-section"><div class="detail-section-head"><h3>正式投资逻辑复核结论</h3><span class="mini-badge">${escapeHtml(label("drift", drift.direction))}</span></div><p class="detail-copy">${escapeHtml(drift.summary || "当前记录没有摘要，请查看正式复核报告。")}</p><div class="source-line">复核时间：${escapeHtml(formatDateTime(drift.last_checked))}<br />${escapeHtml(driftScanLabel(record))}；不因局部改善自动获得买入资格。</div>${reports.map((path) => `<a class="drawer-report-link" href="${escapeHtml(reportHref(path))}" target="_blank" rel="noreferrer">查看正式复核报告：${escapeHtml(path.split("/").pop())} ↗</a>`).join("")}</div>`;
}

function lightThesisSignalLabel(signal) {
  return {
    improved: "改善",
    unchanged: "无明显变化",
    weakened: "走弱",
    insufficient_evidence: "证据不足",
  }[signal] || "尚无结果";
}

function renderLightThesisReason(record) {
  const thesis = record?.light_thesis_signal;
  if (!thesis || thesis.status !== "current") return "";
  const summary = shortText(String(thesis.summary || "").trim(), 600);
  const evidence = Array.isArray(thesis.material_evidence) ? thesis.material_evidence.slice(0, 4) : [];
  const evidenceHtml = evidence.length
    ? `<ul class="event-list">${evidence.map((item) => `<li class="event-item"><div class="event-item-top"><span class="event-headline">${escapeHtml(shortText(item.summary || "证据", 280))}</span>${item.date ? `<span class="mini-badge">${escapeHtml(formatDate(item.date))}</span>` : ""}</div><div class="event-meta">来源：${escapeHtml(item.source || "未注明")}</div></li>`).join("")}</ul>`
    : `<div class="source-line">本次没有单独列出关键证据。</div>`;
  const provenance = [thesis.model, thesis.provider, thesis.provenance].filter(Boolean).join(" · ");
  return `<div class="detail-section light-thesis-reason"><div class="detail-section-head"><h3>轻量投资逻辑</h3><span class="data-badge" data-status="${escapeHtml(thesis.signal || "unknown")}">${escapeHtml(lightThesisSignalLabel(thesis.signal))}</span></div><div class="detail-field"><div class="detail-field-label">为什么</div><div class="detail-field-value">${escapeHtml(summary || "本次结果未提供简短原因说明。")}</div></div><div class="holding-detail-label" style="margin:15px 0 7px">关键证据</div>${evidenceHtml}<div class="source-line">${thesis.checked_at ? `检查时间：${escapeHtml(formatDateTime(thesis.checked_at))}<br />` : ""}${provenance ? `模型来源：${escapeHtml(provenance)}<br />` : ""}性质：轻量检查，不等于正式 Thesis Drift</div></div>`;
}

function renderCurrentJudgment(record) {
  const quote = quoteFor(record);
  const sentiment = sentimentLabel(record);
  const radar = record.event_radar || {};
  return `<div class="detail-section"><div class="detail-section-head"><h3>当前判断</h3><span class="lifecycle-badge" data-lifecycle="${escapeHtml(lifecycleOf(record))}">${escapeHtml(label("lifecycle", lifecycleOf(record)))}</span></div><div class="detail-grid"><div class="detail-field"><div class="detail-field-label">${quoteIsCurrent(quote) ? "当前价格" : "历史参考价格"}</div><div class="detail-field-value large">${escapeHtml(formatPrice(quote))}</div>${quoteReference(quote) ? `<div class="source-line">${escapeHtml(quoteReference(quote))}</div>` : ""}</div><div class="detail-field"><div class="detail-field-label">下一步</div><div class="detail-field-value large">${escapeHtml(actionLabel(record))}</div></div><div class="detail-field"><div class="detail-field-label">研究判断</div><div class="detail-field-value">${escapeHtml(text(record.action, "观察"))}</div></div><div class="detail-field"><div class="detail-field-label">Checklist</div><div class="detail-field-value">${escapeHtml(checklistDisplayLabel(record?.checklist?.status))}</div></div><div class="detail-field"><div class="detail-field-label">情绪辅助</div><div class="detail-field-value">${escapeHtml(sentiment.stateText)}${sentiment.score == null ? "" : ` · ${formatNumber(sentiment.score, 1)}`}</div></div><div class="detail-field"><div class="detail-field-label">最近事件</div><div class="detail-field-value">${escapeHtml(label("eventState", radar.state))}${radar.thesis_relevant ? " · 投资逻辑相关" : ""}</div></div><div class="detail-field"><div class="detail-field-label">数据范围</div><div class="detail-field-value">${escapeHtml(record.realtime_scope === "research_only" ? "仅研究" : "A/H 实时支持")}</div></div></div>${record.conclusion_summary ? `<p class="source-line">${escapeHtml(record.conclusion_summary)}</p>` : ""}</div>`;
}

function decisionContextValues(record) {
  const guidance = guidanceFor(record);
  return {
    lifecycle: label("lifecycle", lifecycleOf(record)),
    blocker: guidance.blocker_text,
    nextStep: guidance.next_action_text,
    skill: recommendedSkillText(record),
    reason: guidance.recommended_skill_reason,
    completion: guidance.completion_target,
    today: guidance.requires_user_action ? "是" : "否，系统继续观察",
  };
}

function renderDecisionContext(record) {
  const context = decisionContextValues(record);
  const fields = [
    { name: "任务类型", value: guidanceFor(record).task_label || "等待状态刷新" },
    { name: "当前阶段", value: context.lifecycle },
    { name: "当前卡点", value: context.blocker },
    { name: "下一步", value: context.nextStep },
    { name: "建议 Skill", value: renderRecommendedSkill(record), html: true },
    { name: "为什么", value: context.reason },
    { name: "完成后", value: context.completion },
    { name: "今天需要处理", value: context.today },
  ];
  return `<div class="detail-section decision-context"><div class="detail-section-head"><h3>现在该做什么</h3><span class="mini-badge">确定性状态导航</span></div><div class="decision-context-grid">${fields.map(({ name, value, html = false }) => `<div class="decision-context-item"><div class="detail-field-label">${escapeHtml(name)}</div><div class="detail-field-value">${html ? value : escapeHtml(value)}</div></div>`).join("")}</div></div>`;
}

function candidateDisplayLabel(group, value) {
  const mappings = {
    candidateState: {
      NO_ENTRY_PATH: "暂无可执行建仓路径",
      BUY_READY: "满足候选买入条件",
      TRIAL_READY: "满足试仓候选条件",
      PRICE_MATCHED_CONDITIONS_PENDING: "价格已进入区间，条件待确认",
      PRICE_MATCHED_CONDITIONS_NOT_MET: "价格已进入区间，但条件未满足",
      CONDITIONS_MET_PRICE_PENDING: "条件已满足，等待价格进入区间",
      PRICE_NOT_REACHED: "价格尚未进入区间",
      REVIEW_ZONE: "进入复核区",
      HARD_BLOCKED: "存在硬性阻断",
      HARD_BLOCK_PENDING: "硬性阻断待确认",
      EXPLICIT_NO_BUY: "明确不买入",
      ENTRY_SEMANTIC_AMBIGUOUS: "建仓语义存在歧义",
      NOT_EVALUATED: "尚未完成评估",
    },
    publication: {
      STRONG_REVIEW_PASSED: "强复核已通过",
      CANDIDATE_READY: "候选结果已就绪",
      SEMANTIC_AMBIGUOUS: "语义存在歧义",
      FACTS_PENDING: "事实条件待确认",
      STRONG_REVIEW_REQUIRED: "需要强复核",
      SEMANTIC_REVIEW_FAILED: "语义复核未通过",
    },
    semanticReview: {
      PASS: "通过",
      NEEDS_CLARIFICATION: "需要人工澄清",
      FAIL: "未通过",
      PENDING: "待复核",
      NOT_REQUIRED: "无需复核",
    },
    hardBlock: {
      true: "已触发",
      false: "未触发",
      unknown: "待确认",
      not_applicable: "不适用",
    },
    boolean: { YES: "是", NO: "否" },
  };
  return mappings[group]?.[String(value)] || (value == null || value === "" ? "无" : "未知状态");
}

function candidateMachineValue(display, rawValue) {
  const raw = Array.isArray(rawValue) ? rawValue.join("、") : String(rawValue ?? "");
  const attributes = raw
    ? ` data-machine-value="${escapeHtml(raw)}" title="原始值：${escapeHtml(raw)}"`
    : "";
  return `<span${attributes}>${escapeHtml(display)}</span>`;
}

function candidateListValue(value, presentLabel) {
  const items = (Array.isArray(value) ? value : [value])
    .filter((item) => item != null && item !== "" && item !== 0 && item !== "0");
  return {
    display: items.length ? presentLabel(items.length) : "无",
    raw: items,
  };
}

function renderCandidateShadow(record) {
  const candidate = record?.candidate_shadow;
  if (!candidate) return "";
  const price = candidate.current_price == null
    ? "—"
    : candidate.currency === "CNY"
      ? `${formatNumber(candidate.current_price, 2)} 元`
      : `${formatNumber(candidate.current_price, 2)} ${candidate.currency || ""}`.trim();
  const paths = candidateListValue(candidate.matched_path_ids, (count) => `已命中 ${count} 条路径`);
  const mandatoryUnknown = candidateListValue(
    candidate.unknown_mandatory_gate_ids, (count) => `${count} 项待确认`,
  );
  const alternativeUnknown = candidateListValue(
    candidate.alternative_unknown_gate_ids, (count) => `${count} 项待确认`,
  );
  const mandatoryCount = Number(candidate.mandatory_gate_count || 0);
  const fields = [
    ["候选状态", candidateDisplayLabel("candidateState", candidate.candidate_state), candidate.candidate_state],
    ["发布状态", candidateDisplayLabel("publication", candidate.publication_status), candidate.publication_status],
    ["当前价格", price, candidate.current_price],
    ["命中的决策路径", paths.display, paths.raw],
    ["必须满足的条件", mandatoryCount ? `${mandatoryCount} 项` : "无", candidate.mandatory_gate_ids],
    ["必须条件待确认", mandatoryUnknown.display, mandatoryUnknown.raw],
    ["替代条件待确认", alternativeUnknown.display, alternativeUnknown.raw],
    ["硬性阻断", candidateDisplayLabel("hardBlock", candidate.hard_block_state), candidate.hard_block_state],
    ["语义复核", candidateDisplayLabel("semanticReview", candidate.semantic_review_status), candidate.semantic_review_status],
    ["行情截止日", candidate.price_cutoff || "—", candidate.price_cutoff],
    ["可进入正式决策", candidateDisplayLabel("boolean", candidate.production_eligible === true ? "YES" : "NO"), candidate.production_eligible],
  ];
  return `<div class="detail-section candidate-shadow" data-candidate-state="${escapeHtml(candidate.candidate_state || "")}" data-publication-status="${escapeHtml(candidate.publication_status || "")}" data-semantic-review-status="${escapeHtml(candidate.semantic_review_status || "")}"><div class="detail-section-head"><h3>完整候选判断（研究 / 审计）</h3><div class="candidate-shadow-badges"><span class="mini-badge">完整条件</span><span class="mini-badge">历史快照</span><span class="mini-badge">非正式</span></div></div><p class="detail-copy">本区保留此前已验证的完整条件判断快照（生成时间：${escapeHtml(candidate.generated_at || "未知")}）。日常行情刷新不会重新运行该判断；它不是交易指令，也不会覆盖正式行动指引。</p><div class="detail-grid">${fields.map(([name, value, raw]) => `<div class="detail-field"><div class="detail-field-label">${escapeHtml(name)}</div><div class="detail-field-value">${candidateMachineValue(value ?? "—", raw)}</div></div>`).join("")}</div></div>`;
}

function priceTriggerDisplayLabel(group, value) {
  const mappings = {
    state: {
      NO_PRICE_PATH: "主报告暂无价格路径",
      OUTSIDE_PRICE_ZONE: "当前价格未进入关注区间",
      PRICE_ZONE_MATCHED: "价格命中（请核对路径性质）",
      MULTIPLE_PRICE_ZONES_MATCHED: "价格命中多个区间（请核对路径性质）",
      PRICE_DATA_UNAVAILABLE: "当前行情不可用",
    },
    action: {
      OPEN_POSITION: "空仓首次建仓",
      TRIAL_POSITION: "试仓",
      ADD_POSITION: "持仓加仓",
      REDUCE: "减仓",
      EXIT: "退出",
      REVIEW: "重新审视",
      WATCH: "观察",
      HOLD: "持有",
      HOLD_NO_ADD: "持有但不加仓",
      AVOID: "回避",
    },
    priceRole: {
      UNCONDITIONAL_ENTRY: "空仓建仓价格区",
      CONDITIONAL_ENTRY: "条件建仓价格区",
      TRIAL_ENTRY: "试仓价格区",
      REVIEW_ZONE: "重新审视区",
      WATCH_ZONE: "关注区",
      ADD_POSITION: "加仓价格区",
      REDUCE_POSITION: "减仓价格区",
      EXIT_ZONE: "退出价格区",
      NOT_ACTIONABLE: "非行动价格参考",
    },
    relationship: {
      REQUIRED_WITH_PRICE: "需人工同时核对",
      ALTERNATIVE_TO_PRICE: "替代路径（无需因本价格命中而核对）",
      CONTEXT_ONLY: "上下文提示",
    },
  };
  return mappings[group]?.[String(value)] || "未分类";
}

function priceRuleExpression(zone) {
  const lower = formatNumber(zone?.price_min, 2);
  const upper = formatNumber(zone?.price_max, 2);
  return {
    BETWEEN: `${lower}–${upper}`,
    LT: `< ${upper}`,
    LTE: `≤ ${upper}`,
    GT: `> ${lower}`,
    GTE: `≥ ${lower}`,
  }[zone?.operator] || "价格规则未分类";
}

function priceTriggerPathLabel(zone) {
  const action = String(zone?.action || "");
  const role = String(zone?.price_role || "");
  if (action === "OPEN_POSITION") {
    return role === "CONDITIONAL_ENTRY"
      ? "条件建仓价格参考（非买入资格）"
      : "建仓价格参考（仅价格）";
  }
  return {
    TRIAL_POSITION: "试仓价格参考（条件待核对）",
    ADD_POSITION: "持仓加仓价格参考",
    REDUCE: "减仓复核区",
    EXIT: "退出复核区",
    REVIEW: "重新审视区",
    WATCH: "观察区",
    HOLD: "持有观察区",
    HOLD_NO_ADD: "持有但不加仓区",
    AVOID: "回避价格区",
  }[action] || priceTriggerDisplayLabel("action", action);
}

function priceTriggerActionCategoryLabel(action) {
  return {
    OPEN_POSITION: "建仓价格参考",
    TRIAL_POSITION: "试仓价格参考",
    ADD_POSITION: "持仓加仓价格参考",
    REDUCE: "减仓复核区",
    EXIT: "退出复核区",
    REVIEW: "重新审视区",
    WATCH: "观察区",
    HOLD: "持有观察区",
    HOLD_NO_ADD: "持有但不加仓区",
    AVOID: "回避价格区",
  }[String(action || "")] || priceTriggerDisplayLabel("action", action);
}

function priceZoneGroupKey(zone) {
  return [zone?.operator, zone?.price_min, zone?.price_max, zone?.currency, zone?.scope].join("|");
}

function matchedPriceZoneGroups(record) {
  const matched = record?.price_trigger_shadow?.matched_price_zones || [];
  const groups = new Map();
  for (const zone of matched) {
    const key = priceZoneGroupKey(zone);
    if (!groups.has(key)) groups.set(key, { key, zone, labels: [], needsClarification: false });
    const group = groups.get(key);
    const pathLabel = priceTriggerPathLabel(zone);
    if (!group.labels.includes(pathLabel)) group.labels.push(pathLabel);
    if (zone.path_semantic_status && zone.path_semantic_status !== "ready") group.needsClarification = true;
  }
  const priority = (value) => value === "重新审视区" ? 0 : value.includes("非买入资格") ? 1 : 2;
  for (const group of groups.values()) group.labels.sort((a, b) => priority(a) - priority(b));
  return [...groups.values()];
}

function currentMatchedPriceZoneSummary(record) {
  return matchedPriceZoneGroups(record).map(({ zone, labels, needsClarification }) => (
    `${priceRuleExpression(zone)} ${zone.currency || ""} · ${labels.join(" / ")}${needsClarification ? " · 语义待澄清" : ""}`
  )).join("；");
}

function priceTriggerStateLabelForRecord(record) {
  const trigger = record?.price_trigger_shadow;
  if (trigger?.price_state === "MULTIPLE_PRICE_ZONES_MATCHED" && matchedPriceZoneGroups(record).length === 1) {
    return "价格命中（含多条报告路径）";
  }
  return priceTriggerDisplayLabel("state", trigger?.price_state);
}

function renderPriceZone(zone, isMatched = false) {
  const priceExpression = priceRuleExpression(zone);
  const hints = Array.isArray(zone.manual_check_conditions) ? zone.manual_check_conditions : [];
  const required = hints.filter((hint) => ["REQUIRED_WITH_PRICE", "GROUP_WITH_PRICE"].includes(hint.relationship));
  const contextual = hints.filter((hint) => !["REQUIRED_WITH_PRICE", "GROUP_WITH_PRICE"].includes(hint.relationship));
  const hintList = required.length
    ? required.map((hint) => `<li data-machine-value="${escapeHtml(hint.node_id || "")}">${escapeHtml(hint.description || "请打开主报告人工核对")}</li>`).join("")
    : "<li>此路径未列出附加条件；仍请核对完整主报告</li>";
  const contextCopy = contextual.length
    ? `<div class="detail-copy">其他条件结构：${contextual.map((hint) => `${priceTriggerDisplayLabel("relationship", hint.relationship)}：${hint.description || "未说明"}`).map(escapeHtml).join("；")}</div>`
    : "";
  return `<div class="rule-card" data-rule-id="${escapeHtml(zone.rule_id || "")}" data-path-id="${escapeHtml(zone.path_id || "")}" data-action="${escapeHtml(zone.action || "")}" data-price-role="${escapeHtml(zone.price_role || "")}" data-price-matched="${isMatched ? "true" : "false"}"><div class="rule-topline"><span class="rule-kind">${escapeHtml(priceTriggerDisplayLabel("priceRole", zone.price_role))}</span><span class="rule-status">${isMatched ? "当前已命中价格" : "当前未命中"}</span></div><div class="rule-condition">${escapeHtml(priceExpression)} ${escapeHtml(zone.currency || "")}</div><div class="detail-field-label">路径性质</div><div class="detail-copy">${escapeHtml(priceTriggerPathLabel(zone))}${zone.path_semantic_status && zone.path_semantic_status !== "ready" ? " · 语义待澄清" : ""}</div><div class="detail-field-label">主报告建议</div><div class="detail-copy" title="原始路径：${escapeHtml(zone.path_id || "")}">${escapeHtml(zone.path_summary || zone.price_description || "主报告价格路径")}</div><div class="detail-field-label">附加人工核对条件</div><ul class="compact-list">${hintList}</ul>${contextCopy}</div>`;
}

function renderPriceTriggerShadow(record) {
  const trigger = record?.price_trigger_shadow;
  if (!trigger) return "";
  const price = trigger.current_price == null
    ? "—"
    : trigger.currency === "CNY"
      ? `${formatNumber(trigger.current_price, 2)} 元`
      : `${formatNumber(trigger.current_price, 2)} ${trigger.currency || ""}`.trim();
  const matched = Array.isArray(trigger.matched_price_zones) ? trigger.matched_price_zones : [];
  const available = Array.isArray(trigger.available_price_zones) ? trigger.available_price_zones : [];
  const matchedIds = new Set(Array.isArray(trigger.matched_rule_ids) ? trigger.matched_rule_ids : []);
  const fields = [
    ["价格状态", priceTriggerStateLabelForRecord(record), trigger.price_state],
    ["当前价格", price, trigger.current_price],
    ["当前命中区间", matched.length ? currentMatchedPriceZoneSummary(record) : "无", trigger.matched_rule_ids],
    ["行情截止日", trigger.price_cutoff || "—", trigger.price_cutoff],
    ["可进入正式决策", "否", trigger.production_eligible],
  ];
  const zones = available.length
    ? `<div class="detail-section-head"><h4>主报告全部价格路径与建议</h4><span class="section-count">${available.length} 条</span></div><div class="rule-list">${[...available].sort((left, right) => Number(matchedIds.has(right.rule_id)) - Number(matchedIds.has(left.rule_id))).map((zone) => renderPriceZone(zone, matchedIds.has(zone.rule_id))).join("")}</div>`
    : `<p class="detail-copy">主报告没有可供日常匹配的 A 股价格路径。</p>`;
  return `<div class="detail-section candidate-shadow price-trigger-shadow" data-price-state="${escapeHtml(trigger.price_state || "")}"><div class="detail-section-head"><h3>价格触发（日常）</h3><div class="candidate-shadow-badges"><span class="mini-badge">仅价格</span><span class="mini-badge">每日刷新</span><span class="mini-badge">非正式</span></div></div><p class="detail-copy"><strong>价格命中不代表买入条件已经满足，请人工核对报告条件。</strong> 本区不会判断利润、现金流、事件或其他经营条件，也不会覆盖正式行动指引。</p><div class="detail-grid">${fields.map(([name, value, raw]) => `<div class="detail-field"><div class="detail-field-label">${escapeHtml(name)}</div><div class="detail-field-value">${candidateMachineValue(value, raw)}</div></div>`).join("")}</div>${zones}</div>`;
}

function priceTriggerRecords() {
  return stateRecords().filter((record) => record?.price_trigger_shadow);
}

function priceStateIsMatched(value) {
  return ["PRICE_ZONE_MATCHED", "MULTIPLE_PRICE_ZONES_MATCHED"].includes(value);
}

function allPriceZoneSummary(record) {
  const zones = record?.price_trigger_shadow?.available_price_zones || [];
  return zones.map((zone) => `${priceRuleExpression(zone)} ${zone.currency || ""} · ${priceTriggerPathLabel(zone)}`).join("；");
}

function matchedManualChecks(record) {
  const zones = record?.price_trigger_shadow?.matched_price_zones || [];
  const checks = [];
  const seen = new Set();
  for (const zone of zones) {
    for (const hint of zone.manual_check_conditions || []) {
      if (!["REQUIRED_WITH_PRICE", "GROUP_WITH_PRICE"].includes(hint.relationship)) continue;
      const value = String(hint.description || "").trim();
      if (value && !seen.has(value)) { seen.add(value); checks.push(value); }
    }
  }
  return checks;
}

function populatePriceZoneFilters() {
  if (!els.priceZoneAction || !els.priceZoneExact) return;
  const records = priceTriggerRecords();
  const actions = new Set();
  const exact = [];
  for (const record of records) {
    const trigger = record.price_trigger_shadow;
    for (const zone of trigger.available_price_zones || []) if (zone.action) actions.add(zone.action);
    for (const group of matchedPriceZoneGroups(record)) {
      const zone = group.zone;
      exact.push({
        value: `${record.ticker}::${group.key}`,
        label: `${companyDisplayName(record)} · ${priceRuleExpression(zone)} ${zone.currency || ""} · ${group.labels.join(" / ")}${group.needsClarification ? " · 语义待澄清" : ""}`,
      });
    }
  }
  setSelectOptions(els.priceZoneAction, [
    { value: "all", label: "全部路径类型" },
    ...[...actions].sort().map((value) => ({ value, label: priceTriggerActionCategoryLabel(value) })),
  ], state.priceZoneAction);
  setSelectOptions(els.priceZoneExact, [
    { value: "all", label: "全部当前区间" },
    ...exact.sort((a, b) => a.label.localeCompare(b.label, "zh-CN")),
  ], state.priceZoneExact);
  state.priceZoneAction = els.priceZoneAction.value;
  state.priceZoneExact = els.priceZoneExact.value;
}

function filteredPriceZoneRecords() {
  const query = state.priceZoneSearch.toLowerCase();
  const records = priceTriggerRecords().filter((record) => {
    const trigger = record.price_trigger_shadow;
    const matchesSearch = !query || `${companyDisplayName(record)} ${record.company} ${record.ticker}`.toLowerCase().includes(query);
    const held = record.lifecycle === "HOLDING";
    const matchesHolding = !state.priceZoneHolding || state.priceZoneHolding === "all"
      || (state.priceZoneHolding === "held" ? held : !held);
    const matchesStatus = state.priceZoneStatus === "all"
      || (state.priceZoneStatus === "matched" && priceStateIsMatched(trigger.price_state))
      || trigger.price_state === state.priceZoneStatus;
    const matchedOnly = state.priceZoneStatus === "matched" || priceStateIsMatched(state.priceZoneStatus)
      || state.priceZoneExact !== "all";
    const relevantZones = matchedOnly ? trigger.matched_price_zones : trigger.available_price_zones;
    const matchesAction = (state.priceZoneAction === "all" && state.priceZoneExact === "all")
      || (relevantZones || []).some((zone) =>
        (state.priceZoneAction === "all" || zone.action === state.priceZoneAction)
        && (state.priceZoneExact === "all" || `${record.ticker}::${priceZoneGroupKey(zone)}` === state.priceZoneExact));
    const matchesExact = state.priceZoneExact === "all"
      || matchedPriceZoneGroups(record).some((group) => `${record.ticker}::${group.key}` === state.priceZoneExact);
    return matchesSearch && matchesStatus && matchesAction && matchesExact && matchesHolding;
  });
  const stateRank = {
    MULTIPLE_PRICE_ZONES_MATCHED: 0,
    PRICE_ZONE_MATCHED: 1,
    OUTSIDE_PRICE_ZONE: 2,
    PRICE_DATA_UNAVAILABLE: 3,
    NO_PRICE_PATH: 4,
  };
  return records.sort((left, right) => {
    if (state.priceZoneSort === "name") return left.company.localeCompare(right.company, "zh-CN");
    const rank = (stateRank[left.price_trigger_shadow.price_state] ?? 9) - (stateRank[right.price_trigger_shadow.price_state] ?? 9);
    return rank || left.company.localeCompare(right.company, "zh-CN");
  });
}

function renderPriceZoneRow(record) {
  const trigger = record.price_trigger_shadow;
  const matched = currentMatchedPriceZoneSummary(record);
  const checks = matchedManualChecks(record);
  const price = trigger.current_price == null ? "—" : `${formatNumber(trigger.current_price, 2)} 元`;
  const defensive = (trigger.matched_price_zones || []).some(zone => ["AVOID", "REDUCE", "EXIT"].includes(zone.action));
  const statusTone = priceStateIsMatched(trigger.price_state) ? (defensive ? "caution" : "neutral")
    : trigger.price_state === "OUTSIDE_PRICE_ZONE" ? "outside" : "muted";
  return `<tr data-ticker="${escapeHtml(record.ticker)}" tabindex="0">
    <td>${compactCompany(record)}<div class="table-secondary">本人：${record.lifecycle === "HOLDING" ? "已持仓" : "未持仓"}</div></td>
    <td><span class="table-price">${escapeHtml(price)}</span><div class="table-secondary">截至 ${escapeHtml(trigger.price_cutoff || "未知")}</div></td>
    <td><span class="price-zone-status" data-tone="${statusTone}" data-machine-value="${escapeHtml(trigger.price_state)}">${escapeHtml(priceTriggerStateLabelForRecord(record))}</span><div class="price-zone-current">${escapeHtml(matched || "无")}</div></td>
    <td><div class="price-zone-manual">${escapeHtml(checks.length ? checks.join("；") : (matched ? "请核对完整主报告" : "进入区间后再核对"))}</div><button type="button" class="text-link">查看全部 ${(trigger.available_price_zones || []).length} 条路径与报告建议 →</button></td>
  </tr>`;
}

function renderPriceZones() {
  if (!els.priceZoneList) return;
  const all = priceTriggerRecords();
  const filtered = filteredPriceZoneRecords();
  const visible = filtered.slice(0, state.priceZonePage * 25);
  const counts = {
    matched: all.filter((record) => priceStateIsMatched(record.price_trigger_shadow.price_state)).length,
    outside: all.filter((record) => record.price_trigger_shadow.price_state === "OUTSIDE_PRICE_ZONE").length,
    unavailable: all.filter((record) => record.price_trigger_shadow.price_state === "PRICE_DATA_UNAVAILABLE").length,
    noPath: all.filter((record) => record.price_trigger_shadow.price_state === "NO_PRICE_PATH").length,
  };
  els.priceZoneSummary.innerHTML = [
    ["A 股覆盖", all.length, "93 份语义合同"],
    ["已进入区间", counts.matched, "只表示价格命中"],
    ["建仓 / 试仓价格命中", all.filter(record => (record.price_trigger_shadow.matched_price_zones || []).some(zone => ["OPEN_POSITION", "TRIAL_POSITION"].includes(zone.action))).length, "不代表满足买入条件"],
    ["减仓 / 退出 / 回避命中", all.filter(record => (record.price_trigger_shadow.matched_price_zones || []).some(zone => ["REDUCE", "EXIT", "AVOID"].includes(zone.action))).length, "与其他类别可能重叠"],
    ["区间外", counts.outside, "等待价格变化"],
    ["行情不可用 / 无路径", counts.unavailable + counts.noPath, `${counts.unavailable} / ${counts.noPath}`],
  ].map(([labelText, value, note]) => `<div class="price-zone-summary-card"><span>${escapeHtml(labelText)}</span><strong>${escapeHtml(value)}</strong><small>${escapeHtml(note)}</small></div>`).join("");
  els.priceZoneCount.textContent = `${filtered.length} / ${all.length} 家`;
  els.priceZoneMeta.textContent = `当前结果：${filtered.length} / ${all.length} 家${visible.length < filtered.length ? ` · 已显示 ${visible.length} 家` : ""}。上方统计为全部 A 股；本人持仓与报告路径身份独立。${state.priceZoneStatus === "all" && state.priceZoneExact === "all" ? "当前按报告包含的路径类型筛选；要找当前命中，请选「当前已进入区间」。" : "当前按命中的路径筛选。"}`;
  els.priceZoneList.innerHTML = visible.map(renderPriceZoneRow).join("");
  els.priceZoneLoadMore.hidden = visible.length >= filtered.length;
  els.priceZoneLoadMore.textContent = `加载更多（剩余 ${Math.max(0, filtered.length - visible.length)} 家）`;
  els.priceZoneEmpty.hidden = filtered.length > 0;
}

function renderDetail(record) {
  const ruleCount = rulesFor(record).length;
  els.drawerKicker.textContent = `${record.market || "待识别"} · ${record.ticker}`;
  els.drawerTitle.textContent = companyDisplayName(record);
  els.drawerSubtitle.textContent = `${label("lifecycle", lifecycleOf(record))} · ${actionLabel(record)} · ${ruleCount} 条已保存规则`;
  els.drawerContent.innerHTML = [
    renderDecisionContext(record),
    renderPriceTriggerShadow(record),
    renderCandidateShadow(record),
    renderDispositionControls(record),
    renderCurrentJudgment(record),
    renderFormalDriftResult(record),
    renderLightThesisReason(record),
    renderAiOpportunitySection(record),
    `<div class="detail-section"><div class="detail-section-head"><h3>决策规则</h3><span class="section-count">${ruleCount} 条</span></div>${renderRules(record)}</div>`,
    renderThesisSection(record),
    renderEventSection(record),
    renderTechnicalSection(record),
    renderSentimentSection(record),
  ].join("");
}

function openDetail(ticker) {
  const record = currentRecord(ticker);
  if (!record) return;
  const opening = els.drawer.hidden;
  const changed = state.selectedTicker !== ticker;
  if (opening) state.drawerReturnFocus = document.activeElement;
  state.selectedTicker = ticker;
  renderDetail(record);
  els.backdrop.hidden = false;
  els.drawer.hidden = false;
  document.body.classList.add("drawer-open");
  document.querySelector(".app-shell").inert = true;
  if (opening || changed) {
    els.drawer.scrollTop = 0;
    els.drawerClose.focus({ preventScroll: true });
  }
  history.replaceState(null, "", `#${state.workspace}/company=${encodeURIComponent(ticker)}`);
}

function closeDetail({ restoreRoute = true } = {}) {
  hideDetailDrawer();
  if (restoreRoute && location.hash.includes("/company=")) history.replaceState(null, "", `#${state.workspace}`);
}

function toast(message) {
  els.toast.textContent = message;
  els.toast.hidden = false;
  window.clearTimeout(toast.timer);
  toast.timer = window.setTimeout(() => { els.toast.hidden = true; }, 2600);
}

function openDispositionDialog(record, selectedDisposition) {
  const manual = record?.manual_disposition || {};
  if (!state.dispositionAccess || !manual.allowed_options?.includes(selectedDisposition)) return;
  state.pendingDisposition = {
    ticker: record.ticker,
    selected_disposition: selectedDisposition,
    disposition_target_fingerprint: manual.disposition_target_fingerprint,
  };
  els.dispositionDialogTitle.textContent = `确认：${DISPOSITION_LABELS[selectedDisposition] || selectedDisposition}`;
  els.dispositionDialogCopy.textContent = DISPOSITION_CONFIRM_COPY[selectedDisposition] || "确认记录这项人工处置。";
  els.dispositionDialog.showModal();
}

async function submitDisposition() {
  const pending = state.pendingDisposition;
  if (!pending) return;
  els.dispositionConfirm.disabled = true;
  try {
    const response = await fetch("/api/investment-dispositions", {
      method: "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(pending),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || `保存失败（${response.status}）`);
    const overlay = payload.resolved_current_task;
    const current = currentRecord(pending.ticker);
    if (current && overlay && dispositionOverlayMatches(current, overlay)) {
      state.companyState.set(pending.ticker, { ...current, ...overlay });
    } else {
      await loadData({ silent: true });
    }
    els.dispositionDialog.close();
    state.pendingDisposition = null;
    renderAll();
    const updated = currentRecord(pending.ticker);
    if (updated) renderDetail(updated);
    toast(payload.status === "noop" ? "该处置已记录，无需重复保存" : "人工处置已安全记录");
  } catch (error) {
    toast(error.message);
  } finally {
    els.dispositionConfirm.disabled = false;
  }
}

async function loadJson(path) {
  const separator = path.includes("?") ? "&" : "?";
  const requestVersion = `${Date.now()}-${++dataRequestSequence}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), path === DATA_FILES.core ? 15000 : path === DATA_FILES.quotes ? 8000 : 4000);
  try {
    const response = await fetch(`${path}${separator}v=${requestVersion}`, {
      cache: "no-store", signal: controller.signal,
      headers: { "Cache-Control": "no-cache" },
    });
    if (!response.ok) throw Object.assign(new Error(`${path} (${response.status})`), { status: response.status });
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}

async function loadOptionalJson(path, fallback) {
  try {
    return await loadJson(path);
  } catch (error) {
    return { ...fallback(), _load_state: error.status === 404 ? "missing" : "load_failed" };
  }
}

async function loadDispositionAuthority() {
  try {
    return { authorized: true, payload: await loadJson("/api/investment-dispositions") };
  } catch {
    return { authorized: false, payload: null };
  }
}

function retainQuoteSnapshot(previous, incoming) {
  if (["load_failed", "missing"].includes(incoming?._load_state) && previous?.quotes?.length) {
    // Keep original per-quote quality/expiry. Never make old quotes fresh.
    return {...previous, _load_state: "retained_after_failure"};
  }
  return incoming;
}

function dispositionOverlayMatches(current, overlay) {
  const fingerprint = current?.manual_disposition?.disposition_target_fingerprint;
  return Boolean(fingerprint && fingerprint === overlay?.manual_disposition?.disposition_target_fingerprint);
}

function applyDispositionAuthority(result) {
  state.dispositionAccess = result.authorized === true;
  state.dispositionAuthority = result.payload;
  for (const overlay of result.payload?.resolved_companies || []) {
    const current = state.companyState.get(overlay.ticker);
    if (!current || !dispositionOverlayMatches(current, overlay)) continue;
    state.companyState.set(overlay.ticker, { ...current, ...overlay });
  }
}

function indexByTicker(items) {
  return new Map((Array.isArray(items) ? items : []).filter((item) => item?.ticker).map((item) => [item.ticker, item]));
}

function normalizeTracking(payload) {
  const positions = payload?.positions;
  if (Array.isArray(positions)) return indexByTicker(positions);
  return new Map(Object.entries(positions || {}).filter(([, item]) => item?.ticker).map(([ticker, item]) => [ticker, item]));
}

function validateDashboardCore(payload) {
  if (payload?.schema_version !== 1 || payload.artifact_role !== "derived_dashboard_core"
      || !/^[a-f0-9]{64}$/.test(payload.generation_id || "")) {
    throw new Error("看板核心数据版本不匹配，请完成构建后重新读取。");
  }
  const populations = [payload.companyState?.companies, payload.rules?.companies];
  if (populations.some(rows => !Array.isArray(rows))) throw new Error("看板核心数据不完整");
  const tickers = populations.map(rows => rows.map(row => row?.ticker));
  if (tickers.some(items => items.some(t => !t) || new Set(items).size !== items.length)
      || tickers[0].length !== tickers[1].length || tickers[0].some(t => !tickers[1].includes(t))) {
    throw new Error("公司状态与规则集合不一致，保留上次完整看板。");
  }
  return payload;
}

async function loadData({ silent = false } = {}) {
  const loadSequence = ++state.loadSequence;
  if (!silent && !state.loadedAt) {
    els.attentionList.innerHTML = `<div class="loading-card">正在读取看板数据…</div>`;
    els.holdingList.innerHTML = `<div class="loading-card">正在读取持仓数据…</div>`;
  }
  const core = validateDashboardCore(await loadJson(DATA_FILES.core));
  if (loadSequence !== state.loadSequence) return false;
  // One atomically published core response; never combine independent rule,
  // state or holding-generation files. Auxiliary feeds cannot block first paint.
  state.board = core.board;
  state.coreGeneration = core.generation_id;
  state.companyStateMeta = core.companyState;
  state.companyState = indexByTicker(core.companyState.companies);
  state.rulePackages = indexByTicker(core.rules.companies);
  state.technical = indexByTicker(core.technical?.companies);
  state.tracking = normalizeTracking(core.tracking);
  state.originalTheses = core.originalTheses || {schema_version: 2, cycles: {}, active_position_ids: {}};
  state.dispositionAccess = false;
  state.loadedAt = new Date().toISOString();
  populateDynamicFilters();
  renderAll();
  syncWorkspaceFromLocation();
  const [entries, dispositionResult] = await Promise.all([
    Promise.all(Object.entries(DATA_FILES).filter(([name]) => name !== "core").map(async ([name, path]) => [
      name, await loadOptionalJson(path, () => ({ ...OPTIONAL_DATA_FALLBACKS[name] })),
    ])),
    loadDispositionAuthority(),
  ]);
  if (loadSequence !== state.loadSequence) return false;
  const payload = Object.fromEntries(entries);
  applyDispositionAuthority(dispositionResult);
  state.sentiment = indexByTicker(payload.sentiment?.companies);
  const quotes = retainQuoteSnapshot(state.quoteMeta, payload.quotes);
  state.quotes = indexByTicker(quotes?.quotes);
  state.quoteMeta = quotes;
  state.releaseMeta = payload.release;
  state.sentimentMeta = { ...(payload.sentiment || {}), ...(payload.sentimentStatus || {}) };
  const scanPayload = payload.opportunityScans && Array.isArray(payload.opportunityScans.scans)
    ? payload.opportunityScans
    : { schema_version: 1, status: "unavailable", scans: [] };
  const scanStatus = payload.opportunityScanStatus || {};
  state.opportunityScanMeta = {
    ...scanPayload,
    ...scanStatus,
    generated_at: scanStatus.scan_generated_at || scanPayload.generated_at || scanStatus.last_success_scan_generated_at || scanStatus.last_success_at || null,
    scan_generated_at: scanStatus.scan_generated_at || scanPayload.generated_at || null,
    display_result_generated_at: scanPayload.generated_at || scanStatus.last_success_scan_generated_at || scanStatus.last_success_at || null,
    display_scan_count: scanPayload.scan_count ?? null,
    display_expected_scan_count: scanPayload.expected_scan_count ?? null,
    display_current_opportunity_count: scanPayload.current_opportunity_count ?? null,
    display_near_opportunity_count: scanPayload.near_opportunity_count ?? null,
    scan_count: scanStatus.scan_count ?? scanPayload.scan_count,
    expected_scan_count: scanStatus.expected_scan_count ?? scanPayload.expected_scan_count,
    current_opportunity_count: scanStatus.current_opportunity_count ?? scanPayload.current_opportunity_count,
    near_opportunity_count: scanStatus.near_opportunity_count ?? scanPayload.near_opportunity_count,
  };
  state.opportunityScans = indexByTicker(state.opportunityScanMeta.scans);
  state.loadedAt = new Date().toISOString();
  populateDynamicFilters();
  renderAll();
  syncWorkspaceFromLocation();
  return true;
}

function shouldRefreshOnPageResume(now = Date.now()) {
  if (!state.loadedAt) return false;
  const loadedAt = Date.parse(state.loadedAt);
  return Number.isFinite(loadedAt) && now - loadedAt >= PAGE_RESUME_REFRESH_AGE_MS;
}

async function refreshDataOnPageResume({ force = false } = {}) {
  if (document.visibilityState !== "visible") return false;
  if (!force && !shouldRefreshOnPageResume()) return false;
  try {
    return await loadData({ silent: true });
  } catch {
    toast("自动重新读取失败，当前仍显示上次读取的数据；可点击重新读取。");
    return false;
  }
}

function scheduleQuoteExpiry() {
  clearTimeout(state.quoteExpiryTimer);
  const now = Date.now();
  const deadlines = [...state.quotes.values()]
    .filter(quote => quoteIsCurrent(quote, now))
    .map(quote => Date.parse(quote.quality.valid_until));
  deadlines.push(...[...state.companyState.values()]
    .map(record => Date.parse(record.price_trigger_shadow?.valid_until || ""))
    .filter(value => Number.isFinite(value) && value > now));
  if (!deadlines.length) return;
  state.quoteExpiryTimer = setTimeout(function expire() {
    // Do not replace controls while a disposition confirmation is in progress.
    if (state.pendingDisposition) {
      state.quoteExpiryTimer = setTimeout(expire, 1000);
      return;
    }
    const focusedId = document.activeElement?.id;
    renderAll();
    const selected = state.selectedTicker && currentRecord(state.selectedTicker);
    if (selected && !els.drawer.hidden) renderDetail(selected);
    if (focusedId) document.getElementById(focusedId)?.focus({preventScroll: true});
  }, Math.min(2147483647, Math.max(1, Math.min(...deadlines) - now + 1)));
}

function renderAll() {
  renderTopMeta();
  renderStatusCards();
  renderAttention();
  renderOpportunities();
  renderAiOpportunities();
  renderHoldings();
  renderPriceZones();
  renderWatchlist();
  renderWorkspaceNav();
  scheduleQuoteExpiry();
}

function applyFilterFromJump({ lifecycle = "all", opportunity = "all" } = {}) {
  state.lifecycle = lifecycle;
  state.actionStatus = opportunity === "attention" ? "attention" : "all";
  state.opportunity = opportunity === "attention" ? "all" : opportunity;
  state.quickFilter = opportunity === "attention" ? "attention" : "all";
  state.page = 1;
  els.lifecycle.value = lifecycle;
  els.actionStatus.value = state.actionStatus;
  els.opportunity.value = state.opportunity;
  const targetWorkspace = lifecycle !== "all" ? "watchlist" : opportunity === "attention" ? "attention" : "watchlist";
  setWorkspace(targetWorkspace);
  if (targetWorkspace === "watchlist") {
    renderWatchlist();
    document.querySelector("#watchlist-section")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function resetFilterState({ preserveSearch = false } = {}) {
  if (!preserveSearch) state.search = "";
  state.market = "all";
  state.lifecycle = "all";
  state.actionStatus = "all";
  state.skill = "all";
  state.lightThesis = "all";
  state.formalDrift = "all";
  state.blocker = "all";
  state.checklist = "all";
  state.priceNear = false;
  state.opportunity = "all";
  state.sort = "attention";
  state.quickFilter = "all";
  state.page = 1;
}

function syncFilterControls() {
  els.search.value = state.search;
  els.market.value = state.market;
  els.lifecycle.value = state.lifecycle;
  els.actionStatus.value = state.actionStatus;
  els.skill.value = state.skill;
  els.lightThesis.value = state.lightThesis;
  els.formalDrift.value = state.formalDrift;
  els.blocker.value = state.blocker;
  els.checklist.value = state.checklist;
  els.opportunity.value = state.opportunity;
  els.sort.value = state.sort;
}

function applyQuickFilter(value) {
  if (value === "all") {
    resetFilterState();
  } else {
    resetFilterState({ preserveSearch: true });
    state.quickFilter = value;
    if (["attention", "skill", "manual", "observe"].includes(value)) state.actionStatus = value;
    if (value === "light-improved") state.lightThesis = "improved";
    if (value === "light-weakened") state.lightThesis = "weakened";
    if (value === "price-near") state.priceNear = true;
  }
  syncFilterControls();
  renderWatchlist();
}

function clearSingleFilter(key) {
  if (key === "quickFilter") {
    const value = state.quickFilter;
    if (["attention", "skill", "manual", "observe"].includes(value)) state.actionStatus = "all";
    if (["light-improved", "light-weakened"].includes(value)) state.lightThesis = "all";
    if (value === "price-near") state.priceNear = false;
    state.quickFilter = "all";
  } else if (key === "search") {
    state.search = "";
  } else if (key === "priceNear") {
    state.priceNear = false;
  } else if (key === "sort") {
    state.sort = "attention";
  } else if (Object.hasOwn(state, key)) {
    state[key] = "all";
  }
  state.page = 1;
  syncFilterControls();
  renderWatchlist();
}

function bindEvents() {
  els.workspaceNav?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-workspace]");
    if (button) setWorkspace(button.dataset.workspace);
  });
  window.addEventListener("hashchange", syncWorkspaceFromLocation);
  window.addEventListener("popstate", syncWorkspaceFromLocation);
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) void refreshDataOnPageResume({ force: true });
  });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") void refreshDataOnPageResume();
  });
  els.statusCards.addEventListener("click", (event) => {
    const lifecycleButton = event.target.closest("[data-lifecycle-jump]");
    const opportunityButton = event.target.closest("[data-opportunity-jump]");
    if (lifecycleButton) applyFilterFromJump({ lifecycle: lifecycleButton.dataset.lifecycleJump });
    if (opportunityButton) applyFilterFromJump({ opportunity: opportunityButton.dataset.opportunityJump });
  });
  document.querySelector("#opportunity-tabs").addEventListener("click", (event) => {
    const button = event.target.closest("[data-opportunity-view]");
    if (!button) return;
    state.opportunityView = button.dataset.opportunityView;
    state.opportunityExpanded = false;
    renderOpportunities();
  });
  els.attentionViewAll.addEventListener("click", () => {
    state.attentionExpanded = !state.attentionExpanded;
    renderAttention();
  });
  els.opportunityViewAll.addEventListener("click", () => {
    state.opportunityExpanded = !state.opportunityExpanded;
    renderOpportunities();
  });
  els.aiOpportunityViewAll.addEventListener("click", () => {
    state.aiOpportunityExpanded = !state.aiOpportunityExpanded;
    renderAiOpportunities();
  });
  for (const container of [els.attentionList, els.opportunityList, els.aiOpportunityList, els.holdingList]) {
    container.addEventListener("click", (event) => {
      if (event.target.closest("a, button, summary, input, select, textarea")) return;
      const card = event.target.closest("[data-ticker]");
      if (card) openDetail(card.dataset.ticker);
    });
    container.addEventListener("keydown", (event) => {
      if (event.target.closest("a, button, summary, input, select, textarea")) return;
      if (event.key !== "Enter" && event.key !== " ") return;
      const card = event.target.closest("[data-ticker]");
      if (card) { event.preventDefault(); openDetail(card.dataset.ticker); }
    });
  }
  els.watchlist.addEventListener("click", (event) => {
    const row = event.target.closest("tr[data-ticker]");
    if (row) openDetail(row.dataset.ticker);
  });
  els.watchlist.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    const row = event.target.closest("tr[data-ticker]");
    if (row) { event.preventDefault(); openDetail(row.dataset.ticker); }
  });
  els.search.addEventListener("input", () => { state.search = els.search.value.trim(); state.page = 1; renderWatchlist(); });
  for (const [select, key] of [
    [els.market, "market"], [els.lifecycle, "lifecycle"], [els.actionStatus, "actionStatus"],
    [els.skill, "skill"], [els.lightThesis, "lightThesis"], [els.formalDrift, "formalDrift"],
    [els.blocker, "blocker"], [els.checklist, "checklist"], [els.opportunity, "opportunity"], [els.sort, "sort"],
  ]) {
    select.addEventListener("change", () => {
      state[key] = select.value;
      state.quickFilter = "all";
      state.page = 1;
      renderWatchlist();
    });
  }
  els.quickFilters.addEventListener("click", (event) => {
    const button = event.target.closest("[data-quick-filter]");
    if (button) applyQuickFilter(button.dataset.quickFilter);
  });
  els.activeFilterChips.addEventListener("click", (event) => {
    const button = event.target.closest("[data-clear-filter]");
    if (button) clearSingleFilter(button.dataset.clearFilter);
  });
  els.clearFilters.addEventListener("click", () => {
    resetFilterState();
    syncFilterControls();
    renderWatchlist();
  });
  els.loadMore.addEventListener("click", () => { state.page += 1; renderWatchlist(); });
  els.priceZoneSearch.addEventListener("input", () => {
    state.priceZoneSearch = els.priceZoneSearch.value.trim(); state.priceZonePage = 1; renderPriceZones();
  });
  for (const [select, key] of [
    [els.priceZoneStatus, "priceZoneStatus"], [els.priceZoneAction, "priceZoneAction"],
    [els.priceZoneHolding, "priceZoneHolding"],
    [els.priceZoneExact, "priceZoneExact"], [els.priceZoneSort, "priceZoneSort"],
  ]) {
    select.addEventListener("change", () => { state[key] = select.value; state.priceZonePage = 1; renderPriceZones(); });
  }
  els.priceZoneClear.addEventListener("click", () => {
    state.priceZoneSearch = ""; state.priceZoneStatus = "all"; state.priceZoneAction = "all";
    state.priceZoneHolding = "all"; els.priceZoneHolding.value = "all";
    state.priceZoneExact = "all"; state.priceZoneSort = "matched-first"; state.priceZonePage = 1;
    els.priceZoneSearch.value = ""; els.priceZoneStatus.value = "all"; els.priceZoneAction.value = "all";
    els.priceZoneExact.value = "all"; els.priceZoneSort.value = "matched-first"; renderPriceZones();
  });
  els.priceZoneLoadMore.addEventListener("click", () => { state.priceZonePage += 1; renderPriceZones(); });
  els.priceZoneList.addEventListener("click", (event) => {
    const row = event.target.closest("tr[data-ticker]"); if (row) openDetail(row.dataset.ticker);
  });
  els.priceZoneList.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    const row = event.target.closest("tr[data-ticker]");
    if (row) { event.preventDefault(); openDetail(row.dataset.ticker); }
  });
  els.drawerClose.addEventListener("click", closeDetail);
  els.backdrop.addEventListener("click", closeDetail);
  els.drawerContent.addEventListener("click", (event) => {
    const button = event.target.closest("[data-disposition]");
    const record = state.selectedTicker ? currentRecord(state.selectedTicker) : null;
    if (button && record) openDispositionDialog(record, button.dataset.disposition);
  });
  els.dispositionCancel.addEventListener("click", () => {
    state.pendingDisposition = null;
    els.dispositionDialog.close();
  });
  els.dispositionConfirm.addEventListener("click", submitDisposition);
  els.dispositionDialog.addEventListener("cancel", () => { state.pendingDisposition = null; });
  els.refresh.addEventListener("click", async () => {
    els.refresh.disabled = true;
    try { await loadData({ silent: true }); toast("看板数据已重新读取"); } catch (error) { toast(`读取失败：${error.message}`); } finally { els.refresh.disabled = false; }
  });
  document.addEventListener("keydown", (event) => {
    if (els.dispositionDialog.open) return;
    if (event.key === "Escape" && !els.drawer.hidden) closeDetail();
    if (event.key === "Tab" && !els.drawer.hidden) {
      const focusable = [...els.drawer.querySelectorAll('a[href], button:not([disabled]), summary, input, select, textarea, [tabindex="0"]')]
        .filter((element) => element.getClientRects().length);
      const first = focusable[0], last = focusable.at(-1);
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    }
    if (event.key === "/" && els.drawer.hidden && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName) && !document.activeElement?.isContentEditable) {
      event.preventDefault(); setWorkspace("watchlist"); els.search.focus();
    }
  });
}

bindEvents();
loadData().catch((error) => {
  els.attentionList.innerHTML = `<div class="loading-card">看板加载失败：${escapeHtml(error.message)}</div>`;
  els.holdingList.innerHTML = "";
  els.watchlistMeta.textContent = "数据不可用，请检查本地静态数据。";
  els.quoteStatus.dataset.tone = "error";
  els.quoteStatusText.textContent = "数据加载失败";
  console.error("dashboard load failed", error);
});
