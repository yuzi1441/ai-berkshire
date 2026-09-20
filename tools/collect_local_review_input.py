#!/usr/bin/env python3
"""Export public deterministic data and raw news, without model scoring.

Writes only a new caller-selected directory. Does not deploy, touch authority,
run the legacy sentiment pipeline, or read model credentials.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import urllib.request
from datetime import datetime
from pathlib import Path

import local_daily_review as local
import sentiment_snapshot as news


def public_json(url):
    with urllib.request.urlopen(url, timeout=30) as response:
        return json.load(response)


def collect_news(root, ticker, company, cutoff, *, industry=None, limit=8):
    url = news.build_eastmoney_search_url(f"{company} 行业" if industry else company, limit)
    response = news.http_text(url)
    match = re.search(r"^[^(]+\((.*)\)\s*;?\s*$", response, re.DOTALL)
    local.require(match, "invalid search response")
    parsed = json.loads(match.group(1))
    local.require(isinstance(parsed.get("result"), dict) and "cmsArticleWebOld" in parsed["result"],
                  "missing news search result; not a verified empty collection")
    rows = news.parse_eastmoney_search(response, company=company, display_name=company,
                                      ticker=ticker, market="行业" if industry else "A股", cutoff=cutoff,
                                      lookback_days=7, scope="industry" if industry else "company")
    rows = news.merge_news_sources(rows)
    for row in rows:
        row["source_grade"] = row["source_tier"]
        if industry:
            row["industry"] = industry
    observed = datetime.now(local.SHANGHAI).isoformat()
    identity = local.digest(ticker)[:20]
    source_name = f"raw/{identity}-response.json"
    local.write(root / source_name, {"url": url, "collected_at": observed, "body": response})
    raw = {"ticker": ticker, "collected_at": observed, "status": "ok", "events": rows,
           "coverage": "single_source_discovery; empty results do not prove absence of events",
           "source_responses": {source_name: local.file_hash(root / source_name)}}
    raw_name = f"raw/{identity}.json"
    local.write(root / raw_name, raw)
    return {**raw, "raw_path": raw_name, "raw_sha256": local.file_hash(root / raw_name)}


def shared_events(collections):
    """One identical headline is reviewed once even across industry searches."""
    grouped = {}
    for collection in sorted(collections, key=lambda item: item["ticker"]):
        for event in collection["events"]:
            identity = news.normalized_news_title(event["title"])
            previous = grouped.get(identity)
            industries = set((previous or {}).get("industries", [])) | {event["industry"]}
            preferred = event if previous is None or news.source_priority(event) > news.source_priority(previous) else previous
            grouped[identity] = {**preferred, "id": local.digest(["shared", identity])[:20], "industries": sorted(industries)}
    return list(grouped.values())


def collect(repo, target, dashboard_url, workers=3):
    local.require(not target.exists(), "existing_collector_export_preserved")
    target.mkdir(parents=True)
    started = datetime.now(local.SHANGHAI)
    universe = local.registry(repo)
    board = public_json(f"{dashboard_url}/data/decision_board.json")
    state = public_json(f"{dashboard_url}/data/company_state.json")
    quotes = public_json(f"{dashboard_url}/data/quotes/latest.json")
    prior_sentiment = public_json(f"{dashboard_url}/data/sentiment.json")
    # Only the static industry mapping is used. No previous news or scores.
    industry_map = {row["ticker"]: row.get("industry") for row in prior_sentiment.get("companies", [])}
    mapping_path = repo / "data/local-daily-review/industry_mapping.json"
    if mapping_path.is_file():
        for ticker, industry in local.read(mapping_path).get("companies", {}).items():
            if not industry_map.get(ticker):
                industry_map[ticker] = industry
    missing_industries = [{"ticker": ticker, "market": "A股"} for ticker in universe if not industry_map.get(ticker)]
    if missing_industries:
        # Local reviews explicitly omit short-history companies. Recover only
        # their static classification, never use old scores as a fallback.
        recovered, _ = news.fetch_provider_industries(missing_industries, workers=workers)
        industry_map.update(recovered)
    technical = []
    failures = []
    for ticker, canonical in universe.items():
        row = next((row for row in board["decisions"] if row.get("ticker") == ticker), {})
        if row.get("report_path") != canonical["current_main_report"]:
            failures.append({"ticker": ticker, "reason": "public_board_canonical_mismatch"})
        technical.append(row.get("technical_analysis") or {"ticker": ticker, "status": "missing"})
        if not industry_map.get(ticker):
            failures.append({"ticker": ticker, "reason": "industry_mapping_missing"})
    local.write(target / "quotes.json", quotes)
    local.write(target / "decisions.json", board)
    local.write(target / "state.json", state)
    local.write(target / "technical.json", {"results": technical})
    local.write(target / "industries.json", {ticker: industry_map.get(ticker) for ticker in universe})
    quote_names = {row["ticker"]: re.sub(r"\s+", "", row.get("name") or "") for row in quotes.get("quotes", [])}
    jobs = [(ticker, quote_names.get(ticker) or row["company"], None) for ticker, row in universe.items()]
    jobs += [(f"industry:{name}", name, name) for name in sorted({industry_map[ticker] for ticker in universe if industry_map.get(ticker)})]
    collections, industry_collections = {}, []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        tasks = {pool.submit(collect_news, target, ticker, company, started, industry=industry): (ticker, industry)
                 for ticker, company, industry in jobs}
        for future in concurrent.futures.as_completed(tasks):
            ticker, industry = tasks[future]
            try:
                record = future.result()
                if industry:
                    industry_collections.append(record)
                else:
                    collections[ticker] = record
                print(f"collected {ticker}: {len(record['events'])} events", flush=True)
            except Exception as error:
                failures.append({"ticker": ticker, "reason": str(error)})
                print(f"FAILED {ticker}: {error}", flush=True)
    local.write(target / "collections.json", {"companies": collections})
    # Preserve industry-specific collection proofs, even when the search is empty.
    shared = {"ticker": "_shared", "status": "ok" if not failures else "failed",
              "collected_at": datetime.now(local.SHANGHAI).isoformat(),
              "events": shared_events(industry_collections),
              "source_responses": {name: sha for item in industry_collections for name, sha in item["source_responses"].items()}}
    local.write(target / "raw/shared.json", shared)
    local.write(target / "shared.json", {**shared, "raw_path": "raw/shared.json", "raw_sha256": local.file_hash(target / "raw/shared.json")})
    status = {"status": "blocked" if failures else "collected", "started_at": started.isoformat(),
              "cutoff": datetime.now(local.SHANGHAI).isoformat(), "companies": len(universe),
              "collected": len(collections), "industries": len(industry_collections), "failures": failures,
              "source": "Eastmoney discovery; single-source coverage, not exhaustive research", "external_llm_calls": 0}
    local.write(target / "collection_status.json", status)
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--dashboard-url", required=True)
    args = parser.parse_args()
    result = collect(args.repo_root.resolve(), args.output_root.resolve(), args.dashboard_url.rstrip("/"))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "collected" else 1


if __name__ == "__main__":
    raise SystemExit(main())
