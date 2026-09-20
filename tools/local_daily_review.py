#!/usr/bin/env python3
"""Transactional current-page review. No model calls, API keys or auto judgments.

An input bundle is exported by deterministic collectors, not inferred from old
sentiment scores. See docs/local-daily-review.md for its versioned contract.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import opportunity_review as opportunity
from quote_quality import quote_quality, with_quote_metadata
from current_reports import file_sha256 as canonical_registry_sha256

SHANGHAI = ZoneInfo("Asia/Shanghai")
INPUT_PREFIX = "data/local-daily-review/input"
PUBLISHED = "data/local-daily-review/published"
AUTHORITY_NAMES = (
    "current_reports.json", "original_buy_theses.json", "checklist_states.json",
    "decision_rules.json", "drift_states.json", "rule_lifecycle.json",
    "overrides.json", "main_report_resolutions.json", "manual_execution_reviews.json",
    "post_buy_tracking.json", "financial_facts.json",
)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def safe_path(root, relative):
    path = (root / relative).resolve()
    require(not Path(relative).is_absolute() and root.resolve() in path.parents,
            f"unsafe path: {relative}")
    return path


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False) as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
        temporary = Path(handle.name)
    temporary.replace(path)


def timestamp(value):
    result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    require(result.tzinfo is not None, "timezone required")
    return result


def registry(root):
    rows = read(root / "data/investment-dashboard/current_reports.json")["companies"]
    return {ticker: row for ticker, row in rows.items()
            if re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", ticker)}


def authority_hashes(root):
    paths = {f"data/investment-dashboard/{name}" for name in AUTHORITY_NAMES}
    for folder in ("data/portfolio", "data/holdings", "data/investment-dashboard/report_judgments",
                   "data/investment-dashboard/main-report-semantic-contracts"):
        paths.update(p.relative_to(root).as_posix() for p in (root / folder).rglob("*.json"))
    paths.update(row["current_main_report"] for row in registry(root).values())
    result = {}
    for name in sorted(paths):
        path = safe_path(root, name)
        if not path.is_file():
            result[name] = None
        elif name == "data/investment-dashboard/checklist_states.json":
            # The dashboard rewrites only this derived envelope timestamp even
            # when every Checklist record is identical. All records (including
            # their own evidence/timestamps) remain bound without exceptions.
            value = read(path)
            result[name] = "checklist-content-v1:" + digest({k: v for k, v in value.items() if k != "generated_at"})
        else:
            result[name] = file_hash(path)
    return result


def check_events(events, cutoff):
    require(isinstance(events, list), "events must be an array")
    ids = set()
    for event in events:
        identity = event.get("id")
        require(isinstance(identity, str) and identity and identity not in ids, "duplicate/missing event id")
        ids.add(identity)
        require(event.get("source_grade") in {"A", "B", "C", "D"}, f"{identity}: source grade missing")
        require(str(event.get("url", "")).startswith(("https://", "http://")) and event.get("title"),
                f"{identity}: source URL/title missing")
        require(timestamp(event["published_at"]) <= cutoff, f"{identity}: future event")


def check_collection(row, input_root, cutoff):
    require(row.get("status") == "ok", "raw_collection_failed")
    observed = timestamp(row["collected_at"])
    require(observed.astimezone(SHANGHAI).date() == cutoff.astimezone(SHANGHAI).date()
            and observed <= cutoff, "raw_collection_stale")
    path = safe_path(input_root, row["raw_path"])
    require(file_hash(path) == row["raw_sha256"], "raw_collection_hash_mismatch")
    raw = read(path)
    require(raw.get("ticker") == row.get("ticker") and raw.get("collected_at") == row["collected_at"]
            and raw.get("status") == "ok", "raw_collection_identity_mismatch")
    check_events(raw.get("events"), cutoff)
    require(raw["events"] == row.get("events"), "raw_event_mismatch")
    for name, expected in raw.get("source_responses", {}).items():
        require(file_hash(safe_path(input_root, name)) == expected, "provider_response_hash_mismatch")


def short_history_reason(technical):
    analysis = technical.get("analysis") or {}
    observations = analysis.get("observations")
    if (isinstance(observations, int) and not isinstance(observations, bool) and 0 < observations < 200
            and technical.get("publishable") is False
            and any("200" in str(note) and "交易日" in str(note) for note in technical.get("warnings", []))):
        return f"仅 {observations} 个交易日，未满足长期趋势的 200 日要求"
    error = str(technical.get("last_error") or "")
    match = re.fullmatch(r"at least (\d+) valid trading rows are required; found (\d+)", error)
    if technical.get("attempt_status") == "insufficient_history" and match and 0 < int(match[2]) < int(match[1]):
        return f"仅 {match[2]} 个交易日，日线计算至少需要 {match[1]} 个"
    return None


def check_bundle(root, input_root, *, live=True):
    marker = read(input_root / "ready.json")
    require(marker.get("schema_version") == 1 and marker.get("status") == "ready", "input_not_ready")
    cutoff = timestamp(marker["cutoff"])
    if live:
        now = datetime.now(SHANGHAI)
        require(cutoff.astimezone(SHANGHAI).date() == now.date() and cutoff <= now, "input_cutoff_not_today")
    require(marker.get("authority_hashes") == authority_hashes(root), "authority_changed")
    universe = registry(root)
    require(sorted(marker.get("tickers", [])) == sorted(universe), "incomplete_A_share_universe")
    hashes = marker.get("files", {})
    require(isinstance(hashes, dict) and hashes, "missing_input_hashes")
    actual = {p.relative_to(input_root).as_posix() for p in input_root.rglob("*.json")
              if p.name != "ready.json"}
    require(actual == set(hashes), "input_file_inventory_mismatch")
    for name, expected in hashes.items():
        require(file_hash(safe_path(input_root, name)) == expected, f"input_hash_mismatch: {name}")
    packets, errors = {}, []
    exclusions = marker.get("exclusions", {})
    require(isinstance(exclusions, dict) and set(exclusions) <= set(universe), "invalid_exclusion_universe")
    for ticker, canonical in universe.items():
        try:
            packet = read(input_root / f"{ticker}.json")
            require(packet.get("ticker") == ticker and packet.get("company") == canonical["company"],
                    "ticker_company_mismatch")
            report = canonical["current_main_report"]
            require(packet.get("report_path") == report and packet.get("report_sha256") == canonical["content_sha256"]
                    and canonical_registry_sha256(safe_path(root, report)) == canonical["content_sha256"], "canonical_mismatch")
            quote = packet.get("quote") or {}
            require(quote.get("ticker") == ticker and quote.get("market") == "A股"
                    and quote.get("currency") == "CNY", "quote_market_mismatch")
            quality = quote_quality(quote, datetime.now(SHANGHAI) if live else cutoff)
            require(quality["eligible"], quality["reason"])
            technical = packet.get("technical") or {}
            require(technical.get("ticker") == ticker, "technical_ticker_mismatch")
            if ticker in exclusions:
                require(exclusions[ticker] == {"reason_code": "USER_APPROVED_SHORT_HISTORY", "reason": short_history_reason(technical)}
                        and short_history_reason(technical), "exclusion_not_supported_by_short_history")
                # Only history length is waived, not an obsolete acquisition.
                observed_day = technical.get("data_cutoff") or timestamp(technical.get("last_attempt_at")).astimezone(SHANGHAI).date().isoformat()
                require(observed_day == quote.get("data_cutoff"), "short_history_attempt_stale")
            else:
                require(technical.get("status") in {"ready", "generated"}
                    and technical.get("freshness") != "stale" and technical.get("publishable") is True
                    and technical.get("data_cutoff") == quote.get("data_cutoff"), "technical_missing_or_stale")
            collection = packet.get("collection") or {}
            require(collection.get("ticker") == ticker, "collection_ticker_mismatch")
            check_collection(collection, input_root, cutoff)
            require(packet.get("sentiment_review_plan") == {
                "classify_event_ids": [event["id"] for event in collection["events"]], "reuse_event_ids": []},
                "invalid_sentiment_plan")
            require(packet.get("opportunity_review_plan") == "reevaluate", "unsupported_reuse_plan")
            # Do not accept a collector-supplied evidence catalog as authority.
            facts = packet["facts"]
            require(isinstance(facts.get("current_quote"), dict) and facts["current_quote"].get("price") == quote.get("price")
                    and all(quote.get(key) == value for key, value in facts["current_quote"].items()), "facts_quote_mismatch")
            require(report in opportunity.evidence_reference_catalog(facts)["report_paths"], "facts_report_missing")
            require(packet.get("evidence_catalog") == opportunity.evidence_reference_catalog(facts), "catalog_mismatch")
            if ticker not in exclusions:
                packets[ticker] = packet
        except (ValueError, KeyError, OSError, TypeError) as error:
            errors.append(f"{ticker}: {error}")
    shared = read(input_root / "shared.json")
    try:
        require(shared.get("ticker") == "_shared", "shared_identity_mismatch")
        check_collection(shared, input_root, cutoff)
    except (ValueError, KeyError, OSError, TypeError) as error:
        errors.append(f"_shared: {error}")
    require(not errors, "\n".join(errors))
    require(bool(packets), "no_reviewable_companies")
    return marker, packets, shared


def sync_input(root, runtime):
    subprocess.run(["git", "fetch", "origin", "vps-generated"], cwd=root, check=True)
    sha = subprocess.check_output(["git", "rev-parse", "FETCH_HEAD"], cwd=root, text=True).strip()
    files = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", sha, "--", INPUT_PREFIX],
                                    cwd=root, text=True).splitlines()
    require(f"{INPUT_PREFIX}/ready.json" in files,
            f"INPUT_NOT_READY: vps-generated {sha} has no {INPUT_PREFIX}/ready.json; no review or publication performed")
    runtime.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="input-sync-", dir=runtime) as scratch:
        source = Path(scratch)
        for name in files:
            destination = safe_path(source, name[len(INPUT_PREFIX) + 1:])
            destination.parent.mkdir(parents=True, exist_ok=True)
            # Decode JSON before persisting: no archive extraction/symlinks.
            value = subprocess.check_output(["git", "show", f"{sha}:{name}"], cwd=root)
            json.loads(value)
            destination.write_bytes(value)
        marker, _, _ = check_bundle(root, source)
        target = runtime / timestamp(marker["cutoff"]).date().isoformat()
        if target.exists():
            require((target / "input/ready.json").is_file()
                    and read(target / "input/ready.json") == marker, "existing_transaction_preserved; use a new transaction")
        else:
            shutil.copytree(source, target / "input")
            (target / "reviews").mkdir()
        return {"status": "ready", "transaction": str(target), "source_commit": sha,
                "companies": len(marker["tickers"])}


def number(value, low, high):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value) and low <= value <= high


def classify(events, reviews):
    require(isinstance(reviews, list), "classifications must be an array")
    indexed = {item.get("event_id"): item for item in reviews}
    require(len(indexed) == len(reviews) and set(indexed) == {event["id"] for event in events},
            "event_classification_coverage_mismatch")
    result = []
    for event in events:
        row = indexed[event["id"]]
        for field, low, high in (("direction", -1, 1), ("impact", 1, 5), ("relevance", 0, 1), ("confidence", 0, 1)):
            require(number(row.get(field), low, high), f"{event['id']}: invalid {field}")
        require(row.get("reason") and row.get("event_type"), "classification reason/type missing")
        if event["source_grade"] in {"A", "B"} and (row["impact"] >= 4 or row["confidence"] < .6
                or abs(row["direction"]) >= .75 or row["relevance"] < .6):
            verification = row.get("verification") or {}
            require(verification.get("decision") in {"confirm", "downgrade", "reject"}
                    and verification.get("reason"), f"{event['id']}: verification required")
        # Downgrade/reject cannot increase the formal score; both leave formal evidence.
        formal = event["source_grade"] in {"A", "B"} and (row.get("verification") or {}).get("decision", "confirm") == "confirm"
        result.append({**event, **{key: row[key] for key in ("direction", "impact", "relevance", "confidence", "reason", "event_type")},
                       "verification": row.get("verification"), "formal": formal})
    return result


def sentiment_view(events):
    formal = [event for event in events if event["formal"]]
    weighted = [(event["direction"], event["impact"] * event["relevance"] * event["confidence"]) for event in formal]
    denominator = sum(weight for _, weight in weighted)
    return {"score_0_100": round(50 + 50 * sum(direction * weight for direction, weight in weighted) / denominator, 2)
            if denominator else None, "formal_count": len(formal), "context_count": len(events) - len(formal),
            "news": events, "scoring_method": "local-review-v1; A/B only; no lexical/model fallback"}


def industry_matches(event, industry):
    return bool(industry) and (event.get("industry") == industry or industry in (event.get("industries") or []))


def prepare(root, source, target, cutoff, *, allow_short_history=()):
    """Compile real collector exports into immutable review packets; never score."""
    require(not target.exists(), "existing_input_preserved")
    quotes = with_quote_metadata(read(source / "quotes.json"))
    technical = {row["ticker"]: row for row in read(source / "technical.json")["results"]}
    require(set(allow_short_history) <= set(registry(root)), "invalid_short_history_ticker")
    exclusions = {}
    for ticker in allow_short_history:
        reason = short_history_reason(technical.get(ticker, {}))
        require(reason, f"{ticker}: not a proven short-history exclusion")
        exclusions[ticker] = {"reason_code": "USER_APPROVED_SHORT_HISTORY", "reason": reason}
    collections = read(source / "collections.json")["companies"]
    industries = read(source / "industries.json") if (source / "industries.json").is_file() else {}
    decisions = {row["ticker"]: row for row in (read(source / "decisions.json")["decisions"]
                 if (source / "decisions.json").is_file() else opportunity.find_decisions(root))}
    with tempfile.TemporaryDirectory(prefix="local-review-prepare-") as directory, \
            tempfile.TemporaryDirectory(prefix="local-review-state-") as state_directory:
        stage = Path(directory)
        # Frozen read-only evidence workspace: use live canonical state without
        # overwriting the working checkout's generated state or formal authority.
        evidence_root = Path(state_directory)
        if (source / "state.json").is_file():
            write(evidence_root / "data/investment-dashboard/company_state.json", read(source / "state.json"))
            write(stage / "source_state.json", read(source / "state.json"))
            for canonical in registry(root).values():
                destination = safe_path(evidence_root, canonical["current_main_report"])
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(safe_path(root, canonical["current_main_report"]), destination)
        facts_root = evidence_root if (source / "state.json").is_file() else root
        shared = read(source / "shared.json")
        for collection in [*collections.values(), shared]:
            relative = collection["raw_path"]
            require(relative.startswith("raw/"), "raw_path must be under raw/")
            raw = safe_path(source, relative)
            require(file_hash(raw) == collection["raw_sha256"], "source_raw_hash_mismatch")
            destination = safe_path(stage, relative)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(raw, destination)
            for name, expected in collection.get("source_responses", {}).items():
                response = safe_path(source, name)
                require(name.startswith("raw/") and file_hash(response) == expected, "provider_response_hash_mismatch")
                destination = safe_path(stage, name)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(response, destination)
        errors = []
        for ticker, canonical in registry(root).items():
            try:
                decision = copy.deepcopy(decisions[ticker])
                decision["industry"] = industries.get(ticker) or decision.get("industry")
                require(decision["report_path"] == canonical["current_main_report"], "board_canonical_mismatch")
                quote, tech, collection = quotes[ticker], technical[ticker], collections[ticker]
                decision["technical_analysis"] = tech
                facts = opportunity.build_opportunity_input(decision, repo_root=facts_root, sentiment=None, intraday=None, quote=quote)
                facts["raw_events"] = [{**event, "source_id": event["id"]} for event in collection["events"]]
                facts["shared_raw_events"] = [{**event, "source_id": event["id"]} for event in shared["events"]
                                              if industry_matches(event, decision.get("industry"))]
                facts["evidence_reference_catalog"] = opportunity.evidence_reference_catalog(facts)
                facts["input_sha256"] = digest({key: value for key, value in facts.items() if key != "input_sha256"})
                packet = {"ticker": ticker, "company": canonical["company"], "industry": decision.get("industry"),
                          "report_path": canonical["current_main_report"], "report_sha256": canonical["content_sha256"],
                          "quote": quote, "technical": tech, "collection": collection, "facts": facts,
                          "evidence_catalog": opportunity.evidence_reference_catalog(facts),
                          "sentiment_review_plan": {"classify_event_ids": [event["id"] for event in collection["events"]],
                                                    "reuse_event_ids": []}, "opportunity_review_plan": "reevaluate"}
                write(stage / f"{ticker}.json", packet)
            except (ValueError, KeyError, OSError) as error:
                errors.append(f"{ticker}: {error}")
        require(not errors, "\n".join(errors))
        write(stage / "shared.json", shared)
        marker = {"schema_version": 1, "status": "ready", "cutoff": cutoff.isoformat(),
                  "exclusions": exclusions,
                  "tickers": sorted(registry(root)), "authority_hashes": authority_hashes(root),
                  "files": {p.relative_to(stage).as_posix(): file_hash(p) for p in sorted(stage.rglob("*.json"))}}
        write(stage / "ready.json", marker)
        check_bundle(root, stage)
        shutil.copytree(stage, target)
    return {"status": "ready", "companies": len(marker["tickers"]) - len(exclusions),
            "universe_count": len(marker["tickers"]), "skipped_count": len(exclusions), "input_root": str(target)}


def compute_review(root, input_root, reviews_dir, *, live=True):
    marker, packets, shared = check_bundle(root, input_root, live=live)
    require({p.stem for p in reviews_dir.glob("*.json")} == set(packets) | ({"_shared"} if shared["events"] else set()),
            "review_coverage_mismatch")
    if shared["events"]:
        shared_review = read(reviews_dir / "_shared.json")
        require(shared_review.get("input_sha256") == file_hash(input_root / "shared.json"), "shared_review_binding_mismatch")
        shared_events = classify(shared["events"], shared_review["sentiment"])
    else:
        shared_events = []
    companies, scans = [], []
    rank = {"证据不足": 0, "暂不构成当前机会": 0, "临近机会": 1, "当前机会": 2}
    for ticker, packet in packets.items():
        review = read(reviews_dir / f"{ticker}.json")
        require(review.get("input_sha256") == file_hash(input_root / f"{ticker}.json")
                and review.get("ticker") == ticker, f"{ticker}: review_input_binding_mismatch")
        events = classify(packet["collection"]["events"], review.get("sentiment"))
        projected = [event for event in shared_events if industry_matches(event, packet.get("industry"))]
        company_view = sentiment_view(events)
        company_view["formal_sentiment"] = {key: company_view[key] for key in ("score_0_100", "formal_count")}
        company_view["context_sentiment"] = {"score_0_100": None, "context_count": company_view["context_count"]}
        companies.append({"ticker": ticker, "company": packet["company"], "market": "A股", "status": "ok",
                          "data_cutoff": marker["cutoff"], "news_sentiment": company_view,
                          "industry_sentiment": sentiment_view(projected)})
        initial = opportunity.validate_assessment(review.get("initial") or {}, deep=False, facts=packet["facts"])
        final = initial
        challenge = review.get("challenge")
        if rank[initial["opportunity_state"]] > 0:
            require(isinstance(challenge, dict) and challenge.get("decision") in {"confirm", "downgrade", "reject"},
                    f"{ticker}: candidate_challenge_required")
            final = opportunity.validate_assessment(challenge.get("assessment") or {}, deep=False, facts=packet["facts"])
            before, after = rank[initial["opportunity_state"]], rank[final["opportunity_state"]]
            require(after <= before, f"{ticker}: challenge_promotion_forbidden")
            require(challenge["decision"] != "reject" or after == 0, "rejected_candidate_cannot_remain_candidate")
            require(challenge["decision"] != "downgrade" or after < before, "downgrade_must_lower_state")
            require(challenge["decision"] != "confirm" or after == before, "confirm_must_preserve_state")
            if initial["opportunity_state"] == "当前机会":
                material = review.get("material_change") or {}
                formal_ids = {event["id"] for event in events + projected if event["formal"]}
                require(material.get("event_id") in formal_ids and material.get("occurred") is True
                        and material.get("reason"), f"{ticker}: occurred_formal_material_change_required")
        elif challenge:
            raise ValueError(f"{ticker}: unexpected_challenge")
        model = {"status": "ready", "model": "current-page-review", "transport": "local",
                 "generated_at": marker["cutoff"], "assessment": final}
        scans.append({"schema_version": 3, "ticker": ticker, "company": packet["company"], "market": "A股",
                      "report_path": packet["report_path"], "report_sha256": packet["report_sha256"],
                      "input_sha256": review["input_sha256"], "generated_at": marker["cutoff"],
                      "status": "ready", "models": {"current-page-review": model}, "initial": initial,
                      "verification": challenge, "final": model, "union": opportunity.union_result({"local": model}),
                      "input_snapshot": packet["facts"], "evaluation_mode": "current_page_review", "model_request_count": 0})
    sentiment = {"schema_version": 1, "generated_at": marker["cutoff"], "status": "ok", "companies": companies,
                 "shared_industry": sentiment_view(shared_events), "source": "local-daily-review"}
    scan = opportunity.build_scan_payload([], scans, workers=1, expected_scan_count=len(packets), checkpoint=False)
    scan.update(generated_at=marker["cutoff"], source="local-daily-review", initial_request_count=0,
                verification_request_count=0, models=[{"model": "current-page-review", "role": "local_review", "transport": "local"}],
                coverage_note="新闻为采集渠道内的观察结果，不代表穷尽全部披露；没有新闻不等于没有变化。",
                inclusion_rule="当前页面复盘；仅供研究关注，不是买卖指令。")
    scan.update(universe_count=len(marker["tickers"]), skipped_count=len(marker.get("exclusions", {})),
                exclusions=marker.get("exclusions", {}))
    sentiment.update(universe_count=len(marker["tickers"]), skipped_count=scan["skipped_count"], exclusions=scan["exclusions"])
    validation = {"schema_version": 1, "status": "ready", "cutoff": marker["cutoff"], "authority_changes": 0,
                  "authority_hashes": marker["authority_hashes"], "input_sha256": digest(marker),
                  "review_sha256": {p.name: file_hash(p) for p in sorted(reviews_dir.glob("*.json"))},
                  "companies": len(packets), "external_llm_calls": 0,
                  "universe_count": len(marker["tickers"]), "exclusions": marker.get("exclusions", {}),
                  "components": {"sentiment.json": digest(sentiment), "opportunity_scans.json": digest(scan)}}
    return sentiment, scan, validation


def validate(root, input_root, reviews_dir, output_root):
    # Existing validated files are not enough to publish: apply recomputes this.
    sentiment, scans, validation = compute_review(root, input_root, reviews_dir)
    write(output_root / "sentiment.json", sentiment)
    write(output_root / "opportunity_scans.json", scans)
    write(output_root / "validation.json", validation)
    return validation


def apply(root, validated_root):
    transaction = validated_root.parent
    sentiment, scans, validation = compute_review(root, transaction / "input", transaction / "reviews")
    require(validation == read(validated_root / "validation.json"), "validation_changed; revalidate first")
    for name, value in (("sentiment.json", sentiment), ("opportunity_scans.json", scans)):
        require(digest(read(validated_root / name)) == digest(value), f"validated_output_changed: {name}")
    day = timestamp(validation["cutoff"]).date().isoformat()
    destination = root / PUBLISHED / day
    require(not destination.exists(), "dated_publication_already_exists; immutable")
    # Dated files become visible only after the pointer is atomically replaced.
    write(destination / "sentiment.json", sentiment)
    write(destination / "opportunity_scans.json", scans)
    pointer = {**validation, "date": day}
    write(root / PUBLISHED / "latest.json", pointer)
    return {"status": "applied", "date": day, "authority_changes": 0}


def published_components(root):
    pointer = root / PUBLISHED / "latest.json"
    if not pointer.exists():
        return None
    manifest = read(pointer)
    require(manifest.get("status") == "ready" and manifest.get("schema_version") == 1, "invalid_publication_pointer")
    require(re.fullmatch(r"\d{4}-\d{2}-\d{2}", manifest.get("date", "")), "invalid_publication_date")
    result = {}
    for name in ("sentiment.json", "opportunity_scans.json"):
        result[name] = read(root / PUBLISHED / manifest["date"] / name)
        require(digest(result[name]) == manifest["components"][name], "published_component_hash_mismatch")
    # Classification metadata only, no scores or economic judgments. Kept
    # independently so omitted short-history stocks retain their classification.
    mapping_path = root / "data/local-daily-review/industry_mapping.json"
    industries = read(mapping_path).get("companies", {}) if mapping_path.is_file() else {}
    for row in result["sentiment.json"]["companies"]:
        row["industry"] = industries.get(row["ticker"])
    if manifest.get("authority_hashes") != authority_hashes(root) or timestamp(manifest["cutoff"]).astimezone(SHANGHAI).date() != datetime.now(SHANGHAI).date():
        # Preserve historical evidence, but never admit a stale current candidate.
        scans = result["opportunity_scans.json"]
        scans["status"] = "stale"
        scans["current_opportunity_count"] = scans["near_opportunity_count"] = scans["ready_count"] = 0
        scans["stale_count"] = len(scans["scans"])
        for row in scans["scans"]:
            row["status"] = "stale"
            for model in row["models"].values():
                model.update(status="stale", stale_reason="本地复盘日期或权威数据已变化，需重新复核")
            row["union"] = opportunity.union_result(row["models"])
        result["sentiment.json"]["status"] = "stale"
        for row in result["sentiment.json"]["companies"]:
            row["status"] = "stale"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("sync-input", "prepare", "validate", "apply", "status"))
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--runtime-root", type=Path)
    parser.add_argument("--input-root", type=Path)
    parser.add_argument("--reviews-dir", type=Path)
    parser.add_argument("--output-root", type=Path)
    parser.add_argument("--validated-root", type=Path)
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--cutoff", type=timestamp)
    parser.add_argument("--allow-short-history", action="append", default=[], metavar="TICKER",
                        help="explicit user-authorized exclusion, requires actual short-history evidence")
    parser.add_argument("--force", action="store_true", help="all packets already use reevaluate; never bypass validation")
    args = parser.parse_args()
    root = args.repo_root.resolve()
    try:
        if args.command == "sync-input":
            result = sync_input(root, args.runtime_root or root / ".runtime/local-review")
        elif args.command == "prepare":
            require(all((args.source_root, args.input_root, args.cutoff)), "source-root/input-root/cutoff required")
            result = prepare(root, args.source_root, args.input_root, args.cutoff, allow_short_history=args.allow_short_history)
        elif args.command == "validate":
            require(all((args.input_root, args.reviews_dir, args.output_root)), "input/reviews/output paths required")
            result = validate(root, args.input_root, args.reviews_dir, args.output_root)
        elif args.command == "apply":
            require(args.validated_root, "validated-root required")
            result = apply(root, args.validated_root)
        else:
            require(args.input_root, "input-root required")
            marker, packets, _ = check_bundle(root, args.input_root)
            result = {"status": "ready", "companies": len(packets), "cutoff": marker["cutoff"]}
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (ValueError, KeyError, OSError, TypeError, RuntimeError, subprocess.CalledProcessError) as error:
        print(json.dumps({"status": "blocked", "reason": str(error), "published": False}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
