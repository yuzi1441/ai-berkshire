#!/usr/bin/env python3
"""Build an auditable Obsidian decision table and static dashboard data.

The builder reads Markdown reports without changing them. It ranks conclusions
only by an explicit report data cutoff, never by filesystem modification time.
When the selected newest conclusion has no buy price, the output deliberately
shows ``价格未给出`` instead of carrying an older value forward.

Only individual company equities are published to the decision board. Industry,
theme, comparison, and screening reports stay in the library catalog only.
Each company also keeps a historical report-conclusion trail from prior company research.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import os
import subprocess
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from source_hash import canonical_file_sha256, canonical_sha256_text
import main_report_review
import current_reports
import decision_state
import event_radar
import investment_dispositions
import holding_research_reviews
import dashboard_snapshot
import quote_quality
import build_local_price_trigger_dashboard as price_trigger_layer


ROOT = Path(__file__).resolve().parents[1]
REALTIME_MARKETS = {"A股", "港股"}
SUPPORTED_OPPORTUNITY_SCAN_SCHEMA_VERSIONS = frozenset({1, 2, 3})
SHANGHAI_TIMEZONE = timezone(timedelta(hours=8))
REPORTS_DIRECTORY = ROOT / "reports"
DATA_DIRECTORY = ROOT / "data" / "investment-dashboard"
SITE_DIRECTORY = ROOT / "site"
REGISTRY_PATH = ROOT / "data" / "report-routing" / "company_registry.json"
OVERRIDES_PATH = DATA_DIRECTORY / "overrides.json"
# Batch/staging reports are retained locally for review but are not formal
# dashboard/catalog assets.  Formal drift evidence lives under
# ``research/sources/thesis-drift-batch`` instead.
SKIPPED_PATH_PARTS = {
    "00-index",
    "_inbox",
    "_scripts",
    "_templates",
    "sources",
    "source_docs",
    "thesis-drift-batch",
}
TOPIC_DIRECTORIES = {
    "AI产业研究",
    "AI高速互联PCB材料",
    "AI高速互联PCB材料层",
    "A股低估行业",
    "A股适合投资行业",
    "A股行业投资前景筛选",
    "A股大型变压器",
    "AI基建-光通信与存储-20260512",
    "bottleneck-map",
    "白酒周期",
    "巴菲特镜子测试",
    "晨星估值筛选",
    "晨星深度低估",
    "存储半导体",
    "当前市场投资方向",
    "电力与资源",
    "电力设备六赛道二次筛选",
    "读书与播客",
    "段永平",
    "段永平vs李录",
    "李录",
    "公众号",
    "宏观利率",
    "换仓决策",
    "净现金折价股-全市场-20260417",
    "科创板召回池",
    "破净&晨星潜在涨幅高",
    "筛选公司",
    "数据中心电气瓶颈",
    "存储",
    "召回池",
    "主题文章",
    "中国汽车市场",
    "多公司对比",
    "港股召回池",
    "美股召回池",
    "行业研究",
    "国防含能材料-民爆-防务材料链",
    "半导体设备材料国产化",
    "大型变压器",
    "血液制品",
    "Token中转站",
    "Temu",
    "NASDAQ-100",
}
INDUSTRY_NAME_MARKERS = (
    "行业",
    "产业链",
    "产业研究",
    "产业全景",
    "赛道",
    "漏斗",
    "筛选",
    "对比",
    "全景",
    "指数",
    "召回池",
    "行业研究",
)
INDUSTRY_PATH_MARKERS = (
    "industry",
    "industry-research",
    "funnel",
    "对比",
    "行业",
    "产业链",
)
DATE_PATTERN = re.compile(r"(?<!\d)(20\d{2})\s*[-./年]\s*(\d{1,2})\s*[-./月]\s*(\d{1,2})\s*日?")
TICKER_PATTERN = re.compile(r"(?i)(?<!\d)(\d{6}\.(?:SH|SZ|BJ)|\d{4,5}\.HK)(?!\d)")
SIX_DIGIT_TICKER_PATTERN = re.compile(r"(?:股票|证券)代码[^\n|]{0,24}?(?<!\d)(\d{6})(?!\d)")
US_EXCHANGE_TOKEN = r"(?:NASDAQ|NYSE(?:\s+American)?|AMEX|NYSEArca)"
US_EXCHANGE_PATTERN = re.compile(
    rf"{US_EXCHANGE_TOKEN}\s*[:：]\s*([A-Z][A-Z0-9.\-]{{0,9}})"
)
US_PAREN_TICKER_PATTERN = re.compile(r"[（(]\s*([A-Z][A-Z0-9.\-]{0,9})\s*[）)]")
US_TICKER_TOKEN_PATTERN = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")
US_TICKER_BLOCKLIST = {
    "ADR", "ADS", "USD", "HKD", "CNY", "RMB", "EUR", "JPY", "GBP",
    "PE", "PB", "PS", "ROE", "ROIC", "FCF", "TTM", "GAAP", "EPS",
    "AI", "ESG", "IPO", "ETF", "NAV", "CEO", "CFO", "CTO", "COO",
    "US", "HK", "CN", "EU", "UK", "Q1", "Q2", "Q3", "Q4", "H1", "H2",
    "YOY", "QOQ", "CAGR", "DCF", "WACC", "EBIT", "EBITDA", "ARPU", "SBC",
}
DECISION_MARKERS = ("最终决策", "最终建议", "最终投资建议", "明确结论", "投资建议", "综合结论", "行动建议", "行动清单", "操作建议", "分层操作建议", "分层价格区间", "一句话投资判断", "买入前 Checklist", "买入前Checklist")
DECISION_CONTRACT_HEADING = "看板决策契约"
DECISION_CONTRACT_VERSION = "1"
DECISION_CONTRACT_FIELDS = (
    "契约版本",
    "报告类型",
    "公司",
    "股票代码",
    "市场",
    "报告日期",
    "数据截止日",
    "基本面建议动作",
    "结论摘要",
    "激进型动作",
    "激进型价格区间",
    "稳健型动作",
    "稳健型价格区间",
    "保守型动作",
    "保守型价格区间",
    "买入失效条件",
    "下次复核日期",
    "研究置信度",
)
DECISION_CONTRACT_OPTIONAL_FIELDS = ("硬性否决",)
DECISION_CONTRACT_ACTIONS = {"买入", "分批买入", "持有", "观察", "减仓/卖出", "待复核"}
DECISION_CONTRACT_MARKETS = {"A股", "港股", "美股", "未识别"}
DECISION_CONTRACT_NULL_VALUES = {"", "-", "--", "无", "不适用", "未给出", "待复核"}
PRICE_PATTERN = re.compile(
    r"(?P<operator>≤|<=|<|低于|以下|跌至|回落至|约)?\s*"
    r"(?P<currency>HK\$|HKD|RMB|CNY|US\$|USD|\$)?\s*"
    r"(?P<first>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*"
    r"(?:[—–-]\s*(?P<second>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?))?\s*"
    r"(?P<unit>元|港元|美元)?",
    flags=re.IGNORECASE,
)


def clean_markdown(value: str) -> str:
    """Turn a short Markdown fragment into compact dashboard text."""
    value = re.sub(r"!?(?:\[[^\]]*\]\([^)]*\))", "", value)
    # Keep comparison operators used by price bands; only strip Markdown emphasis.
    value = re.sub(r"[`*_#]", "", value)
    value = value.replace("|", " ")
    return re.sub(r"\s+", " ", value).strip()


def parse_date(text: str) -> str | None:
    """Return an ISO date from the first supported Chinese or ISO date string."""
    match = DATE_PATTERN.search(text)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat()
    except ValueError:
        return None


def load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    """Load a JSON object or return the supplied default when it is absent."""
    if not path.is_file():
        return default
    with path.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return payload


def load_registry(path: Path) -> list[dict[str, Any]]:
    """Load valid company registry entries for canonical-name lookup."""
    payload = load_json(path, {"companies": []})
    companies = payload.get("companies", [])
    return companies if isinstance(companies, list) else []


def normalize_text(value: str) -> str:
    """Normalize user-visible names for exact alias matching."""
    return re.sub(r"[\s_-]+", "", value).casefold()


def registry_company(
    registry: list[dict[str, Any]], company: str, ticker: str | None
) -> dict[str, Any] | None:
    """Resolve an entity through exact ticker or configured aliases."""
    ticker_key = (ticker or "").upper()
    name_key = normalize_text(company)
    for entry in registry:
        tickers = {str(item).upper() for item in entry.get("tickers", [])}
        aliases = [entry.get("canonical_name", ""), *entry.get("aliases", [])]
        if ticker_key and ticker_key in tickers:
            return entry
        if name_key and name_key in {normalize_text(str(alias)) for alias in aliases}:
            return entry
    return None


CUTOFF_PRIMARY_LABELS = (
    "数据截止",
    "数据截至",
    "截止日期",
    "data cutoff",
    "as of",
    "股价截至",
    "行情基准",
)
CUTOFF_SECONDARY_LABELS = ("报告日期", "研究日期", "撰写日期", "分析日期")
MARKET_CUTOFF_LABELS = ("股价截至", "行情基准")
MARKET_CUTOFF_MARKERS = ("行情", "股价", "收盘", "快照", "休市", "交易日")


def labelled_date_segments(line: str, labels: tuple[str, ...]) -> list[tuple[str, str, str]]:
    """Return (label, context-before-label, text-after-label) for each label.

    Each segment ends at the next label occurrence, so a date attached to
    another field on the same line (for example the later report date) can
    never be attributed to the first label.
    """
    folded = line.casefold()
    occurrences: list[tuple[int, int, str]] = []
    for label in labels:
        needle = label.casefold()
        start = 0
        while True:
            index = folded.find(needle, start)
            if index < 0:
                break
            occurrences.append((index, index + len(needle), label))
            start = index + len(needle)
    occurrences.sort(key=lambda item: (-(item[1] - item[0]), item[0]))
    retained: list[tuple[int, int, str]] = []
    for occurrence in occurrences:
        if any(
            occurrence[0] < kept[1] and occurrence[1] > kept[0]
            for kept in retained
        ):
            continue
        retained.append(occurrence)
    retained.sort(key=lambda item: item[0])
    segments: list[tuple[str, str, str]] = []
    for index, (start, end, label) in enumerate(retained):
        next_start = retained[index + 1][0] if index + 1 < len(retained) else len(line)
        segments.append((label, line[max(0, start - 12) : start], line[end:next_start]))
    return segments


def first_date_in_text(text: str) -> str | None:
    """Return the first supported date in a text fragment, if any."""
    match = DATE_PATTERN.search(text)
    if not match:
        return None
    return parse_date(match.group(0))


def extract_data_cutoff(lines: list[str]) -> str | None:
    """Extract the latest explicitly labelled data cutoff from a report.

    Only labelled lines are considered, and each date is read from the text
    following its own label. Report-date labels are a secondary fallback used
    only when no explicit cutoff exists. A filename date and filesystem
    timestamp are intentionally ignored because neither is a report data cutoff.
    """
    primary: list[str] = []
    secondary: list[str] = []
    for line in lines[:120]:
        for label, _before, segment in labelled_date_segments(
            line, CUTOFF_PRIMARY_LABELS + CUTOFF_SECONDARY_LABELS
        ):
            parsed = first_date_in_text(segment)
            if not parsed:
                continue
            if label in CUTOFF_PRIMARY_LABELS:
                primary.append(parsed)
            else:
                secondary.append(parsed)
    if primary:
        return max(primary)
    return max(secondary) if secondary else None


def extract_market_data_cutoff(lines: list[str]) -> str | None:
    """Return the latest explicitly labelled market/quote cutoff.

    Only labels or sub-clauses that clearly refer to prices or the trading
    session qualify; financial-period cutoffs such as "财务数据至 2026-03-31"
    are ignored even when they sit under a generic 数据截止 label.
    """
    candidates: list[str] = []
    for line in lines[:120]:
        for label, _before, segment in labelled_date_segments(line, CUTOFF_PRIMARY_LABELS):
            if label in MARKET_CUTOFF_LABELS:
                parsed = first_date_in_text(segment)
                if parsed:
                    candidates.append(parsed)
                continue
            for clause in re.split(r"[；;，,。]", segment):
                if not any(marker in clause for marker in MARKET_CUTOFF_MARKERS):
                    continue
                parsed = first_date_in_text(clause)
                if parsed:
                    candidates.append(parsed)
    return max(candidates) if candidates else None


def resolve_data_cutoff(lines: list[str], contract: dict[str, Any] | None) -> str | None:
    """Resolve the effective data cutoff for one report.

    A decision contract is authoritative unless it merely repeats the report's
    own completion date while the body states a different market cutoff; in
    that case the explicitly labelled market cutoff wins.
    """
    contract = contract if isinstance(contract, dict) else {}
    contract_cutoff = contract.get("data_cutoff")
    market_cutoff = extract_market_data_cutoff(lines)
    if contract_cutoff:
        completion = contract.get("report_completed_at") or extract_report_completed_date(lines)
        if market_cutoff and market_cutoff != contract_cutoff and completion == contract_cutoff:
            return market_cutoff
        return contract_cutoff
    return extract_data_cutoff(lines)


REFERENCE_PRICE_LABELS = (
    "当前股价",
    "当前A股股价",
    "当前价格",
    "A 股收盘价",
    "A股收盘价",
    "A股股价",
    "最新收盘价",
    "最新股价",
    "当前价",
    "收盘价",
    "参考股价",
    "股价基准日",
    "股价基准",
    "价格锚",
    "行情基准",
    "数据基准",
    "股价",
)
REFERENCE_FIELD_DATE_PREFIX = re.compile(
    r"^[（(]?\s*20\d{2}[-./年]\d{1,2}[-./月]\d{1,2}日?"
    r"(?:\s*(?:收盘|收盘价|行情|交易日))?\s*[）)]?\s*",
    re.I,
)
REFERENCE_ANNOTATION_PREFIX = re.compile(
    r"^(?:"
    r"[（(]\s*\d{4,6}(?:\.(?:SH|SZ|HK|BJ))?\s*[）)]"
    r"|A股|A 股|H股|H 股"
    r"|腾讯|新浪|东方财富|东财|同花顺|富途|雪球|moomoo|老虎证券"
    r"|investing(?:\.com)?|yahoo|hstong|wind"
    r"|收于|收报|现报|为|是|报|约|见|~|口径|基准|快照"
    r")\s*[:：]?\s*",
    re.I,
)
REFERENCE_PRICE_PATTERN = re.compile(
    r"(?P<prefix>HK\$|US\$|USD|HKD|RMB|CNY|¥|￥|\$)?\s*"
    r"(?P<value>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*"
    r"(?P<unit>港元|港币|美元|人民币|元|CNY|HKD|USD)?",
    re.I,
)
REFERENCE_FIELD_ENDINGS = "|｜，,。；;（(【「、"
REFERENCE_LABEL_CONTEXT_REJECT = re.compile(
    r"(?:PB|PE|PS|倍|目标|合理|对应|回调|回落|加仓|止损|跌至|涨至|触发"
    r"|历史|高估|低估|安全边际|招股|竞品|市值)",
    re.I,
)
REFERENCE_FIELD_REJECT = re.compile(
    r"(?:目标价|目标股价|合理价|安全边际|高估|低估|招股|回调|回落|跌至|涨至"
    r"|触发|过期|历史|腰斩|回撤)",
)


def _cut_reference_field(field: str) -> str:
    """Cut a labelled field at its first separator, keeping thousands commas."""
    for index, character in enumerate(field):
        if character not in REFERENCE_FIELD_ENDINGS:
            continue
        if (
            character in {",", "，"}
            and index > 0
            and index + 1 < len(field)
            and field[index - 1].isdigit()
            and field[index + 1].isdigit()
        ):
            continue
        return field[:index]
    return field


def _reference_field_text(raw_line: str) -> str:
    """Strip Markdown emphasis while keeping the field separators."""
    text = re.sub(r"!?(?:\[[^\]]*\]\([^)]*\))", "", raw_line)
    text = re.sub(r"[`*_#]", "", text)
    return re.sub(r"[ \t\u3000]+", " ", text).strip()


def _reference_currency(prefix: str, unit: str) -> str | None:
    prefix = (prefix or "").upper()
    unit = (unit or "").upper()
    if prefix in {"HK$", "HKD"} or unit in {"港元", "港币", "HKD"}:
        return "HKD"
    if prefix in {"US$", "USD", "$"} or unit in {"美元", "USD"}:
        return "USD"
    if prefix in {"CNY", "RMB", "¥", "￥"} or unit in {"元", "人民币", "CNY"}:
        return "CNY"
    return None


def _reference_price_field(field: str) -> tuple[float, str] | None:
    """Read one labelled price field without borrowing another field's number."""
    text = field.strip().lstrip("|｜").strip()
    if not text:
        return None
    if text[:1] in "（(【":
        closing = min(
            (index for index in (text.find(character) for character in "）)】") if index > 0),
            default=-1,
        )
        if closing > 0:
            inner = text[1:closing].strip()
            if not re.fullmatch(r"\d{4,6}(?:\.(?:SH|SZ|HK|BJ))?", inner, re.I):
                text = inner
    if "|" in text or "｜" in text:
        head, tail = re.split(r"[|｜]", text, maxsplit=1)
        if not re.search(r"元|港元|港币|美元|CNY|RMB|USD|HKD|¥|￥|\$", head, re.I):
            text = tail
    text = _cut_reference_field(text)
    if not text or REFERENCE_FIELD_REJECT.search(text):
        return None
    text = re.sub(r"^[:：]\s*", "", text)
    text = REFERENCE_FIELD_DATE_PREFIX.sub("", text, count=1)
    for _ in range(4):
        stripped = REFERENCE_ANNOTATION_PREFIX.sub("", text, count=1)
        if stripped == text:
            break
        text = stripped.lstrip()
    text = text.strip()
    match = REFERENCE_PRICE_PATTERN.match(text)
    if not match:
        return None
    currency = _reference_currency(match.group("prefix") or "", match.group("unit") or "")
    if not currency:
        return None
    value = float(match.group("value").replace(",", ""))
    if not 0 < value < 1_000_000:
        return None
    following = text[match.end() :].lstrip()
    if following[:1] in set("年月日%％亿万倍xX:：-、"):
        return None
    if following.startswith("/") and len(following) > 1 and following[1].isdigit():
        return None
    return value, currency


def extract_report_reference_price(
    lines: list[str], market: str | None
) -> dict[str, Any] | None:
    """Extract the explicitly labelled price on which the report decision was made.

    This is not a buy threshold. It is used only to prevent a report saying
    "current price can buy" from remaining actionable after the quote has risen
    above the price that the author actually assessed. A candidate must sit in
    the field directly behind its own current-price label, must carry its own
    currency marker, and must not sit in a target, trigger, or valuation
    context. When no such price can be tied to a label, the function returns
    None so the execution layer falls back to review.
    """
    if market not in {"A股", "港股", "美股"}:
        return None
    expected_currency = {"A股": "CNY", "港股": "HKD", "美股": "USD"}[market]
    # Reports sometimes state the assessed price below the header block, so the
    # scan is wider than the cutoff window; every candidate still has to sit
    # directly behind its own current-price label.
    for line_number, raw_line in enumerate(lines[:240], start=1):
        text = _reference_field_text(raw_line)
        if not text or not any(label.casefold() in text.casefold() for label in REFERENCE_PRICE_LABELS):
            continue
        for _label, context, segment in labelled_date_segments(text, REFERENCE_PRICE_LABELS):
            if REFERENCE_LABEL_CONTEXT_REJECT.search(context) or context.rstrip().endswith("招"):
                continue
            parsed = _reference_price_field(segment)
            if not parsed:
                continue
            value, currency = parsed
            if currency != expected_currency:
                continue
            return {
                "price": value,
                "currency": currency,
                "line": line_number,
                "source": "主报告明确标注的分析基准价",
            }
    return None


def parse_frontmatter(lines: list[str]) -> dict[str, str]:
    """Parse the small YAML frontmatter subset used by generated reports."""
    if not lines or lines[0].strip() != "---":
        return {}
    values: dict[str, str] = {}
    for line in lines[1:80]:
        if line.strip() == "---":
            return values
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:\s*(.*?)\s*$", line)
        if not match:
            continue
        value = match.group(2).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        values[match.group(1)] = value
    return {}


def frontmatter_date(value: str | None) -> str | None:
    """Validate a frontmatter date without falling back to filename timestamps."""
    return parse_date(value or "")


def extract_technical_lights(lines: list[str]) -> list[dict[str, str]]:
    """Extract the fixed four-row trend-light table from a technical report."""
    start = next(
        (index for index, line in enumerate(lines) if re.sub(r"[#*\s]", "", line).startswith("三盏趋势灯")),
        None,
    )
    if start is None:
        return []
    lights: list[dict[str, str]] = []
    for line in lines[start + 1 : start + 24]:
        if not line.lstrip().startswith("|"):
            if lights:
                break
            continue
        cells = [clean_markdown(cell) for cell in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0] in {"观察维度", "---"} or re.fullmatch(r":?-{3,}:?", cells[0]):
            continue
        signal = cells[1].replace("信号", "").strip()
        if signal not in {"绿", "黄", "红"}:
            continue
        lights.append({"dimension": cells[0], "light": signal, "meaning": cells[2]})
    return lights


def technical_snapshot(report_path: Path, repo_root: Path, registry: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Read a technical report as an auxiliary snapshot, never a decision candidate."""
    relative = report_path.relative_to(repo_root)
    if any(part in SKIPPED_PATH_PARTS for part in relative.parts):
        return None
    text = report_path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    frontmatter = parse_frontmatter(lines)
    if frontmatter.get("type") != "technical-analysis":
        return None
    company = normalize_company_name(frontmatter.get("company", ""))
    ticker = (frontmatter.get("ticker") or "").upper() or None
    registry_entry = registry_company(registry, company, ticker)
    if registry_entry:
        company = str(registry_entry["canonical_name"])
    analysis_date = frontmatter_date(frontmatter.get("analysis_date"))
    data_cutoff = frontmatter_date(frontmatter.get("data_cutoff"))
    lights = extract_technical_lights(lines)
    required_dimensions = {"短期（20日）", "中期（60日）", "长期（200日）", "量能确认"}
    light_dimensions = {item["dimension"] for item in lights}
    try:
        latest_price = float(frontmatter["latest_price"])
    except (KeyError, ValueError):
        latest_price = None
    publishable = frontmatter.get("publishable", "").casefold() == "true"
    display_complete = bool(
        company
        and analysis_date
        and data_cutoff
        and frontmatter.get("technical_state")
        and frontmatter.get("preferred_observation_zone")
        and latest_price is not None
        and required_dimensions <= light_dimensions
    )
    return {
        "company": company,
        "ticker": ticker,
        "status": "ready" if publishable and display_complete else "review",
        "report_path": report_path.relative_to(repo_root).as_posix(),
        "analysis_date": analysis_date,
        "data_cutoff": data_cutoff,
        "analysis_mode": frontmatter.get("analysis_mode") or "daily_close",
        "state": frontmatter.get("technical_state") or "待复核",
        "confidence": frontmatter.get("technical_confidence") or "待复核",
        "publishable": publishable,
        "latest_price": latest_price,
        "currency": frontmatter.get("currency") or None,
        "observation_zone": frontmatter.get("preferred_observation_zone") or None,
        "fundamental_entry_plan": frontmatter.get("fundamental_entry_plan") or None,
        "combined_candidate_zone": frontmatter.get("combined_candidate_zone") or None,
        "valid_buy_candidate": frontmatter.get("valid_buy_candidate") or None,
        "lights": lights,
    }


def technical_snapshot_rank(snapshot: dict[str, Any]) -> tuple[str, str, str]:
    """Rank technical snapshots only by their explicit market and analysis dates."""
    return (
        snapshot.get("data_cutoff") or "0000-00-00",
        snapshot.get("analysis_date") or "0000-00-00",
        snapshot.get("report_path") or "",
    )


def attach_technical_snapshots(
    decisions: list[dict[str, Any]], snapshots: list[dict[str, Any]]
) -> None:
    """Attach one latest technical snapshot without changing fundamental decisions."""
    by_ticker: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    by_company_without_ticker: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for snapshot in snapshots:
        if snapshot.get("ticker"):
            by_ticker[str(snapshot["ticker"])].append(snapshot)
        elif snapshot.get("company"):
            by_company_without_ticker[str(snapshot["company"])].append(snapshot)

    for decision in decisions:
        ticker = str(decision.get("ticker") or "").upper()
        candidates = by_ticker.get(ticker, []) if ticker else by_company_without_ticker.get(str(decision["company"]), [])
        if not candidates:
            # Canonical-name matching is only a fallback when the technical report has no ticker.
            candidates = by_company_without_ticker.get(str(decision["company"]), [])
        if candidates:
            decision["technical_analysis"] = max(candidates, key=technical_snapshot_rank).copy()
        else:
            decision["technical_analysis"] = {"status": "missing", "lights": []}


def load_intraday_technical(data_directory: Path) -> dict[str, Any]:
    """Load the optional independent 30-minute layer without failing daily builds."""
    payload = load_json(
        data_directory / "intraday_technical.json",
        {
            "schema_version": 1,
            "status": "missing",
            "interval": "30m",
            "companies": [],
            "failures": [],
        },
    )
    if payload.get("schema_version") != 1:
        raise ValueError("Unsupported intraday technical schema")
    if not isinstance(payload.get("companies"), list) or not isinstance(payload.get("failures"), list):
        raise ValueError("Invalid intraday technical payload")
    return payload


def intraday_technical_rank(snapshot: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(snapshot.get("bar_timestamp") or ""),
        str(snapshot.get("data_cutoff") or ""),
        str(snapshot.get("company") or ""),
    )


def attach_intraday_technical(
    decisions: list[dict[str, Any]], payload: dict[str, Any]
) -> None:
    """Attach A-share intraday observations as a separate, non-decision field."""
    by_ticker: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    by_company: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for snapshot in payload.get("companies") or []:
        if not isinstance(snapshot, dict):
            continue
        if snapshot.get("ticker"):
            by_ticker[str(snapshot["ticker"]).upper()].append(snapshot)
        if snapshot.get("company"):
            by_company[str(snapshot["company"])].append(snapshot)

    failures = {
        str(item.get("ticker") or "").upper(): item
        for item in payload.get("failures") or []
        if isinstance(item, dict) and item.get("ticker")
    }
    for decision in decisions:
        if str(decision.get("market") or "") != "A股":
            decision["intraday_technical_analysis"] = {
                "status": "not_applicable",
                "analysis_mode": "intraday_30m",
                "interval": payload.get("interval") or "30m",
                "reason": "30分钟技术面目前只覆盖A股",
                "lights": [],
            }
            continue
        ticker = str(decision.get("ticker") or "").upper()
        candidates = by_ticker.get(ticker) or by_company.get(str(decision.get("company") or "")) or []
        if candidates:
            decision["intraday_technical_analysis"] = max(candidates, key=intraday_technical_rank).copy()
        elif ticker in failures:
            failure = failures[ticker]
            decision["intraday_technical_analysis"] = {
                "status": "failed",
                "analysis_mode": "intraday_30m",
                "interval": payload.get("interval") or "30m",
                "error": failure.get("error") or "盘中数据抓取失败",
                "lights": [],
            }
        else:
            decision["intraday_technical_analysis"] = {
                "status": "missing",
                "analysis_mode": "intraday_30m",
                "interval": payload.get("interval") or "30m",
                "lights": [],
            }


def load_decision_reviews(data_directory: Path) -> dict[str, Any]:
    """Load optional DeepSeek cross-module review results as a separate layer."""
    payload = load_json(
        data_directory / "decision_reviews.json",
        {"schema_version": 1, "status": "missing", "model": None, "reviews": []},
    )
    if payload.get("schema_version") != 1 or not isinstance(payload.get("reviews"), list):
        raise ValueError("Invalid decision review payload")
    return payload


def load_manual_execution_reviews(data_directory: Path) -> dict[str, Any]:
    """Load the auditable human decision layer for the reviewed A-share universe."""
    payload = load_json(
        data_directory / "manual_execution_reviews.json",
        {"schema_version": 1, "status": "missing", "categories": {}},
    )
    schema_version = payload.get("schema_version")
    valid = (
        schema_version == 1
        and isinstance(payload.get("categories"), dict)
    ) or (
        schema_version == 2
        and isinstance(payload.get("reviews"), dict)
    )
    if not valid:
        raise ValueError("Invalid manual execution review payload")
    return payload


def a_share_selection_manifest(decisions: list[dict[str, Any]]) -> str:
    """Hash the exact ticker/report pairs whose conclusions were manually reviewed."""
    rows = sorted(
        (
            str(item.get("ticker") or "").upper(),
            str(item.get("report_path") or ""),
        )
        for item in decisions
        if item.get("market") == "A股"
    )
    serialized = "\n".join(f"{ticker}|{report_path}" for ticker, report_path in rows)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def file_sha256(repo_root: Path, relative_path: str | None) -> str | None:
    """Hash one repository file without allowing paths to escape the checkout."""
    if not relative_path:
        return None
    candidate = (repo_root / str(relative_path)).resolve()
    try:
        candidate.relative_to(repo_root.resolve())
    except ValueError:
        return None
    if not candidate.is_file():
        return None
    return canonical_file_sha256(candidate)


def manual_review_source_snapshot(
    decision: dict[str, Any], source_report: str | None, repo_root: Path
) -> dict[str, Any]:
    """Return the exact per-stock inputs that keep a human review valid."""
    report_path = str(decision.get("report_path") or "")
    checklist = decision.get("checklist") if isinstance(decision.get("checklist"), dict) else {}
    checklist_path = str(checklist.get("report_path") or "") or None
    return {
        "ticker": str(decision.get("ticker") or "").upper(),
        "main_report": {
            "path": report_path or None,
            "sha256": file_sha256(repo_root, report_path),
        },
        "checklist": {
            "path": checklist_path,
            "sha256": file_sha256(repo_root, checklist_path),
        },
        "review_report": {
            "path": source_report or None,
            "sha256": file_sha256(repo_root, source_report),
        },
    }


def manual_review_fingerprint(snapshot: dict[str, Any]) -> str:
    serialized = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def manual_review_valid_until(
    reviewed_at: str | None, explicit: str | None, next_review_date: str | None
) -> str | None:
    candidates: list[date] = []
    if explicit:
        try:
            candidates.append(date.fromisoformat(str(explicit)[:10]))
        except ValueError:
            pass
    if reviewed_at:
        try:
            candidates.append(datetime.fromisoformat(str(reviewed_at)).date() + timedelta(days=30))
        except ValueError:
            pass
    if next_review_date:
        try:
            candidates.append(date.fromisoformat(str(next_review_date)[:10]))
        except ValueError:
            pass
    return min(candidates).isoformat() if candidates else None


def legacy_manual_review_records(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Read schema v1 without retaining its universe-wide failure behavior."""
    records: dict[str, dict[str, Any]] = {}
    for category, definition in (payload.get("categories") or {}).items():
        if not isinstance(definition, dict) or not isinstance(definition.get("tickers"), list):
            continue
        for raw_ticker in definition["tickers"]:
            ticker = str(raw_ticker).upper()
            if ticker in records:
                continue
            records[ticker] = {
                "category": category,
                "execution_key": definition.get("execution_key"),
                "label": definition.get("label"),
                "detail": definition.get("detail"),
                "opportunity_tier": definition.get("opportunity_tier"),
                "opportunity_summary": definition.get("opportunity_summary"),
                "checklist_blocked": definition.get("checklist_blocked") is True,
                "reviewed_at": payload.get("reviewed_at"),
                "price_as_of": payload.get("price_as_of"),
                "source_report": payload.get("source_report"),
                "reviewer": payload.get("reviewer"),
            }
    return records


def attach_manual_execution_reviews(
    decisions: list[dict[str, Any]],
    payload: dict[str, Any],
    repo_root: Path = ROOT,
    as_of: date | None = None,
) -> None:
    """Attach independent per-stock reviews and fail closed only for stale records."""
    records = (
        payload.get("reviews")
        if payload.get("schema_version") == 2
        else legacy_manual_review_records(payload)
    )
    records = records if isinstance(records, dict) else {}
    current_date = as_of or datetime.now().astimezone().date()
    for decision in decisions:
        if decision.get("market") not in REALTIME_MARKETS:
            decision.update(
                {
                    "validity_state": "research_only",
                    "invalidation_reason": "当前市场不在 A 股 + 港股实时支持范围，仅保留研究浏览",
                    "valid_until": None,
                    "source_fingerprint_sha256": None,
                    "market_session_state": "research_only",
                    "quote_freshness": "not_applicable",
                    "next_trading_day_candidate": False,
                }
            )
            continue
        ticker = str(decision.get("ticker") or "").upper()
        raw = records.get(ticker)
        if not isinstance(raw, dict):
            snapshot = manual_review_source_snapshot(decision, None, repo_root)
            current_fingerprint = manual_review_fingerprint(snapshot)
            missing = {
                "schema_version": 2,
                "status": "missing",
                "validity_state": "missing",
                "invalidation_reason": "该股票尚无逐股人工复核记录",
                "execution_key": "review",
                "source": "human_review",
                "valid_until": None,
                "source_snapshot": snapshot,
                "source_fingerprint_sha256": current_fingerprint,
                "current_source_fingerprint_sha256": current_fingerprint,
            }
            decision["manual_execution_review"] = missing
            decision.update(
                {
                    "validity_state": "missing",
                    "invalidation_reason": missing["invalidation_reason"],
                    "valid_until": None,
                    "source_fingerprint_sha256": current_fingerprint,
                    "market_session_state": "runtime_required",
                    "quote_freshness": "runtime_required",
                    "next_trading_day_candidate": False,
                }
            )
            continue
        source_report = str(raw.get("source_report") or payload.get("source_report") or "") or None
        snapshot = manual_review_source_snapshot(decision, source_report, repo_root)
        current_fingerprint = manual_review_fingerprint(snapshot)
        expected_fingerprint = str(raw.get("source_fingerprint_sha256") or "")
        valid_until = manual_review_valid_until(
            str(raw.get("reviewed_at") or payload.get("reviewed_at") or "") or None,
            str(raw.get("valid_until") or "") or None,
            str((decision.get("checklist") or {}).get("next_review_date") or "") or None,
        )
        reason = None
        if payload.get("status") != "ready":
            reason = "人工复核数据未处于 ready 状态"
        elif payload.get("schema_version") == 2 and expected_fingerprint != current_fingerprint:
            checklist_cutoff = str((decision.get("checklist") or {}).get("data_cutoff") or "")
            if checklist_cutoff:
                reason = (
                    "主报告、Checklist 或人工复核依据已经变化"
                    f"（当前 Checklist 数据截止：{checklist_cutoff}）"
                )
            else:
                reason = "主报告、Checklist 或人工复核依据已经变化"
        elif valid_until and current_date > date.fromisoformat(valid_until):
            reason = f"人工复核已于 {valid_until} 到期"
        validity_state = "stale" if reason else "ready"
        record = {
            "schema_version": 2,
            "status": "stale" if reason else "ready",
            "validity_state": validity_state,
            "invalidation_reason": reason,
            "source": "human_review",
            "reviewer": raw.get("reviewer") or payload.get("reviewer") or "人工复核",
            "reviewed_at": raw.get("reviewed_at") or payload.get("reviewed_at"),
            "valid_until": valid_until,
            "price_as_of": raw.get("price_as_of") or payload.get("price_as_of"),
            "source_report": source_report,
            "category": raw.get("category"),
            "execution_key": "review" if reason else raw.get("execution_key"),
            "label": raw.get("label"),
            "detail": raw.get("detail"),
            "opportunity_tier": None if reason else raw.get("opportunity_tier"),
            "opportunity_summary": None if reason else raw.get("opportunity_summary"),
            "checklist_blocked": raw.get("checklist_blocked") is True,
            # Optional explicit acknowledgement of one formal Drift result.
            # A later generic execution review must never close a major Drift.
            "resolved_drift_trigger_fingerprint": raw.get(
                "resolved_drift_trigger_fingerprint"
            ),
            "source_snapshot": snapshot,
            "source_fingerprint_sha256": expected_fingerprint or current_fingerprint,
            "current_source_fingerprint_sha256": current_fingerprint,
        }
        decision["manual_execution_review"] = record
        decision.update(
            {
                "validity_state": validity_state,
                "invalidation_reason": reason,
                "valid_until": valid_until,
                "source_fingerprint_sha256": expected_fingerprint or current_fingerprint,
                "market_session_state": "runtime_required",
                "quote_freshness": "runtime_required",
                "next_trading_day_candidate": (
                    not reason and raw.get("execution_key") in {"actionable", "trial"}
                ),
            }
        )


def load_opportunity_scans(data_directory: Path) -> dict[str, Any]:
    """Load model-led opportunity scans without changing report decisions.

    The scan is intentionally a separate display layer.  It contains the
    semantic opinion and panel classification; it must never be folded
    back into the deterministic current-execution classification.
    """
    payload = load_json(
        data_directory / "opportunity_scans.json",
        {"schema_version": 1, "status": "missing", "models": [], "scans": []},
    )
    if (
        not isinstance(payload, dict)
        or payload.get("schema_version") not in SUPPORTED_OPPORTUNITY_SCAN_SCHEMA_VERSIONS
        or not isinstance(payload.get("scans"), list)
    ):
        raise ValueError("Invalid opportunity scan payload")
    return payload


def public_opportunity_scans(payload: dict[str, Any]) -> dict[str, Any]:
    """Remove the large audit-only evidence snapshot from the public site copy.

    The complete model input remains in data/investment-dashboard for audit.
    The browser only needs the assessment, classification, and compact quote
    context, which keeps the landing page responsive after a full-market scan.
    """
    public = {key: value for key, value in payload.items() if key != "scans"}
    scans: list[dict[str, Any]] = []
    for record in payload.get("scans", []) if isinstance(payload.get("scans"), list) else []:
        if not isinstance(record, dict):
            continue
        compact = {key: value for key, value in record.items() if key != "input_snapshot"}
        snapshot = record.get("input_snapshot") if isinstance(record.get("input_snapshot"), dict) else {}
        compact["input_context"] = {
            "current_quote": snapshot.get("current_quote") or {},
            "local_price_context": snapshot.get("local_price_context") or {},
            "report_data_cutoff": (snapshot.get("report") or {}).get("data_cutoff")
            if isinstance(snapshot.get("report"), dict)
            else None,
        }
        scans.append(compact)
    public["scans"] = scans
    public["public_payload"] = "compact; full evidence snapshot retained in data/investment-dashboard"
    return public


def extract_report_completed_date(lines: list[str]) -> str | None:
    """Extract an explicitly labelled report completion date for tie-breaking.

    This is intentionally separate from the data cutoff. It is only used when
    two reports cover the same data date, so newer completed research can
    supersede an earlier tracking note without relying on file timestamps.
    """
    labels = (
        "报告完成日期",
        "报告完成日",
        "报告生成日期",
        "研究完成日",
        "研究日期",
        "报告日期",
        "分析日期",
        "撰写日期",
        "建立日期",
        "完成日期",
    )
    dates: list[str] = []
    for line in lines[:120]:
        for _label, _before, segment in labelled_date_segments(line, labels):
            parsed = first_date_in_text(segment)
            if parsed:
                dates.append(parsed)
    return max(dates) if dates else None


def extract_ticker(text: str) -> str | None:
    """Extract a standard A-share, Beijing-board, or Hong Kong ticker."""
    match = TICKER_PATTERN.search(text)
    if match:
        ticker = match.group(1).upper()
        return f"{ticker.zfill(8)[:-3]}.HK" if ticker.endswith(".HK") and len(ticker) < 8 else ticker
    match = SIX_DIGIT_TICKER_PATTERN.search(text)
    if match:
        code = match.group(1)
        return f"{code}.SH" if code.startswith(("6", "9")) else f"{code}.SZ"
    return None


def us_ticker_token(value: str | None) -> str | None:
    """Return a validated US-style ticker token, or None for known non-tickers."""
    token = str(value or "").strip().upper()
    if not token or not US_TICKER_TOKEN_PATTERN.fullmatch(token):
        return None
    if token in US_TICKER_BLOCKLIST:
        return None
    # Fiscal/period labels such as FY2025 or H1 are never tickers.
    if re.fullmatch(r"(?:FY|CY|Q|H|E|G)\d{2,4}", token):
        return None
    return token


def extract_us_ticker(text: str) -> str | None:
    """Extract an exchange-qualified US ticker such as ``NASDAQ: QCOM``."""
    match = US_EXCHANGE_PATTERN.search(text or "")
    return us_ticker_token(match.group(1)) if match else None


def extract_subject_ticker(
    lines: list[str],
    company: str,
    registry: list[dict[str, Any]] | None = None,
) -> str | None:
    """Extract only a ticker explicitly bound to the report subject.

    Arbitrary six-digit values in valuation tables and competitor sections are
    not stock identity. A ticker is accepted only from frontmatter, a labelled
    code field, a heading that also names the subject company, or a registry
    entry. US listings are accepted from exchange-qualified fields and, on the
    H1 ``Company (TICKER)`` line, only when the registry already knows the
    token so private-company abbreviations cannot invent listings.
    """
    frontmatter_ticker = str(parse_frontmatter(lines).get("ticker") or "").strip()
    if frontmatter_ticker:
        return extract_ticker(frontmatter_ticker) or us_ticker_token(frontmatter_ticker)
    registered_tickers: set[str] = set()
    for entry in registry or []:
        registered_tickers.update(us_ticker_token(item) or "" for item in entry.get("tickers", []))
    registered_tickers.discard("")
    normalized_company = normalize_company_name(company)
    # Explicit code fields win over any heading convention.
    for line in lines[:120]:
        if not re.search(r"(?:股票代码|证券代码|股份代码|公司代码|Ticker)\s*[:：|｜]", line, re.I):
            continue
        cleaned = clean_markdown(line)
        ticker = extract_ticker(cleaned) or extract_us_ticker(cleaned)
        if ticker:
            return ticker
    for line in lines[:120]:
        cleaned = clean_markdown(line)
        if line.lstrip().startswith("#") and normalized_company.casefold() in normalize_company_name(cleaned).casefold():
            ticker = extract_ticker(cleaned) or extract_us_ticker(cleaned)
            if ticker:
                return ticker
            paren = US_PAREN_TICKER_PATTERN.search(cleaned)
            if paren:
                token = us_ticker_token(paren.group(1))
                if token and (not registry or token in registered_tickers):
                    return token
    return None


def market_for_ticker(ticker: str | None, market_hint: str | None = None) -> str:
    """Return a display market, prioritizing an explicit ticker suffix."""
    if ticker and ticker.endswith(".HK"):
        return "港股"
    if ticker and ticker.endswith((".SH", ".SZ", ".BJ")):
        return "A股"
    if ticker and US_TICKER_TOKEN_PATTERN.fullmatch(ticker) and ticker.upper() not in US_TICKER_BLOCKLIST:
        # Bare uppercase tokens only reach this path from exchange-qualified
        # fields, H1 ``Company (TICKER)`` headings, or the company registry.
        return "美股"
    return market_hint or "未识别"


def extract_title(lines: list[str], fallback: str) -> str:
    """Use the first H1 heading as a report title when available."""
    for line in lines[:80]:
        if line.startswith("# "):
            return clean_markdown(line[2:]) or fallback
    return fallback


def decision_section(lines: list[str]) -> list[str]:
    """Return the most decision-specific report section, if one exists."""
    starts: list[int] = []
    for index, line in enumerate(lines):
        if (
            line.lstrip().startswith("#")
            and DECISION_CONTRACT_HEADING not in line
            and any(marker in line for marker in DECISION_MARKERS)
        ):
            starts.append(index)
    if starts:
        start = starts[-1]
        end = min(len(lines), start + 48)
        for index in range(start + 1, min(len(lines), start + 48)):
            if index > start + 2 and lines[index].startswith("## "):
                end = index
                break
        return lines[start:end]

    for index, line in enumerate(lines[:100]):
        if "一句话投资判断" in line:
            return lines[index : min(len(lines), index + 20)]
    return []


def _action_from_blob(blob: str) -> str | None:
    """Map one focused decision blob to a coarse action label.

    Priority favors the explicit stance (观望/回避/不追) over nested price-band
    language such as "到 XX 元再分批建仓", which previously caused false 分批买入.
    """
    text = clean_markdown(blob)
    if not text:
        return None
    # Ignore pure signal-table headers that are not the stance itself.
    if re.fullmatch(r"(卖出信号|加仓信号|买入信号|风险信号)", text):
        return None

    if re.search(
        r"坚决回避|明确回避|当前回避|回避当前|不建议买入|不宜买入|不要买入|"
        r"暂不买入|先不买入|远离|坚决不买|不要追",
        text,
    ):
        return "观察"
    # Dual stance common in team reports: holders hold, new money does not chase.
    if re.search(r"持有\s*[/、]\s*观望|持有或观望|观望\s*[/、]\s*持有", text):
        return "持有"
    if re.search(r"不追高|不追价|不追", text) and not re.search(r"持有", text):
        return "观察"
    if re.search(
        r"立即卖出|大幅减仓|建议卖出|建议减仓|进入.{0,8}减仓|减仓观察|考虑减仓|清仓|锁定利润",
        text,
    ) and not re.search(r"卖出信号|加仓信号|离场信号|减仓信号", text):
        return "减仓/卖出"
    if re.search(
        r"观望为主|继续观察|保持观望|建议观望|观望|等待更好|等待.{0,8}买点|"
        r"放入观察|只观察|暂观望|先观望|等待基本面|等待验证",
        text,
    ):
        return "观察"
    if re.search(r"持有但不加|持有[/\s、与和]*观望|继续持有(?!.*买入)|持有观望", text):
        return "持有"
    if re.search(r"强烈买入|积极买入|重点买入", text) and not re.search(r"观望|等待|回避|不追", text):
        return "买入"
    if re.search(
        r"小额分批买入|分批买入|分批建仓|逐步建仓|逢低建仓|可开始.{0,8}买入|开始建仓|可建仓|适度建仓|"
        r"建议.{0,6}买入|可以买入|可配置|可研究分批",
        text,
    ) and not re.search(r"观望为主|等待更好|回避|不追|等待.{0,8}买点", text):
        return "分批买入"
    if re.search(r"持有", text) and not re.search(r"买入|建仓", text):
        return "持有"
    if re.search(r"观察|等待", text):
        return "观察"
    return None


def classify_action(section: list[str]) -> str:
    """Classify the dominant action in a decision section conservatively.

    Prefer explicit conclusion lines and the 空仓者 (new-money) stance. Nested
    "到某价格再分批" language must not override a primary 观望/回避 conclusion.
    """
    text = "\n".join(section)

    # 1) Explicit conclusion sentences.
    conclusion_pattern = (
        r"(?:明确结论|一句话投资判断|综合结论|最终结论|结论)[：:\s]*\**([^\n]{4,240})"
    )
    for match in re.finditer(conclusion_pattern, text):
        hit = _action_from_blob(match.group(1))
        if hit:
            return hit

    # 2) 空仓者 guidance in Markdown tables or prose.
    empty_blobs: list[str] = []
    table_pattern = r"空仓者[^\n|]{0,16}\|\s*\**([^\n|]{4,280})"
    prose_pattern = r"空仓者[：:\s]+([^\n]{4,240})"
    for match in re.finditer(table_pattern, text):
        empty_blobs.append(match.group(1))
    for match in re.finditer(prose_pattern, text):
        empty_blobs.append(match.group(1))
    for blob in empty_blobs:
        hit = _action_from_blob(blob)
        if hit:
            return hit

    # 3) Whole decision section with the same conservative priority.
    hit = _action_from_blob(text)
    if hit:
        return hit
    if re.search(
        r"立即卖出|大幅减仓|建议卖出|建议减仓|进入.{0,8}减仓|减仓观察|考虑减仓|清仓",
        text,
    ) and not re.search(r"卖出信号|加仓信号|离场信号|减仓信号", text):
        return "减仓/卖出"
    return "未提取"


def extract_summary(section: list[str]) -> str:
    """Extract a readable decision summary from a selected section."""
    preferred = [
        line
        for line in section
        if any(marker in line for marker in ("明确结论", "一句话投资判断", "空仓者", "投资建议"))
    ]
    for line in [*preferred, *section]:
        summary = clean_markdown(line)
        has_explicit_action = len(summary) >= 8 and re.search(
            r"观察|等待|买入|建仓|持有|减仓|卖出|不追",
            summary,
        )
        if (len(summary) >= 16 or has_explicit_action) and not re.fullmatch(r"[-:| ]+", summary):
            return summary[:360]
    return "未提取到可供看板展示的结论。"


def format_price_match(match: re.Match[str]) -> str | None:
    """Convert a PRICE_PATTERN match into a display string with unit or currency."""
    currency = (match.group("currency") or "").upper()
    unit = match.group("unit") or ""
    if not currency and not unit:
        return None
    if currency in {"HK$", "HKD"} or unit == "港元":
        prefix = "HK$"
    elif currency in {"US$", "USD", "$"} or unit == "美元":
        prefix = "US$"
    else:
        prefix = ""
    value = match.group("first")
    if match.group("second"):
        value = f"{value}-{match.group('second')}"
    operator = match.group("operator") or ""
    return f"{operator}{prefix}{value}{'' if prefix else ' 元'}"


def extract_buy_price(section: list[str], market: str | None = None) -> str | None:
    """Extract the best-supported buy or add position price from a conclusion.

    Price candidates must contain an explicit unit or currency. This prevents a
    report year, P/E ratio, or other bare number from becoming a false price.
    When the listing market is known, a candidate quoted for another market is
    skipped so dual-listed reports cannot leak HKD/USD bands into an A-share
    conclusion.
    """
    candidates: list[tuple[int, str]] = []
    action_line = re.compile(
        r"买入|建仓|加仓|空仓|观察名单|等待|回落至|跌至|低于|优先|稳健|激进|保守|安全边际|价格区间|目标价|合理价"
    )
    for line in section:
        if not action_line.search(line):
            continue
        buy_context = re.search(
            r"买入|建仓|加仓|分批|首批|配置|逢低|等待|回落至|跌至|低于|以下|不高于",
            line,
        )
        target_context = re.search(
            r"目标价|目标市值|分析师|券商|一致预期|平均目标|内在价值|估值修复|合理价格区间|合理估值区间",
            line,
        )
        current_context = re.search(
            r"当前股价|现价|股价为|当前价|当前\s*[$HKUS]?\s*\d|股价约|当前约|股价\s*[:：]\s*(?:约)?\s*[$HKUS]?\s*\d",
            line,
        )
        historical_context = re.search(r"回购平均|历史平均|过去.{0,6}平均|平均成本", line)
        if not buy_context:
            continue
        if target_context and not re.search(r"买入|建仓", line):
            continue
        if historical_context and not re.search(r"买入|建仓", line):
            continue
        if current_context and not re.search(r"买入|建仓|加仓|分批|等待|低于|以下|回落|跌至", line):
            continue
        if re.search(r"如果|若|假设", line) and not re.search(r"买入|建仓|加仓|分批", line):
            continue
        if re.search(r"以.{0,14}(?:买入|建仓).{0,14}(?:\d+\s*年|年后)", line):
            continue
        if re.search(r"\d+\s*年后", line) and not re.search(r"等待|回调|跌至|建仓|买入|低于", line):
            continue
        if re.search(r"从\s*[^。；]{0,20}(?:跌到|跌至|涨到|涨至)", line):
            continue
        # Parenthetical PE-linked bands: PE 12-13x（约20-23元）
        for pe_match in re.finditer(
            r"(?:PE|市盈率).{0,40}?(?:约)?\s*(\d+(?:\.\d+)?)\s*[-—~至到]\s*(\d+(?:\.\d+)?)\s*元",
            line,
            flags=re.I,
        ):
            display = f"{pe_match.group(1)}-{pe_match.group(2)} 元"
            score = 55
            if re.search(r"建仓|买入", line):
                score += 20
            candidates.append((score, display))
        for match in PRICE_PATTERN.finditer(line):
            # Commodity/financial metrics are not share prices even when they
            # carry a currency symbol.
            following = line[match.end() :]
            if re.match(r"\s*/\s*(?:吨|桶|股|盎司|公斤|千克)", following):
                continue
            if re.match(r"\s*(?:亿|万|千)", following):
                continue
            before = line[max(0, match.start() - 10) : match.start()]
            if re.search(r"铜价|铝价|金价|油价|白银|钼|多晶硅|碳酸锂|股息|分红|每股收益|EPS|每ADS", before):
                continue
            if re.search(r"内在价值|DCF|公允价值|目标价|目标市值|合理价", before):
                continue
            display = format_price_match(match)
            if not display:
                continue
            if market and not _price_plan_matches_market(
                {"price_range": display, "action": "买入"}, market
            ):
                continue
            score = 0
            if current_context:
                before = line[max(0, match.start() - 12) : match.start()]
                if not re.search(r"低于|以下|不高于|跌至|回落至|以内|约", before):
                    score -= 100
            if re.search(r"买入|建仓", line):
                score += 50
            if re.search(r"等待|观察名单|轻仓观察", line):
                score += 40
            if "加仓" in line:
                score += 35
            if "空仓" in line:
                score += 20
            if "目标价" in line and not re.search(r"买入|建仓|等待", line):
                score += 15
            if "当前股价" in line and not re.search(r"买入|建仓", line):
                score -= 30
            if re.search(r"市值|营收|净利润|亿元", line) and "元" in display:
                if "亿" in line[max(0, match.start() - 6): match.end() + 6]:
                    continue
            if re.fullmatch(r"(?:≤|≥|<|>|低于|高于)?\s*20\d{2}\s*元?", display):
                continue
            candidates.append((score, display))
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def markdown_cells(line: str) -> list[str] | None:
    """Return cells from one ordinary Markdown table row, excluding separators."""
    stripped = line.strip()
    if not stripped.startswith("|") or stripped.count("|") < 2:
        return None
    cells = [clean_markdown(cell) for cell in stripped.strip("|").split("|")]
    if all(re.fullmatch(r"[: -]*", cell) for cell in cells):
        return None
    return cells


def is_contract_null(value: str | None) -> bool:
    """Return whether a contract cell intentionally carries no usable value."""
    return clean_markdown(value or "") in DECISION_CONTRACT_NULL_VALUES


def contract_ticker(value: str) -> str | None:
    """Normalize a contract ticker while retaining plain US ticker symbols."""
    if is_contract_null(value):
        return None
    parsed = extract_ticker(f"股票代码：{value}")
    if parsed:
        return parsed
    text = clean_markdown(value).upper()
    return text if re.fullmatch(r"[A-Z][A-Z0-9.-]{0,14}", text) else None


def extract_decision_contract(lines: list[str]) -> dict[str, Any] | None:
    """Read one complete, validated dashboard contract from a report.

    Contracts are deliberately strict. A malformed or incomplete one is ignored
    so legacy natural-language extraction remains the safe compatibility path.
    """
    headings = [
        index
        for index, line in enumerate(lines)
        if line.lstrip().startswith("#") and DECISION_CONTRACT_HEADING in line
    ]
    if not headings:
        return None

    for heading_index in reversed(headings):
        values: dict[str, str] = {}
        table_started = False
        for index in range(heading_index + 1, min(len(lines), heading_index + 48)):
            cells = markdown_cells(lines[index])
            if cells is None:
                if table_started:
                    if lines[index].lstrip().startswith("|"):
                        # Markdown table separators are intentionally filtered by
                        # markdown_cells; they do not end the contract table.
                        continue
                    break
                continue
            if len(cells) < 2:
                continue
            if cells[0] == "字段" and cells[1] in {"内容", "值"}:
                table_started = True
                continue
            if not table_started:
                continue
            field, value = cells[0], cells[1]
            if field not in (*DECISION_CONTRACT_FIELDS, *DECISION_CONTRACT_OPTIONAL_FIELDS) or field in values:
                return None
            values[field] = value

        if not set(DECISION_CONTRACT_FIELDS).issubset(values):
            continue
        if values["契约版本"] != DECISION_CONTRACT_VERSION:
            continue
        if values["报告类型"] not in {"company-fundamental", "company-checklist"}:
            continue
        company = clean_markdown(values["公司"])
        summary = clean_markdown(values["结论摘要"])
        report_completed_at = None if is_contract_null(values["报告日期"]) else parse_date(values["报告日期"])
        data_cutoff = None if is_contract_null(values["数据截止日"]) else parse_date(values["数据截止日"])
        action = clean_markdown(values["基本面建议动作"])
        if (
            not company
            or is_contract_null(company)
            or (not is_contract_null(values["报告日期"]) and not report_completed_at)
            or (not is_contract_null(values["数据截止日"]) and not data_cutoff)
            or action not in DECISION_CONTRACT_ACTIONS
        ):
            continue
        if is_contract_null(summary):
            summary = ""
        market = clean_markdown(values["市场"])
        if not is_contract_null(market) and market not in DECISION_CONTRACT_MARKETS:
            continue
        confidence = clean_markdown(values["研究置信度"])
        if confidence not in {"高", "中", "低", "待复核"}:
            continue

        stances: list[dict[str, str]] = []
        for stance in ("激进型", "稳健型", "保守型"):
            stance_action = clean_markdown(values[f"{stance}动作"])
            price_range = clean_markdown(values[f"{stance}价格区间"])
            if is_contract_null(stance_action) and is_contract_null(price_range):
                continue
            if is_contract_null(stance_action):
                return None
            item = {"stance": stance, "action": stance_action}
            if not is_contract_null(price_range):
                item["price_range"] = price_range
            stances.append(item)

        hard_veto_value = clean_markdown(values.get("硬性否决") or "")
        hard_veto_state = {
            "已触发": "triggered",
            "是": "triggered",
            "true": "triggered",
            "未触发": "clear",
            "否": "clear",
            "false": "clear",
            "0项": "clear",
            "待复核": "unknown",
            "未给出": "unknown",
        }.get(hard_veto_value, "unknown")
        return {
            "version": DECISION_CONTRACT_VERSION,
            "report_type": values["报告类型"],
            "company": company,
            "ticker": contract_ticker(values["股票代码"]),
            "market": None if is_contract_null(market) else market,
            "report_completed_at": report_completed_at,
            "data_cutoff": data_cutoff,
            "action": action,
            "summary": summary or None,
            "investor_stances": stances,
            "invalidation_triggers": clean_markdown(values["买入失效条件"]),
            "next_review_date": parse_date(values["下次复核日期"]),
            "confidence": confidence,
            "hard_veto_state": hard_veto_state,
        }
    return None


CHECKLIST_GATE_NAMES = (
    ("能力圈", ("能力圈", "生意是否容易理解", "生意能否理解")),
    ("好生意", ("好生意", "经济特征")),
    ("护城河", ("护城河", "竞争优势")),
    ("管理层", ("管理层", "人的因素")),
    ("安全边际", ("安全边际", "价格是否足够便宜", "价格与安全边际")),
    ("仓位纪律", ("仓位纪律", "决策纪律")),
)

def checklist_gate_name(text: str) -> str | None:
    """Map a table label or nearby heading to one of the six standard gates."""
    for name, aliases in CHECKLIST_GATE_NAMES:
        if any(alias in text for alias in aliases):
            return name
    return None


def extract_checklist_summary(lines: list[str]) -> str:
    """Extract a concise conclusion from a standalone Checklist report."""
    preferred_markers = (
        "最终判定",
        "总判定",
        "Checklist 结果",
        "Checklist结果",
        "Checklist 结论",
        "Checklist结论",
        "Checklist通过率",
        "Checklist通过",
        "灰色地带",
    )
    candidates = [
        clean_markdown(line)
        for line in lines
        if any(marker.casefold() in line.casefold() for marker in preferred_markers)
    ]
    for candidate in reversed(candidates):
        if len(candidate) >= 8:
            return candidate[:360]
    return ""


def extract_checklist_gates(lines: list[str]) -> list[dict[str, str]]:
    """Extract standard six-gate rows and legacy numbered Checklist rows."""
    gates: list[dict[str, str]] = []
    result_vocab = re.compile(
        r"^(?:通过|不通过|未通过|部分|部分通过|灰色(?:地带)?|条件通过|待验证|待复核|否决|未满足|满足)$"
    )

    def gate_name(label: str) -> str | None:
        matched = checklist_gate_name(label)
        if matched:
            return matched
        if re.match(r"^\s*(?:第[一二三四五六七八九十\d]+关[：:]?|\d+[.、)]|\d+\s+)", label):
            fallback = re.sub(
                r"^\s*(?:第[一二三四五六七八九十\d]+关[：:]?|\d+[.、)]|\d+\s+)\s*",
                "",
                label,
            ).strip()
            return fallback or None
        return None

    for line in lines:
        cells = markdown_cells(line)
        if not cells or len(cells) < 2:
            continue
        score_index = next(
            (
                index
                for index, cell in enumerate(cells)
                if re.fullmatch(r"[★☆]{1,5}", cell.replace(" ", ""))
            ),
            None,
        )
        if score_index is None:
            continue
        score = cells[score_index].replace(" ", "")
        label = " ".join(cells[:score_index]).strip()
        after = [clean_markdown(cell) for cell in cells[score_index + 1 :]]
        before_cell = clean_markdown(cells[score_index - 1]) if score_index >= 1 else ""
        result_first = (
            score_index >= 2
            and bool(result_vocab.match(before_cell))
            and not (after and result_vocab.match(after[0]))
        )
        if result_first:
            result = before_cell
            reason = after[0] if after else ""
        else:
            result = after[0] if after else "待复核"
            reason = after[1] if len(after) > 1 else ""
        matched_name = gate_name(label)
        if not matched_name or any(item["name"] == matched_name for item in gates):
            continue
        gates.append({"name": matched_name, "score": score, "result": result, "reason": reason})

    # Some older reports put the score in prose below a gate heading instead of
    # in the summary table. Prefer the nearest preceding gate heading, then fall
    # back to a nearby text window so unrelated stars are still ignored.
    if len(gates) < len(CHECKLIST_GATE_NAMES):
        for index, line in enumerate(lines):
            score_match = re.search(r"评分[：:]?\s*([★☆]{1,5})", line)
            if not score_match:
                continue
            matched_name: str | None = None
            for back in range(index, max(-1, index - 40), -1):
                candidate = lines[back]
                if candidate.lstrip().startswith("#"):
                    matched_name = checklist_gate_name(candidate)
                    if matched_name:
                        break
            if matched_name is None:
                nearby = " ".join(lines[max(0, index - 12) : index + 1])
                matched_name = checklist_gate_name(nearby)
            if not matched_name or any(item["name"] == matched_name for item in gates):
                continue
            result = "待复核"
            result_match = re.search(r"(?:评分[：:]?\s*[★☆]{1,5}[。；,，、\s]*)((?:不|未)?通过|灰色|条件通过|待验证)", line)
            if result_match:
                result = result_match.group(1)
            gates.append(
                {
                    "name": matched_name,
                    "score": score_match.group(1),
                    "result": result,
                    "reason": clean_markdown(line),
                }
            )

    # A number of legacy reports use a 10-item table without star scores. It is
    # still useful in the board as an auditable pre-buy check, so preserve those
    # rows as generic gates when no six-gate score table was found.
    if not gates:
        generic: list[dict[str, str]] = []
        for line in lines:
            cells = markdown_cells(line)
            if not cells or len(cells) < 3 or not re.fullmatch(r"\d+\.?", cells[0].strip()):
                continue
            label = clean_markdown(cells[1])
            if not label or label in {"检查项", "项目"}:
                continue
            result = clean_markdown(cells[2]) or "待复核"
            reason = clean_markdown(cells[3]) if len(cells) >= 4 else ""
            generic.append({"name": label, "score": "", "result": result, "reason": reason})
        gates = generic
    return gates


def extract_checklist_status(
    lines: list[str], contract: dict[str, Any], gates: list[dict[str, str]]
) -> dict[str, Any]:
    """Build a display-only Checklist summary without changing the main decision."""
    text = "\n".join(lines) + "\n" + str(contract.get("summary") or "")
    hard_veto_state = str(contract.get("hard_veto_state") or "unknown")
    if hard_veto_state not in {"triggered", "clear", "unknown"}:
        hard_veto_state = "unknown"
    if hard_veto_state == "unknown":
        explicit_states: list[str] = []
        for line in lines:
            cleaned = clean_markdown(line)
            if re.search(
                r"(?:暂未|尚未|未|没有|暂无|未发现)[^。；\n]{0,18}触发硬性否决"
                r"|硬性否决\s*[：:]\s*(?:0\s*项|未触发|没有触发|未发现|无|否)",
                cleaned,
            ):
                explicit_states.append("clear")
            elif re.search(
                r"(?:触发硬性否决|硬性否决)\s*[：:]\s*(?!0\s*项|未触发|没有触发|未发现|无|否)\S",
                cleaned,
            ) or re.search(r"(?<!不)是[，,]?\s*(?:已)?触发硬性否决", cleaned):
                explicit_states.append("triggered")
        if explicit_states:
            hard_veto_state = explicit_states[-1]
    hard_veto = hard_veto_state == "triggered"
    summary_text = str(contract.get("summary") or "")
    if hard_veto:
        status = "否决"
    elif "灰色地带" in summary_text and not re.search(r"❌|否决|未通过\s*Checklist", summary_text):
        status = "灰色地带"
    elif re.search(r"未通过[^\n]{0,12}Checklist|Checklist[^\n]{0,25}(?:未通过|不通过)", summary_text):
        status = "未通过"
    elif "灰色地带" in text:
        status = "灰色地带"
    elif re.search(r"未通过[^\n]{0,12}Checklist|Checklist[^\n]{0,25}(?:未通过|不通过)", text):
        status = "未通过"
    elif re.search(r"通过[^\n]{0,25}Checklist|Checklist[^\n]{0,25}通过", text):
        status = "通过"
    else:
        status = "待复核"

    ratio_pattern = r"(?<!\d)(\d+)\s*/\s*(\d{1,3})(?!\d)"
    strong_matches: list[tuple[int, int]] = []
    weak_matches: list[tuple[int, int]] = []
    for line in lines:
        if not re.search(r"Checklist|判定|结论|通过率", line, flags=re.IGNORECASE):
            continue
        if re.search(r"抽检|数据点|警告|准出|report_audit|失败", line):
            continue
        for match in re.finditer(ratio_pattern, line):
            item = (int(match.group(1)), int(match.group(2)))
            if not (0 <= item[0] <= item[1] and 2 <= item[1] <= 100):
                continue
            after = line[match.end() :]
            if "通过率" in line or re.match(r"\s*(?:关|项)", after):
                strong_matches.append(item)
            else:
                weak_matches.append(item)
    ratio_matches = strong_matches or weak_matches
    passed_count, total_gates = ratio_matches[-1] if ratio_matches else (None, None)
    if total_gates is None:
        total_gates = len(gates) or None
    if passed_count is None:
        passed_count = sum(
            1
            for gate in gates
            if re.search(r"(?:通过|基本是|^是$|✅)", gate["result"])
            and not re.search(r"不通过|未通过|否", gate["result"])
        ) or None
    mirror_match = re.search(r"镜子测试[：:]?\s*(通过|未通过|不通过)", text)
    mirror_status = mirror_match.group(1) if mirror_match else "待复核"
    return {
        "status": status,
        "passed_count": passed_count,
        "total_gates": total_gates,
        "gates": gates,
        "hard_veto": hard_veto,
        "hard_veto_state": hard_veto_state,
        "hard_veto_label": {
            "triggered": "已触发",
            "clear": "未触发/未发现",
            "unknown": "待复核",
        }[hard_veto_state],
        "mirror_test": mirror_status,
        "action": contract.get("action") or "待复核",
        "summary": contract.get("summary") or "",
        "data_cutoff": contract.get("data_cutoff"),
        "report_date": contract.get("report_completed_at"),
        "next_review_date": contract.get("next_review_date"),
        "confidence": contract.get("confidence") or "待复核",
        "invalidation_triggers": contract.get("invalidation_triggers") or "",
    }


def checklist_record(
    report_path: Path, repo_root: Path, registry: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Read only a standalone investment-checklist report as an auxiliary layer."""
    text = report_path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    relative = report_path.relative_to(repo_root)
    if any(part in SKIPPED_PATH_PARTS for part in relative.parts):
        return None
    entity_relative = report_path.relative_to(repo_root / "reports")
    path_company, entity_kind, path_market, _ = entity_from_path(entity_relative)
    if entity_kind != "company" or re.search(r"多公司|对比|筛选|行业", path_company):
        return None

    contract = extract_decision_contract(lines)
    is_standalone = bool(re.search(r"checklist", report_path.stem, flags=re.IGNORECASE))
    if contract and contract.get("report_type") == "company-checklist":
        checklist_lines = lines
        source_type = "standalone"
    elif is_standalone:
        checklist_lines = lines
        source_type = "standalone"
    else:
        return None

    gates = extract_checklist_gates(checklist_lines)
    summary = extract_checklist_summary(checklist_lines)
    if not gates and not summary:
        return None

    metadata_contract = contract if contract and contract.get("report_type") == "company-checklist" else None
    company = normalize_company_name(str((contract or {}).get("company") or path_company))
    ticker = (contract or {}).get("ticker") or extract_ticker("\n".join(lines[:180]))
    registry_entry = registry_company(registry, company, ticker)
    if registry_entry:
        company = str(registry_entry["canonical_name"])
    market = (contract or {}).get("market") or market_for_ticker(ticker, path_market)
    data_cutoff = resolve_data_cutoff(lines, contract)
    report_date = (contract or {}).get("report_completed_at") or extract_report_completed_date(lines)
    checklist_contract = metadata_contract or {
        "report_type": "legacy-checklist",
        "company": company,
        "ticker": ticker,
        "market": market,
        "data_cutoff": data_cutoff,
        "report_completed_at": report_date,
        "action": "待复核",
        "summary": summary or None,
        "confidence": "待复核",
        "invalidation_triggers": "",
        "next_review_date": None,
    }
    if not checklist_contract.get("summary") and summary:
        checklist_contract["summary"] = summary
    status = extract_checklist_status(checklist_lines, checklist_contract, gates)
    if summary and not status.get("summary"):
        status["summary"] = summary
    return {
        "company": company,
        "ticker": ticker,
        "market": market,
        "report_path": relative.as_posix(),
        "report_link": relative.as_posix(),
        "report_sha256": canonical_sha256_text(text),
        "title": extract_title(lines, report_path.stem),
        "source_type": source_type,
        "decision_contract": metadata_contract,
        **status,
    }


def checklist_rank(record: dict[str, Any]) -> tuple[str, str, int, str]:
    return (
        record.get("data_cutoff") or "0000-00-00",
        record.get("report_date") or "0000-00-00",
        1 if record.get("source_type") == "standalone" else 0,
        record.get("report_path") or "",
    )


def attach_checklists(
    decisions: list[dict[str, Any]], records: list[dict[str, Any]]
) -> None:
    """Attach the latest Checklist and its compact history by canonical company."""
    grouped: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        grouped[str(record["company"])].append(record)
    for decision in decisions:
        candidates = grouped.get(str(decision["company"]), [])
        if not candidates and decision.get("ticker"):
            candidates = [
                record for record in records if record.get("ticker") == decision.get("ticker")
            ]
        if not candidates:
            decision["checklist"] = {"status": "missing", "gates": [], "history": []}
            continue
        ordered = sorted(candidates, key=checklist_rank, reverse=True)
        latest = ordered[0].copy()
        latest["history"] = [
            {
                "status": item.get("status"),
                "action": item.get("action"),
                "data_cutoff": item.get("data_cutoff"),
                "report_date": item.get("report_date"),
                "report_path": item.get("report_path"),
                "report_link": item.get("report_link"),
                "source_type": item.get("source_type"),
            }
            for item in ordered
        ]
        decision["checklist"] = latest


def load_report_judgments(directory: Path) -> list[dict[str, Any]]:
    """Load model-reviewed main-report judgments from durable JSON artifacts."""
    if not directory.is_dir():
        return []
    artifacts: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        artifact = load_json(path, {})
        if artifact.get("schema_version") != 1:
            raise ValueError(f"Unsupported report judgment schema: {path}")
        if not artifact.get("ticker") or not isinstance(artifact.get("judgment"), dict):
            raise ValueError(f"Incomplete report judgment artifact: {path}")
        artifacts.append(artifact)
    return artifacts


HUMAN_REVIEW_METRIC_PATTERNS: tuple[tuple[str, str], ...] = (
    ("毛利率", r"毛利率|毛利"),
    ("经营现金流", r"经营现金流|经营活动现金流|CFO"),
    ("自由现金流", r"自由现金流|FCF"),
    ("利润", r"归母净利|归母利润|净利润|扣非利润|扣非净利|利润"),
    ("收入", r"收入|营收|销售额"),
    ("ROE", r"ROE"),
    ("ROIC", r"ROIC"),
    ("订单", r"订单|在手订单|新签订单"),
    ("回款", r"回款|应收账款|应收"),
    ("库存", r"库存|存货"),
    ("债务", r"短债|短期借款|净债务|负债率|杠杆"),
    ("分红", r"分红|股息"),
    ("政策", r"政策|关税|监管"),
    ("产能/销量", r"产能|销量|产量|出货"),
    ("产品/客户", r"产品|客户|服务收入|海外收入|市场份额|认证"),
    ("估值", r"估值|PE|PB|PS|市值"),
)


def human_review_metric_names(text: str) -> list[str]:
    """Extract only named review metrics from an already human-reviewed sentence."""
    return [
        label for label, pattern in HUMAN_REVIEW_METRIC_PATTERNS if re.search(pattern, text, re.I)
    ]


def human_review_periods(text: str) -> list[str]:
    """Map explicit report-period words to calendar keys without inventing thresholds."""
    periods: list[str] = []
    if re.search(r"中报|半年报|半年度|上半年|H1|Q2|第二季度", text, re.I):
        periods.append("H1")
    if re.search(r"三季报|第三季度|Q3", text, re.I):
        periods.append("Q3")
    if re.search(r"年报|年度报告|年度财报|FY", text, re.I):
        periods.append("FY")
    if re.search(r"连续\s*[两二三2-9]?\s*(?:个|期|次)?季度|后续季度|多个季度|每期财报|每季度", text):
        periods.append("quarterly")
    return list(dict.fromkeys(periods))


def build_human_review_tasks(judgment: dict[str, Any]) -> list[dict[str, Any]]:
    """Create auditable task groups from the three human judgment fields.

    This is deliberately deterministic: it does not read Checklist, technical,
    sentiment, model-consensus, or old manual-execution data, and it never
    creates a metric or threshold absent from the reviewed judgment.
    """
    tasks: list[dict[str, Any]] = []
    fields = (
        ("entry", "买入前提", "empty_position_action"),
        ("holder", "持仓验证", "holder_action"),
        ("risk", "风险/失效条件", "trigger_condition"),
    )
    evidence = judgment.get("evidence") if isinstance(judgment.get("evidence"), list) else []
    for task_id, scope_label, source_field in fields:
        content = clean_markdown(str(judgment.get(source_field) or ""))
        if not content or content in {"-", "未给出", "待复核"}:
            continue
        metrics = human_review_metric_names(content)
        periods = human_review_periods(content)
        financial = bool(
            re.search(
                r"毛利|现金流|FCF|利润|收入|ROE|ROIC|财报|中报|半年报|季报|年报|季度",
                content,
                re.I,
            )
        )
        price_signal = bool(
            re.search(r"价格|股价|价位|估值|PE|PB|PS|市值|\d+\s*元", content, re.I)
        )
        event_signal = bool(
            re.search(
                r"验证|确认|改善|兑现|落地|政策|订单|产能|销量|认证|客户|回款|基本面|经营|财报|中报|半年报|季报|年报|季度",
                content,
                re.I,
            )
        )
        schedule_type = "filing" if periods and periods != ["quarterly"] else (
            "recurring_filing" if financial else "event"
        )
        if schedule_type == "filing" and "quarterly" in periods:
            schedule_type = "recurring_filing"
        if price_signal and not event_signal and not periods:
            schedule_type = "price"
        tasks.append(
            {
                "task_id": task_id,
                "scope": task_id,
                "scope_label": scope_label,
                "title": f"复核{scope_label}",
                "content": content,
                "metrics": metrics,
                "periods": periods,
                "schedule_type": schedule_type,
                "source_field": source_field,
                "evidence": evidence,
            }
        )
    return tasks


def validate_human_review_tasks(tasks: Any, ticker: str) -> None:
    """Validate optional structured task groups without changing legacy fixtures."""
    if tasks is None:
        return
    if not isinstance(tasks, list):
        raise ValueError(f"primary_judgment review_tasks must be a list: {ticker}")
    seen: set[str] = set()
    valid_scopes = {"entry", "holder", "risk"}
    valid_schedules = {"filing", "recurring_filing", "event", "price"}
    for task in tasks:
        if not isinstance(task, dict):
            raise ValueError(f"primary_judgment review task must be an object: {ticker}")
        task_id = str(task.get("task_id") or "")
        if (
            not task_id
            or task_id in seen
            or task.get("scope") not in valid_scopes
            or not str(task.get("scope_label") or "").strip()
            or not str(task.get("title") or "").strip()
            or not str(task.get("content") or "").strip()
            or not isinstance(task.get("metrics"), list)
            or not isinstance(task.get("periods"), list)
            or task.get("schedule_type") not in valid_schedules
            or not str(task.get("source_field") or "").strip()
        ):
            raise ValueError(f"Incomplete primary_judgment review task: {ticker}")
        seen.add(task_id)


def load_human_review_calendar(path: Path, fallback_path: Path | None = None) -> dict[str, Any]:
    """Load official filing dates, with a source seed for pre-extension snapshots."""
    payload = load_json(path, {})
    periods = payload.get("report_periods")
    if isinstance(periods, list):
        return payload
    if fallback_path and fallback_path.is_file():
        fallback = load_json(fallback_path, {})
        if isinstance(fallback.get("report_periods"), list):
            return {
                **fallback,
                "runtime_snapshot_generated_at": payload.get("generated_at"),
                "runtime_snapshot_legacy": True,
            }
    return {**payload, "report_periods": []}


def human_review_calendar_entries(
    calendar: dict[str, Any], ticker: str, periods: list[str], schedule_type: str
) -> list[dict[str, Any]]:
    """Resolve task period labels to the matching official calendar rows."""
    wanted = set(periods)
    entries: list[dict[str, Any]] = []
    for period in calendar.get("report_periods") or []:
        if not isinstance(period, dict):
            continue
        period_key = str(period.get("period_key") or "")
        suffix = re.search(r"(?:Q1|H1|Q3|FY)$", period_key)
        period_suffix = suffix.group(0) if suffix else ""
        if schedule_type == "recurring_filing" or "quarterly" in wanted or period_suffix in wanted:
            record = next(
                (
                    item
                    for item in period.get("records") or []
                    if isinstance(item, dict) and str(item.get("ticker") or "").upper() == ticker
                ),
                None,
            )
            if record:
                entries.append({**period, "record": record})
    return entries


def resolve_human_review_task(
    task: dict[str, Any], ticker: str, calendar: dict[str, Any], as_of: date
) -> dict[str, Any]:
    """Attach date/status metadata while preserving the reviewed condition verbatim."""
    resolved = dict(task)
    schedule_type = str(task.get("schedule_type") or "event")
    if schedule_type == "price":
        resolved.update(
            {
                "schedule_label": "随行情判断",
                "date_status": "price_only",
                "status_label": "随行情判断",
                "next_review_date": None,
                "calendar_dates": [],
                "calendar_date_details": [],
            }
        )
        return resolved
    if schedule_type == "event":
        resolved.update(
            {
                "schedule_label": "事件触发后",
                "date_status": "event_trigger",
                "status_label": "事件触发后复核",
                "next_review_date": None,
                "calendar_dates": [],
                "calendar_date_details": [],
            }
        )
        return resolved

    entries = human_review_calendar_entries(
        calendar,
        ticker,
        [str(item) for item in task.get("periods") or []],
        schedule_type,
    )
    dates: list[str] = []
    mismatched = False
    labels: list[str] = []
    date_details: list[dict[str, Any]] = []
    for entry in entries:
        record = entry.get("record") or {}
        if record.get("date_status") == "source_mismatch":
            mismatched = True
        effective_date = record.get("effective_date")
        if effective_date:
            dates.append(str(effective_date))
        if entry.get("label"):
            labels.append(str(entry["label"]))
        if any(
            record.get(key)
            for key in (
                "actual_disclosure_date",
                "scheduled_disclosure_date",
                "effective_date",
                "actual_eastmoney",
                "actual_cninfo",
                "scheduled_eastmoney",
                "scheduled_cninfo",
            )
        ):
            date_details.append(
                {
                    "period_key": entry.get("period_key"),
                    "period_label": entry.get("label"),
                    "actual_date": record.get("actual_disclosure_date"),
                    "scheduled_date": record.get("scheduled_disclosure_date"),
                    "effective_date": record.get("effective_date"),
                    "effective_type": record.get("effective_type"),
                    "actual_verification": record.get("actual_verification"),
                    "scheduled_verification": record.get("scheduled_verification"),
                    "actual_eastmoney": record.get("actual_eastmoney"),
                    "actual_cninfo": record.get("actual_cninfo"),
                    "scheduled_eastmoney": record.get("scheduled_eastmoney"),
                    "scheduled_cninfo": record.get("scheduled_cninfo"),
                }
            )
    dates = sorted(set(dates))
    if mismatched:
        resolved.update(
            {
                "schedule_label": "、".join(labels) or "财报披露后",
                "date_status": "source_mismatch",
                "status_label": "日期待核对",
                "next_review_date": None,
                "calendar_dates": [],
                "calendar_date_details": date_details,
            }
        )
        return resolved
    if not dates:
        resolved.update(
            {
                "schedule_label": "、".join(labels) or "财报披露后",
                "date_status": "unannounced",
                "status_label": "日期待公布",
                "next_review_date": None,
                "calendar_dates": [],
                "calendar_date_details": date_details,
            }
        )
        return resolved

    today = as_of.isoformat()
    due_dates = [value for value in dates if value <= today]
    if due_dates:
        next_date = due_dates[-1]
        status = "due"
        status_label = "已到期待确认"
    else:
        next_date = dates[0]
        status = "pending"
        status_label = "待披露"
    resolved.update(
        {
            "schedule_label": "、".join(labels) or "财报披露后",
            "date_status": status,
            "status_label": status_label,
            "next_review_date": next_date,
            "calendar_dates": dates,
            "calendar_date_details": date_details,
        }
    )
    return resolved


def attach_human_review_plans(
    decisions: list[dict[str, Any]],
    calendar: dict[str, Any],
    as_of: date | None = None,
    generated_at: str | None = None,
) -> None:
    """Attach the independent human-report review schedule to each decision."""
    current_date = as_of or datetime.now().astimezone().date()
    calendar_generated_at = calendar.get("generated_at")
    for decision in decisions:
        judgment = decision.get("primary_judgment")
        if decision.get("market") != "A股" or not isinstance(judgment, dict):
            decision["human_review_plan"] = {
                "schema_version": 1,
                "status": "research_only",
                "tasks": [],
                "task_count": 0,
            }
            continue
        if judgment.get("human_reviewed") is not True or judgment.get("source_matches") is False:
            decision["human_review_plan"] = {
                "schema_version": 1,
                "status": "review",
                "source": "human_main_report",
                "tasks": [],
                "task_count": 0,
                "message": "人工主报告裁决当前不可用，暂不生成复核计划",
                "calendar_generated_at": calendar_generated_at,
            }
            continue
        tasks = judgment.get("review_tasks")
        if not isinstance(tasks, list):
            tasks = build_human_review_tasks(judgment)
        resolved_tasks = [
            resolve_human_review_task(
                task,
                str(decision.get("ticker") or "").upper(),
                calendar,
                current_date,
            )
            for task in tasks
            if isinstance(task, dict)
        ]
        due = [task for task in resolved_tasks if task.get("date_status") == "due"]
        dated = [task for task in resolved_tasks if task.get("next_review_date")]
        ordered = sorted(
            resolved_tasks,
            key=lambda task: (
                0 if task.get("date_status") == "due" else 1,
                task.get("next_review_date") or "9999-12-31",
                str(task.get("task_id") or ""),
            ),
        )
        decision["human_review_plan"] = {
            "schema_version": 1,
            "status": "ready",
            "source": "human_main_report + official_filing_calendar",
            "generated_at": generated_at or datetime.now().astimezone().isoformat(timespec="seconds"),
            "calendar_generated_at": calendar_generated_at,
            "reviewed_at": judgment.get("human_reviewed_at"),
            "tasks": ordered,
            "task_count": len(ordered),
            "due_count": len(due),
            "next_review_date": min((task["next_review_date"] for task in dated), default=None),
        }


def load_main_report_resolutions(path: Path) -> list[dict[str, Any]]:
    """Load durable human resolutions for model disagreements on one exact report.

    A resolution is deliberately tied to both the report path and SHA-256.  A
    newer or edited main report therefore falls back to the normal model/review
    path instead of silently inheriting an old human decision.
    """
    if not path.is_file():
        return []
    payload = load_json(path, {})
    if payload.get("schema_version") != 1:
        raise ValueError(f"Unsupported main-report resolution schema: {path}")
    resolutions = payload.get("resolutions")
    if not isinstance(resolutions, list):
        raise ValueError(f"Main-report resolutions must be a list: {path}")
    seen: set[str] = set()
    required = {
        "label",
        "action_kind",
        "empty_position_action",
        "trigger_condition",
        "summary",
        "source_basis",
        "currency",
    }
    normalized: list[dict[str, Any]] = []
    for item in resolutions:
        if not isinstance(item, dict):
            raise ValueError(f"Main-report resolution must be an object: {path}")
        ticker = str(item.get("ticker") or "").upper()
        report_path = str(item.get("report_path") or "")
        report_sha256 = str(item.get("report_sha256") or "")
        judgment = item.get("judgment")
        if (
            not ticker
            or ticker in seen
            or not report_path
            or not re.fullmatch(r"[0-9a-f]{64}", report_sha256)
            or not isinstance(judgment, dict)
            or any(not clean_markdown(str(judgment.get(key) or "")) for key in required)
        ):
            raise ValueError(f"Incomplete main-report resolution for {ticker or 'unknown'}: {path}")
        if judgment.get("action_kind") not in {"buy", "trial", "hold", "watch", "no"}:
            raise ValueError(f"Invalid human-reviewed action for {ticker}: {path}")
        if judgment.get("currency") not in {"CNY", "HKD", "USD", "KRW"}:
            raise ValueError(f"Invalid human-reviewed currency for {ticker}: {path}")
        evidence = judgment.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            raise ValueError(f"Human-reviewed judgment needs report evidence for {ticker}: {path}")
        validate_human_review_tasks(judgment.get("review_tasks"), ticker)
        seen.add(ticker)
        normalized.append(item)
    return normalized


def attach_report_judgments(
    decisions: list[dict[str, Any]], artifacts: list[dict[str, Any]], repo_root: Path
) -> None:
    """Attach only judgments that match the currently selected report byte-for-byte."""
    by_ticker = {str(item.get("ticker") or "").upper(): item for item in artifacts}
    for decision in decisions:
        ticker = str(decision.get("ticker") or "").upper()
        artifact = by_ticker.get(ticker)
        if not artifact:
            if isinstance(decision.get("primary_judgment"), dict):
                continue
            if decision.get("market") == "A股":
                decision["primary_judgment"] = {
                    "enabled": True,
                    "label": "待人工复核",
                    "action_kind": "unknown",
                    "empty_position_action": "尚未生成双模型主报告判断",
                    "trigger_condition": "完成主报告双模型复核后再自动归类",
                    "summary": "缺少判断缓存，不能沿用原契约粗标签进入可买筛选。",
                    "source_basis": "报告判断缓存状态检查",
                    "model_consensus": False,
                    "report_field_conflict": False,
                    "conflict_note": "当前主报告尚无可用的双模型判断结果。",
                    "artifact_status": "missing",
                    "source_matches": False,
                    "models": {},
                }
            continue
        report_path = str(decision.get("report_path") or "")
        source_path = repo_root / report_path
        expected_hash = str(artifact.get("report_sha256") or "")
        actual_hash = (
            canonical_file_sha256(source_path) if source_path.is_file() else ""
        )
        source_matches = (
            artifact.get("report_path") == report_path
            and bool(expected_hash)
            and expected_hash == actual_hash
        )
        judgment = dict(artifact["judgment"])
        conservative = (
            conservative_screening_judgment(artifact, decision.get("market"))
            if artifact.get("status") == "review" and source_matches
            else None
        )
        if conservative:
            judgment = conservative
        elif artifact.get("status") != "ready" or not source_matches:
            judgment.update(
                {
                    "enabled": True,
                    "label": "待人工复核",
                    "action_kind": "unknown",
                    "empty_position_action": "模型结果不可用，暂停自动归类",
                    "trigger_condition": "重新解析当前主报告并完成人工复核",
                    "summary": "模型分歧、失败或报告已更新，不能进入可买筛选。",
                    "source_basis": "报告判断缓存状态检查",
                    "model_consensus": False,
                    "report_field_conflict": False,
                    "conflict_note": "模型结果未通过双模型共识或报告哈希校验。",
                }
            )
        judgment["artifact_status"] = artifact.get("status")
        judgment["source_matches"] = source_matches
        judgment["generated_at"] = artifact.get("generated_at")
        judgment["models"] = {
            name: value.get("model")
            for name, value in (artifact.get("models") or {}).items()
            if isinstance(value, dict)
        }
        decision["primary_judgment"] = judgment


def attach_main_report_resolutions(
    decisions: list[dict[str, Any]], resolutions: list[dict[str, Any]], repo_root: Path
) -> None:
    """Let an exact, source-hashed main-report review adjudicate model disagreement."""
    by_ticker = {str(item.get("ticker") or "").upper(): item for item in resolutions}
    for decision in decisions:
        ticker = str(decision.get("ticker") or "").upper()
        resolution = by_ticker.get(ticker)
        if not resolution:
            continue
        report_path = str(decision.get("report_path") or "")
        source_path = repo_root / report_path
        expected_hash = str(resolution.get("report_sha256") or "")
        actual_hash = (
            canonical_file_sha256(source_path) if source_path.is_file() else ""
        )
        source_matches = (
            resolution.get("report_path") == report_path
            and bool(expected_hash)
            and expected_hash == actual_hash
        )
        if not source_matches:
            # Keep the model/stale-report safety result already attached above.
            continue
        previous = (
            decision.get("primary_judgment")
            if isinstance(decision.get("primary_judgment"), dict)
            else {}
        )
        judgment = dict(resolution["judgment"])
        judgment.update(
            {
                "enabled": True,
                "human_reviewed": True,
                "human_reviewed_at": resolution.get("reviewed_at"),
                "model_consensus": False,
                "screening_consensus": False,
                "artifact_status": "human_reviewed",
                "source_matches": True,
                "generated_at": resolution.get("reviewed_at"),
                "models": previous.get("models") if isinstance(previous.get("models"), dict) else {},
            }
        )
        decision["primary_judgment"] = judgment


def reviewed_main_report_paths(
    resolutions: list[dict[str, Any]], repo_root: Path
) -> set[str]:
    """Return report paths whose human resolution still matches the current file."""
    paths: set[str] = set()
    for resolution in resolutions:
        report_path = str(resolution.get("report_path") or "")
        expected_hash = str(resolution.get("report_sha256") or "")
        source_path = repo_root / report_path
        if not report_path or not expected_hash or not source_path.is_file():
            continue
        if canonical_file_sha256(source_path) == expected_hash:
            paths.add(report_path)
    return paths


def is_markdown_table_separator(line: str) -> bool:
    """Return True only for a Markdown table's header separator row."""
    stripped = line.strip()
    if not stripped.startswith("|") or stripped.count("|") < 2:
        return False
    cells = [cell.strip() for cell in stripped.strip("|").split("|")]
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells)


def table_after_heading(
    lines: list[str], heading_terms: tuple[str, ...], required_headers: tuple[str, ...]
) -> tuple[list[str], list[list[str]]] | None:
    """Find a named Markdown table and return its headers plus body rows."""
    for heading_index, heading in enumerate(lines):
        if not all(term in heading for term in heading_terms):
            continue
        for index in range(heading_index + 1, min(len(lines), heading_index + 36)):
            headers = markdown_cells(lines[index])
            if (
                not headers
                or index + 1 >= len(lines)
                or not is_markdown_table_separator(lines[index + 1])
                or not all(any(term in header for header in headers) for term in required_headers)
            ):
                continue
            rows: list[list[str]] = []
            for row_index in range(index + 1, min(len(lines), index + 18)):
                row = markdown_cells(lines[row_index])
                if row is None:
                    if rows:
                        break
                    continue
                if len(row) == len(headers):
                    rows.append(row)
            return headers, rows
    return None


def header_index(headers: list[str], label: str) -> int | None:
    """Find a Markdown table column by a unique label fragment."""
    for index, header in enumerate(headers):
        if label in header:
            return index
    return None



def heading_level(line: str) -> int | None:
    """Return Markdown heading depth, or None when the line is not a heading."""
    match = re.match(r"^(#{1,6})\s+\S", line.strip())
    return len(match.group(1)) if match else None


def extract_valuation_section(lines: list[str]) -> dict[str, Any] | None:
    """Copy the report's valuation / margin-of-safety section verbatim.

    Strategy when the exact chapter boundary is ambiguous:
    1. Prefer standard titles such as ``估值与安全边际``.
    2. If only a nested subheading (e.g. 三情景估值) is found, expand upward to the
       nearest parent valuation chapter.
    3. Expand downward through related price/scenario/action tables until a clear
       non-valuation major section begins, so complete original tables are kept.
    """

    def heading_score(line: str, level: int) -> int:
        score = 0
        if re.search(r"估值与安全边际", line):
            score = 100
        elif re.search(r"财务质量与估值|估值与价格纪律", line):
            score = 90
        elif re.search(r"估值与行动|估值锚点|估值判断", line):
            score = 88
        elif re.search(r"最终决策与行动|最终决策|行动清单", line):
            # Many reports put action price bands in step 8; keep it eligible.
            score = 86
        elif re.search(r"最终投资建议|分层操作建议|分层价格区间", line):
            score = 82
        elif re.search(r"行动价格带|价格区间建议|合理价格区间|什么价位", line):
            score = 75
        elif re.search(r"三情景估值|情景估值|压力测试|反向估值", line):
            score = 68
        elif re.search(r"估值更新|估值复核", line):
            score = 58
        elif re.search(r"财务估值|估值基准|估值分析|估值", line) and level <= 3:
            score = 45 if re.search(r"财务估值|估值基准|估值分析", line) else 28
        # Nested tiny fragments should not outrank full chapters.
        if level >= 4:
            score = max(0, score - 15)
        return score

    def is_decision_action_heading(line: str) -> bool:
        """Step-8 style chapters that often hold the actionable price tables."""
        return bool(
            re.search(
                r"最终决策与行动|最终决策|行动清单|最终投资建议|最终建议|"
                r"操作建议|分层操作|行动价格|价格与动作|价格纪律",
                line,
            )
        )

    def is_related_valuation_heading(line: str) -> bool:
        if is_decision_action_heading(line):
            return True
        return bool(
            re.search(
                r"估值|安全边际|情景|价格带|价格区间|目标价|压力测试|反向估值|"
                r"分层操作|分层价格|行动价格|买入价|建仓|操作建议|合理价|"
                r"内在价值|对的价格|安全垫|第八步",
                line,
            )
        )

    def is_hard_stop_heading(line: str, level: int, start_level: int) -> bool:
        """Major sections that should end the valuation capture."""
        if level > start_level:
            return False
        # Decision/action chapters belong with valuation tables — never hard-stop.
        if is_decision_action_heading(line):
            return False
        # Same-or-higher level related valuation headings are continuations.
        if is_related_valuation_heading(line):
            return False
        if re.search(
            r"附录|数据来源|免责|Checklist|论文跟踪|新闻脉搏|下一步研究|"
            r"信息来源|参考资料|系列总结|研究框架|目录|风险矩阵|看多 vs|"
            r"第九步|第十步|第9部分|第10部分",
            line,
        ):
            return True
        # Bare "风险" section without valuation wording ends the capture.
        if re.search(r"风险", line) and not is_related_valuation_heading(line):
            return True
        # Generic next major step after decision chapter, without price content.
        if re.search(r"第[九九十\d]+[步部分章节]", line):
            return True
        if level <= start_level and not is_related_valuation_heading(line):
            return True
        return False

    scored: list[tuple[int, int, int, int, int]] = []
    for index, line in enumerate(lines):
        level = heading_level(line)
        if level is None:
            continue
        score = heading_score(line, level)
        if score:
            # Prefer higher score, shallower heading, earlier occurrence.
            scored.append((score, -level, -index, index, level))

    if not scored:
        # Fallback: locate first dense table near a valuation keyword paragraph.
        for index, line in enumerate(lines):
            if re.search(r"估值|安全边际|三情景|目标价", line) and index + 1 < len(lines):
                window = lines[index : min(len(lines), index + 80)]
                if any(row.strip().startswith("|") for row in window):
                    start = index
                    start_level = heading_level(line) or 2
                    scored.append((20, -start_level, -index, index, start_level))
                    break
    if not scored:
        return None

    best = max(scored)
    start = best[3]
    start_level = best[4]
    start_score = best[0]

    # Expand upward: nested 7.2 / 三情景 -> parent 第七步：估值与安全边际.
    if start_level >= 3 or start_score < 90:
        for index in range(start - 1, max(-1, start - 80), -1):
            level = heading_level(lines[index])
            if level is None:
                continue
            parent_score = heading_score(lines[index], level)
            if parent_score >= 88 and level < start_level:
                start = index
                start_level = level
                start_score = parent_score
                break
            # Stop climbing once we hit an unrelated major heading above.
            if level <= 2 and parent_score < 40 and not is_related_valuation_heading(lines[index]):
                break

    # Primary end: next hard-stop heading at same or higher level.
    end = len(lines)
    for index in range(start + 1, len(lines)):
        level = heading_level(lines[index])
        if level is None:
            continue
        if is_hard_stop_heading(lines[index], level, start_level):
            end = index
            break

    # If the captured body is still thin / table-less, keep absorbing following
    # related valuation blocks (price bands, scenarios, action tables).
    def body_has_table(a: int, b: int) -> bool:
        return any(line.strip().startswith("|") for line in lines[a:b])

    def body_quality(a: int, b: int) -> int:
        chunk = "\n".join(lines[a:b])
        quality = b - a
        if "|" in chunk:
            quality += 40
        if re.search(r"乐观|中性|悲观|激进|稳健|保守", chunk):
            quality += 20
        return quality

    guard = 0
    while end < len(lines) and guard < 12:
        guard += 1
        # Skip blanks
        cursor = end
        while cursor < len(lines) and not lines[cursor].strip():
            cursor += 1
        if cursor >= len(lines):
            break
        level = heading_level(lines[cursor])
        if level is None:
            # Non-heading continuation; absorb a short prose/table run.
            run_end = cursor
            while run_end < len(lines) and heading_level(lines[run_end]) is None:
                run_end += 1
                if run_end - end > 120:
                    break
            if body_has_table(end, run_end) or body_quality(start, end) < 30:
                end = run_end
                continue
            break

        if is_hard_stop_heading(lines[cursor], level, start_level):
            break
        if not is_related_valuation_heading(lines[cursor]):
            # Allow one more same-level action/price section if current body lacks tables.
            if body_has_table(start, end) and body_quality(start, end) >= 50:
                break
            if not re.search(r"建议|操作|价格|仓位|买入|持有", lines[cursor]):
                break

        # Extend through this related subsection.
        next_end = len(lines)
        for index in range(cursor + 1, len(lines)):
            lvl = heading_level(lines[index])
            if lvl is not None and lvl <= level:
                if is_hard_stop_heading(lines[index], lvl, start_level):
                    next_end = index
                    break
                if lvl < level:
                    next_end = index
                    break
                # same level: stop this subsection extension here; outer loop may continue
                next_end = index
                break
        end = next_end
        # Enough material collected.
        if body_quality(start, end) >= 160 and body_has_table(start, end):
            # Keep going only if the immediate next heading is still valuation-related.
            peek = end
            while peek < len(lines) and not lines[peek].strip():
                peek += 1
            if peek < len(lines):
                peek_level = heading_level(lines[peek])
                if peek_level is not None and is_hard_stop_heading(lines[peek], peek_level, start_level):
                    break
            if body_quality(start, end) >= 260:
                break

    # Always try to append the following decision/action chapter when present.
    # Many full-research reports put price bands under 「第八步：最终决策与行动清单」.
    peek = end
    while peek < len(lines) and not lines[peek].strip():
        peek += 1
    if peek < len(lines):
        peek_level = heading_level(lines[peek])
        if peek_level is not None and is_decision_action_heading(lines[peek]):
            decision_end = len(lines)
            for index in range(peek + 1, len(lines)):
                level = heading_level(lines[index])
                if level is not None and level <= peek_level and not is_decision_action_heading(lines[index]):
                    if is_hard_stop_heading(lines[index], level, start_level) or level <= start_level:
                        decision_end = index
                        break
            end = max(end, decision_end)

    body = lines[start:end]
    # Bound payload, but allow full multi-subsection valuation chapters.
    if len(body) > 900:
        body = body[:900] + ["", "> （原文后续内容已截断，完整内容见报告）"]
    markdown = "\n".join(body).strip()
    if len(markdown) < 40:
        return None
    return {
        "heading": clean_markdown(lines[start]),
        "start_line": start + 1,
        "end_line": end,
        "markdown": markdown,
    }



def normalize_company_name(name: str) -> str:
    """Collapse team / deepseek suffix folders into the underlying company name."""
    cleaned = clean_markdown(name)
    cleaned = re.sub(r"-team-\d{8}$", "", cleaned)
    cleaned = re.sub(r"-deepseek分析$", "", cleaned)
    cleaned = cleaned.replace("-被排除", "")
    return cleaned.strip() or name


def valuation_section_quality(section: dict[str, Any] | None) -> int:
    """Score a valuation section for display priority (higher is better)."""
    if not section:
        return -1
    heading = str(section.get("heading") or "")
    markdown = str(section.get("markdown") or "")
    score = 0
    if "估值与安全边际" in heading:
        score = 100
    elif re.search(r"财务质量与估值|估值与价格纪律", heading):
        score = 90
    elif re.search(r"最终投资建议|分层操作|价格区间", heading):
        score = 70
    elif re.search(r"估值更新|估值复核|三情景|行动价格", heading):
        score = 55
    elif "估值" in heading:
        score = 30
    # Prefer sections that still contain original Markdown tables.
    if "|" in markdown and re.search(r"\|\s*:-?\s*\|", markdown):
        score += 15
    elif "|" in markdown:
        score += 8
    score += min(len(markdown) // 120, 20)
    return score


def prefer_valuation_section(
    selected: dict[str, Any],
    candidates: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Prefer the original ``估值与安全边际`` tables for the decision board.

    Current action / cutoff still come from the selected newest report. Valuation
    text prefers the selected report when it already has a solid chapter; only
    thin news/tracker notes backfill from a newer full-research report.
    """

    def path_bias(path: str) -> int:
        score = 0
        if re.search(r"news|thesis-tracker|checklist|MOC|README", path, re.I):
            score -= 40
        if re.search(r"0[1-4]-|巴菲特视角|芒格视角|李录视角|段永平视角", path):
            score -= 20
        if re.search(r"investment-team|研究报告|最终报告|research", path, re.I):
            score += 15
        return score

    def score_record(record: dict[str, Any]) -> tuple[int, str, dict[str, Any] | None, str]:
        path = str(record.get("report_path") or "")
        section = record.get("valuation_section")
        if not isinstance(section, dict):
            return -1, "", None, path
        score = valuation_section_quality(section) + path_bias(path)
        # Prefer longer complete chapters over short nested fragments.
        markdown = str(section.get("markdown") or "")
        score += min(len(markdown) // 200, 15)
        cutoff = str(record.get("data_cutoff") or "")
        return score, cutoff, section, path

    selected_score, _, selected_section, selected_path = score_record(selected)
    best_score = -1
    best_cutoff = ""
    best_section: dict[str, Any] | None = None
    best_source: str | None = None

    pool: list[dict[str, Any]] = [selected, *candidates]
    seen: set[str] = set()
    for record in pool:
        path = str(record.get("report_path") or "")
        if path in seen:
            continue
        seen.add(path)
        score, cutoff, section, source = score_record(record)
        if section is None:
            continue
        if score > best_score or (score == best_score and cutoff > best_cutoff):
            best_score = score
            best_cutoff = cutoff
            best_section = dict(section)
            best_source = source

    if not best_section:
        return selected_section if isinstance(selected_section, dict) else None

    # Keep selected report's own chapter when it is already a full valuation write-up.
    if isinstance(selected_section, dict) and selected_score >= 90:
        return selected_section

    # Swap only when another report is clearly better (full research vs thin note).
    if best_score >= selected_score + 15 or (selected_score < 70 and best_score >= 95):
        if best_source and best_source != selected_path:
            best_section["source_report_path"] = best_source
            best_section["source_note"] = (
                f"当前结论来自较新跟踪稿；估值原文取自更完整报告：{best_source}"
            )
        return best_section

    if isinstance(selected_section, dict):
        return selected_section
    return best_section


def normalize_scenario_label(value: str) -> str | None:
    """Map common scenario labels onto the dashboard's three-case vocabulary."""
    cleaned = clean_markdown(value)
    if not cleaned:
        return None
    if "乐观" in cleaned:
        return "乐观"
    if "悲观" in cleaned:
        return "悲观"
    if "中性" in cleaned or "基准" in cleaned:
        return "中性"
    return None


def find_tables_near_terms(
    lines: list[str],
    heading_options: tuple[tuple[str, ...], ...],
    header_matchers: tuple[tuple[str, ...], ...],
) -> list[tuple[list[str], list[list[str]]]]:
    """Collect Markdown tables near any of several report headings.

    Each header_matcher is an OR group; every group must match at least one column.
    """
    tables: list[tuple[list[str], list[list[str]]]] = []
    for heading_index, heading in enumerate(lines):
        if not any(all(term in heading for term in option) for option in heading_options):
            continue
        for index in range(heading_index + 1, min(len(lines), heading_index + 48)):
            headers = markdown_cells(lines[index])
            if not headers:
                continue
            if index + 1 >= len(lines) or not is_markdown_table_separator(lines[index + 1]):
                continue
            if not all(any(any(term in header for term in group) for header in headers) for group in header_matchers):
                continue
            rows: list[list[str]] = []
            for row_index in range(index + 1, min(len(lines), index + 24)):
                row = markdown_cells(lines[row_index])
                if row is None:
                    if rows:
                        break
                    continue
                if len(row) == len(headers):
                    rows.append(row)
            if rows:
                tables.append((headers, rows))
            break
    return tables


def first_header_index(headers: list[str], labels: tuple[str, ...]) -> int | None:
    """Return the first column whose header contains any of the label fragments."""
    for label in labels:
        index = header_index(headers, label)
        if index is not None:
            return index
    return None



def looks_like_price_band(value: str) -> bool:
    """Return True when a cell resembles an investable price band rather than a metric note."""
    text = clean_markdown(value)
    if not text or not re.search(r"\d", text):
        return False
    if re.search(r"(市值|股本|归母|净利差|不良|资本充足|同比增长|TTM|股息率|ROE|ROA|拨备|中报|现金流|短债|FCF)", text):
        return False
    # Reject calendar years posing as prices, e.g. 2025 元.
    if re.fullmatch(r"(?:低于|高于|不高于|≤|≥|<|>)?\s*20\d{2}\s*元?", text):
        return False
    # Prefer compact price cells; long conditional sentences are not price bands.
    if len(text) > 28 and not re.search(r"(元|港元|HK\$|US\$)", text):
        return False
    if len(text) > 40 and text.count("，") + text.count(",") >= 1:
        return False
    return bool(
        re.search(
            r"(元|港元|美元|HK\$|US\$|\$|PE|x|倍|以下|以上|低于|高于|不高于|不超过|≤|≥|<|>|—|–|-|~)",
            text,
            re.I,
        )
    )


def looks_like_action(value: str) -> bool:
    """Return True when a cell describes a buy/hold/sell style action."""
    return bool(
        re.search(
            r"买入|买点|建仓|加仓|持有|观望|观察|等待|回避|减仓|卖出|配置|追高|重仓|重注|分批|积累|介入|不追|降低|暂停|小仓|重点研究|轻仓|试错|验证|不建议|新增仓位|获利了结|谨慎",
            clean_markdown(value),
        )
    )


SCENARIO_TARGET_HEADERS = (
    "目标股价",
    "目标价格",
    "目标价",
    "每股价值",
    "每股价格",
    "合理价值",
    "合理股价",
    "隐含股价",
    "当前价值",
)
SCENARIO_NON_PRICE_TOKENS = (
    "市值",
    "收入",
    "营收",
    "利润",
    "净利",
    "GMV",
    "EPS",
    "PE",
    "增速",
    "CAGR",
)


def extract_scenario_valuation(lines: list[str]) -> list[dict[str, str]]:
    """Extract a report's three-scenario target prices when explicitly tabulated."""
    tables = find_tables_near_terms(
        lines,
        heading_options=(("三情景",), ("情景估值",), ("三情景估值",)),
        header_matchers=(("情景",), SCENARIO_TARGET_HEADERS),
    )
    if not tables:
        for index, line in enumerate(lines):
            headers = markdown_cells(line)
            if not headers or not any("情景" in header for header in headers):
                continue
            if first_header_index(headers, SCENARIO_TARGET_HEADERS) is None:
                # A scenario table without an explicit per-share price column
                # (for example a profit forecast) is not a valuation target.
                continue
            rows: list[list[str]] = []
            for row_index in range(index + 1, min(len(lines), index + 24)):
                row = markdown_cells(lines[row_index])
                if row is None:
                    if rows:
                        break
                    continue
                if len(row) == len(headers):
                    rows.append(row)
            if rows:
                tables.append((headers, rows))

    for headers, rows in tables:
        scenario_index = first_header_index(headers, ("情景",))
        target_price_index = first_header_index(headers, SCENARIO_TARGET_HEADERS)
        if scenario_index is None or target_price_index is None:
            continue
        target_header = headers[target_price_index]
        if any(token in target_header for token in SCENARIO_NON_PRICE_TOKENS):
            continue
        fields = {
            "eps_growth": first_header_index(headers, ("EPS 年增速", "年增速", "EPS/股息增速", "增速")),
            "target_pe": first_header_index(headers, ("目标 PE", "目标PE", "目标倍数")),
            "target_eps": first_header_index(headers, ("3 年后 EPS", "3年后目标EPS", "3年后 EPS", "目标EPS")),
            "upside": next(
                (
                    index
                    for index, header in enumerate(headers)
                    if any(token in header for token in ("涨跌幅", "较现价", "较当前"))
                ),
                None,
            ),
        }
        scenarios: list[dict[str, str]] = []
        for row in rows:
            scenario = normalize_scenario_label(row[scenario_index])
            if not scenario:
                continue
            target = clean_markdown(row[target_price_index])
            if not target or not re.search(r"\d", target):
                continue
            if re.search(r"亿|万亿|万|%|％|倍|GMV|CAGR", target):
                continue
            if not re.search(r"(元|港元|美元|HK\$|US\$|\$)", target, re.I):
                # Allow bare numbers only when the column header is clearly a price column.
                if not any(token in target_header for token in SCENARIO_TARGET_HEADERS):
                    continue
            entry = {"scenario": scenario, "target_price": target}
            for key, field_index in fields.items():
                if field_index is not None and field_index < len(row):
                    entry[key] = clean_markdown(row[field_index])
            scenarios.append(entry)
        if scenarios:
            return scenarios

    # Inline prose formats: 乐观40.0元 / 中性31.6元 / 悲观21.9元
    joined = "\n".join(lines)
    inline = re.search(
        r"乐观\s*[：:]?\s*(?P<bull>[HK$US$]?\s*\d+(?:\.\d+)?)\s*(?P<bull_unit>美元|港元|元)?"
        r"[^\n]{0,40}?"
        r"中性\s*[：:]?\s*(?P<base>[HK$US$]?\s*\d+(?:\.\d+)?)\s*(?P<base_unit>美元|港元|元)?"
        r"[^\n]{0,40}?"
        r"悲观\s*[：:]?\s*(?P<bear>[HK$US$]?\s*\d+(?:\.\d+)?)\s*(?P<bear_unit>美元|港元|元)?",
        joined,
    )
    if inline:
        def _price(raw: str, unit: str | None) -> str:
            raw = re.sub(r"\s+", "", raw)
            if raw.upper().startswith(("HK$", "US$")):
                return f"{raw}{unit}" if unit and not raw.endswith(unit) else raw
            return f"{raw}{unit or ' 元'}"

        return [
            {"scenario": "乐观", "target_price": _price(inline.group("bull"), inline.group("bull_unit"))},
            {"scenario": "中性", "target_price": _price(inline.group("base"), inline.group("base_unit"))},
            {"scenario": "悲观", "target_price": _price(inline.group("bear"), inline.group("bear_unit"))},
        ]

    slash = re.search(
        r"(?:三情景|情景)[^\n]{0,40}?(?P<a>\d+(?:\.\d+)?)\s*/\s*(?P<b>\d+(?:\.\d+)?)\s*/\s*(?P<c>\d+(?:\.\d+)?)\s*元",
        joined,
    )
    if slash:
        return [
            {"scenario": "乐观", "target_price": f"{slash.group('a')} 元"},
            {"scenario": "中性", "target_price": f"{slash.group('b')} 元"},
            {"scenario": "悲观", "target_price": f"{slash.group('c')} 元"},
        ]
    return []


def extract_price_plan(
    lines: list[str],
    *,
    market: str | None = None,
) -> list[dict[str, str]]:
    """Extract explicit buy, hold, and caution price bands from a report table."""
    table_specs = (
        (("价格区间建议",), (("类型", "区间", "投资者"), ("区间", "价格", "建仓价格"), ("动作", "建议"))),
        (("价格区间",), (("类型", "区间", "投资者", "投资风格"), ("区间", "价格", "建仓价格"), ("动作", "建议", "研究动作"))),
        (("行动价格带",), (("区间", "价格", "当前价格"), ("动作", "建议", "行动", "预期年化"))),
        (("分层操作建议",), (("投资者", "类型"), ("建仓价格", "价格区间", "区间"), ("建议", "动作"))),
        (("分层价格区间",), (("投资风格", "类型", "风格"), ("价格区间", "区间", "价格"), ("研究动作", "建议", "动作"))),
        (("合理价格区间",), (("区间", "价格"), ("动作", "建议"))),
        (("价格区间",), (("价格区间",), ("建议", "动作"))),
    )
    tables: list[tuple[list[str], list[list[str]]]] = []
    for heading_terms, header_groups in table_specs:
        tables.extend(find_tables_near_terms(lines, (heading_terms,), header_groups))

    for index, line in enumerate(lines):
        headers = markdown_cells(line)
        if not headers:
            continue
        if index + 1 >= len(lines) or not is_markdown_table_separator(lines[index + 1]):
            # Body rows can contain words such as "价格" and "建议". Requiring
            # a real header separator prevents position limits and signal
            # numbers from being parsed as share-price bands.
            continue
        joined = " ".join(headers)
        if not any(
            token in joined
            for token in ("价格区间", "行动", "价格带", "合理价格", "买入价")
        ) and not (
            any("区间" in header or "价格" in header for header in headers)
            and any(
                any(
                    token in header
                    for token in (
                        "建议",
                        "动作",
                        "策略",
                        "空仓",
                        "新资金",
                        "适合",
                        "逻辑",
                        "判断",
                        "估值含义",
                        "安全边际含义",
                    )
                )
                for header in headers
            )
        ) and not (
            (
                any(token in header for header in headers for token in ("策略", "维度", "类别"))
                and any("价格" in header or "区间" in header for header in headers)
            )
            or (
                any("策略" in header for header in headers)
                and any("建议" in header for header in headers)
                and any("投资策略" in clean_markdown(item) for item in lines[max(0, index - 5) : index])
            )
        ):
            continue
        rows: list[list[str]] = []
        for row_index in range(index + 1, min(len(lines), index + 24)):
            row = markdown_cells(lines[row_index])
            if row is None:
                if rows:
                    break
                continue
            if len(row) == len(headers):
                rows.append(row)
        if rows:
            tables.append((headers, rows))

    for headers, rows in tables:
        header_blob = " ".join(headers)
        if "情景" in header_blob and "目标" in header_blob:
            continue
        profile_index = first_header_index(
            headers,
            (
                "投资者类型",
                "投资风格",
                "类型",
                "策略",
                "维度",
                "情景",
                "价格区间",
                "区间",
                "价格",
                "档位",
                "安全边际",
                "风格",
            ),
        )
        range_index = None
        market_price_headers = {
            "A股": ("A股价格", "A 股价格", "人民币价格"),
            "港股": ("H股价格", "H 股价格", "港股价格", "港元价格"),
            "美股": ("美股价格", "美元价格"),
        }
        if market in market_price_headers:
            range_index = first_header_index(
                headers,
                market_price_headers[market],
            )
        if range_index is None:
            range_index = first_header_index(
                headers,
                (
                    "建仓价格区间",
                    "建仓价格",
                    "买入价格",
                    "买入价",
                    "股价",
                    "价格区间",
                    "价格",
                    "区间",
                ),
            )
        action_index = first_header_index(
            headers,
            (
                "动作建议",
                "操作建议",
                "具体建议",
                "动作",
                "建议",
                "策略",
                "新资金动作",
                "行动",
                "适合",
                "逻辑",
                "判断",
                "估值含义",
                "安全边际含义",
            ),
        )
        empty_money_index = first_header_index(
            headers,
            ("空仓者", "空仓", "新资金", "未持有者"),
        )
        if action_index is None and empty_money_index is not None:
            # Some reports provide separate 空仓者 / 持仓者 columns. The
            # dashboard's entry-price layers should follow the empty-money
            # action rather than mix two different position states.
            action_index = empty_money_index
        rationale_index = next(
            (
                index
                for index, header in enumerate(headers)
                if any(token in header for token in ("逻辑", "隐含", "对应估值", "对应PE", "预期年化"))
            ),
            None,
        )
        if profile_index is None or action_index is None:
            continue
        if range_index is None or range_index == profile_index:
            for candidate in range(len(headers)):
                if candidate in {profile_index, action_index}:
                    continue
                if any(token in headers[candidate] for token in ("价格", "区间")):
                    range_index = candidate
                    break
        plans: list[dict[str, str]] = []
        for row in rows:
            profile = clean_markdown(row[profile_index])
            action = clean_markdown(row[action_index]) if action_index is not None and action_index < len(row) else ""
            if range_index is None:
                # Generic "策略 | 具体建议" tables sometimes put the price
                # inside the value cell. Require an explicit currency so
                # years, percentages, and position sizes are not treated as
                # share-price bands.
                price_range = next(
                    (
                        clean_markdown(cell)
                        for cell in row
                        if looks_like_price_band(cell)
                        and re.search(
                            r"元|港元|美元|HK\$|US\$|\$",
                            clean_markdown(cell),
                            re.I,
                        )
                    ),
                    "",
                )
            else:
                price_range = _price_range_with_header_unit(
                    clean_markdown(row[range_index]),
                    headers[range_index],
                    market,
                )
            if not profile and not price_range:
                continue
            if range_index is not None and range_index == profile_index:
                # First column is already the band.
                if looks_like_price_band(profile):
                    price_range = profile
                    profile = action or "价格带"
                elif looks_like_price_band(price_range):
                    profile = profile or action or "价格带"
            if not looks_like_price_band(price_range):
                continue
            semantic_action_column = bool(
                action_index is not None
                and any(
                    token in headers[action_index]
                    for token in ("判断", "估值含义", "安全边际含义")
                )
            )
            if not (
                semantic_action_column
                or looks_like_action(action)
                or looks_like_action(profile)
                or looks_like_action(price_range)
            ):
                continue
            if not looks_like_action(action) and looks_like_action(profile):
                action = profile
            # Prefer concise labels when the action column is already descriptive.
            if looks_like_action(action) and (not profile or profile == price_range or looks_like_price_band(profile)):
                profile = action
            # Prefer an explicit per-share currency token over PE, position
            # size, market-cap, or signal numbers that may appear earlier.
            explicit_suffix = re.search(
                r"((?:不高于|不低于|不超过|低于|高于|≤|≥|<|>|约)?\s*"
                r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
                r"(?:\s*[-—–~至到]\s*(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?))?\s*"
                r"(?:港元|美元|(?<![亿万千百])元)\s*(?:以下|以上|以内|附近|起)?)",
                price_range,
                re.I,
            )
            explicit_prefix = re.search(
                r"((?:不高于|不低于|不超过|低于|高于|≤|≥|<|>|约)?\s*"
                r"(?:CNY|RMB|HKD|USD|HK\$|US\$|\$)\s*"
                r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
                r"(?:\s*[-—–~至到]\s*(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?))?\s*"
                r"(?:以下|以上|以内|附近|起)?)",
                price_range,
                re.I,
            )
            compact = explicit_suffix or explicit_prefix or re.search(
                r"((?:不高于|不低于|低于|高于|≤|≥|<|>|约)?\s*"
                r"(?:(?:HK|US)?\$)?\s*(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
                r"(?:\s*[-—–~至到]\s*(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?))?\s*"
                r"(?:元|港元|美元)?\s*(?:以下|以上|以内|附近)?)",
                price_range,
            )
            if not (explicit_suffix or explicit_prefix) and re.search(
                r"亿元|万元|千元|百元|PE|PB|PS|倍|x\b|%",
                price_range,
                re.I,
            ):
                continue
            if compact and (
                range_index is None
                or len(price_range) > len(compact.group(1)) + 2
            ):
                price_range = clean_markdown(compact.group(1))
            entry = {
                "profile": profile or "价格带",
                "price_range": price_range,
                "action": action or profile or "见报告",
            }
            if rationale_index is not None and rationale_index < len(row):
                rationale = clean_markdown(row[rationale_index])
                if rationale and not looks_like_price_band(rationale):
                    entry["rationale"] = rationale
            plans.append(entry)
        # Keep only tables that look like multi-band action plans.
        if len(plans) >= 2 and sum(1 for item in plans if looks_like_action(item["action"]) or looks_like_action(item["profile"])) >= 2:
            return plans
    return []




def normalize_investor_stance(label: str) -> str | None:
    """Map free-form investor-type labels onto 激进型 / 稳健型 / 保守型."""
    text = clean_markdown(label or "")
    if not text:
        return None
    # Metric / contract language such as "保守口径约9亿元" is not a stance label.
    if re.search(r"口径|亿元|万千瓦|中标金额|候选报价", text) and not re.search(
        r"激进型|稳健型|保守型|进取型", text
    ):
        return None
    # Rows describing holders or pure market prices are not investor styles.
    if re.search(r"已有持仓|已持有|现有持有|当前持有|持仓者|已持仓|趋势交易|当前价", text):
        if not re.search(r"激进型|稳健型|保守型|进取型|空仓", text):
            return None
    if re.search(r"保守型|空仓[、,/\s]*保守|保守[型者]", text):
        return "保守型"
    if re.search(r"稳健型|空仓[、,/\s]*稳健|稳健[型者]", text):
        return "稳健型"
    if re.search(r"激进型|进取型|空仓[、,/\s]*激进|空仓[、,/\s]*进取|激进[型者]|VC风格|周期交易", text):
        return "激进型"
    # Short standalone labels: 保守 / 稳健 / 激进 / 空仓稳健
    if re.fullmatch(r"(?:空仓)?(?:保守|稳健|激进|进取)", text):
        token = re.search(r"保守|稳健|激进|进取", text)
        mapping = {"保守": "保守型", "稳健": "稳健型", "激进": "激进型", "进取": "激进型"}
        return mapping.get(token.group(0) if token else "")
    return None


def extract_step8_lines(lines: list[str]) -> list[str]:
    """Prefer the final decision / action checklist chapter when present."""
    starts: list[tuple[int, int]] = []
    for index, line in enumerate(lines):
        level = heading_level(line)
        if level is None:
            continue
        if re.search(
            r"最终决策与行动|最终决策|行动清单|最终投资建议|最终建议|"
            r"第八步|第8步|第 8 步|八、最终|分层操作建议|分层价格区间|"
            r"操作建议|行动价格带|价格区间建议",
            line,
        ):
            # Higher score for true step-8 style headings.
            score = 100 if re.search(r"最终决策|行动清单|第八|最终建议|最终投资", line) else 70
            starts.append((score, index))
    if not starts:
        return []
    starts.sort(key=lambda item: (-item[0], item[1]))
    start = starts[0][1]
    start_level = heading_level(lines[start]) or 2
    end = len(lines)
    for index in range(start + 1, len(lines)):
        level = heading_level(lines[index])
        if level is not None and level <= start_level and index > start + 1:
            # Keep adjacent related action/price subchapters.
            if re.search(
                r"最终|行动|操作|价格|分层|清单|买入|Checklist|空仓|持仓",
                lines[index],
            ):
                continue
            end = index
            break
    return lines[start:end]



def _price_from_cells(
    cells: list[str],
    headers: list[str] | None = None,
) -> str | None:
    """Pick the most price-like cell from a table row."""
    best: tuple[int, str] | None = None
    price_token = re.compile(
        r"(?:不高于|不低于|低于|高于|≤|≥|<|>|约)?\s*"
        r"(?:HK\$|US\$|₩|\$)?\s*"
        r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
        r"(?:\s*[-—–~至到]\s*(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)?\s*"
        r"(?:元|港元|美元|韩元)?",
        re.I,
    )
    for cell_index, cell in enumerate(cells):
        text = clean_markdown(cell)
        if not text or not re.search(r"\d", text):
            continue
        header = clean_markdown(
            headers[cell_index]
            if headers and cell_index < len(headers)
            else ""
        )
        explicit_currency = bool(
            re.search(r"元|港元|美元|韩元|HK\$|US\$|\$|₩", text, re.I)
        )
        price_header = bool(
            re.search(r"价格|股价|价位|买入价|价格区间", header)
        )
        if not explicit_currency and not price_header:
            continue
        if explicit_currency and re.search(
            r"亿元|亿港元|亿美元|万元|万股|铜价|金价|油价|/吨|每吨",
            text,
        ):
            continue
        if not explicit_currency and re.search(
            r"%|20\d{2}|年|季度|收入|利润|回撤|市值|PE|PB|PS|倍",
            text,
            re.I,
        ):
            continue
        # Reject revenue / contract magnitudes that are not share prices.
        if re.search(r"亿元|万千瓦|亿港元|亿美元", text) and not re.search(r"\d+(?:\.\d+)?\s*元", text):
            continue
        score = 0
        if looks_like_price_band(text):
            score += 40
        if re.search(r"(元|港元|美元|HK\$|US\$|\$|₩|韩元)", text, re.I):
            score += 20
        if re.search(r"(不高于|不低于|低于|高于|≤|≥|<|>|约|\d\s*[-—–~至到]\s*\d)", text):
            score += 10
        if re.search(r"(PE|PB|PS|市盈|市净|倍|x\b)", text, re.I) and not re.search(r"元|港元|HK\$|US\$", text, re.I):
            score -= 15
        if re.search(r"亿元|中标|报价口径", text):
            score -= 40
        score -= min(len(text) // 20, 8)
        token_matches = list(price_token.finditer(text))
        compact = next(
            (
                match
                for match in token_matches
                if re.search(
                    r"元|港元|美元|韩元|HK\$|US\$|\$|₩",
                    match.group(0),
                    re.I,
                )
            ),
            token_matches[0] if token_matches else None,
        )
        if compact:
            score += 15
            display = clean_markdown(compact.group(0))
        else:
            display = text if looks_like_price_band(text) else None
        if not display or score <= 0:
            continue
        if best is None or score > best[0]:
            best = (score, display)
    return best[1] if best else None



def _action_label_from_cells(cells: list[str], stance: str) -> str:
    """Pick an action phrase that is not merely the stance label."""
    preferred: list[tuple[int, str]] = []
    for cell in cells:
        text = clean_markdown(cell)
        if not text:
            continue
        if normalize_investor_stance(text) == stance and not looks_like_action(text):
            continue
        if looks_like_price_band(text) and len(text) < 24 and not looks_like_action(text):
            continue
        rank = 2
        if looks_like_action(text) or re.search(
            r"等待|观望|回避|跟踪|试探|试错|配置|持有|买入|建仓|减仓|卖出|观察池|不追|重仓|轻仓|小仓|考虑|研究",
            text,
        ):
            rank = 0
        elif normalize_investor_stance(text) is None and not re.search(r"亿元|中标|口径", text):
            rank = 1
        else:
            continue
        clipped = re.split(r"[；;。]", text)[0].strip()
        preferred.append((rank, clipped or text))
    if preferred:
        preferred.sort(key=lambda item: (item[0], len(item[1])))
        return preferred[0][1][:60]
    return "见报告"


def _note_from_cells(cells: list[str], used: set[str]) -> str | None:
    for cell in cells:
        text = clean_markdown(cell)
        if not text or text in used:
            continue
        if len(text) < 8:
            continue
        if looks_like_price_band(text) and len(text) < 28:
            continue
        if normalize_investor_stance(text) and len(text) < 12:
            continue
        return text[:160]
    return None


def _stances_from_table_rows(headers: list[str], rows: list[list[str]]) -> dict[str, dict[str, str]]:
    """Collect investor stances from one Markdown table."""
    collected: dict[str, dict[str, str]] = {}
    header_blob = " ".join(headers)
    if "情景" in header_blob and not re.search(
        r"投资者|投资风格|建议|动作|操作|纪律",
        header_blob,
    ):
        return collected
    looks_investorish = bool(
        re.search(r"投资者|投资风格|类型|风格|档位|价格区间|建议|动作|合理动作", header_blob)
        or any(normalize_investor_stance(cell) for row in rows for cell in row)
    )
    if not looks_investorish:
        return collected

    for row in rows:
        cells = [clean_markdown(cell) for cell in row]
        if not any(cells):
            continue
        stance = None
        stance_cell = ""
        for cell in cells:
            stance = normalize_investor_stance(cell)
            if stance:
                stance_cell = cell
                break
        if stance is None:
            # Price-first tables: action cell embeds "稳健型重点买入区".
            for cell in cells:
                maybe = normalize_investor_stance(cell)
                if maybe and looks_like_action(cell):
                    stance = maybe
                    stance_cell = cell
                    break
        if stance is None:
            continue
        price = _price_from_cells(cells, headers)
        action = _action_label_from_cells(cells, stance)
        # Decision-contract placeholder rows (for example "激进型动作 | 未给出")
        # are schema scaffolding, not real strategy layers. Keeping them here
        # prevents the parser from reaching usable price/action tables later in
        # the report.
        if is_contract_null(action) and not price:
            continue
        used = {stance_cell, action}
        if price:
            used.add(price)
        note = _note_from_cells(cells, used)
        # Prefer richer later rows only if missing fields.
        previous = collected.get(stance)
        entry = {
            "stance": stance,
            "action": action,
            "price_range": price or (previous or {}).get("price_range") or "",
        }
        if note:
            entry["note"] = note
        elif previous and previous.get("note"):
            entry["note"] = previous["note"]
        if previous:
            # Keep the more action-like / longer action text.
            if looks_like_action(previous.get("action", "")) and not looks_like_action(action):
                entry["action"] = previous["action"]
            if previous.get("price_range") and not entry.get("price_range"):
                entry["price_range"] = previous["price_range"]
        collected[stance] = entry
    return collected


def _stances_from_lines(lines: list[str]) -> list[dict[str, str]]:
    """Scan Markdown tables in a line window for layered investor stances."""
    collected: dict[str, dict[str, str]] = {}
    index = 0
    while index < len(lines):
        headers = markdown_cells(lines[index])
        if headers is None:
            index += 1
            continue
        rows: list[list[str]] = []
        row_index = index + 1
        # Skip separator rows handled by markdown_cells returning None / empty.
        while row_index < min(len(lines), index + 30):
            row = markdown_cells(lines[row_index])
            if row is None:
                if rows:
                    break
                row_index += 1
                continue
            if len(row) == len(headers) or (rows and abs(len(row) - len(headers)) <= 1):
                # Normalize short/long rows lightly.
                if len(row) < len(headers):
                    row = row + [""] * (len(headers) - len(row))
                rows.append(row[: len(headers)])
            elif rows:
                break
            row_index += 1
        if rows:
            for stance, entry in _stances_from_table_rows(headers, rows).items():
                if stance not in collected or (
                    not collected[stance].get("price_range") and entry.get("price_range")
                ):
                    collected[stance] = entry
            index = row_index
            continue
        index += 1

    ordered = [collected[name] for name in ("激进型", "稳健型", "保守型") if name in collected]
    return ordered


def stances_from_price_plan(price_plan: list[dict[str, str]]) -> list[dict[str, str]]:
    """Normalize an extracted price-plan table into investor stances when possible."""
    collected: dict[str, dict[str, str]] = {}
    for item in price_plan or []:
        profile = item.get("profile") or ""
        action = item.get("action") or ""
        if is_contract_null(action) and is_contract_null(item.get("price_range") or ""):
            continue
        stance = normalize_investor_stance(profile) or normalize_investor_stance(action)
        if stance is None:
            continue
        entry = {
            "stance": stance,
            "action": action if looks_like_action(action) else (profile if looks_like_action(profile) else action or profile or "见报告"),
            "price_range": item.get("price_range") or "",
        }
        if item.get("rationale"):
            entry["note"] = item["rationale"]
        collected[stance] = entry
    return [collected[name] for name in ("激进型", "稳健型", "保守型") if name in collected]


def _price_plan_market(item: dict[str, str]) -> str | None:
    """Identify an explicitly denominated price-plan row."""
    blob = " ".join(
        str(item.get(field) or "")
        for field in ("price_range", "profile", "action")
    )
    if re.search(r"港元|HK\$|HKD", blob, re.I):
        return "港股"
    if re.search(r"美元|US\$|USD|(?<!HK)\$", blob, re.I):
        return "美股"
    if re.search(r"\d\s*元", blob):
        return "A股"
    return None


def _price_plan_matches_market(item: dict[str, str], market: str | None) -> bool:
    """Keep A/H/US price bands from leaking into another listing's row."""
    row_market = _price_plan_market(item)
    if not market or market == "未识别" or row_market is None:
        return True
    return row_market == market


def _price_plan_anchor(price_range: str) -> float | None:
    """Return the upper end of a price band for risk-tolerance ordering."""
    numbers = re.findall(r"\d+(?:\.\d+)?", clean_markdown(price_range or ""))
    if not numbers:
        return None
    values = [float(number) for number in numbers[:2]]
    return max(values)


def _compact_price_plan_action(item: dict[str, str]) -> tuple[str, str | None]:
    """Make long action-discipline cells fit the layered dashboard row."""
    original = clean_markdown(
        item.get("action") or item.get("profile") or "见报告"
    )
    original = re.sub(r"^(?:[-*>]\s*)+", "", original).strip()
    compact = re.sub(r"[（(]\s*现价[^）)]*[）)]", "", original).strip()
    if re.search(r"[：:]", compact):
        left, right = re.split(r"[：:]", compact, maxsplit=1)
        left = left.strip()
        right = right.strip()
        if looks_like_action(left) and not looks_like_price_band(left):
            compact = left
        elif looks_like_price_band(left) and looks_like_action(right):
            compact = right
    first_sentence = re.split(r"[。；;]", compact, maxsplit=1)[0].strip()
    if first_sentence:
        compact = first_sentence
    if len(compact) > 60:
        compact = compact[:59].rstrip("，, ") + "…"
    note = clean_markdown(item.get("rationale") or "")
    if not note and original != compact:
        note = original
    return compact or "见报告", note or None


def _price_plan_action_kind(action: str) -> str | None:
    """Classify one price-band action as buy, watch, or unusable."""
    text = clean_markdown(action or "")
    positive_action = re.sub(
        r"(?:不|勿|停止|暂停|暂缓|无需|无须|不建议|不宜|不急于|不必|避免)"
        r"[^，。；;]{0,5}(?:买入|建仓|加仓|配置)",
        "",
        text,
    )
    positive_action = re.sub(
        r"分批[^，。；;]{0,4}(?:减仓|卖出|退出|兑现)|"
        r"(?:减仓|卖出|退出|兑现)[^，。；;]{0,4}分批",
        "",
        positive_action,
    )
    is_buy = bool(
        re.search(
            r"买入|买点|建仓|加仓|增持|配置|小仓|轻仓|重仓(?!者)|积累|介入|"
            r"重注|分批|试探|试错|研究性|"
            r"\d+\s*/\s*\d+\s*仓|建立[^，。；;]{0,8}仓位|"
            r"(?:建立|可建)[^，。；;]{0,4}观察仓",
            positive_action,
        )
    )
    is_watch = bool(
        re.search(
            r"持有|观望|观察|等待|不追|不加仓|不新建仓|暂停|不新增|无安全边际",
            text,
        )
    )
    is_exit = bool(
        re.search(
            r"减仓|卖出|清仓|降低仓位|回避|不建议买入|不宜买入|分批兑现|兑现利润",
            text,
        )
    )
    if is_exit and not is_buy:
        return None
    if is_buy:
        return "buy"
    if is_watch:
        return "watch"
    return None


def infer_stances_from_price_plan(
    price_plan: list[dict[str, str]],
    *,
    market: str | None = None,
) -> list[dict[str, str]]:
    """Infer layered display rows from one report's unlabeled action bands.

    The fallback is intentionally conservative: it requires at least one
    buy/build-position band and at least two distinct usable price bands.
    Explicit investor-style labels remain authoritative.
    """
    candidates: list[dict[str, Any]] = []
    for index, item in enumerate(price_plan or []):
        if not isinstance(item, dict) or not _price_plan_matches_market(item, market):
            continue
        action = clean_markdown(
            item.get("action") or item.get("profile") or ""
        )
        price_range = clean_markdown(item.get("price_range") or "")
        anchor = _price_plan_anchor(price_range)
        if not action or anchor is None:
            continue
        kind = _price_plan_action_kind(action)
        if kind is None:
            continue
        candidates.append(
            {
                "index": index,
                "item": item,
                "anchor": anchor,
                "kind": kind,
            }
        )

    buy_candidates = [item for item in candidates if item["kind"] == "buy"]
    if not buy_candidates:
        return []

    # Keep one row per price boundary. Prefer a buy action over a watch action
    # when a report repeats the same boundary in adjacent rows.
    distinct: dict[float, dict[str, Any]] = {}
    for candidate in candidates:
        previous = distinct.get(candidate["anchor"])
        if previous is None or (
            previous["kind"] == "watch" and candidate["kind"] == "buy"
        ):
            distinct[candidate["anchor"]] = candidate
    candidates = list(distinct.values())
    # A prose report may repeat the current quote inside a wider actionable
    # band. Keep the band and drop the redundant point-in-time quote.
    filtered_candidates: list[dict[str, Any]] = []
    for candidate in candidates:
        item = candidate["item"]
        price_numbers = re.findall(
            r"\d+(?:\.\d+)?",
            clean_markdown(item.get("price_range") or ""),
        )
        action_text = clean_markdown(item.get("action") or "")
        nested_current = False
        if len(price_numbers) == 1 and re.search(r"当前|现价|当前位置", action_text):
            point = float(price_numbers[0])
            for other in candidates:
                if other is candidate:
                    continue
                other_numbers = re.findall(
                    r"\d+(?:\.\d+)?",
                    clean_markdown(
                        other["item"].get("price_range") or ""
                    ),
                )
                if len(other_numbers) >= 2:
                    lower, upper = sorted(
                        (float(other_numbers[0]), float(other_numbers[1]))
                    )
                    if lower <= point <= upper:
                        nested_current = True
                        break
        if not nested_current:
            filtered_candidates.append(candidate)
    candidates = filtered_candidates
    buy_candidates = sorted(
        (item for item in candidates if item["kind"] == "buy"),
        key=lambda item: (-item["anchor"], item["index"]),
    )
    watch_candidates = sorted(
        (item for item in candidates if item["kind"] == "watch"),
        key=lambda item: (item["anchor"], item["index"]),
    )

    selected: list[dict[str, Any]]
    if len(buy_candidates) >= 3:
        middle = buy_candidates[len(buy_candidates) // 2]
        selected = [buy_candidates[0], middle, buy_candidates[-1]]
    elif watch_candidates and len(buy_candidates) >= 2:
        # Closest wait/observe band, first entry band, and deepest entry band.
        selected = [watch_candidates[0], buy_candidates[0], buy_candidates[-1]]
    elif watch_candidates and buy_candidates:
        selected = [watch_candidates[0], buy_candidates[0]]
    else:
        selected = buy_candidates

    # Remove any duplicate selected rows and require real layering.
    unique: list[dict[str, Any]] = []
    seen: set[tuple[float, int]] = set()
    for candidate in selected:
        key = (candidate["anchor"], candidate["index"])
        if key not in seen:
            unique.append(candidate)
            seen.add(key)
    if len(unique) < 2:
        return []

    stance_names = (
        ("激进型", "稳健型", "保守型")
        if len(unique) >= 3
        else ("激进型", "保守型")
    )
    stances: list[dict[str, str]] = []
    for stance, candidate in zip(stance_names, unique[:3]):
        item = candidate["item"]
        action, note = _compact_price_plan_action(item)
        price_range = _price_range_with_header_unit(
            clean_markdown(item.get("price_range") or ""),
            "",
            market,
        )
        executable_price = not bool(
            re.search(r"PE|PB|PS|倍|x\b|%", price_range, re.I)
        )
        entry = {
            "stance": stance,
            "action": action,
            "price_range": price_range,
            "source": "inferred_price_plan",
            "buy_eligible": candidate["kind"] == "buy" and executable_price,
        }
        if note:
            entry["note"] = note
        stances.append(entry)
    return stances


def _compact_valuation_band_meaning(meaning: str) -> str:
    """Prefer the decision-bearing phrase from a valuation-band explanation."""
    text = clean_markdown(meaning or "")
    if "安全边际充分" in text:
        return "安全边际充分"
    if "赔率明显占优" in text:
        return "赔率明显占优"
    if "估值合理偏低" in text:
        return "估值合理偏低，需条件验证" if re.search(r"验证|确认|等待", text) else "估值合理偏低"
    first_sentence = re.split(r"[。；;]", text, maxsplit=1)[0].strip()
    if len(first_sentence) > 60:
        return first_sentence[:59].rstrip("，, ") + "…"
    return first_sentence or "见报告"


def _price_range_with_header_unit(
    price_range: str,
    header: str,
    market: str | None,
) -> str:
    """Attach a currency unit when it exists only in a table header."""
    price = clean_markdown(price_range or "")
    header_text = clean_markdown(header or "")
    if not price or re.search(
        r"元|港元|美元|韩元|HK\$|US\$|(?<![A-Z])\$|₩|CNY|RMB|HKD|USD|KRW",
        price,
        re.I,
    ):
        return price
    if re.search(r"港元|HKD|HK\$", header_text, re.I):
        return f"{price} 港元"
    if re.search(r"美元|USD|US\$", header_text, re.I):
        return f"{price} 美元"
    if re.search(r"人民币|CNY|RMB", header_text, re.I):
        return f"{price} 元"
    # Bare numeric bands are common in older tables. The selected listing
    # market supplies the unit, but valuation multiples/percentages must stay
    # display-only rather than masquerade as share prices.
    if re.search(r"PE|PB|PS|倍|x\b|%", price, re.I):
        return price
    if not re.fullmatch(
        r"(?:不高于|不低于|不超过|低于|高于|≤|≥|<|>|约)?\s*"
        r"\d+(?:\.\d+)?"
        r"(?:\s*[-—–~至到]\s*\d+(?:\.\d+)?)?\s*"
        r"(?:以下|以上|以内|附近|起)?",
        price,
    ):
        return price
    if market == "港股":
        return f"{price} 港元"
    if market == "美股":
        return f"{price} 美元"
    if market == "A股":
        return f"{price} 元"
    return price


def infer_stances_from_valuation_bands(
    lines: list[str],
    *,
    market: str | None = None,
) -> list[dict[str, Any]]:
    """Use an explicit three-plus-band valuation table as a display-only fallback."""
    for index, line in enumerate(lines):
        headers = markdown_cells(line)
        if not headers:
            continue
        # Scenario target tables are forecasts, not investor/action layers.
        # A few reports unfortunately call valuation *zones* "情景"; retain
        # those only when the table also has an explicit action column.
        has_explicit_action_header = any(
            any(token in header for token in ("动作", "操作建议", "投资建议", "策略"))
            for header in headers
        )
        if any("指标" in header for header in headers) and not has_explicit_action_header:
            continue
        if any("情景" in header for header in headers) and not has_explicit_action_header:
            continue
        price_index = first_header_index(
            headers,
            (
                "价格区间",
                "股价区间",
                "A股价格",
                "H股价格",
                "对应价格",
                "对应股价",
                "股价范围",
                "股价",
                "价位",
                "价格",
                "区间",
            ),
        )
        meaning_index = first_header_index(
            headers,
            (
                "动作纪律",
                "投资建议",
                "操作建议",
                "策略",
                "建议",
                "估值含义",
                "安全边际含义",
                "含义",
                "估值判断",
                "判断",
                "触发条件",
            ),
        )
        if price_index is None or meaning_index is None or price_index == meaning_index:
            continue
        context_index = first_header_index(
            headers,
            ("区间定义", "区间", "档位", "情景"),
        )
        if context_index in {price_index, meaning_index}:
            context_index = None
        candidates: list[dict[str, Any]] = []
        for row_index in range(index + 1, min(len(lines), index + 18)):
            row = markdown_cells(lines[row_index])
            if row is None:
                if candidates:
                    break
                continue
            if len(row) != len(headers):
                continue
            price_range = _price_range_with_header_unit(
                row[price_index],
                headers[price_index],
                market,
            )
            meaning = clean_markdown(row[meaning_index])
            context = (
                clean_markdown(row[context_index])
                if context_index is not None
                else ""
            )
            evidence = "：".join(part for part in (context, meaning) if part)
            if not looks_like_price_band(price_range) or not meaning:
                continue
            if re.search(r"当前位置|当前价|现价", context):
                continue
            synthetic = {
                "price_range": price_range,
                "profile": context or meaning,
                "action": meaning,
            }
            if not _price_plan_matches_market(synthetic, market):
                continue
            # High-price caution rows are not part of the three useful lower
            # valuation layers.
            if re.search(r"赔率转差|明显高估|估值过高|减仓|卖出|回避", evidence):
                continue
            anchor = _price_plan_anchor(price_range)
            if anchor is None:
                continue
            candidates.append(
                {
                    "index": row_index,
                    "anchor": anchor,
                    "price_range": price_range,
                    "meaning": meaning,
                    "evidence": evidence,
                }
            )
        distinct: dict[float, dict[str, Any]] = {}
        for candidate in candidates:
            distinct.setdefault(candidate["anchor"], candidate)
        if len(distinct) < 3:
            continue
        # The three lowest valuation bands represent increasing safety margin.
        selected = sorted(
            distinct.values(),
            key=lambda item: (item["anchor"], item["index"]),
        )[:3]
        selected.reverse()
        stances: list[dict[str, Any]] = []
        for stance, candidate in zip(
            ("激进型", "稳健型", "保守型"),
            selected,
        ):
            stances.append(
                {
                    "stance": stance,
                    "action": _compact_valuation_band_meaning(candidate["meaning"]),
                    "price_range": candidate["price_range"],
                    "note": candidate["evidence"],
                    "source": "inferred_valuation_bands",
                    "buy_eligible": (
                        _price_plan_action_kind(candidate["evidence"]) == "buy"
                        and not re.search(
                            r"PE|PB|PS|倍|x\b|%",
                            candidate["price_range"],
                            re.I,
                        )
                    ),
                }
            )
        return stances
    return []


def infer_stances_from_inline_price_actions(
    lines: list[str],
    *,
    market: str | None = None,
) -> list[dict[str, Any]]:
    """Infer layers from two-plus explicit price/action phrases in report prose.

    This covers concise decision lines such as "110 元以下分批，90-100 元
    重注" without treating scenario targets or isolated valuation numbers as
    actionable bands.
    """
    price_token = re.compile(
        r"(?<![\d.])"
        r"(?:(?:不高于|不低于|低于|高于|不超过|约|≤|≥|<|>)\s*)?"
        r"(?:(?:HK|US)?\$\s*)?"
        r"\d+(?:\.\d+)?"
        r"(?:\s*[-—–~至到]\s*\d+(?:\.\d+)?)?"
        r"\s*(?:港元|美元|元)?"
        r"(?:以下|以上|以内|附近|左右|起)?"
        r"(?![\d.,%倍xX年月日亿万])",
        re.I,
    )
    candidates: list[dict[str, str]] = []
    for raw_line in lines:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("|"):
            continue
        text = clean_markdown(stripped)
        if not text or len(text) > 900:
            continue
        if stripped.startswith(">") and re.search(r"巴菲特|芒格|段永平|李录", text):
            continue
        if re.search(
            r"回购|股东|员工持股|买入逻辑|买入成本|买入价没有|"
            r"愿意[^。；]{0,60}持有[^。；]{0,20}吗|能否[^。；]{0,20}加仓|"
            r"什么情况下[^。；]{0,20}买入|宁愿[^。；]{0,20}买入|"
            r"按(?:中位价|最低价|最高价)|买入[^。；]{0,15}跌到|"
            r"被套|买入价|不视为[^。；]{0,20}买入|不满足[^。；]{0,20}条件|"
            r"前提下可控|(?:^|[，。；])\s*以[^。；]{0,20}买入",
            text,
        ):
            continue
        # Split dense final-decision sentences so each price keeps its nearby
        # action rather than inheriting an unrelated action elsewhere.
        fragments = [
            fragment.strip()
            for fragment in re.split(r"[，；;。]\s*", text)
            if fragment.strip()
        ]
        if len(price_token.findall(text)) == 1:
            fragments.append(text)
        for fragment in fragments:
            if re.search(
                r"^以[^。；]{0,20}买入|愿意[^。；]{0,60}持有[^。；]{0,20}吗|"
                r"买入[^。；]{0,15}跌到|被套|买入价",
                fragment,
            ):
                continue
            kind = _price_plan_action_kind(fragment)
            if kind is None:
                continue
            match = price_token.search(fragment)
            if not match:
                continue
            price_range = clean_markdown(match.group(0))
            if not looks_like_price_band(price_range):
                continue
            if not re.search(
                r"元|港元|美元|HK\$|US\$|\$",
                price_range,
                re.I,
            ) and not re.search(
                r"股价|价格|价位|买点|买入区|建仓区",
                fragment,
            ):
                continue
            item = {
                "profile": fragment,
                "price_range": price_range,
                "action": fragment,
            }
            if not _price_plan_matches_market(item, market):
                continue
            candidates.append(item)

    stances = infer_stances_from_price_plan(candidates, market=market)
    for item in stances:
        item["source"] = "inferred_inline_price_actions"
    return stances


def _stance_prices_for_market(
    stances: list[dict[str, Any]],
    market: str | None,
) -> list[dict[str, Any]]:
    """Blank an explicit price quoted for a different listing market."""
    cleaned: list[dict[str, Any]] = []
    for stance in stances:
        item = dict(stance)
        price_range = clean_markdown(item.get("price_range") or "")
        if price_range and not _price_plan_matches_market(
            {"price_range": price_range},
            market,
        ):
            item["price_range"] = ""
        elif price_range:
            item["price_range"] = _price_range_with_header_unit(
                price_range,
                "",
                market,
            )
        cleaned.append(item)
    return cleaned


def extract_investor_stances(
    lines: list[str],
    *,
    valuation_lines: list[str] | None = None,
    price_plan: list[dict[str, str]] | None = None,
    market: str | None = None,
) -> list[dict[str, str]]:
    """Extract 激进/稳健/保守 layered advice, preferring step-8 decision tables.

    Step-7 scenario targets are intentionally not treated as investor stances.
    """
    windows: list[list[str]] = []
    step8 = extract_step8_lines(lines)
    if step8:
        windows.append(step8)
    if valuation_lines:
        windows.append(valuation_lines)
    windows.append(lines)

    best: list[dict[str, str]] = []
    for window in windows:
        stances = _stance_prices_for_market(
            _stances_from_lines(window),
            market,
        )
        if len(stances) >= 2:
            return stances
        if len(stances) > len(best):
            best = stances
        elif len(stances) == len(best) and stances and sum(1 for item in stances if item.get("price_range")) > sum(
            1 for item in best if item.get("price_range")
        ):
            best = stances

    plan_stances = _stance_prices_for_market(
        stances_from_price_plan(price_plan or []),
        market,
    )
    if len(plan_stances) >= 2:
        return plan_stances
    if len(plan_stances) > len(best):
        best = plan_stances
    if best:
        return best
    inferred_plan = infer_stances_from_price_plan(price_plan or [], market=market)
    if inferred_plan:
        return inferred_plan
    if valuation_lines:
        valuation_stances = infer_stances_from_valuation_bands(
            valuation_lines,
            market=market,
        )
        if valuation_stances:
            return valuation_stances
    valuation_stances = infer_stances_from_valuation_bands(lines, market=market)
    if valuation_stances:
        return valuation_stances
    return infer_stances_from_inline_price_actions(lines, market=market)


def classify_action_from_stances(stances: list[dict[str, str]]) -> str | None:
    """Derive a coarse filter label, preferring the 稳健型 empty-money stance."""
    if not stances:
        return None
    # Inferred display layers organize an existing price plan; they must not
    # rewrite the report's own coarse current recommendation.
    if all(str(item.get("source") or "").startswith("inferred_") for item in stances):
        return None
    by_name = {item["stance"]: item for item in stances if item.get("stance")}
    for name in ("稳健型", "激进型", "保守型"):
        item = by_name.get(name)
        if not item:
            continue
        blob = " ".join(
            part
            for part in (item.get("action"), item.get("price_range"), item.get("note"))
            if part
        )
        hit = _action_from_blob(blob)
        if hit:
            return hit
    return None


def investor_stances_summary(stances: list[dict[str, str]]) -> str | None:
    """Compact multi-angle conclusion for Obsidian tables and exports."""
    if not stances:
        return None
    parts: list[str] = []
    for item in stances:
        stance = item.get("stance") or "分层"
        action = item.get("action") or "见报告"
        price = item.get("price_range") or ""
        if price:
            parts.append(f"{stance}：{action}（{price}）")
        else:
            parts.append(f"{stance}：{action}")
    return "；".join(parts)


EXECUTION_ACTIONABLE_KINDS = {"buy", "trial"}
EXECUTION_NON_ACTIONABLE_KINDS = {"watch", "hold", "no"}
EXECUTION_EVENT_PATTERN = re.compile(
    r"财报|中报|季报|年报|业绩|利润|收入|现金流|毛利率|订单|政策|关税|"
    r"落地|兑现|验证|确认|改善|转正|拐点|上修|恢复|企稳|客户|产能|销量|"
    r"份额|ROE|ROIC|TCE|分红|运价|景气|认证|产销率|基本面|红线",
    re.I,
)
EXECUTION_GUARD_PATTERN = re.compile(
    r"失效|红线|未恶化|不恶化|未坏|不下滑|没有进一步破坏|基本面未损|"
    r"减仓|卖出|清仓|异常|减值|确认负增长|分红下调|论文破裂",
    re.I,
)
EXECUTION_PRICE_PATTERN = re.compile(
    r"(?P<operator>不高于|不超过|不低于|低于|高于|跌至|回落至|进入|达到|约|≤|≥|<=|>=|<|>)?\s*"
    r"(?P<prefix>CNY|RMB|HKD|USD|HK\$|US\$|¥|￥|\$)?\s*"
    r"(?P<first>\d+(?:\.\d+)?)"
    r"(?:\s*[-—–~至到]\s*(?P<second>\d+(?:\.\d+)?))?\s*"
    r"(?P<unit>港元|美元|人民币|元)?\s*(?P<suffix>以下|以上|以内|附近|左右)?",
    re.I,
)


def execution_action_kind(action: str, note: str = "") -> str:
    """Normalize only what the report explicitly permits at one price tier."""
    text = clean_markdown(f"{action} {note}")
    if not text or is_contract_null(text):
        return "unknown"
    positive = re.sub(
        r"(?:不|勿|停止|暂停|暂缓|无需|无须|不建议|不宜|不急于|不必|避免|不适合)"
        r"[^，。；;]{0,8}(?:买入|建仓|加仓|配置|重仓)",
        "",
        text,
    )
    positive = re.sub(r"分批[^，。；;]{0,4}(?:减仓|卖出|退出|兑现)", "", positive)
    has_entry = bool(
        re.search(
            r"买入|买点|建仓|加仓|配置|介入|积累|首批|扩大仓位|建立仓位|"
            r"重仓区|重仓候选|观察仓|小仓|轻仓|少量|小比例|试探|试错|研究性|"
            r"分批|主题交易",
            positive,
        )
    )
    hard_exit = bool(
        re.search(
            r"回避|卖出|清仓|减仓|不建议买入|不宜买入|不参与|坚决不买|分批兑现|兑现利润",
            text,
        )
    )
    if hard_exit and not has_entry:
        return "no"
    if has_entry and re.search(
        r"观察仓|小仓|轻仓|少量|小比例|试探|试错|研究性|首批|主题交易|"
        r"不超过[^，。；;]{0,8}(?:仓位|目标仓位)|1\s*/\s*[234]\s*仓",
        positive,
    ):
        return "trial"
    if has_entry:
        return "buy"
    if re.search(r"持有|收息|不加仓", text) and not re.search(r"空仓|新资金|未持有", text):
        return "hold"
    if re.search(r"等待|观望|观察|不追|暂停|重新评估|再评估|暂不|关注", text):
        return "watch"
    return "unknown"


def execution_requires_validation(action: str, note: str = "") -> bool:
    """Return whether a price tier has an explicit non-price prerequisite."""
    text = clean_markdown(f"{action} {note}")
    if not EXECUTION_EVENT_PATTERN.search(text):
        return False
    return bool(
        re.search(
            r"(?:等待|等|需|需要|必须|且|同时|并且|前提|条件|只有|若|在)"
            r"[^，。；;]{0,42}(?:验证|确认|改善|转正|落地|兑现|维持|增长|"
            r"财报|中报|季报|订单|现金流|毛利率|ROE|ROIC|基本面未|红线未)",
            text,
        )
        or re.search(
            r"(?:验证|确认|改善|转正|落地|兑现|企稳|未恶化|不恶化|未坏|未触发)"
            r"[^，。；;]{0,12}(?:后|时|才|为前提)",
            text,
        )
    )


def execution_price_band(price_range: str, market: str | None) -> dict[str, Any] | None:
    """Parse one report price expression into a deterministic comparison band."""
    text = clean_markdown(price_range or "").replace(",", "")
    if not text or re.search(r"(?:PE|PB|PS|倍|x\b|%|股息率)", text, re.I):
        return None
    match = EXECUTION_PRICE_PATTERN.search(text)
    if not match or not (match.group("prefix") or match.group("unit")):
        return None
    prefix = (match.group("prefix") or "").upper()
    unit = match.group("unit") or ""
    if unit == "港元" or prefix in {"HKD", "HK$"}:
        currency = "HKD"
    elif unit == "美元" or prefix in {"USD", "US$", "$"}:
        currency = "USD"
    else:
        currency = "CNY" if market == "A股" or unit in {"元", "人民币"} else None
    expected = {"A股": "CNY", "港股": "HKD", "美股": "USD"}.get(str(market or ""))
    if not currency or (expected and currency != expected):
        return None
    first = float(match.group("first"))
    second = float(match.group("second")) if match.group("second") else None
    operator = match.group("operator") or ""
    suffix = match.group("suffix") or ""
    if second is not None:
        low, high = sorted((first, second))
        mode = "range"
    elif operator in {"不高于", "不超过", "低于", "跌至", "回落至", "≤", "<=", "<"} or suffix in {"以下", "以内"}:
        low, high, mode = None, first, "ceiling"
    elif operator in {"不低于", "高于", "≥", ">=", ">"} or suffix == "以上":
        low, high, mode = first, None, "floor"
    else:
        low, high, mode = first, first, "point"
    return {"min": low, "max": high, "mode": mode, "currency": currency}


def _execution_rule_from_row(
    row: dict[str, Any], market: str | None, *, source: str
) -> dict[str, Any] | None:
    action = clean_markdown(str(row.get("action") or row.get("profile") or ""))
    note = clean_markdown(str(row.get("note") or row.get("rationale") or ""))
    kind = execution_action_kind(action, note)
    if kind not in EXECUTION_ACTIONABLE_KINDS:
        return None
    price_range = clean_markdown(str(row.get("price_range") or ""))
    band = execution_price_band(price_range, market)
    # Some decision contracts store only "38 元" in the price column while
    # the adjacent action retains the operative direction ("38 元以下").
    # Preserve that report meaning instead of treating the tier as one exact
    # price point.
    if band and band["mode"] == "point":
        contextual_band = execution_price_band(f"{action} {note}", market)
        if (
            contextual_band
            and contextual_band["mode"] != "point"
            and contextual_band.get("max") == band.get("max")
        ):
            band = contextual_band
    if not band or band["mode"] == "floor" or not isinstance(band.get("max"), (int, float)):
        return None
    validation = execution_requires_validation(action, note)
    return {
        "action_kind": kind,
        "action": action or "按报告价格档执行",
        "price_range": price_range,
        "min": band.get("min"),
        "ceiling": band["max"],
        "mode": band["mode"],
        "currency": band["currency"],
        "requires_validation": validation,
        "validation_condition": (note or action) if validation else None,
        "source": source,
    }


def report_price_execution_rules(decision: dict[str, Any]) -> list[dict[str, Any]]:
    """Keep report-specific actionable tiers without inventing investor profiles."""
    rules: list[dict[str, Any]] = []
    for row in decision.get("price_plan") or []:
        if not isinstance(row, dict) or not _price_plan_matches_market(row, decision.get("market")):
            continue
        rule = _execution_rule_from_row(row, decision.get("market"), source="report_price_plan")
        if rule:
            rules.append(rule)
    # Some older A/H reports expose one explicit, unit-bearing buy price but
    # no normalized price table. Reuse that already parsed field only when the
    # action is explicitly actionable and the currency matches the listing;
    # never infer a price from a bare number or a valuation multiple.
    if not rules and decision.get("buy_price"):
        fallback = {
            "action": clean_markdown(str(decision.get("action") or decision.get("conclusion_summary") or "")),
            "price_range": clean_markdown(str(decision.get("buy_price") or "")),
        }
        if _price_plan_matches_market(fallback, decision.get("market")):
            rule = _execution_rule_from_row(
                fallback,
                decision.get("market"),
                source="report_explicit_buy_price",
            )
            if rule:
                rules.append(rule)
    unique: dict[tuple[Any, ...], dict[str, Any]] = {}
    for rule in rules:
        key = (rule["ceiling"], rule["action_kind"], rule["action"], rule["price_range"])
        unique.setdefault(key, rule)
    return sorted(unique.values(), key=lambda item: float(item["ceiling"]))


def _evidence_numbers(judgment: dict[str, Any]) -> list[float]:
    evidence = judgment.get("evidence") if isinstance(judgment.get("evidence"), list) else []
    values: list[float] = []
    for item in evidence:
        if not isinstance(item, dict):
            continue
        for value in re.findall(r"\d+(?:\.\d+)?", str(item.get("quote") or "").replace(",", "")):
            values.append(float(value))
    return values


def trigger_price_execution_rules(
    judgment: dict[str, Any], market: str | None
) -> list[dict[str, Any]]:
    """Extract model-interpreted price triggers only with consistent report evidence.

    Model-interpreted triggers are labelled ``validated_judgment_trigger``, so
    the numbers must be confirmed by the judgment's own evidence quotes. A
    judgment without evidence produces no rule at all, and a price whose number
    is missing from the evidence is dropped instead of being marked validated.
    """
    trigger = clean_markdown(str(judgment.get("trigger_condition") or ""))
    if not trigger:
        return []
    evidence_values = _evidence_numbers(judgment)
    if not evidence_values:
        return []
    empty_action = clean_markdown(str(judgment.get("empty_position_action") or ""))
    default_kind = execution_action_kind(empty_action)
    if default_kind not in EXECUTION_ACTIONABLE_KINDS:
        default_kind = "trial" if re.search(r"再考虑|重新评估|观察价位", trigger) else "buy"
    rules: list[dict[str, Any]] = []
    for clause in re.split(r"[；;。]", trigger):
        clause = clean_markdown(clause)
        if not clause:
            continue
        if re.search(r"减仓|卖出|止盈|失效|回避", clause) and not re.search(r"买入|建仓|介入", clause):
            continue
        for match in EXECUTION_PRICE_PATTERN.finditer(clause.replace(",", "")):
            expression = clean_markdown(match.group(0))
            if not (match.group("prefix") or match.group("unit")):
                continue
            band = execution_price_band(expression, market)
            if not band or band["mode"] == "floor" or not isinstance(band.get("max"), (int, float)):
                continue
            numbers = [float(match.group("first"))]
            if match.group("second"):
                numbers.append(float(match.group("second")))
            if any(
                not any(abs(number - evidence) <= 0.011 for evidence in evidence_values)
                for number in numbers
            ):
                continue
            local_start = max(0, match.start() - 34)
            local_end = min(len(clause), match.end() + 46)
            local = clean_markdown(clause[local_start:local_end])
            local_kind = execution_action_kind(local)
            if local_kind not in EXECUTION_ACTIONABLE_KINDS:
                local_kind = default_kind
            validation = execution_requires_validation(clause, local)
            rules.append(
                {
                    "action_kind": local_kind,
                    "action": clause,
                    "price_range": expression,
                    "min": band.get("min"),
                    "ceiling": band["max"],
                    "mode": band["mode"],
                    "currency": band["currency"],
                    "requires_validation": validation,
                    "validation_condition": clause if validation else None,
                    "source": "validated_judgment_trigger",
                }
            )
    unique: dict[tuple[Any, ...], dict[str, Any]] = {}
    for rule in rules:
        key = (rule["ceiling"], rule["price_range"], rule["action_kind"])
        unique.setdefault(key, rule)
    return sorted(unique.values(), key=lambda item: float(item["ceiling"]))


def execution_condition_contract(
    judgment: dict[str, Any], price_rules: list[dict[str, Any]]
) -> dict[str, Any]:
    """Describe how report price and operating conditions combine."""
    trigger = clean_markdown(str(judgment.get("trigger_condition") or ""))
    clauses = [clean_markdown(item) for item in re.split(r"[；;。]", trigger) if clean_markdown(item)]
    guard_clauses = [item for item in clauses if EXECUTION_GUARD_PATTERN.search(item)]
    event_clauses = [
        item
        for item in clauses
        if EXECUTION_EVENT_PATTERN.search(item)
        and not (
            EXECUTION_GUARD_PATTERN.search(item)
            and not re.search(r"验证|确认|改善|转正|上修|恢复|企稳|兑现|落地", item)
        )
    ]
    has_price = bool(price_rules)
    has_event = bool(event_clauses)
    main_kind = str(judgment.get("action_kind") or "unknown")
    if main_kind in EXECUTION_ACTIONABLE_KINDS:
        mode = "current_action"
    elif main_kind == "no":
        mode = "no_buy"
    elif main_kind == "hold":
        mode = "hold_only"
    elif main_kind == "unknown":
        mode = "review"
    elif has_price and has_event:
        if re.search(r"至少.{0,8}(?:其二|两项|2项)", trigger):
            mode = "compound"
        elif re.search(r"(?:两者|价格.{0,24}事件).{0,8}(?:需|要)?同时|且需|并且|均需", trigger):
            mode = "price_and_event"
        elif "或" in trigger:
            mode = "price_or_event"
        else:
            mode = "price_and_event"
    elif has_price:
        mode = "price_only"
    elif has_event or trigger:
        mode = "event_only"
    else:
        mode = "review"
    return {
        "mode": mode,
        "event_condition": "；".join(event_clauses) or None,
        "guard_condition": "；".join(guard_clauses) or None,
        "source_trigger": trigger or None,
    }


def remove_condition_clauses(text: str | None, excluded: str | None) -> str | None:
    """Remove already-structured redline clauses from a mixed trigger sentence."""
    if not text or not excluded:
        return text or None

    def key(value: str) -> str:
        return re.sub(r"[\s，,、；;。]", "", clean_markdown(value))

    excluded_keys = [key(item) for item in re.split(r"[；;。]", excluded) if key(item)]
    kept: list[str] = []
    for clause in re.split(r"[；;。]", text):
        cleaned = clean_markdown(clause)
        clause_key = key(cleaned)
        if not clause_key or any(item in clause_key or clause_key in item for item in excluded_keys):
            continue
        kept.append(cleaned)
    return "；".join(kept) or None


def conservative_screening_judgment(
    artifact: dict[str, Any], market: str | None
) -> dict[str, Any] | None:
    """Resolve only what two valid model outputs safely agree about for screening.

    A disagreement about whether *current* buying is allowed remains review. If
    both outputs reject current buying but disagree between wait/avoid/hold, the
    board may safely keep the stock out of the buy list and use the more useful
    waiting trigger. API failure, missing output, and stale report hashes are not
    resolved here.
    """
    models = artifact.get("models") if isinstance(artifact.get("models"), dict) else {}
    results = [
        item.get("result")
        for item in models.values()
        if isinstance(item, dict) and isinstance(item.get("result"), dict)
    ]
    if len(results) != 2:
        return None
    kinds = [str(item.get("action_kind") or "unknown") for item in results]
    known = [kind for kind in kinds if kind != "unknown"]
    if all(kind in EXECUTION_ACTIONABLE_KINDS for kind in kinds):
        safe_kind = "trial" if "trial" in kinds else "buy"
    elif all(kind in EXECUTION_NON_ACTIONABLE_KINDS | {"unknown"} for kind in kinds) and known:
        if "unknown" in kinds and all(str(item.get("confidence") or "") == "low" for item in results):
            return None
        if market == "A股" and all("A股不买" in str(item.get("empty_position_action") or "") for item in results):
            safe_kind = "no"
        elif "watch" in known:
            safe_kind = "watch"
        elif set(known) == {"no"}:
            safe_kind = "no"
        elif set(known) == {"hold"}:
            safe_kind = "hold"
        else:
            return None
    else:
        return None

    preference = {
        "buy": ("buy", "trial"),
        "trial": ("trial", "buy"),
        "watch": ("watch", "no", "hold", "unknown"),
        "hold": ("hold", "watch", "unknown"),
        "no": ("no", "watch", "unknown"),
    }[safe_kind]
    chosen = next(
        item for preferred in preference for item in results if item.get("action_kind") == preferred
    )
    trigger = clean_markdown(str(chosen.get("trigger_condition") or ""))
    if safe_kind == "watch":
        label = "等待价格" if re.search(r"价格|股价|价位|回调|跌至|低于|区间|元", trigger) else "等待验证"
    else:
        label = {
            "buy": "可分批买入",
            "trial": "小仓验证",
            "hold": "持有但不加仓",
            "no": "回避/卖出",
        }[safe_kind]
    resolved = dict(chosen)
    resolved.update(
        {
            "label": label,
            "action_kind": safe_kind,
            "enabled": True,
            "source_basis": "双模型对当前是否可买取交集；细分口径分歧时采用不放入可买列表的保守结果",
            "model_consensus": False,
            "screening_consensus": True,
            "screening_resolution": "conservative_intersection",
            "report_field_conflict": any(item.get("report_field_conflict") is True for item in results),
            "confidence": "medium",
        }
    )
    for key in ("currency", "entry_ceiling", "trial_range", "price_source"):
        if key in artifact.get("judgment", {}):
            resolved[key] = artifact["judgment"][key]
    return resolved


def build_execution_policy(decision: dict[str, Any]) -> dict[str, Any]:
    """Build the current-executability contract for supported A/H decisions."""
    primary = decision.get("primary_judgment") if isinstance(decision.get("primary_judgment"), dict) else {}
    contract = decision.get("decision_contract") if isinstance(decision.get("decision_contract"), dict) else {}
    contract_only = not primary and bool(contract)
    if primary:
        judgment = primary
    elif contract:
        contract_action = clean_markdown(str(contract.get("action") or ""))
        contract_kind = execution_action_kind(contract_action, str(contract.get("summary") or ""))
        if contract_kind not in EXECUTION_ACTIONABLE_KINDS | EXECUTION_NON_ACTIONABLE_KINDS:
            contract_kind = "watch"
        judgment = {
            "enabled": True,
            "label": contract_action or "待复核",
            "action_kind": contract_kind,
            "empty_position_action": contract.get("summary") or contract_action,
            "trigger_condition": None,
            "summary": contract.get("summary") or "",
            "confidence": contract.get("confidence"),
            "source_matches": True,
            "currency": "HKD" if decision.get("market") == "港股" else "CNY",
        }
    else:
        judgment = {}
    main_kind = str(judgment.get("action_kind") or "unknown")
    policy_input = decision
    if not decision.get("price_plan") and contract.get("investor_stances"):
        policy_input = {**decision, "price_plan": contract.get("investor_stances")}
    report_rules = report_price_execution_rules(policy_input)
    trigger_rules = trigger_price_execution_rules(judgment, decision.get("market"))
    human_reviewed = judgment.get("human_reviewed") is True
    conflict_note = clean_markdown(str(judgment.get("conflict_note") or ""))
    explicit_action_conflict = bool(
        judgment.get("report_field_conflict")
        and re.search(
            r"以正文为准|契约.{0,24}允许.{0,24}冲突|正文.{0,28}(?:不鼓励|要求等待).{0,28}契约",
            conflict_note,
        )
    )
    if explicit_action_conflict and report_rules:
        accepted_ceilings = [float(rule["ceiling"]) for rule in trigger_rules]
        artifact_ceiling = judgment.get("entry_ceiling")
        if isinstance(artifact_ceiling, (int, float)) and artifact_ceiling > 0:
            accepted_ceilings.append(float(artifact_ceiling))
        if accepted_ceilings:
            accepted_ceiling = max(accepted_ceilings)
            report_rules = [
                rule for rule in report_rules if float(rule["ceiling"]) <= accepted_ceiling + 1e-9
            ]
        else:
            # The reviewed正文 explicitly rejects the contract tier, and no
            # evidence-backed replacement threshold is available. Keeping the
            # contract row would recreate the exact conflict the models found.
            report_rules = []
    # A current-buy conclusion is anchored to the report's then-current price;
    # an "ideal add" trigger must not be misread as its maximum allowed price.
    if human_reviewed:
        combined: dict[tuple[Any, ...], dict[str, Any]] = {}
        for rule in report_rules + trigger_rules:
            key = (rule.get("ceiling"), rule.get("action_kind"))
            existing = combined.get(key)
            if existing is None or (
                rule.get("requires_validation") is True
                and existing.get("requires_validation") is not True
            ):
                combined[key] = rule
        price_rules = sorted(
            combined.values(),
            key=lambda item: (
                float(item["ceiling"]),
                0 if item.get("action_kind") == "trial" else 1,
            ),
        )
    elif main_kind in EXECUTION_ACTIONABLE_KINDS:
        price_rules = report_rules
    else:
        price_rules = report_rules or trigger_rules
    conditions = execution_condition_contract(judgment, price_rules)
    if contract_only:
        invalidation = clean_markdown(str(contract.get("invalidation_triggers") or ""))
        conditions["event_condition"] = None
        conditions["guard_condition"] = invalidation or None
        conditions["mode"] = "price_only" if price_rules else "event_only" if invalidation else "review"
    else:
        # A human-reviewed primary judgment can still coexist with a durable
        # contract carrying the report's explicit invalidation field.  Keep
        # that redline independent from the validation trigger and remove any
        # duplicated clauses from the mixed trigger sentence.
        invalidation = clean_markdown(str(contract.get("invalidation_triggers") or ""))
        if invalidation and invalidation not in {"未给出", "无", "待复核"}:
            conditions["event_condition"] = remove_condition_clauses(
                conditions.get("event_condition"), invalidation
            )
            existing_guard = conditions.get("guard_condition")
            guards = [item for item in (existing_guard, invalidation) if item]
            conditions["guard_condition"] = "；".join(dict.fromkeys(guards)) or None
            if not conditions["event_condition"] and price_rules:
                conditions["mode"] = "price_only"
    if conditions["mode"] in {"price_and_event", "compound"}:
        for rule in price_rules:
            rule["requires_validation"] = True
            rule["validation_condition"] = conditions["event_condition"] or conditions["source_trigger"]

    reference = decision.get("report_reference_price")
    current_action: dict[str, Any] | None = None
    if main_kind in EXECUTION_ACTIONABLE_KINDS:
        current_action = {
            "action_kind": main_kind,
            "action": judgment.get("empty_position_action") or judgment.get("summary"),
            "currency": judgment.get("currency") or "CNY",
            "reference_price": reference.get("price") if isinstance(reference, dict) else None,
            "reference_source": reference.get("source") if isinstance(reference, dict) else None,
            "requires_validation": False,
        }

    trusted = bool(
        judgment.get("enabled") is True
        and judgment.get("source_matches") is not False
        and main_kind != "unknown"
        and (
            judgment.get("human_reviewed") is True
            or judgment.get("model_consensus") is True
            or judgment.get("screening_consensus") is True
        )
    )
    if contract_only:
        trusted = (
            contract.get("confidence") in {"高", "中", "high", "medium"}
            and main_kind in EXECUTION_ACTIONABLE_KINDS | EXECUTION_NON_ACTIONABLE_KINDS
        )
    if not trusted:
        conditions["mode"] = "review"
        if decision.get("market") == "港股" and report_rules:
            # Explicit H-share price bands remain auditable, but without a
            # trusted judgment they require review and never become a direct
            # purchase permission.
            price_rules = [
                {
                    **rule,
                    "requires_validation": True,
                    "validation_condition": rule.get("validation_condition") or "等待人工复核主报告买入前提",
                    "source": rule.get("source") or "report_price_plan",
                }
                for rule in report_rules
            ]
        else:
            price_rules = []
        current_action = None
    return {
        "schema_version": 1,
        "main_action_kind": main_kind,
        "main_label": judgment.get("label") or "待人工复核",
        "condition_mode": conditions["mode"],
        "event_condition": conditions["event_condition"],
        "guard_condition": conditions["guard_condition"],
        "price_rules": price_rules,
        "current_action": current_action,
        "report_rule_count": len(report_rules),
        "reliability": (
            "high"
            if judgment.get("human_reviewed") is True or judgment.get("model_consensus") is True
            else "conservative"
            if judgment.get("screening_consensus") is True
            else "review"
        ),
        "normalization_rule": "保留报告原始层级；只统一动作许可、价格门槛、事件门槛及其关系，不强制换算投资者风格",
    }


def attach_execution_policies(decisions: list[dict[str, Any]]) -> None:
    """Attach executable-condition contracts to the supported A/H markets."""
    for decision in decisions:
        if decision.get("market") in REALTIME_MARKETS:
            decision["execution_policy"] = build_execution_policy(decision)



def preferred_buy_price(price_plan: list[dict[str, str]]) -> str | None:
    """Choose the explicit priority-buy band while retaining the full plan elsewhere."""
    ranked_keywords = (
        "优先买入",
        "稳健型分批买入",
        "稳健型",
        "小额分批买入",
        "分批买入",
        "跟踪型买入",
        "重点研究并分批建仓",
        "可分批买入",
        "分批建仓",
        "分批配置",
        "买入",
        "建仓",
        "配置",
        "积累",
    )
    for keyword in ranked_keywords:
        for item in price_plan:
            blob = f"{item.get('profile', '')} {item.get('action', '')}"
            if keyword in blob and not re.search(r"减仓|卖出|不追高|不建议追高|暂停加仓", blob):
                return item.get("price_range")
    for item in price_plan:
        blob = f"{item.get('profile', '')} {item.get('action', '')}"
        if re.search(r"买入|建仓|配置|积累", blob) and not re.search(r"减仓|卖出|不追", blob):
            return item.get("price_range")
    return None


def entity_from_path(relative_path: Path) -> tuple[str, str, str | None, str]:
    """Infer a subject, its kind, market hint, and entity directory from a path."""
    parts = relative_path.parts
    if not parts:
        return "未识别", "topic", None, ""
    # Recall pools contain company folders, but the pool root itself is not a stock.
    if parts[0] in {"港股召回池", "美股召回池", "科创板召回池", "召回池"}:
        if len(parts) >= 3:
            company = parts[1].replace("-被排除", "")
            market = "港股" if parts[0].startswith("港股") else "美股" if parts[0].startswith("美股") else None
            return company, "company", market, "/".join(parts[:2])
        return parts[0], "topic", None, parts[0]
    if parts[0] in TOPIC_DIRECTORIES:
        return parts[0], "topic", None, parts[0]
    return parts[0], "company", None, parts[0]


def is_company_equity(record: dict[str, Any]) -> bool:
    """Keep only individual-stock conclusions for the public decision board."""
    if record.get("entity_kind") != "company":
        return False
    company = str(record.get("company") or "")
    report_path = str(record.get("report_path") or "")
    if company in TOPIC_DIRECTORIES:
        return False

    non_equity_names = {
        "段永平",
        "李录",
        "瑞·达利欧",
        "银行股",
        "Temu",
        "NASDAQ-100",
        "Token中转站",
        "巴菲特镜子测试",
        "当前市场投资方向",
        "换仓决策",
        "读书与播客",
        "公众号",
        "主题文章",
        "宇视科技",
        "小红书",
        "散户乙",
        "智元机器人",
    }
    if company in non_equity_names:
        return False
    if any(marker in company for marker in INDUSTRY_NAME_MARKERS):
        return False
    if re.search(
        r"(房产研究|深度研究|宏观|组合|播客|公众号|召回池$|行业|产业|赛道|对比|筛选|指数|访谈|合集)",
        company,
    ):
        return False
    if re.search(r"(研究|分析|报告|系列|专题|地图|bottleneck)", company, re.I):
        # Team / deepseek folders are normalized before this check; leftovers stay out.
        return False
    if any(marker in report_path for marker in INDUSTRY_PATH_MARKERS) and not record.get("ticker"):
        return False

    # Listed names with a parsed ticker are always equities.
    if record.get("ticker"):
        return True

    # Private / overseas names without a ticker still count as individual companies
    # when the folder name looks like a firm rather than a theme note.
    return bool(re.search(r"[\u4e00-\u9fffA-Za-z]", company))


def is_post_buy_tracking_report(record: dict[str, Any]) -> bool:
    """Return whether a report belongs exclusively to the post-buy workflow.

    Thesis, drift, and news-pulse reports are valuable library artifacts, but
    they must never supersede a pre-buy fundamental conclusion or expand the
    decision board. Their results reach the board through the explicit post-buy
    layer and the structured drift state.
    """
    filename = Path(str(record.get("report_path") or "")).name
    return bool(
        re.search(
            r"(?:^|[-_])(thesis(?:[-_]?tracker)?|drift|news(?:[-_]?pulse)?)(?:[-_.]|$)",
            filename,
            re.I,
        )
    )


def is_role_subreport_path(relative_path: str | None) -> bool:
    """Return whether a path is a role/topic sub-report rather than a main report."""
    path = str(relative_path or "")
    return bool(
        re.search(
            r"(?:^|/)(?:0[1-9]-|开篇|终章|商业模式分析|财务估值分析|行业竞争分析|"
            r"风险管理层评估|巴菲特视角|芒格视角|李录视角|段永平视角)",
            path,
        )
    )


def candidate_group_records(records: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Group dashboard-eligible report candidates by ``market:ticker``."""
    groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        ticker = str(record.get("ticker") or "").upper()
        market = str(record.get("market") or "")
        if (
            is_company_equity(record)
            and not is_post_buy_tracking_report(record)
            and ticker
            and market in {"A股", "港股", "美股"}
        ):
            groups[f"{market}:{ticker}"].append(record)
    return dict(groups)


def candidate_record(
    report_path: Path,
    repo_root: Path,
    registry: list[dict[str, Any]],
    overrides: dict[str, Any],
) -> dict[str, Any] | None:
    """Parse one Markdown report into a dashboard candidate, without modifying it."""
    relative = report_path.relative_to(repo_root / "reports")
    if any(part in SKIPPED_PATH_PARTS for part in relative.parts):
        return None
    # Index / scaffolding files are not research conclusions.
    if report_path.name.lower() in {"readme.md", "moc.md"}:
        return None
    text = report_path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    if parse_frontmatter(lines).get("type") == "technical-analysis":
        return None
    # Standalone Checklist reports are an auxiliary pre-buy layer even when an
    # older file lacks a typed contract. They must never become the main report.
    if re.search(r"checklist", report_path.stem, re.IGNORECASE):
        return None
    decision_contract = extract_decision_contract(lines)
    # A Checklist is a screening gate, not a replacement for a full investment
    # recommendation. Its typed contract prevents it from superseding the main report.
    if decision_contract and decision_contract["report_type"] == "company-checklist":
        return None
    valuation_section = extract_valuation_section(lines)
    section = decision_section(lines)
    if not section:
        # Some full research reports put prices under valuation / action headings
        # without a classic "最终建议" title. Still admit them when prices exist.
        has_prices = bool(
            extract_price_plan(lines)
            or extract_scenario_valuation(lines)
            or valuation_section
        )
        if not has_prices:
            return None
        section = lines[-160:] if len(lines) > 160 else lines

    entity, entity_kind, market_hint, entity_directory = entity_from_path(relative)
    entity = normalize_company_name(decision_contract["company"] if decision_contract else entity)
    ticker = (decision_contract or {}).get("ticker") or extract_subject_ticker(lines, entity, registry)
    registry_entry = registry_company(registry, entity, ticker)
    if registry_entry:
        entity = str(registry_entry["canonical_name"])
    else:
        entity = normalize_company_name(entity)
    report_relative = report_path.relative_to(repo_root).as_posix()
    report_override = overrides.get("reports", {}).get(report_relative, {})
    if not isinstance(report_override, dict):
        raise ValueError(f"Report override must be an object: {report_relative}")
    registry_tickers = registry_entry.get("tickers") if isinstance(registry_entry, dict) else []
    registry_ticker = str(registry_tickers[0]) if isinstance(registry_tickers, list) and registry_tickers else None
    effective_ticker = report_override.get(
        "ticker", (decision_contract or {}).get("ticker") or ticker or registry_ticker
    )
    effective_market = report_override.get(
        "market", (decision_contract or {}).get("market") or market_for_ticker(effective_ticker, market_hint)
    )

    # Prefer prices from the valuation section itself; fall back to the full report.
    valuation_lines = (
        valuation_section["markdown"].splitlines()
        if valuation_section
        else lines
    )
    contract_stances = (decision_contract or {}).get("investor_stances") or []
    price_plan = report_override.get(
        "price_plan",
        contract_stances
        or extract_price_plan(valuation_lines, market=effective_market)
        or extract_price_plan(lines, market=effective_market),
    )
    scenarios = report_override.get(
        "scenario_valuation",
        extract_scenario_valuation(valuation_lines) or extract_scenario_valuation(lines),
    )
    if not isinstance(price_plan, list) or not isinstance(scenarios, list):
        raise ValueError(f"Price plan and scenario overrides must be lists: {report_relative}")
    fallback_buy_price = extract_buy_price(
        valuation_lines, market=effective_market
    ) or extract_buy_price(section, market=effective_market)
    buy_price = report_override.get(
        "buy_price",
        preferred_buy_price(usable_price_plan_rows(price_plan, effective_market)) or fallback_buy_price,
    )
    investor_stances = report_override.get(
        "investor_stances",
        contract_stances
        or extract_investor_stances(
            lines,
            valuation_lines=valuation_lines,
            price_plan=price_plan if isinstance(price_plan, list) else [],
            market=effective_market,
        ),
    )
    if not isinstance(investor_stances, list):
        raise ValueError(f"investor_stances override must be a list: {report_relative}")
    stance_action = classify_action_from_stances(investor_stances)
    coarse_action = report_override.get(
        "action", (decision_contract or {}).get("action") or stance_action or classify_action(section)
    )

    record: dict[str, Any] = {
        "company": report_override.get("company", entity),
        "entity_kind": report_override.get("entity_kind", entity_kind),
        "entity_directory": entity_directory,
        "ticker": effective_ticker,
        "market": effective_market,
        "data_cutoff": report_override["data_cutoff"]
        if "data_cutoff" in report_override
        else resolve_data_cutoff(lines, decision_contract),
        "report_reference_price": report_override.get(
            "report_reference_price", extract_report_reference_price(lines, effective_market)
        ),
        "report_completed_at": report_override.get(
            "report_completed_at",
            (decision_contract or {}).get("report_completed_at") or extract_report_completed_date(lines),
        ),
        "action": coarse_action,
        "investor_stances": investor_stances,
        "conclusion_summary": report_override.get(
            "recommendation",
            (decision_contract or {}).get("summary")
            or investor_stances_summary(investor_stances)
            or extract_summary(section),
        ),
        "buy_price": buy_price,
        "price_plan": price_plan,
        "scenario_valuation": scenarios,
        "valuation_section": report_override.get("valuation_section", valuation_section),
        "recommendation": report_override.get("recommendation", extract_summary(section)),
        "title": extract_title(lines, report_path.stem),
        "report_path": report_relative,
        "report_link": report_path.relative_to(repo_root / "reports").as_posix(),
    }
    if decision_contract:
        record["decision_source"] = "看板决策契约"
        record["decision_contract"] = decision_contract
    record["price_status"] = price_status_for(record)
    record["data_status"] = "已标注" if record["data_cutoff"] else "待复核：未标注数据截止日"
    return record


def record_rank(record: dict[str, Any]) -> tuple[int, str, str, int, int, int, str]:
    """Rank candidates by cutoff, completion date, report kind, then content.

    ``record_rank`` is not the production source of truth for current main
    reports. Canonical ownership lives in
    ``data/investment-dashboard/current_reports.json``; this ranking only orders
    the historical archive, legacy fallback during migration, and migration
    recommendations. No filesystem timestamp or filename date participates in
    this ranking. A completion date is considered only when reports share the
    same explicit data cutoff. Report kind outranks content and action
    completeness so that a full research report always supersedes a role
    sub-report or tracking note when both describe the same data date.
    """
    action_rank = {"买入": 5, "分批买入": 4, "持有": 3, "观察": 2, "减仓/卖出": 1}.get(
        record["action"], 0
    )
    content_rank = 0
    if record.get("decision_contract"):
        content_rank += 2
    if record.get("price_plan"):
        content_rank += 2
    if record.get("scenario_valuation"):
        content_rank += 1
    if record.get("buy_price"):
        content_rank += 1
    if record.get("valuation_section"):
        content_rank += 2
    if record.get("investor_stances"):
        content_rank += min(len(record.get("investor_stances") or []), 3)
    # Prefer full research over role sub-reports, checklist/news notes, and
    # tracking artifacts when date evidence is equal.
    kind_rank = 0
    path = str(record.get("report_path") or "")
    name = Path(path).name
    if re.search(r"investment-team|投研团队|研究报告|最终报告", name, re.I):
        kind_rank += 4
    elif re.search(r"research", path, re.I):
        kind_rank += 2
    if re.search(r"0[1-4]-|财务估值分析|巴菲特视角|芒格视角|李录视角|段永平视角", path):
        kind_rank -= 4
    if re.search(r"checklist|thesis|news|MOC", path, re.I):
        kind_rank -= 2
    return (
        1 if record["data_cutoff"] else 0,
        record["data_cutoff"] or "0000-00-00",
        record.get("report_completed_at") or "0000-00-00",
        kind_rank,
        content_rank,
        action_rank,
        record["report_path"],
    )


def report_snapshot(record: dict[str, Any]) -> dict[str, Any]:
    """Project one report into a compact historical report-conclusion record."""
    snapshot = {
        "data_cutoff": record.get("data_cutoff"),
        "action": record.get("action"),
        "investor_stances": record.get("investor_stances") or [],
        "conclusion_summary": record.get("conclusion_summary"),
        "buy_price": record.get("buy_price"),
        "price_plan": record.get("price_plan") or [],
        "scenario_valuation": record.get("scenario_valuation") or [],
        "valuation_section": record.get("valuation_section"),
        "price_status": price_status_for(record),
        "title": record.get("title"),
        "report_path": record.get("report_path"),
        "report_link": record.get("report_link"),
    }
    if record.get("decision_contract"):
        snapshot["decision_source"] = record.get("decision_source")
        snapshot["decision_contract"] = record["decision_contract"]
    return snapshot


def usable_price_plan_rows(
    price_plan: list[dict[str, Any]] | None,
    market: str | None,
) -> list[dict[str, str]]:
    """Keep only price/action rows safe to present as an actual price reference.

    This is intentionally stricter than merely checking whether a legacy table
    contained a number.  It rejects valuation multiples and rows denominated for
    another listing, but accepts an unambiguous band whose currency is implied by
    the report's selected market.
    """
    usable: list[dict[str, str]] = []
    for row in price_plan or []:
        if not isinstance(row, dict):
            continue
        price_range = clean_markdown(str(row.get("price_range") or ""))
        action = clean_markdown(str(row.get("action") or row.get("profile") or ""))
        if (
            not price_range
            or is_contract_null(price_range)
            or not action
            or is_contract_null(action)
            or not looks_like_price_band(price_range)
            or _price_plan_anchor(price_range) is None
            or not _price_plan_matches_market(row, market)
        ):
            continue
        normalized = {
            "profile": clean_markdown(str(row.get("profile") or "")),
            "price_range": price_range,
            "action": action,
        }
        rationale = clean_markdown(str(row.get("rationale") or ""))
        if rationale:
            normalized["rationale"] = rationale
        usable.append(normalized)
    return usable


def price_status_for(
    record: dict[str, Any],
    historical_reference: dict[str, Any] | None = None,
) -> str:
    """Describe the price source without treating a historical band as current."""
    if usable_price_plan_rows(record.get("price_plan"), record.get("market")):
        return "已提取价格计划"
    if historical_reference:
        return "历史价格参照"
    if record.get("scenario_valuation"):
        return "已提取三情景"
    if record.get("buy_price"):
        return "已提取"
    return "价格未给出"


def historical_price_reference(
    selected: dict[str, Any],
    ordered: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Return one transparent, market-compatible historical price reference.

    The selected report remains the sole source of current fundamental action.
    A historical price table is only attached when the selected report has no
    usable price rows, and the UI must label it as historical rather than feed it
    into live-price matching or buy/sell filters.
    """
    market = selected.get("market")
    if usable_price_plan_rows(selected.get("price_plan"), market):
        return None
    selected_path = selected.get("report_path")
    seen_paths: set[str] = set()
    for candidate in ordered:
        path = str(candidate.get("report_path") or "")
        if not path or path == selected_path or path in seen_paths:
            continue
        seen_paths.add(path)
        data_cutoff = candidate.get("data_cutoff")
        if not data_cutoff:
            # An undated price reference cannot be evaluated for freshness.
            continue
        rows = usable_price_plan_rows(candidate.get("price_plan"), market)
        if not rows:
            continue
        return {
            "source_report_path": path,
            "source_report_link": candidate.get("report_link"),
            "source_title": candidate.get("title"),
            "source_data_cutoff": data_cutoff,
            "price_plan": rows,
            "usage": "display_only",
        }
    return None


def normalize_primary_judgment(value: Any, company: str) -> dict[str, Any] | None:
    """Validate an opt-in, reviewed main-report judgment used by the UI preview."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError(f"primary_judgment override must be an object: {company}")
    if value.get("enabled") is not True:
        return None

    required_text = (
        "label",
        "action_kind",
        "empty_position_action",
        "trigger_condition",
        "summary",
        "source_basis",
        "currency",
    )
    normalized = {key: clean_markdown(str(value.get(key) or "")) for key in required_text}
    if any(not normalized[key] for key in required_text):
        raise ValueError(f"primary_judgment override is incomplete: {company}")
    if normalized["action_kind"] not in {"buy", "trial", "hold", "watch", "no", "unknown"}:
        raise ValueError(f"primary_judgment action_kind is invalid: {company}")
    if normalized["currency"] not in {"CNY", "HKD", "USD", "KRW"}:
        raise ValueError(f"primary_judgment currency is invalid: {company}")

    entry_ceiling = value.get("entry_ceiling")
    trial_range = value.get("trial_range")
    if not isinstance(entry_ceiling, (int, float)) or entry_ceiling <= 0:
        raise ValueError(f"primary_judgment entry_ceiling is invalid: {company}")
    if not isinstance(trial_range, dict):
        raise ValueError(f"primary_judgment trial_range must be an object: {company}")
    trial_min = trial_range.get("min")
    trial_max = trial_range.get("max")
    if (
        not isinstance(trial_min, (int, float))
        or not isinstance(trial_max, (int, float))
        or trial_min <= 0
        or trial_max < trial_min
        or trial_max > entry_ceiling
    ):
        raise ValueError(f"primary_judgment trial_range is invalid: {company}")

    normalized.update(
        {
            "enabled": True,
            "report_field_conflict": value.get("report_field_conflict") is True,
            "conflict_note": clean_markdown(str(value.get("conflict_note") or "")),
            "entry_ceiling": float(entry_ceiling),
            "trial_range": {"min": float(trial_min), "max": float(trial_max)},
        }
    )
    return normalized


def select_decisions(
    records: list[dict[str, Any]],
    overrides: dict[str, Any],
    *,
    priority_report_paths: set[str] | None = None,
    canonical_reports: dict[str, str] | None = None,
    legacy_tickers: set[str] | None = None,
    exclude_unregistered: bool = False,
) -> list[dict[str, Any]]:
    """Select one conclusion per tradable market+ticker and merge alias histories.

    ``canonical_reports`` is the production source of truth (ticker -> report
    path). When a ticker is registered there, that exact report is the current
    main report and ``record_rank`` no longer has current-report authority.
    ``record_rank`` still orders the historical archive, legacy fallback, and
    migration recommendations. ``priority_report_paths`` carries source-hashed
    human-reviewed main reports for companies that have not migrated yet. At the
    same data cutoff a reviewed report is not displaced by an unreviewed
    candidate; a strictly newer data cutoff still wins so corrected data always
    reaches the board. Unregistered companies are excluded when
    ``exclude_unregistered`` is set so catalog-only reports cannot expand the
    production universe.
    """
    priority = {str(path) for path in (priority_report_paths or set()) if path}
    canonical = {
        str(ticker).upper(): str(path)
        for ticker, path in (canonical_reports or {}).items()
        if ticker and path
    }
    legacy = {str(ticker).upper() for ticker in (legacy_tickers or set()) if ticker}

    def selection_rank(record: dict[str, Any]) -> tuple[Any, ...]:
        has_cutoff, cutoff, completed, kind_rank, content_rank, action_rank, path = record_rank(record)
        reviewed = 1 if str(record.get("report_path") or "") in priority else 0
        return (has_cutoff, cutoff, reviewed, completed, kind_rank, content_rank, action_rank, path)

    groups = candidate_group_records(records)

    selections: list[dict[str, Any]] = []
    for key, candidates in groups.items():
        ticker = key.split(":", 1)[1]
        if canonical and ticker not in canonical and ticker not in legacy and exclude_unregistered:
            continue
        ordered = sorted(candidates, key=selection_rank, reverse=True)
        if ticker in canonical:
            by_path = {str(item.get("report_path") or ""): item for item in candidates}
            registered = by_path.get(canonical[ticker])
            if registered is None:
                raise ValueError(
                    f"canonical current report is not a candidate for {key}: {canonical[ticker]}"
                )
            selected = registered.copy()
            selected["current_report_source"] = "canonical"
        else:
            selected = ordered[0].copy()
            selected["current_report_source"] = "legacy_ranked"
        company = str(selected["company"])
        company_override = overrides.get("companies", {}).get(company, {})
        if not isinstance(company_override, dict):
            raise ValueError(f"Company override must be an object: {company}")
        selected.update(company_override)
        primary_judgment = normalize_primary_judgment(
            company_override.get("primary_judgment"), company
        )
        if primary_judgment:
            selected["primary_judgment"] = primary_judgment
        else:
            selected.pop("primary_judgment", None)
        # Prefer original valuation tables (第七步：估值与安全边际) for display.
        preferred_section = prefer_valuation_section(selected, ordered)
        if preferred_section:
            selected["valuation_section"] = preferred_section
        historical_reference = historical_price_reference(selected, ordered)
        if historical_reference:
            selected["historical_price_reference"] = historical_reference
        selected["price_status"] = price_status_for(selected, historical_reference)
        selected["data_status"] = "已标注" if selected.get("data_cutoff") else "待复核：未标注数据截止日"
        selected["selection_basis"] = "报告数据截止日"
        # Full history remains newest-first. Historical prices never become this
        # report's price plan; a separately labelled display-only reference may
        # be attached above when the selected report itself has no usable price.
        selected["report_history"] = [report_snapshot(item) for item in ordered]
        selected["report_history_count"] = len(selected["report_history"])
        selections.append(selected)

    market_order = {"A股": 0, "港股": 1, "美股": 2, "未识别": 3}
    return sorted(selections, key=lambda item: (market_order.get(item["market"], 9), item["company"]))


def markdown_cell(value: str | None) -> str:
    """Escape a value for a compact Markdown table cell."""
    return (value or "-").replace("|", "\\|").replace("\n", " ")


def price_plan_summary(price_plan: list[dict[str, str]]) -> str | None:
    """Compress a structured price plan into a readable table cell."""
    if not price_plan:
        return None
    parts = []
    for item in price_plan:
        profile = item.get("profile") or "区间"
        price_range = item.get("price_range") or "-"
        action = item.get("action") or ""
        if action and action not in {profile, "见报告"}:
            parts.append(f"{profile} {price_range}（{action}）")
        else:
            parts.append(f"{profile} {price_range}")
    return "；".join(parts)


def scenario_summary(scenarios: list[dict[str, str]]) -> str | None:
    """Compress scenario target prices in downside-to-upside order."""
    if not scenarios:
        return None
    order = {"悲观": 0, "中性": 1, "乐观": 2}
    return "；".join(
        f"{item.get('scenario', '情景')} {item.get('target_price', '-')}"
        for item in sorted(scenarios, key=lambda item: order.get(item.get("scenario", ""), 9))
    )


def write_decision_table(path: Path, decisions: list[dict[str, Any]], generated_at: str) -> None:
    """Write the Obsidian-facing total table from generated decision records."""
    lines = [
        "---",
        'title: "投资决策总表"',
        "type: generated-index",
        f"generated_at: {generated_at}",
        "selection_rule: report-data-cutoff-only",
        "scope: individual-stocks-only",
        "---",
        "",
        "# 投资决策总表",
        "",
        "> 仅收录个股研究结论，不收录行业/主题/筛选类报告。",
        "> 当前结论只按报告明确的“数据截止日”排序，不按文件修改时间排序。",
        "> 当前结论优先读取报告末尾已校验的「看板决策契约」；旧报告则兼容解析第八步「最终决策与行动清单」等原文。粗粒度标签仅作筛选辅助。",
        "> 技术面仅用于辅助观察，不参与分层结论、综合操作筛选或买入建议。下方另附每家公司的历史研报结论。",
        "> 买入后论文追踪和异动报告仅进入持仓跟踪层，不替换基本面结论、分层价格或技术面快照。",
        "> 仅供学习与研究，不构成投资建议。",
        "",
        "| 公司 | 市场 / 代码 | 数据截止日 | 分层结论（激进/稳健/保守） | 粗粒度 | 技术面 | Checklist | 历史研报数 | 报告 |",
        "|---|---|---|---|---|---|---|---:|---|",
    ]
    for item in decisions:
        market_ticker = " / ".join(part for part in (item["market"], item.get("ticker")) if part)
        link = item["report_link"].rsplit(".", 1)[0]
        technical = item.get("technical_analysis") or {}
        technical_status = technical.get("status") if isinstance(technical, dict) else "missing"
        if technical_status == "ready":
            technical_label = f"{technical.get('state', '待复核')}（技术日 {technical.get('data_cutoff', '待复核')}）"
        elif technical_status == "review":
            technical_label = "待复核技术报告"
        else:
            technical_label = "未生成技术面报告"
        checklist = item.get("checklist") or {}
        if checklist.get("status") == "missing":
            checklist_label = "未生成"
        else:
            checklist_label = checklist.get("status", "待复核")
            passed = checklist.get("passed_count")
            total = checklist.get("total_gates")
            if passed is not None and total:
                checklist_label += f"（{passed}/{total}）"
            elif passed is not None:
                checklist_label += f"（{passed} 项通过）"
        layered = item.get("conclusion_summary") or investor_stances_summary(item.get("investor_stances") or []) or item.get("action")
        lines.append(
            "| {company} | {market_ticker} | {cutoff} | {layered} | {action} | {technical} | {checklist} | {history} | [[{link}|{title}]] |".format(
                company=markdown_cell(str(item["company"])),
                market_ticker=markdown_cell(market_ticker),
                cutoff=markdown_cell(item.get("data_cutoff") or "待复核"),
                layered=markdown_cell(layered),
                action=markdown_cell(item["action"]),
                technical=markdown_cell(technical_label),
                checklist=markdown_cell(checklist_label),
                history=item.get("report_history_count", len(item.get("report_history", []))),
                link=link,
                title=markdown_cell(item["title"]),
            )
        )
    review = [item for item in decisions if not item.get("data_cutoff")]
    lines.extend(["", "## 待复核", ""])
    if review:
        lines.append("以下结论缺少明确数据截止日，未被视作可比较的当前结论：")
        lines.extend(f"- [[{item['report_link'].rsplit('.', 1)[0]}|{item['company']}]]" for item in review)
    else:
        lines.append("当前入表结论均提取到了明确的数据截止日。")

    lines.extend(["", "## 技术面快照附录", ""])
    lines.append("> 技术面只辅助观察建仓节奏，不参与综合操作归类、筛选或买入建议。技术日与研报截止日相互独立。")
    for item in decisions:
        lines.extend(["", f"### {item['company']}", ""])
        technical = item.get("technical_analysis") or {}
        if technical.get("status") == "missing":
            lines.append("未生成技术面报告。")
            continue
        if technical.get("status") == "review":
            lines.append("技术报告待复核，暂不展示推断指标。")
            continue
        source_link = str(technical.get("report_path") or "").removeprefix("reports/").rsplit(".", 1)[0]
        lines.extend(
            [
                f"技术状态：**{technical.get('state', '待复核')}**；技术日：{technical.get('data_cutoff', '待复核')}；观察区：{technical.get('observation_zone', '待复核')}",
                f"来源：[[{source_link}|技术面辅助报告]]" if source_link else "来源：日线结构化快照（不生成重复报告）",
                "",
                "| 短期 | 中期 | 长期 | 量能 |",
                "|---|---|---|---|",
                "| " + " | ".join(
                    markdown_cell(next((light.get('light', '待复核') for light in technical.get('lights', []) if light.get('dimension') == dimension), '待复核'))
                    for dimension in ("短期（20日）", "中期（60日）", "长期（200日）", "量能确认")
                ) + " |",
            ]
        )

    lines.extend(["", "## 买入前 Checklist 附录", ""])
    lines.append("> Checklist 是买入前筛选闸门，不覆盖基本面主报告的结论、价格计划或综合操作归类。")
    for item in decisions:
        checklist = item.get("checklist") or {}
        lines.extend(["", f"### {item['company']}", ""])
        if checklist.get("status") == "missing":
            lines.append("未生成 Checklist 报告。")
            continue
        passed = checklist.get("passed_count")
        total = checklist.get("total_gates")
        if passed is not None and total:
            passed_text = f"{passed}/{total}"
        elif passed is not None:
            passed_text = f"{passed} 项通过"
        else:
            passed_text = "待复核"
        lines.append(
            f"结论：**{checklist.get('status', '待复核')}**（{passed_text}）；"
            f"硬性否决：{checklist.get('hard_veto_label', '待复核')}；"
            f"镜子测试：{checklist.get('mirror_test', '待复核')}；"
            f"数据截止：{checklist.get('data_cutoff') or '待复核'}；"
            f"下次复核：{checklist.get('next_review_date') or '未安排'}。"
        )
        lines.extend(["", "| 关卡 | 评分 | 结果 | 核心理由 |", "|---|---|---|---|"])
        for gate in checklist.get("gates") or []:
            lines.append(
                "| {name} | {score} | {result} | {reason} |".format(
                    name=markdown_cell(gate.get("name")),
                    score=markdown_cell(gate.get("score")),
                    result=markdown_cell(gate.get("result")),
                    reason=markdown_cell(gate.get("reason")),
                )
            )
        if checklist.get("report_path"):
            link = str(checklist["report_path"]).rsplit(".", 1)[0].removeprefix("reports/")
            lines.append(f"\n来源：[[{link}|打开 Checklist 报告]]")

    lines.extend(["", "## 历史研报结论", ""])
    lines.append("> 每家公司按数据截止日从新到旧列出历次基本面研报结论。价格细节见各期报告原文；旧报告价格不会自动延续到新报告。")
    for item in decisions:
        history = item.get("report_history") or []
        if not history:
            continue
        lines.extend(
            [
                "",
                f"### {item['company']}",
                "",
                "| 数据截止日 | 结论 | 报告 |",
                "|---|---|---|",
            ]
        )
        for snap in history:
            link = str(snap.get("report_link") or "").rsplit(".", 1)[0]
            lines.append(
                "| {cutoff} | {action} | [[{link}|{title}]] |".format(
                    cutoff=markdown_cell(snap.get("data_cutoff") or "待复核"),
                    action=markdown_cell(snap.get("action")),
                    link=link,
                    title=markdown_cell(snap.get("title") or "报告"),
                )
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join(line.rstrip() for line in "\n".join(lines).splitlines()) + "\n"
    write_text_atomic(path, content)


def write_library_moc(path: Path, reports_directory: Path, decisions: list[dict[str, Any]], generated_at: str) -> None:
    """Write a concise generated MOC for the report library."""
    selected_directories = {item["entity_directory"].split("/")[0] for item in decisions}
    all_directories = sorted(
        directory.name
        for directory in reports_directory.iterdir()
        if directory.is_dir() and not directory.name.startswith("_") and directory.name != "00-index"
    )
    company_directories = [name for name in all_directories if name in selected_directories]
    topic_directories = [name for name in all_directories if name not in selected_directories]
    lines = [
        "---",
        'title: "报告库 MOC"',
        "type: generated-index",
        f"generated_at: {generated_at}",
        "---",
        "",
        "# 报告库 MOC",
        "",
        "- [[投资决策总表]]",
        "",
        "## 有当前结论的公司",
        "",
    ]
    lines.extend(f"- [{name}](../{name}/)" for name in company_directories)
    lines.extend(["", "## 主题、比较与候选池", ""])
    lines.extend(f"- [{name}](../{name}/)" for name in topic_directories)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(path, "\n".join(lines) + "\n")


def write_text_atomic(path: Path, content: str) -> None:
    """Write UTF-8 text through a same-directory temporary file and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write stable UTF-8 JSON for the website and review workflow."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    encoded = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    with temporary.open("w", encoding="utf-8") as handle:
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def dashboard_detail_id(decision: dict[str, Any]) -> str:
    """Return a stable, collision-resistant filename key for one decision."""
    identity = f"{decision.get('ticker') or ''}::{decision.get('company') or ''}"
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]


def split_dashboard_files(board: dict[str, Any], site_directory: Path, data_directory: Path) -> dict[str, Any]:
    """Write a light list payload and one lazy-loaded detail payload per stock.

    The legacy full board remains available for compatibility. The summary
    removes only the fields that are expensive on the first paint; all
    decision/filter/action fields remain in the list payload.
    """
    detail_fields = {"report_history", "valuation_section", "scenario_valuation"}
    summary_decisions: list[dict[str, Any]] = []
    site_detail_directory = site_directory / "data" / "decision_details"
    data_detail_directory = data_directory / "decision_details"
    generation_id = str(board.get("generation_id") or "")
    expected_filenames: set[str] = set()
    for decision in board.get("decisions") or []:
        if not isinstance(decision, dict):
            continue
        detail_id = dashboard_detail_id(decision)
        detail = dict(decision)
        detail["generation_id"] = generation_id
        detail["detail_id"] = detail_id
        detail["detail_path"] = f"./data/decision_details/{detail_id}.json"
        expected_filenames.add(f"{detail_id}.json")
        write_json(site_detail_directory / f"{detail_id}.json", detail)
        write_json(data_detail_directory / f"{detail_id}.json", detail)

        summary = {key: value for key, value in decision.items() if key not in detail_fields}
        valuation = decision.get("valuation_section")
        if isinstance(valuation, dict) and valuation.get("heading"):
            summary["valuation_heading"] = valuation["heading"]
        history = [
            entry
            for entry in decision.get("report_history") or []
            if isinstance(entry, dict)
            and entry.get("action")
            and entry.get("action") != "未提取"
        ]
        if history:
            recent = next(
                (entry for entry in history if "最终报告" in str(entry.get("report_path") or "")),
                history[0],
            )
            summary["recent_history_fallback"] = {
                key: recent.get(key)
                for key in ("action", "recommendation", "conclusion_summary", "data_cutoff", "report_path")
                if recent.get(key) is not None
            }
        summary["detail_id"] = detail_id
        summary["detail_path"] = detail["detail_path"]
        summary_decisions.append(summary)

    summary_board = {
        key: value
        for key, value in board.items()
        if key != "decisions"
    }
    summary_board["schema_version"] = 7
    summary_board["source_schema_version"] = board.get("schema_version")
    summary_board["generation_id"] = generation_id
    summary_board["detail_directory"] = "decision_details/"
    summary_board["decisions"] = summary_decisions
    write_json(data_directory / "decision_board_summary.json", summary_board)
    write_json(site_directory / "data" / "decision_board_summary.json", summary_board)
    for directory in (site_detail_directory, data_detail_directory):
        for orphan in directory.glob("*.json"):
            if orphan.name not in expected_filenames:
                orphan.unlink()
    return summary_board


def split_existing_dashboard(repo_root: Path = ROOT) -> dict[str, Any]:
    """Create split dashboard files from an existing generated full board."""
    site_directory = repo_root / "site"
    data_directory = repo_root / "data" / "investment-dashboard"
    board_path = site_directory / "data" / "decision_board.json"
    board = load_json(board_path, {})
    if not isinstance(board.get("decisions"), list):
        raise ValueError(f"Invalid decision board: {board_path}")
    return split_dashboard_files(board, site_directory, data_directory)


def quarantine_stale_rule_identities(
    decisions: list[dict[str, Any]],
    payload: dict[str, Any],
    quarantined: set[str],
) -> dict[str, Any]:
    """Project rules without a known-wrong legacy security identity.

    The Git-authoritative rule file is not rewritten. A corrected canonical
    ticker receives an explicit zero-rule projection until its rules are
    separately reviewed and migrated; stale rules are never silently rebound.
    """
    if not quarantined:
        return payload
    result = json.loads(json.dumps(payload, ensure_ascii=False))
    companies = [
        item
        for item in result.get("companies", [])
        if isinstance(item, dict)
        and str(item.get("ticker") or "").upper() not in quarantined
    ]
    existing = {str(item.get("ticker") or "").upper() for item in companies}
    for decision in decisions:
        ticker = str(decision.get("ticker") or "").upper()
        if not ticker or ticker in existing:
            continue
        companies.append(
            {
                "company_id": ticker,
                "company": decision.get("company"),
                "ticker": ticker,
                "market": decision.get("market"),
                "realtime_scope": decision.get("realtime_scope", "unsupported"),
                "canonical_report": decision.get("report_path"),
                "rules": [],
                "zero_rule_reason": "identity_migration_requires_rule_review",
            }
        )
        existing.add(ticker)
    companies.sort(key=lambda item: str(item.get("ticker") or ""))
    result["companies"] = companies
    result["rule_count"] = sum(len(item.get("rules") or []) for item in companies)
    result["identity_quarantine"] = sorted(quarantined)
    return result


def refresh_daily_price_triggers(
    repo_root: Path,
    company_state: dict[str, Any],
    *,
    generated_at: str,
    compile_rules: bool,
) -> dict[str, Any]:
    """Build and attach the production read-only daily price-trigger layer.

    Full dashboard builds compile static rules from reviewed Semantic Contracts.
    Quote-only ``--state-only`` refreshes consume the saved rules and run only
    deterministic price matching.  Neither path loads persistent facts, review
    approvals, or the Full Candidate evaluator, and this projection never
    changes Action Guidance or claims investment eligibility.
    """
    contract_directory = repo_root / price_trigger_layer.CONTRACT_DIRECTORY
    contract_paths = sorted(contract_directory.glob("*.json"))
    if not contract_paths:
        # Minimal legacy-mode test repositories do not contain Semantic
        # Contracts.  Production validation separately requires the canonical
        # repository and exercises the full 93-company population.
        return {"company_count": 0, "state_counts": {}, "skipped": True}

    data_directory = repo_root / "data" / "investment-dashboard"
    site_data_directory = repo_root / "site" / "data"
    rules_path = data_directory / "price_trigger_rules.json"
    if compile_rules:
        rules = price_trigger_layer.compile_price_rules(repo_root, production=True)
        write_json(rules_path, rules)
    else:
        if not rules_path.is_file():
            raise ValueError(
                "production price-trigger rules missing; run a full dashboard build after contract changes"
            )
        rules = load_json(rules_path, {})
        rule_errors = price_trigger_layer.validate_price_rules(
            rules,
            set(price_trigger_layer.discover_contract_tickers(repo_root)),
            production=True,
        )
        if rule_errors:
            raise ValueError("Invalid production price-trigger rules: " + "; ".join(rule_errors))
    binding_errors = price_trigger_layer.validate_price_rule_bindings(rules, repo_root)
    if binding_errors:
        raise ValueError("Stale production price-trigger rules: " + "; ".join(binding_errors))

    quote_path = data_directory / "quotes" / "latest.json"
    quotes = load_json(quote_path, {"data_cutoff": None, "quotes": []})
    # Provenance timestamps must never freeze quote freshness at an old build.
    evaluated_at = datetime.now().astimezone()
    layer = price_trigger_layer.match_price_triggers(
        rules, quotes, evaluated_at, production=True
    )
    by_ticker = {str(item["ticker"]): item for item in layer["companies"]}
    rendered = 0
    for company in company_state.get("companies", []):
        trigger = by_ticker.get(str(company.get("ticker") or ""))
        if trigger is None:
            continue
        if company.get("company") != trigger.get("company"):
            raise ValueError(f"daily price-trigger company mismatch for {trigger['ticker']}")
        # Backward-compatible field name used by the current UI.  The payload
        # itself declares price_trigger_daily + production_consumable=true and
        # remains explicitly non-eligible for formal investment decisions.
        company["price_trigger_shadow"] = trigger
        rendered += 1
    if rendered != len(by_ticker):
        raise ValueError(
            f"daily price-trigger render population mismatch: {rendered}/{len(by_ticker)}"
        )
    company_state["price_trigger_daily"] = {
        "authority": layer["authority"],
        "production_consumable": True,
        "generated_at": layer["generated_at"],
        "price_cutoff": layer.get("price_cutoff"),
        "company_count": rendered,
        "state_counts": layer["state_counts"],
        "investment_eligibility": False,
    }
    write_json(data_directory / "price_triggers.json", layer)
    write_json(site_data_directory / "price_trigger_rules.json", rules)
    write_json(site_data_directory / "price_triggers.json", layer)
    return {
        "company_count": rendered,
        "state_counts": layer["state_counts"],
        "price_cutoff": layer.get("price_cutoff"),
    }


def refresh_runtime_state(
    repo_root: Path = ROOT,
    *,
    investment_dispositions_path: Path | None = None,
    as_of: date | None = None,
) -> dict[str, Any]:
    """Re-evaluate runtime state without reparsing or rewriting research.

    The five-minute quote timer needs Company State to use the same snapshot
    that was just published. A full dashboard build also scans thousands of
    research files and rewrites report indexes, which is unnecessary for a
    quote-only refresh. This path reads the existing board and authoritative
    Rule definitions, then updates only runtime-derived state projections.
    """
    repo_root = repo_root.resolve()
    # Validate the optional runtime authority before writing any projection.
    disposition_payload = investment_dispositions.load(
        investment_dispositions_path, strict=True
    )
    data_directory = repo_root / "data" / "investment-dashboard"
    site_data_directory = repo_root / "site" / "data"
    board = load_json(data_directory / "decision_board.json", {})
    decisions = board.get("decisions") if isinstance(board, dict) else None
    if not isinstance(decisions, list):
        raise ValueError("Invalid decision board for runtime state refresh")
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    # The saved board is a projection, never authority for execution facts.
    # Reuse the full-build binding path after every runtime position change.
    tracking, alerts = load_post_buy_layer(
        data_directory, strict=(data_directory / "post_buy_tracking.json").is_file()
    )
    original_buy_theses = load_json(data_directory / "original_buy_theses.json", {})
    attach_post_buy_tracking(
        decisions, tracking, alerts,
        research_reviews=holding_research_reviews.load(
            data_directory / holding_research_reviews.RELATIVE_PATH.name
        ),
        original_buy_theses=original_buy_theses,
        repo_root=repo_root,
        as_of=as_of or datetime.fromisoformat(generated_at).astimezone(SHANGHAI_TIMEZONE).date(),
    )
    event_snapshot = event_radar.build_event_radar(
        repo_root, write=False, generated_at=generated_at
    )
    rule_payload = decision_state.load_rule_definitions(
        data_directory / decision_state.RULES_RELATIVE.name,
        strict=True,
    )
    canonical_payload = current_reports.load(
        data_directory / current_reports.FILENAME, strict=False
    )
    rule_payload = quarantine_stale_rule_identities(
        decisions,
        rule_payload,
        current_reports.quarantined_rule_tickers(canonical_payload),
    )
    decision_tickers = {
        str(item.get("ticker") or "").upper()
        for item in decisions
        if isinstance(item, dict) and item.get("ticker")
    }
    rule_tickers = {
        str(item.get("ticker") or "").upper()
        for item in rule_payload.get("companies", [])
        if isinstance(item, dict) and item.get("ticker")
    }
    if decision_tickers != rule_tickers:
        raise ValueError("decision_rules company set does not match decision board")
    layers = decision_state.build_state_layers(
        decisions,
        repo_root,
        event_payload=event_snapshot,
        rule_payload=rule_payload,
        write=False,
        investment_disposition_payload=disposition_payload,
        generated_at=generated_at,
        as_of=as_of,
    )
    errors = decision_state.validate_payloads(layers)
    if errors:
        raise ValueError("Invalid structured state: " + "; ".join(errors))
    price_trigger_summary = refresh_daily_price_triggers(
        repo_root, layers["state"], generated_at=generated_at, compile_rules=False
    )
    outputs = {
        "company_state.json": layers["state"],
        "technical_latest.json": layers["technical"],
        "checklist_states.json": layers["checklist"],
        "rule_evaluations.json": layers["evaluations"],
        "drift_review_audit.json": layers["drift_review_audit"],
    }
    for filename, payload in outputs.items():
        decision_state.write_json(data_directory / filename, payload)
        write_json(site_data_directory / filename, payload)
    # The source file is Git-authoritative and must never be rewritten by a
    # runtime refresh. Only its lifecycle/baseline-aware projection is public.
    write_json(site_data_directory / "light_thesis_signals.json", layers["light_thesis"])
    # Browser Rule packages include current Evaluation status, while the data
    # copy remains the immutable definition source.
    write_json(site_data_directory / "decision_rules.json", layers["rules"])
    write_json(data_directory / "event_radar.json", event_snapshot)
    write_json(site_data_directory / "event_radar.json", event_snapshot)
    write_json(site_data_directory / "post_buy_tracking.json", public_post_buy_tracking(tracking, decisions))
    write_json(site_data_directory / "post_buy_alerts.json", public_post_buy_alerts(alerts, decisions))
    original_path = data_directory / "original_buy_theses.json"
    if original_path.is_file():
        write_json(site_data_directory / original_path.name, original_buy_theses)
    quote_path = data_directory / "quotes" / "latest.json"
    if quote_path.is_file():
        write_json(site_data_directory / "quotes" / "latest.json", quote_quality.annotate_snapshot(
            load_json(quote_path, {}), evaluated_at=datetime.fromisoformat(generated_at)))
    dashboard_snapshot.publish_snapshot(
        site_data_directory / dashboard_snapshot.FILENAME,
        board=board, layers=layers, tracking=public_post_buy_tracking(tracking, decisions),
        original_theses=original_buy_theses,
    )
    return {
        "decision_count": len(decisions),
        "rule_count": layers["rules"].get("rule_count", 0),
        "evaluation_count": layers["evaluations"].get("evaluation_count", 0),
        "price_trigger_count": price_trigger_summary.get("company_count", 0),
    }


def load_post_buy_layer(
    data_directory: Path, *, strict: bool = True
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load optional post-buy tracking and generated alert state.

    The layer is deliberately separate from report-derived decisions. Missing
    files mean that no user-confirmed positions exist; malformed files fail the
    build rather than silently attaching stale tracking state to another stock.
    """
    tracking_path = data_directory / "post_buy_tracking.json"
    tracking = (
        decision_state.load_strict_json(tracking_path, label="post_buy_tracking")
        if strict
        else load_json(tracking_path, {"schema_version": 1, "positions": {}})
    )
    alerts = load_json(
        data_directory / "post_buy_alerts.json",
        {"schema_version": 1, "alerts": []},
    )
    if tracking.get("schema_version") != 1 or not isinstance(tracking.get("positions"), dict):
        raise ValueError("Unsupported post-buy tracking schema")
    if not isinstance(tracking.get("position_history", []), list):
        raise ValueError("post_buy_tracking.position_history must be a list")
    if alerts.get("schema_version") != 1 or not isinstance(alerts.get("alerts"), list):
        raise ValueError("Unsupported post-buy alerts schema")
    return tracking, alerts


def attach_post_buy_tracking(
    decisions: list[dict[str, Any]],
    tracking: dict[str, Any],
    alerts: dict[str, Any],
    *,
    research_reviews: dict[str, Any] | None = None,
    original_buy_theses: dict[str, Any] | None = None,
    repo_root: Path | None = None,
    allow_legacy_research: bool = False,
    as_of: date | None = None,
) -> dict[str, int]:
    """Attach only explicitly registered post-buy positions to board records."""
    positions = tracking.get("positions") or {}
    alerts_by_ticker: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for alert in alerts.get("alerts") or []:
        if isinstance(alert, dict) and alert.get("ticker"):
            alerts_by_ticker[str(alert["ticker"]).upper()].append(alert)

    active_count = sum(
        1
        for position in positions.values()
        if isinstance(position, dict) and (position.get("status") or "holding") == "holding"
    )
    alert_count = sum(
        1
        for alert in alerts.get("alerts") or []
        if isinstance(alert, dict) and str(alert.get("ticker") or "").upper() in positions
    )
    for decision in decisions:
        ticker = str(decision.get("ticker") or "").upper()
        registered = positions.get(ticker)
        if not isinstance(registered, dict):
            decision["post_buy_tracking"] = {"status": "not_tracked", "alerts": []}
            continue
        current_alerts = alerts_by_ticker.get(ticker, [])
        status = registered.get("status") or "holding"
        projection = {
            "status": status,
            "position_id": registered.get("position_id"),
            "buy_date": registered.get("buy_date"),
            "cost_basis": registered.get("cost_basis"),
            "position_weight": registered.get("position_weight"),
            "thesis_report_path": registered.get("thesis_report_path"),
            "thesis_status": registered.get("thesis_status") or "not_established",
            "health_score": registered.get("health_score"),
            "last_review_date": registered.get("last_review_date"),
            "next_review_date": registered.get("next_review_date"),
            "review_action": registered.get("review_action"),
            "metrics": registered.get("metrics") if isinstance(registered.get("metrics"), list) else [],
            "latest_event": registered.get("latest_event"),
            "alerts": current_alerts,
        }
        if repo_root is not None:
            position_record = {**registered, "ticker": ticker}
            review = ((research_reviews or {}).get("reviews") or {}).get(
                str(registered.get("position_id") or "")
            )
            projection = holding_research_reviews.apply_review(
                projection,
                review=review,
                position=position_record,
                original_buy_theses=original_buy_theses or {},
                repo_root=repo_root,
                allow_legacy=allow_legacy_research,
            )
        if as_of is not None:
            projection["alerts"] = (
                holding_research_reviews.pending_alerts(projection, as_of=as_of)
                if status == "holding" else []
            )
        decision["post_buy_tracking"] = projection
    if as_of is not None:
        alert_count = sum(len((d.get("post_buy_tracking") or {}).get("alerts", [])) for d in decisions)
    return {"registered_count": len(positions), "active_count": active_count, "alert_count": alert_count}


def public_post_buy_alerts(alerts: dict[str, Any], decisions: list[dict[str, Any]]) -> dict[str, Any]:
    current = [
        {**alert, "ticker": decision["ticker"], "company": decision.get("company")}
        for decision in decisions
        for alert in (decision.get("post_buy_tracking") or {}).get("alerts", [])
    ]
    return {**alerts, "alerts": current, "alert_count": len(current)}


def public_post_buy_tracking(
    tracking: dict[str, Any], decisions: list[dict[str, Any]]
) -> dict[str, Any]:
    """Project the same bound research layer used by the decision board.

    The runtime source is never mutated.  Execution fields remain intact, but
    stale runtime research fields cannot disagree with the public board.
    """
    payload = json.loads(json.dumps(tracking, ensure_ascii=False))
    positions = payload.get("positions") or {}
    by_ticker = {
        str(item.get("ticker") or "").upper(): item.get("post_buy_tracking")
        for item in decisions
        if isinstance(item, dict) and isinstance(item.get("post_buy_tracking"), dict)
    }
    research_fields = (
        "thesis_report_path", "thesis_status", "health_score", "last_review_date",
        "next_review_date", "review_action", "metrics", "research_evidence",
        "research_provenance", "research_binding_status", "research_binding_reasons",
    )
    for ticker, position in positions.items():
        projection = by_ticker.get(str(ticker).upper())
        if not isinstance(position, dict) or not isinstance(projection, dict):
            continue
        for field in research_fields:
            if field in projection:
                position[field] = projection[field]
    payload["authority"] = {
        "execution_facts": "runtime",
        "research_results": "git_bound_holding_research_reviews",
    }
    return payload


def build_main_report_review_snapshot(
    repo_root: Path,
    *,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Build the read-only dashboard layer from atomic per-stock review files."""
    rules_directory = repo_root / "data" / "investment-dashboard" / "main-report-review-rules"
    results_directory = repo_root / "local" / "fundamental-review-current"
    legacy_directory = repo_root / "local" / "fundamental-review-full"
    if not rules_directory.is_dir() or not any(rules_directory.glob("*.json")):
        return {
            "schema_version": main_report_review.PUBLIC_SNAPSHOT_VERSION,
            "generated_at": generated_at or datetime.now().astimezone().isoformat(timespec="seconds"),
            "source": "human_locked_rules + saved_deepseek_daily_review + strict_incremental_evidence",
            "status_counts": {},
            "stock_count": 0,
            "comparison": None,
            "reviews": [],
        }
    comparison_path = results_directory / "comparison-current.json"
    comparison = load_json(comparison_path, {})
    if not main_report_review.comparison_snapshot_is_current(repo_root, comparison):
        comparison = main_report_review.comparison_snapshot(repo_root)
    snapshot = main_report_review.public_review_snapshot(
        rules_directory,
        results_directory,
        comparison,
        legacy_directory,
        generated_at=generated_at,
    )
    saved = load_json(repo_root / "data" / "investment-dashboard" / "main_report_review.json", {})
    return main_report_review.merge_saved_layer_snapshot(snapshot, saved)


def build_model_review_comparison_snapshot(
    repo_root: Path,
    *,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Publish the saved ZCode and DeepSeek comparison without rebuilding either run."""
    return main_report_review.model_review_comparison_snapshot(
        repo_root,
        generated_at=generated_at,
    )


def dashboard_projection_generated_at(repo_root: Path) -> str:
    """Return the newest stable provenance time for a normal Git build.

    A dashboard build does not acquire market or research evidence. Reusing
    source timestamps prevents the build wall clock from masquerading as a new
    observation and makes repeated builds of identical inputs byte-stable.
    Runtime refresh commands continue to record their actual execution time.
    """
    candidates: list[datetime] = []

    def add(value: Any) -> None:
        text = str(value or "").strip()
        if not text:
            return
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=SHANGHAI_TIMEZONE)
        candidates.append(parsed)

    try:
        completed = subprocess.run(
            ["git", "-C", str(repo_root), "log", "-1", "--format=%cI"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if completed.returncode == 0:
            add(completed.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass

    data_directory = repo_root / "data" / "investment-dashboard"
    timestamp_sources = (
        (data_directory / "quotes" / "latest.json", ("generated_at", "updated_at")),
        (data_directory / "event_radar.json", ("generated_at", "updated_at")),
        (data_directory / "decision_rules.json", ("generated_at", "updated_at")),
        (data_directory / "light_thesis_signals.json", ("generated_at", "updated_at")),
        (data_directory / "drift_scan_state.json", ("generated_at", "updated_at")),
        (data_directory / "drift_states.json", ("generated_at", "updated_at")),
        (data_directory / "annual_report_dates.json", ("generated_at", "updated_at")),
        (data_directory / "human_review_calendar_seed.json", ("generated_at", "updated_at")),
        (data_directory / "opportunity_scans.json", ("generated_at", "updated_at", "completed_at")),
        (data_directory / "post_buy_tracking.json", ("generated_at", "updated_at")),
    )
    for path, fields in timestamp_sources:
        payload = load_json(path, {})
        if not isinstance(payload, dict):
            continue
        for field in fields:
            add(payload.get(field))

    projection_time = max(candidates) if candidates else datetime.now(SHANGHAI_TIMEZONE)
    return projection_time.astimezone(SHANGHAI_TIMEZONE).isoformat(timespec="seconds")


def build_dashboard(
    repo_root: Path = ROOT,
    *,
    legacy_mode: bool = False,
    investment_dispositions_path: Path | None = None,
    as_of: date | None = None,
    require_canonical_reports: bool = False,
    tracked_assets_manifest: Path | None = None,
) -> dict[str, Any]:
    """Generate dashboard data and Obsidian indexes from the current report library."""
    repo_root = repo_root.resolve()
    bootstrap_release = (
        (repo_root / ".source-sha").is_file()
        and not (repo_root / ".git").exists()
        and (repo_root / current_reports.TRACKED_MANIFEST_FILENAME).is_file()
    )
    if bootstrap_release and not legacy_mode:
        # An old installed publisher cannot pass the new canonical flags.  The
        # release markers supplied by the new source make that invocation
        # canonical-required without weakening the tracked-asset gate.
        require_canonical_reports = True
    # Validate the optional runtime authority before the builder can write any
    # report index or dashboard projection. Missing is a valid empty layer;
    # malformed input fails closed.
    disposition_payload = investment_dispositions.load(
        investment_dispositions_path, strict=True
    )
    reports_directory = repo_root / "reports"
    data_directory = repo_root / "data" / "investment-dashboard"
    site_directory = repo_root / "site"
    generated_at = dashboard_projection_generated_at(repo_root)
    projection_date = as_of or datetime.fromisoformat(generated_at).astimezone(SHANGHAI_TIMEZONE).date()
    post_buy_tracking, post_buy_alerts = load_post_buy_layer(
        data_directory, strict=not legacy_mode
    )
    holding_reviews = holding_research_reviews.load(
        data_directory / holding_research_reviews.RELATIVE_PATH.name,
        strict=not legacy_mode,
    )
    original_buy_theses = load_json(
        data_directory / "original_buy_theses.json",
        {"schema_version": 2, "cycles": {}, "active_position_ids": {}},
    )
    intraday_technical = load_intraday_technical(data_directory)
    decision_reviews = load_decision_reviews(data_directory)
    manual_execution_reviews = load_manual_execution_reviews(data_directory)
    opportunity_scans = load_opportunity_scans(data_directory)
    # Optional, independently validated research display layer. Never feed this
    # back into company_state, Checklist, or Action Guidance construction.
    local_review = None
    if (repo_root / "data/local-daily-review/published/latest.json").is_file():
        from local_daily_review import published_components
        local_review = published_components(repo_root)
    public_opportunity_payload = local_review["opportunity_scans.json"] if local_review else opportunity_scans
    registry = load_registry(repo_root / "data" / "report-routing" / "company_registry.json")
    overrides = load_json(
        data_directory / "overrides.json",
        {"schema_version": 1, "reports": {}, "companies": {}},
    )
    if overrides.get("schema_version") != 1:
        raise ValueError("Unsupported dashboard overrides schema")

    report_paths = sorted(reports_directory.rglob("*.md"), key=lambda item: item.as_posix().casefold())
    records = [
        record
        for report_path in report_paths
        if (record := candidate_record(report_path, repo_root, registry, overrides)) is not None
    ]
    checklist_records = [
        record
        for report_path in report_paths
        if (record := checklist_record(report_path, repo_root, registry)) is not None
    ]
    main_report_resolutions = load_main_report_resolutions(
        data_directory / "main_report_resolutions.json"
    )
    canonical_payload = None if legacy_mode else current_reports.load(
        data_directory / current_reports.FILENAME, strict=False
    )
    canonical_map: dict[str, str] = {}
    legacy_allowlist: set[str] = set()
    if canonical_payload:
        tracked_assets = current_reports.tracked_paths(repo_root, tracked_assets_manifest)
        canonical_relative = (
            data_directory / current_reports.FILENAME
        ).relative_to(repo_root).as_posix()
        if require_canonical_reports and canonical_relative not in tracked_assets:
            raise ValueError(
                "--require-canonical-reports: current_reports.json is not a formal tracked asset"
            )
        validation_errors = current_reports.validate(
            canonical_payload,
            repo_root=repo_root,
            registry=registry,
            records_by_path={str(record["report_path"]): record for record in records},
            tracked=tracked_assets,
        )
        if validation_errors:
            raise ValueError(
                "invalid canonical current reports registry: " + "; ".join(validation_errors)
            )
        canonical_map = current_reports.mappings(canonical_payload)
        legacy_allowlist = current_reports.legacy_allowlist(canonical_payload)
    groups = candidate_group_records(records)
    unregistered = sorted(
        key
        for key in groups
        if key.split(":", 1)[1] not in canonical_map
        and key.split(":", 1)[1] not in legacy_allowlist
    )
    if canonical_map and unregistered:
        print(
            "EXCLUDED_UNREGISTERED_REPORT_GROUP: " + ", ".join(unregistered),
            file=sys.stderr,
        )
    decisions = select_decisions(
        records,
        overrides,
        priority_report_paths=reviewed_main_report_paths(main_report_resolutions, repo_root),
        canonical_reports=canonical_map,
        legacy_tickers=legacy_allowlist,
        exclude_unregistered=bool(canonical_map),
    )
    legacy_selected = sorted(
        str(decision.get("ticker") or "")
        for decision in decisions
        if decision.get("current_report_source") != "canonical"
    )
    if legacy_selected:
        print(
            "LEGACY_CURRENT_REPORT_SELECTION: " + ", ".join(legacy_selected),
            file=sys.stderr,
        )
    if require_canonical_reports:
        if not canonical_map:
            raise ValueError("--require-canonical-reports: canonical registry is missing or empty")
        if legacy_selected:
            raise ValueError(
                "--require-canonical-reports: companies still selected by legacy ranking: "
                + ", ".join(legacy_selected)
            )
    for decision in decisions:
        selected_path = repo_root / str(decision.get("report_path") or "")
        decision["current_report_sha256"] = (
            canonical_file_sha256(selected_path) if selected_path.is_file() else None
        )
    report_judgments = load_report_judgments(data_directory / "report_judgments")
    attach_report_judgments(decisions, report_judgments, repo_root)
    attach_main_report_resolutions(decisions, main_report_resolutions, repo_root)
    human_review_calendar = load_human_review_calendar(
        data_directory / "annual_report_dates.json",
        data_directory / "human_review_calendar_seed.json",
    )
    attach_human_review_plans(
        decisions,
        human_review_calendar,
        as_of=projection_date,
        generated_at=generated_at,
    )
    attach_execution_policies(decisions)
    attach_checklists(decisions, checklist_records)
    attach_manual_execution_reviews(
        decisions,
        manual_execution_reviews,
        repo_root,
        as_of=projection_date,
    )
    technical_snapshots = [
        snapshot
        for report_path in report_paths
        if (snapshot := technical_snapshot(report_path, repo_root, registry)) is not None
    ]
    attach_technical_snapshots(decisions, technical_snapshots)
    # Daily runtime output supersedes legacy Markdown for every consumer,
    # including the AI opportunity input, not only company_state.
    daily_runtime = decision_state._load_technical_latest(data_directory)
    for decision in decisions:
        current_daily = daily_runtime.get(str(decision.get("ticker") or "").upper())
        if current_daily is not None:
            decision["technical_analysis"] = dict(current_daily)
    post_buy_summary = attach_post_buy_tracking(
        decisions,
        post_buy_tracking,
        post_buy_alerts,
        research_reviews=holding_reviews,
        original_buy_theses=original_buy_theses,
        repo_root=repo_root,
        allow_legacy_research=legacy_mode,
        as_of=projection_date,
    )
    # Structured state is the new source consumed by the dashboard.  The
    # legacy fields above remain in the board for compatibility with existing
    # consumers and historical reports.
    event_radar_snapshot = event_radar.build_event_radar(repo_root, write=False, generated_at=generated_at)
    # Decision Rule extraction is an explicit migration-stage operation.  A
    # normal dashboard build loads the saved rules and only evaluates/merges
    # them; it must not semantically reread every Markdown report.
    persisted_rule_payload = decision_state.load_rule_definitions(
        data_directory / decision_state.RULES_RELATIVE.name,
        strict=not legacy_mode,
    )
    persisted_rule_payload = quarantine_stale_rule_identities(
        decisions,
        persisted_rule_payload,
        current_reports.quarantined_rule_tickers(canonical_payload),
    )
    decision_tickers = {
        str(item.get("ticker") or "").upper()
        for item in decisions
        if item.get("ticker")
    }
    persisted_tickers = {
        str(item.get("ticker") or "").upper()
        for item in persisted_rule_payload.get("companies", [])
        if isinstance(item, dict) and item.get("ticker")
    }
    if not legacy_mode and persisted_tickers != decision_tickers:
        missing = sorted(decision_tickers - persisted_tickers)
        extra = sorted(persisted_tickers - decision_tickers)
        raise ValueError(
            "decision_rules company set does not match decision board"
            f" (missing={missing[:5]}, extra={extra[:5]})"
        )
    main_report_review_snapshot = build_main_report_review_snapshot(
        repo_root,
        generated_at=generated_at,
    )
    state_layers = decision_state.build_state_layers(
        decisions,
        repo_root,
        event_payload=event_radar_snapshot,
        rule_payload=persisted_rule_payload if persisted_rule_payload.get("companies") else None,
        write=False,
        generated_at=generated_at,
        main_report_review_payload=main_report_review_snapshot,
        investment_disposition_payload=disposition_payload,
        legacy_mode=legacy_mode,
        as_of=as_of,
    )
    state_errors = decision_state.validate_payloads(state_layers)
    if state_errors:
        raise ValueError("Invalid structured state: " + "; ".join(state_errors))
    refresh_daily_price_triggers(
        repo_root, state_layers["state"], generated_at=generated_at, compile_rules=True
    )
    decision_state.attach_company_states(decisions, state_layers["state"])
    for decision in decisions:
        decision["realtime_scope"] = (
            "supported" if decision.get("market") in REALTIME_MARKETS else "research_only"
        )
    model_review_comparison_snapshot = build_model_review_comparison_snapshot(
        repo_root,
        generated_at=generated_at,
    )
    generation_id = hashlib.sha256(
        (
            f"{generated_at}|{len(decisions)}|"
            f"{a_share_selection_manifest(decisions)}"
        ).encode("utf-8")
    ).hexdigest()[:20]
    catalog = {
        "schema_version": 1,
        "generated_at": generated_at,
        "as_of": projection_date.isoformat(),
        "record_count": len(records),
        "checklist_count": len(checklist_records),
        "records": records,
    }
    board = {
        "schema_version": 7,
        "data_health": {"annual_report_dates": {
            key: value for key, value in load_json(data_directory / "annual_report_dates.json", {}).items()
            if key in {"status", "generated_at", "last_attempt_at", "last_success_at", "freshness", "source_outcomes"}
        }},
        "generated_at": generated_at,
        "as_of": projection_date.isoformat(),
        "generation_id": generation_id,
        "scope": "individual-stocks-only",
        "state_layer": {
            "schema_version": decision_state.SCHEMA_VERSION,
            "company_state": "data/investment-dashboard/company_state.json",
            "decision_rules": "data/investment-dashboard/decision_rules.json",
            "event_radar": "data/investment-dashboard/event_radar.json",
            "technical_latest": "data/investment-dashboard/technical_latest.json",
            "checklist_states": "data/investment-dashboard/checklist_states.json",
            "light_thesis_signals": "data/investment-dashboard/light_thesis_signals.json",
        },
        "selection_rule": "Each stock uses the latest pre-buy fundamental report with an explicit data cutoff; filesystem modification times and filename dates are excluded. Source-hashed human review of that exact main report may adjudicate model disagreement, while a changed report invalidates the resolution. A market-compatible, dated historical price reference may be displayed only when the selected report has no usable price plan; it never becomes the current report's price plan and does not affect live-price matching, conclusions, sorting, or filters. Daily technical snapshots, independent 30-minute intraday observations, and Checklist reports are attached separately and never replace the main fundamental conclusion or coarse filters. Explicit post-buy thesis/news reports are attached separately. Industry/theme reports are excluded from the decision board.",
        "decision_count": len(decisions),
        "real_time_execution_scope": "A股 + 港股",
        "real_time_market_counts": {
            "A股": sum(1 for item in decisions if item.get("market") == "A股"),
            "港股": sum(1 for item in decisions if item.get("market") == "港股"),
            "research_only": sum(1 for item in decisions if item.get("market") not in REALTIME_MARKETS),
        },
        "a_share_execution_summary": {
            "current_executable_count": 0,
            "current_executable_requires_runtime_quote": True,
            "next_trading_day_candidate_count": sum(
                1 for item in decisions if item.get("next_trading_day_candidate") is True
            ),
        },
        "checklist_count": len(checklist_records),
        "post_buy_tracking": post_buy_summary,
        "main_report_review": {
            "stock_count": main_report_review_snapshot.get("stock_count", 0),
            "status_counts": main_report_review_snapshot.get("status_counts", {}),
            "generated_at": main_report_review_snapshot.get("generated_at"),
            "next_check_at": main_report_review_snapshot.get("next_check_at"),
        },
        "decisions": decisions,
    }
    history_board = {
        "schema_version": 1,
        "generated_at": generated_at,
        "companies": [
            {
                "company": item["company"],
                "ticker": item.get("ticker"),
                "market": item.get("market"),
                "report_history": item.get("report_history") or [],
            }
            for item in decisions
        ],
    }
    write_json(data_directory / "reports_catalog.json", catalog)
    write_json(data_directory / "decision_board.json", board)
    write_json(data_directory / "report_history.json", history_board)
    write_json(data_directory / "intraday_technical.json", intraday_technical)
    write_json(data_directory / "decision_reviews.json", decision_reviews)
    write_json(data_directory / "manual_execution_reviews.json", manual_execution_reviews)
    write_json(data_directory / "opportunity_scans.json", opportunity_scans)
    write_json(data_directory / "main_report_review.json", main_report_review_snapshot)
    write_json(data_directory / "model_review_comparison.json", model_review_comparison_snapshot)
    decision_state.write_json(data_directory / "company_state.json", state_layers["state"])
    decision_state.write_json(data_directory / "technical_latest.json", state_layers["technical"])
    decision_state.write_json(data_directory / "checklist_states.json", state_layers["checklist"])
    decision_state.write_json(data_directory / "rule_evaluations.json", state_layers["evaluations"])
    decision_state.write_json(
        data_directory / "drift_review_audit.json",
        state_layers["drift_review_audit"],
    )
    event_radar.build_event_radar(repo_root, write=True, generated_at=event_radar_snapshot.get("generated_at"))
    write_json(site_directory / "data" / "reports_catalog.json", catalog)
    write_json(site_directory / "data" / "decision_board.json", board)
    split_dashboard_files(board, site_directory, data_directory)
    write_json(site_directory / "data" / "report_history.json", history_board)
    write_json(site_directory / "data" / "intraday_technical.json", intraday_technical)
    write_json(site_directory / "data" / "decision_reviews.json", decision_reviews)
    write_json(site_directory / "data" / "manual_execution_reviews.json", manual_execution_reviews)
    write_json(site_directory / "data" / "model_review_comparison.json", model_review_comparison_snapshot)
    write_json(
        site_directory / "data" / "opportunity_scans.json",
        public_opportunity_scans(public_opportunity_payload),
    )
    if local_review:
        write_json(site_directory / "data" / "sentiment.json", local_review["sentiment.json"])
    opportunity_status_path = data_directory / "opportunity_scan_status.json"
    if opportunity_status_path.is_file():
        write_json(
            site_directory / "data" / "opportunity_scan_status.json",
            load_json(opportunity_status_path, {}),
        )
    if local_review:
        # Legacy provider failures must not relabel a validated local result.
        for component, filename in (("opportunity_scans.json", "opportunity_scan_status.json"),
                                    ("sentiment.json", "sentiment_status.json")):
            payload = local_review[component]
            write_json(site_directory / "data" / filename,
                       {"schema_version": 1, "source": "local-daily-review", "status": payload["status"],
                        "generated_at": payload["generated_at"], "scan_generated_at": payload["generated_at"],
                        "message": "当前页面本地复盘；未调用外部模型 API"})
    quote_path = data_directory / "quotes" / "latest.json"
    if quote_path.is_file():
        # Quotes are runtime input, while site/data is only the rebuildable
        # browser payload. Keep both copies aligned after every ordinary build.
        write_json(
            site_directory / "data" / "quotes" / "latest.json",
            quote_quality.annotate_snapshot(load_json(quote_path, {}),
                                            evaluated_at=datetime.fromisoformat(generated_at)),
        )
    write_json(site_directory / "data" / "main_report_review.json", main_report_review_snapshot)
    write_json(site_directory / "data" / "decision_rules.json", state_layers["rules"])
    write_json(site_directory / "data" / "company_state.json", state_layers["state"])
    write_json(site_directory / "data" / "technical_latest.json", state_layers["technical"])
    write_json(site_directory / "data" / "checklist_states.json", state_layers["checklist"])
    write_json(site_directory / "data" / "rule_evaluations.json", state_layers["evaluations"])
    # Publish a read-only projection; never copy site data back into the
    # Git-authoritative source file.
    write_json(
        site_directory / "data" / "light_thesis_signals.json",
        state_layers["light_thesis"],
    )
    write_json(
        site_directory / "data" / "post_buy_tracking.json",
        public_post_buy_tracking(post_buy_tracking, decisions),
    )
    write_json(site_directory / "data" / "post_buy_alerts.json", public_post_buy_alerts(post_buy_alerts, decisions))
    original_theses_path = data_directory / "original_buy_theses.json"
    if original_theses_path.is_file():
        # The frozen thesis is a holding-cycle read model.  Publish it
        # separately from the mutable latest report so the UI can show the
        # purchase-time baseline without pretending the report link is
        # immutable.
        write_json(
            site_directory / "data" / "original_buy_theses.json",
            load_json(original_theses_path, {}),
        )
    write_json(
        site_directory / "data" / "drift_review_audit.json",
        state_layers["drift_review_audit"],
    )
    write_decision_table(reports_directory / "00-index" / "投资决策总表.md", decisions, generated_at)
    write_library_moc(reports_directory / "00-index" / "报告库-MOC.md", reports_directory, decisions, generated_at)
    dashboard_snapshot.publish_snapshot(
        site_directory / "data" / dashboard_snapshot.FILENAME,
        board=board, layers=state_layers,
        tracking=public_post_buy_tracking(post_buy_tracking, decisions),
        original_theses=original_buy_theses,
    )
    return board


def main() -> int:
    """Run the dashboard build command."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=ROOT)
    parser.add_argument(
        "--split-only",
        action="store_true",
        help="Split the existing static decision board without rebuilding reports or indexes.",
    )
    parser.add_argument(
        "--state-only",
        action="store_true",
        help="Refresh quote-dependent state projections without reparsing research reports.",
    )
    parser.add_argument(
        "--legacy-mode",
        action="store_true",
        help="Allow explicit migration/test compatibility fallbacks; never use for production builds.",
    )
    parser.add_argument(
        "--investment-dispositions",
        type=Path,
        default=None,
        help=(
            "Explicit runtime authority path. If omitted, no live dispositions "
            "are read and clean builds remain deterministic."
        ),
    )
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=None,
        help="Evaluate calendar deadlines as of YYYY-MM-DD without treating that date as evidence.",
    )
    parser.add_argument(
        "--require-canonical-reports",
        action="store_true",
        help=(
            "Fail the build unless every production company has a validated "
            "canonical current report in current_reports.json."
        ),
    )
    parser.add_argument(
        "--tracked-assets-manifest",
        type=Path,
        default=None,
        help=(
            "Tracked-asset manifest generated from the source checkout. An old-publisher "
            "no-Git release can auto-discover the verified root .tracked-assets.json."
        ),
    )
    arguments = parser.parse_args()
    if arguments.split_only and arguments.state_only:
        parser.error("--split-only and --state-only are mutually exclusive")
    try:
        board = (
            split_existing_dashboard(arguments.repo_root.resolve())
            if arguments.split_only
            else refresh_runtime_state(
                arguments.repo_root.resolve(),
                investment_dispositions_path=arguments.investment_dispositions,
                as_of=arguments.as_of,
            )
            if arguments.state_only
            else build_dashboard(
                arguments.repo_root.resolve(),
                legacy_mode=arguments.legacy_mode,
                investment_dispositions_path=arguments.investment_dispositions,
                as_of=arguments.as_of,
                require_canonical_reports=arguments.require_canonical_reports,
                tracked_assets_manifest=arguments.tracked_assets_manifest,
            )
        )
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if arguments.state_only:
        print(
            f"Refreshed runtime state for {board['decision_count']} companies "
            f"and {board['evaluation_count']} Rule Evaluations."
        )
    else:
        action = "Split" if arguments.split_only else "Built"
        print(f"{action} {board['decision_count']} current company decisions from report data cutoffs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
