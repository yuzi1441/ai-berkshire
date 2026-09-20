import copy
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import local_daily_review as local


class LocalDailyReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.input = self.root / ".runtime/local-review/test/input"
        self.reviews = self.input.parent / "reviews"
        self.validated = self.input.parent / "validated"
        self.ticker = "600000.SH"
        self.cutoff = datetime.now(local.SHANGHAI).replace(microsecond=0)
        report = self.root / "reports/example/report.md"
        report.parent.mkdir(parents=True)
        report.write_text("# 主报告\n仅研究，不是买卖指令。\n", encoding="utf-8")
        self.canonical = {"company": "示例", "current_main_report": "reports/example/report.md",
                          "content_sha256": local.canonical_registry_sha256(report)}
        local.write(self.root / "data/investment-dashboard/current_reports.json",
                    {"schema_version": 2, "companies": {self.ticker: self.canonical}})
        self.event = {"id": "event-1", "source_grade": "A", "title": "公司发布已签署的订单公告",
                      "published_at": self.cutoff.isoformat(), "url": "https://example.com/announcement"}
        collection = {"ticker": self.ticker, "status": "ok", "collected_at": self.cutoff.isoformat(),
                      "events": [self.event]}
        local.write(self.input / "raw/company.json", collection)
        collection.update(raw_path="raw/company.json", raw_sha256=local.file_hash(self.input / "raw/company.json"))
        shared = {"ticker": "_shared", "status": "ok", "collected_at": self.cutoff.isoformat(), "events": []}
        local.write(self.input / "raw/shared.json", shared)
        shared.update(raw_path="raw/shared.json", raw_sha256=local.file_hash(self.input / "raw/shared.json"))
        local.write(self.input / "shared.json", shared)
        quote = {"ticker": self.ticker, "market": "A股", "currency": "CNY", "price": 10,
                 "data_cutoff": self.cutoff.date().isoformat()}
        facts = {"current_quote": {"price": 10}, "report_path": self.canonical["current_main_report"],
                 "raw_events": [{**self.event, "source_id": self.event["id"]}]}
        self.packet = {"ticker": self.ticker, "company": "示例", "report_path": self.canonical["current_main_report"],
                       "report_sha256": self.canonical["content_sha256"], "quote": quote,
                       "technical": {"ticker": self.ticker, "status": "ready", "publishable": True,
                                     "data_cutoff": quote["data_cutoff"]}, "collection": collection,
                       "facts": facts, "evidence_catalog": local.opportunity.evidence_reference_catalog(facts),
                       "sentiment_review_plan": {"classify_event_ids": ["event-1"], "reuse_event_ids": []},
                       "opportunity_review_plan": "reevaluate"}
        self.save_packet()
        self.review = {"ticker": self.ticker, "input_sha256": local.file_hash(self.input / f"{self.ticker}.json"),
                       "sentiment": [{"event_id": "event-1", "direction": .4, "impact": 3, "confidence": .8,
                                      "relevance": 1, "event_type": "order", "reason": "已签署，规模仍需核对"}],
                       "initial": self.assessment("暂不构成当前机会")}
        self.save_review()
        mock = patch.object(local, "quote_quality", return_value={"eligible": True, "reason": "current"})
        mock.start()
        self.addCleanup(mock.stop)

    def assessment(self, state):
        return {"opportunity_state": state, "opportunity_summary": "需结合订单规模和执行情况复核",
                "why_now": "新公告已披露", "satisfied_conditions": ["订单已签署"], "unmet_conditions": ["规模待核对"],
                "supporting_evidence": ["公告原文"], "risks_or_counterevidence": ["执行不确定"], "confidence": "medium",
                "evidence_refs": [{"type": "news", "source_id": "event-1", "reason": "公司公告"}]}

    def seal(self):
        files = {p.relative_to(self.input).as_posix(): local.file_hash(p) for p in self.input.rglob("*.json")
                 if p.name != "ready.json"}
        local.write(self.input / "ready.json", {"schema_version": 1, "status": "ready", "cutoff": self.cutoff.isoformat(),
                    "tickers": [self.ticker], "authority_hashes": local.authority_hashes(self.root), "files": files})

    def save_packet(self):
        local.write(self.input / f"{self.ticker}.json", self.packet)
        self.seal()

    def save_review(self):
        local.write(self.reviews / f"{self.ticker}.json", self.review)

    def compute(self):
        return local.compute_review(self.root, self.input, self.reviews)

    def test_valid_transaction_and_publication_adapter(self):
        before = local.authority_hashes(self.root)
        local.write(self.root / "data/local-daily-review/industry_mapping.json",
                    {"companies": {self.ticker: "银行Ⅱ"}})
        validation = local.validate(self.root, self.input, self.reviews, self.validated)
        self.assertEqual(validation["companies"], 1)
        local.apply(self.root, self.validated)
        payload = local.published_components(self.root)
        self.assertEqual(payload["sentiment.json"]["companies"][0]["industry"], "银行Ⅱ")
        self.assertEqual(payload["opportunity_scans.json"]["model_request_count"], 0)
        self.assertEqual(before, local.authority_hashes(self.root))
        self.assertEqual(set(p.name for p in (self.root / local.PUBLISHED / self.cutoff.date().isoformat()).iterdir()),
                         {"sentiment.json", "opportunity_scans.json"})

    def test_no_publication_is_noop(self):
        self.assertIsNone(local.published_components(self.root))

    def test_checklist_build_timestamp_is_not_a_semantic_change(self):
        path = self.root / "data/investment-dashboard/checklist_states.json"
        value = {"schema_version": 1, "generated_at": "first", "companies": [{"ticker": self.ticker, "status": "未通过"}]}
        local.write(path, value)
        before = local.authority_hashes(self.root)
        value["generated_at"] = "rebuilt"
        local.write(path, value)
        self.assertEqual(local.authority_hashes(self.root), before)
        value["companies"][0]["status"] = "通过"
        local.write(path, value)
        self.assertNotEqual(local.authority_hashes(self.root), before)

    def test_context_never_contributes_to_formal(self):
        event = {**self.event, "source_grade": "C"}
        rows = local.classify([event], self.review["sentiment"])
        self.assertIsNone(local.sentiment_view(rows)["score_0_100"])
        self.assertEqual(local.sentiment_view(rows)["context_count"], 1)

    def test_important_event_requires_verification(self):
        rows = copy.deepcopy(self.review["sentiment"])
        rows[0]["impact"] = 5
        with self.assertRaisesRegex(ValueError, "verification required"):
            local.classify([self.event], rows)
        rows[0]["verification"] = {"decision": "downgrade", "reason": "影响范围未确认"}
        self.assertFalse(local.classify([self.event], rows)[0]["formal"])

    def test_missing_and_duplicate_classifications_fail(self):
        for rows in ([], self.review["sentiment"] * 2):
            with self.assertRaisesRegex(ValueError, "coverage"):
                local.classify([self.event], rows)

    def test_nan_and_boolean_are_not_scores(self):
        for value in (float("nan"), True, 2):
            rows = copy.deepcopy(self.review["sentiment"])
            rows[0]["direction"] = value
            with self.assertRaises(ValueError):
                local.classify([self.event], rows)

    def test_candidate_needs_challenge(self):
        self.review["initial"] = self.assessment("临近机会")
        self.save_review()
        with self.assertRaisesRegex(ValueError, "candidate_challenge_required"):
            self.compute()

    def test_challenge_cannot_promote(self):
        self.review.update(initial=self.assessment("临近机会"), challenge={"decision": "confirm", "assessment": self.assessment("当前机会")})
        self.save_review()
        with self.assertRaisesRegex(ValueError, "promotion_forbidden"):
            self.compute()

    def test_current_requires_occurred_formal_event(self):
        self.review.update(initial=self.assessment("当前机会"), challenge={"decision": "confirm", "assessment": self.assessment("当前机会")})
        self.save_review()
        with self.assertRaisesRegex(ValueError, "occurred_formal"):
            self.compute()
        self.review["material_change"] = {"event_id": "event-1", "occurred": True, "reason": "订单公告已经发布"}
        self.save_review()
        self.assertEqual(self.compute()[1]["current_opportunity_count"], 1)

    def test_unknown_evidence_rejected(self):
        self.review["initial"]["evidence_refs"][0]["source_id"] = "invented"
        self.save_review()
        with self.assertRaisesRegex(local.opportunity.OpportunityReviewError, "does not exist"):
            self.compute()

    def test_packet_hash_tamper_rejected(self):
        local.write(self.input / f"{self.ticker}.json", {})
        with self.assertRaisesRegex(ValueError, "input_hash_mismatch"):
            self.compute()

    def test_authority_mutation_rejected(self):
        local.write(self.root / "data/investment-dashboard/post_buy_tracking.json", {"changed": True})
        with self.assertRaisesRegex(ValueError, "authority_changed"):
            self.compute()

    def test_old_review_binding_rejected(self):
        self.review["input_sha256"] = "old"
        self.save_review()
        with self.assertRaisesRegex(ValueError, "binding_mismatch"):
            self.compute()

    def test_bad_quote_market_rejected(self):
        self.packet["quote"]["currency"] = "HKD"
        self.save_packet()
        with self.assertRaisesRegex(ValueError, "quote_market_mismatch"):
            self.compute()

    def test_stale_quote_rejected(self):
        with patch.object(local, "quote_quality", return_value={"eligible": False, "reason": "quote_stale"}):
            with self.assertRaisesRegex(ValueError, "quote_stale"):
                self.compute()

    def test_stale_technical_rejected(self):
        self.packet["technical"]["freshness"] = "stale"
        self.save_packet()
        with self.assertRaisesRegex(ValueError, "technical_missing_or_stale"):
            self.compute()

    def test_raw_tampering_cannot_be_fixed_by_marker_alone(self):
        local.write(self.input / "raw/company.json", {"events": []})
        self.seal()
        with self.assertRaisesRegex(ValueError, "raw_collection_hash_mismatch"):
            self.compute()

    def test_stale_collection_rejected(self):
        self.packet["collection"]["collected_at"] = (self.cutoff - timedelta(days=1)).isoformat()
        self.save_packet()
        with self.assertRaisesRegex(ValueError, "raw_collection_stale"):
            self.compute()

    def test_partial_universe_rejected(self):
        marker = local.read(self.input / "ready.json")
        marker["tickers"] = []
        local.write(self.input / "ready.json", marker)
        with self.assertRaisesRegex(ValueError, "incomplete_A_share"):
            self.compute()

    def test_apply_rechecks_reviews_and_preserves_publication_on_failure(self):
        local.validate(self.root, self.input, self.reviews, self.validated)
        self.review["initial"]["why_now"] = "Changed after validation"
        self.save_review()
        with self.assertRaisesRegex(ValueError, "validation_changed"):
            local.apply(self.root, self.validated)
        self.assertFalse((self.root / local.PUBLISHED).exists())

    def test_apply_rejects_tampered_validated_output(self):
        local.validate(self.root, self.input, self.reviews, self.validated)
        local.write(self.validated / "sentiment.json", {})
        with self.assertRaisesRegex(ValueError, "validated_output_changed"):
            local.apply(self.root, self.validated)

    def test_published_hash_tamper_rejected(self):
        local.validate(self.root, self.input, self.reviews, self.validated)
        local.apply(self.root, self.validated)
        local.write(self.root / local.PUBLISHED / self.cutoff.date().isoformat() / "sentiment.json", {})
        with self.assertRaisesRegex(ValueError, "component_hash"):
            local.published_components(self.root)

    def test_authority_change_makes_published_candidates_stale(self):
        self.review.update(initial=self.assessment("临近机会"), challenge={"decision": "confirm", "assessment": self.assessment("临近机会")})
        self.save_review()
        local.validate(self.root, self.input, self.reviews, self.validated)
        local.apply(self.root, self.validated)
        local.write(self.root / "data/investment-dashboard/post_buy_tracking.json", {})
        payload = local.published_components(self.root)["opportunity_scans.json"]
        self.assertEqual(payload["near_opportunity_count"], 0)
        self.assertFalse(payload["scans"][0]["union"]["near_included"])

    def test_path_traversal_forbidden(self):
        for path in ("../secret", "/etc/passwd"):
            with self.assertRaises(ValueError):
                local.safe_path(self.root, path)

    def exclude_short_history(self, *, with_active=True):
        self.packet["technical"].update(publishable=False, analysis={"observations": 108},
                                        warnings=["仅有108个有效交易日，少于200交易日"])
        self.save_packet()
        if with_active:
            registry = local.read(self.root / "data/investment-dashboard/current_reports.json")
            registry["companies"]["600001.SH"] = copy.deepcopy(self.canonical)
            local.write(self.root / "data/investment-dashboard/current_reports.json", registry)
            active = copy.deepcopy(self.packet)
            active["ticker"] = active["quote"]["ticker"] = active["technical"]["ticker"] = "600001.SH"
            active["technical"].update(status="ready", publishable=True)
            collection = active["collection"]
            collection.update(ticker="600001.SH", raw_path="raw/active.json")
            local.write(self.input / "raw/active.json", {k: collection[k] for k in ("ticker", "status", "collected_at", "events")})
            collection["raw_sha256"] = local.file_hash(self.input / "raw/active.json")
            local.write(self.input / "600001.SH.json", active)
        self.seal()
        marker = local.read(self.input / "ready.json")
        marker["tickers"] = sorted(local.registry(self.root))
        marker["exclusions"] = {self.ticker: {"reason_code": "USER_APPROVED_SHORT_HISTORY",
                                             "reason": local.short_history_reason(self.packet["technical"])}}
        local.write(self.input / "ready.json", marker)

    def test_approved_short_history_excluded_not_fabricated(self):
        self.exclude_short_history()
        marker, packets, _ = local.check_bundle(self.root, self.input)
        self.assertEqual(set(packets), {"600001.SH"})
        self.assertEqual(len(marker["tickers"]), 2)
        self.assertIn(self.ticker, marker["exclusions"])

    def test_all_excluded_cannot_publish(self):
        self.exclude_short_history(with_active=False)
        with self.assertRaisesRegex(ValueError, "no_reviewable_companies"):
            local.check_bundle(self.root, self.input)

    def test_short_history_does_not_waive_bad_quote(self):
        self.exclude_short_history()
        with patch.object(local, "quote_quality", return_value={"eligible": False, "reason": "quote_stale"}):
            with self.assertRaisesRegex(ValueError, "quote_stale"):
                local.check_bundle(self.root, self.input)

    def test_short_history_must_be_recent(self):
        self.packet["technical"]["data_cutoff"] = "2000-01-01"
        self.exclude_short_history()
        with self.assertRaisesRegex(ValueError, "short_history_attempt_stale"):
            local.check_bundle(self.root, self.input)

    def test_arbitrary_technical_failure_not_excludable(self):
        self.assertIsNone(local.short_history_reason({"attempt_status": "network_error", "last_error": "timeout"}))
        self.assertIsNone(local.short_history_reason({"publishable": False, "analysis": {"observations": 250},
                                                    "warnings": ["200交易日"]}))
        self.assertIsNotNone(local.short_history_reason({"attempt_status": "insufficient_history",
                         "last_error": "at least 60 valid trading rows are required; found 40"}))

    def test_no_model_requests(self):
        with patch.object(local.opportunity, "model_config", side_effect=AssertionError("API forbidden")), \
             patch.object(local.opportunity, "request_json", side_effect=AssertionError("API forbidden")):
            self.compute()

    def test_canonical_registry_uses_exact_bytes_not_normalized_markdown(self):
        report = self.root / self.canonical["current_main_report"]
        report.write_bytes(b"# report\r\n\r\nKeep original bytes.\r\n")
        sha = local.file_hash(report)
        self.canonical["content_sha256"] = sha
        local.write(self.root / "data/investment-dashboard/current_reports.json",
                    {"schema_version": 2, "companies": {self.ticker: self.canonical}})
        self.packet["report_sha256"] = sha
        self.save_packet()
        self.review["input_sha256"] = local.file_hash(self.input / f"{self.ticker}.json")
        self.save_review()
        self.assertEqual(self.compute()[2]["companies"], 1)

    def test_prepare_compiles_export_without_scoring_or_overwriting(self):
        source = self.root / "source"
        source.mkdir()
        import shutil
        shutil.copytree(self.input / "raw", source / "raw")
        local.write(source / "quotes.json", {"quotes": [self.packet["quote"]]})
        local.write(source / "technical.json", {"results": [self.packet["technical"]]})
        local.write(source / "collections.json", {"companies": {self.ticker: self.packet["collection"]}})
        local.write(source / "shared.json", local.read(self.input / "shared.json"))
        decision = {"ticker": self.ticker, "company": "示例", "report_path": self.packet["report_path"]}
        target = self.root / "prepared"
        with patch.object(local.opportunity, "find_decisions", return_value=[decision]), \
             patch.object(local.opportunity, "build_opportunity_input", return_value=copy.deepcopy(self.packet["facts"])), \
             patch.object(local.opportunity, "model_config", side_effect=AssertionError("model forbidden")):
            self.assertEqual(local.prepare(self.root, source, target, self.cutoff)["companies"], 1)
            self.assertEqual(local.check_bundle(self.root, target)[0]["status"], "ready")
            with self.assertRaisesRegex(ValueError, "preserved"):
                local.prepare(self.root, source, target, self.cutoff)

    def test_sync_preserves_exact_source_bytes(self):
        prefix = local.INPUT_PREFIX + "/"
        files = {prefix + p.relative_to(self.input).as_posix(): p.read_bytes() for p in self.input.rglob("*.json")}
        def git(command, **kwargs):
            if command[1] == "rev-parse":
                return "source-sha\n"
            if command[1] == "ls-tree":
                return "\n".join(files)
            return files[command[-1].split(":", 1)[1]]
        with patch.object(local.subprocess, "run"), patch.object(local.subprocess, "check_output", side_effect=git):
            result = local.sync_input(self.root, self.root / "synced")
        self.assertEqual(result["companies"], 1)
        synced = Path(result["transaction"]) / "input"
        for name, value in files.items():
            self.assertEqual((synced / name[len(prefix):]).read_bytes(), value)


if __name__ == "__main__":
    unittest.main()
