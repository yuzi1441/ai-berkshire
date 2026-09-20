import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import collect_local_review_input as collector
import local_daily_review as local


class CollectorTests(unittest.TestCase):
    def test_missing_response_is_not_successful_empty_collection(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(collector.news, "http_text", return_value='callback({"result":{}})'):
            with self.assertRaisesRegex(ValueError, "not a verified empty"):
                collector.collect_news(Path(directory), "600000.SH", "示例", datetime.now(local.SHANGHAI))

    def test_real_empty_response_preserves_raw_and_hash(self):
        response = 'callback({"result":{"cmsArticleWebOld":[]}})'
        with tempfile.TemporaryDirectory() as directory, patch.object(collector.news, "http_text", return_value=response), \
             patch.object(collector.news, "score_articles", side_effect=AssertionError("must not score")):
            root = Path(directory)
            result = collector.collect_news(root, "600000.SH", "示例", datetime.now(local.SHANGHAI))
            self.assertEqual(result["events"], [])
            self.assertEqual(local.file_hash(root / result["raw_path"]), result["raw_sha256"])
            name = next(iter(result["source_responses"]))
            self.assertEqual(local.read(root / name)["body"], response)
            local.check_collection(result, root, datetime.now(local.SHANGHAI))

    def test_shared_event_reviewed_once_across_industries(self):
        event = {"id": "a", "title": "共同政策", "industry": "电池", "source_tier": "C"}
        result = collector.shared_events([
            {"ticker": "industry:电池", "events": [event]},
            {"ticker": "industry:乘用车", "events": [{**event, "id": "b", "industry": "乘用车", "source_tier": "B"}]},
        ])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["source_tier"], "B")
        self.assertTrue(local.industry_matches(result[0], "电池"))
        self.assertTrue(local.industry_matches(result[0], "乘用车"))
        self.assertFalse(local.industry_matches(result[0], "银行"))


if __name__ == "__main__":
    unittest.main()
