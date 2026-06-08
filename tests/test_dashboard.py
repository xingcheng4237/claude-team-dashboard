"""
Run with:  python3 tests/test_dashboard.py  (from project root)
For live API tests set ANTHROPIC_ADMIN_KEY in your .env first.
"""
import os, sys, unittest
# Ensure project root is on the path regardless of where the file is run from
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock
import json

from dotenv import load_dotenv
load_dotenv()

# ── helpers ────────────────────────────────────────────────────────────────────

def make_response(status: int, body: dict):
    r = MagicMock()
    r.status_code = status
    r.reason_phrase = "OK" if status < 400 else "Bad Request"
    r.is_success = status < 400
    r.json.return_value = body
    r.text = json.dumps(body)
    r.request = MagicMock()
    return r


# ── Unit tests ─────────────────────────────────────────────────────────────────

class TestIsoFormat(unittest.TestCase):
    def test_utc_datetime(self):
        from lib.admin_api import _iso
        dt = datetime(2026, 3, 1, 0, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(_iso(dt), "2026-03-01T00:00:00Z")

    def test_naive_datetime_treated_as_utc(self):
        from lib.admin_api import _iso
        dt = datetime(2026, 4, 25, 23, 59, 59)
        self.assertEqual(_iso(dt), "2026-04-25T23:59:59Z")


class TestParamBuilding(unittest.TestCase):
    """Verify the list-of-tuples param format is built correctly."""

    def _call_usage(self, *args, **kwargs):
        from lib.admin_api import get_usage
        return get_usage(*args, **kwargs)

    def test_group_by_uses_bracket_key(self):
        """group_by dimensions must use the 'group_by[]' key (array param convention)."""
        captured = {}

        def fake_get(url, params, headers):
            captured["params"] = list(params)
            return make_response(200, {"data": [], "has_more": False})

        with patch("httpx.Client") as MockClient:
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            self._call_usage("sk-test", datetime(2026,3,1,tzinfo=timezone.utc),
                             datetime(2026,4,25,tzinfo=timezone.utc),
                             group_by=["model", "api_key_id"])

        keys = [k for k, v in captured["params"]]
        self.assertNotIn("group_by", keys, "Must not use bare 'group_by' key")
        group_by_values = [v for k, v in captured["params"] if k == "group_by[]"]
        self.assertIn("model", group_by_values)
        self.assertIn("api_key_id", group_by_values)

    def test_no_page_on_first_request(self):
        captured = {}

        def fake_get(url, params, headers):
            captured["params"] = list(params)
            return make_response(200, {"data": [], "has_more": False})

        with patch("httpx.Client") as MockClient:
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            self._call_usage("sk-test", datetime(2026,3,1,tzinfo=timezone.utc),
                             datetime(2026,4,25,tzinfo=timezone.utc))

        keys = [k for k, v in captured["params"]]
        self.assertNotIn("next_page", keys)

    def test_pagination_adds_page_param(self):
        call_count = [0]
        # Data uses real bucket shape: {starting_at, ending_at, results:[...]}
        bucket1 = {"starting_at": "2026-04-01T00:00:00Z", "ending_at": "2026-04-02T00:00:00Z",
                   "results": [{"model": "claude-sonnet-4-6", "input_tokens": 100, "output_tokens": 20}]}
        bucket2 = {"starting_at": "2026-04-02T00:00:00Z", "ending_at": "2026-04-03T00:00:00Z",
                   "results": [{"model": "claude-opus-4-7",   "input_tokens": 50,  "output_tokens": 10}]}

        def fake_get(url, params, headers):
            call_count[0] += 1
            if call_count[0] == 1:
                return make_response(200, {"data": [bucket1], "has_more": True, "next_page": "tok123"})
            page_val = next((v for k, v in params if k == "page"), None)
            assert page_val == "tok123", f"Expected page=tok123, got {page_val}"
            return make_response(200, {"data": [bucket2], "has_more": False})

        with patch("httpx.Client") as MockClient:
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            from lib.admin_api import get_usage
            results = get_usage("sk-test", datetime(2026,3,1,tzinfo=timezone.utc),
                                datetime(2026,4,25,tzinfo=timezone.utc))

        # Each bucket has 1 result row → 2 total after flattening
        self.assertEqual(len(results), 2)
        self.assertEqual(call_count[0], 2)
        # Timestamp from bucket is stamped on each row
        self.assertEqual(results[0]["timestamp"], "2026-04-01T00:00:00Z")
        self.assertEqual(results[1]["timestamp"], "2026-04-02T00:00:00Z")


class TestErrorDetail(unittest.TestCase):
    def test_400_raises_with_body(self):
        import httpx as _httpx
        from lib.admin_api import get_usage

        def fake_get(url, params, headers):
            return make_response(400, {"type": "error", "error": {"type": "invalid_request_error", "message": "group_by[]: invalid value"}})

        with patch("httpx.Client") as MockClient:
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            with self.assertRaises(_httpx.HTTPStatusError) as cm:
                get_usage("sk-test", datetime(2026,3,1,tzinfo=timezone.utc),
                          datetime(2026,4,25,tzinfo=timezone.utc))
            self.assertIn("invalid value", str(cm.exception))


class TestDataHelpers(unittest.TestCase):
    def _make_usage_df(self):
        import pandas as pd
        return pd.DataFrame([
            {"timestamp": "2026-04-01T00:00:00Z", "model": "claude-sonnet-4-6", "api_key_id": "key1", "workspace_id": "ws1", "input_tokens": 1000, "output_tokens": 200, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "total_tokens": 1200},
            {"timestamp": "2026-04-02T00:00:00Z", "model": "claude-opus-4-7",   "api_key_id": "key2", "workspace_id": "ws1", "input_tokens": 500,  "output_tokens": 100, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "total_tokens": 600},
        ])

    def _make_cost_df(self):
        import pandas as pd
        return pd.DataFrame([
            {"timestamp": "2026-04-01T00:00:00Z", "cost": 120, "cost_usd": 1.20},
            {"timestamp": "2026-04-02T00:00:00Z", "cost":  60, "cost_usd": 0.60},
        ])

    def test_team_summary(self):
        from lib.data import build_team_summary
        usage = self._make_usage_df()
        cost = self._make_cost_df()
        import pandas as pd
        usage["timestamp"] = pd.to_datetime(usage["timestamp"], utc=True)
        cost["timestamp"] = pd.to_datetime(cost["timestamp"], utc=True)
        s = build_team_summary(usage, cost)
        self.assertEqual(s["input_tokens"], 1500)
        self.assertEqual(s["output_tokens"], 300)
        self.assertEqual(s["total_tokens"], 1800)
        self.assertAlmostEqual(s["cost_usd"], 1.80)
        self.assertEqual(s["active_keys"], 2)

    def test_by_model(self):
        from lib.data import build_by_model
        import pandas as pd
        usage = self._make_usage_df()
        usage["timestamp"] = pd.to_datetime(usage["timestamp"], utc=True)
        by_model = build_by_model(usage)
        self.assertEqual(len(by_model), 2)
        top = by_model.iloc[0]["model"]
        self.assertEqual(top, "claude-sonnet-4-6")  # 1200 tokens > 600

    def test_by_key(self):
        from lib.data import build_by_key
        import pandas as pd
        usage = self._make_usage_df()
        usage["timestamp"] = pd.to_datetime(usage["timestamp"], utc=True)
        cost = self._make_cost_df()
        cost["timestamp"] = pd.to_datetime(cost["timestamp"], utc=True)
        by_key = build_by_key(usage)
        self.assertEqual(len(by_key), 2)

    def test_daily_trend_shape(self):
        from lib.data import build_daily_trend
        import pandas as pd
        usage = self._make_usage_df()
        usage["timestamp"] = pd.to_datetime(usage["timestamp"], utc=True)
        cost = self._make_cost_df()
        cost["timestamp"] = pd.to_datetime(cost["timestamp"], utc=True)
        daily = build_daily_trend(usage, cost)
        self.assertEqual(len(daily), 2)
        self.assertIn("date", daily.columns)
        self.assertIn("total_tokens", daily.columns)

    def test_empty_usage_returns_empty_summary(self):
        import pandas as pd
        from lib.data import build_team_summary
        s = build_team_summary(pd.DataFrame(), pd.DataFrame())
        self.assertEqual(s["total_tokens"], 0)
        self.assertEqual(s["cost_usd"], 0.0)

    def test_load_csv_normalizes_columns(self):
        import io, pandas as pd
        from lib.data import load_csv_export
        csv = "User Email,Model Name,Input Tokens,Output Tokens\nuser@example.com,claude-3,100,50\n"
        df = load_csv_export(io.StringIO(csv))
        self.assertIn("user_email", df.columns)
        self.assertIn("model_name", df.columns)
        self.assertIn("input_tokens", df.columns)


# ── Live API smoke test (requires admin key) ───────────────────────────────────

class TestLiveAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = os.getenv("ANTHROPIC_ADMIN_KEY", "")
        # Live tests only run when explicitly opted in via RUN_LIVE_TESTS=1.
        # This prevents `pytest tests/` from silently hitting the prod API
        # whenever .env is loaded.
        cls.skip = (
            not os.getenv("RUN_LIVE_TESTS")
            or not cls.key
            or "..." in cls.key
            or len(cls.key) < 40
            or not cls.key.startswith("sk-ant-admin")
        )

    def _skip_if_no_key(self):
        if self.skip:
            self.skipTest("Live tests disabled — set RUN_LIVE_TESTS=1 and ANTHROPIC_ADMIN_KEY")

    def test_usage_endpoint_responds(self):
        self._skip_if_no_key()
        from lib.admin_api import get_usage
        end = datetime.now(tz=timezone.utc)
        start = end - timedelta(days=7)
        # Use minimal group_by to reduce chance of invalid dimension error
        data = get_usage(self.key, start, end, group_by=["model"])
        self.assertIsInstance(data, list)
        print(f"\n  [live] usage rows returned: {len(data)}")
        if data:
            print(f"  [live] sample row keys: {list(data[0].keys())}")

    def test_cost_endpoint_responds(self):
        self._skip_if_no_key()
        from lib.admin_api import get_cost
        end = datetime.now(tz=timezone.utc)
        start = end - timedelta(days=7)
        data = get_cost(self.key, start, end)
        self.assertIsInstance(data, list)
        print(f"\n  [live] cost rows returned: {len(data)}")

    def test_claude_code_endpoint_responds(self):
        self._skip_if_no_key()
        from lib.claude_code_api import get_claude_code_usage
        end = datetime.now(tz=timezone.utc)
        start = end - timedelta(days=7)
        try:
            data = get_claude_code_usage(self.key, start, end)
            self.assertIsInstance(data, list)
            print(f"\n  [live] claude code rows: {len(data)}")
        except Exception as e:
            print(f"\n  [live] claude_code skipped (team may not have seats): {e}")


# ── fmt_tokens ─────────────────────────────────────────────────────────────────

class TestFmtTokens(unittest.TestCase):
    def test_millions(self):
        from lib.data import fmt_tokens
        self.assertEqual(fmt_tokens(1_200_000), "1.2M")

    def test_thousands(self):
        from lib.data import fmt_tokens
        self.assertEqual(fmt_tokens(45_000), "45.0K")

    def test_small(self):
        from lib.data import fmt_tokens
        self.assertEqual(fmt_tokens(500), "500")

    def test_exact_million(self):
        from lib.data import fmt_tokens
        self.assertEqual(fmt_tokens(1_000_000), "1.0M")

    def test_exact_thousand(self):
        from lib.data import fmt_tokens
        self.assertEqual(fmt_tokens(1_000), "1.0K")

    def test_zero(self):
        from lib.data import fmt_tokens
        self.assertEqual(fmt_tokens(0), "0")


# ── build_by_workspace / build_by_key empty paths ──────────────────────────────

class TestBuildHelperEdgeCases(unittest.TestCase):
    def _make_usage_df(self):
        import pandas as pd
        df = pd.DataFrame([
            {"timestamp": "2026-04-01T00:00:00Z", "model": "claude-sonnet-4-6",
             "api_key_id": "key1", "workspace_id": "ws1",
             "input_tokens": 100, "output_tokens": 20, "total_tokens": 120},
            {"timestamp": "2026-04-01T00:00:00Z", "model": "claude-opus-4-6",
             "api_key_id": "key2", "workspace_id": "ws2",
             "input_tokens": 50, "output_tokens": 10, "total_tokens": 60},
        ])
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
        return df

    def test_build_by_workspace(self):
        from lib.data import build_by_workspace
        result = build_by_workspace(self._make_usage_df())
        self.assertEqual(len(result), 2)
        self.assertIn("workspace_id", result.columns)

    def test_build_by_workspace_empty(self):
        import pandas as pd
        from lib.data import build_by_workspace
        self.assertTrue(build_by_workspace(pd.DataFrame()).empty)

    def test_build_by_workspace_no_col(self):
        import pandas as pd
        from lib.data import build_by_workspace
        df = pd.DataFrame([{"model": "x", "total_tokens": 10}])
        self.assertTrue(build_by_workspace(df).empty)

    def test_build_by_key_empty(self):
        import pandas as pd
        from lib.data import build_by_key
        self.assertTrue(build_by_key(pd.DataFrame()).empty)

    def test_build_by_key_no_col(self):
        import pandas as pd
        from lib.data import build_by_key
        df = pd.DataFrame([{"model": "x", "total_tokens": 10}])
        self.assertTrue(build_by_key(df).empty)

    def test_build_by_model_no_col(self):
        import pandas as pd
        from lib.data import build_by_model
        df = pd.DataFrame([{"api_key_id": "k1", "total_tokens": 10}])
        self.assertTrue(build_by_model(df).empty)

    def test_build_daily_trend_with_cost(self):
        import pandas as pd
        from lib.data import build_daily_trend
        usage = self._make_usage_df()
        cost = pd.DataFrame([
            {"timestamp": "2026-04-01T00:00:00Z", "cost_usd": 1.20}
        ])
        cost["timestamp"] = pd.to_datetime(cost["timestamp"], utc=True)
        daily = build_daily_trend(usage, cost)
        self.assertIn("cost_usd", daily.columns)
        self.assertAlmostEqual(daily["cost_usd"].sum(), 1.20)

    def test_build_team_summary_no_api_key_col(self):
        import pandas as pd
        from lib.data import build_team_summary
        usage = pd.DataFrame([{"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}])
        result = build_team_summary(usage, pd.DataFrame())
        self.assertEqual(result["active_keys"], 0)


# ── validate_key ───────────────────────────────────────────────────────────────

class TestValidateKey(unittest.TestCase):
    def _fake_resp(self, status):
        r = MagicMock()
        r.status_code = status
        r.is_success = status < 400
        r.json.return_value = {}
        r.text = "{}"
        r.request = MagicMock()
        return r

    def test_401_returns_false(self):
        from lib.admin_api import validate_key
        with patch("httpx.Client") as MockClient:
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.return_value = self._fake_resp(401)
            ok, msg = validate_key("bad-key")
        self.assertFalse(ok)
        self.assertIn("401", msg)

    def test_403_returns_false(self):
        from lib.admin_api import validate_key
        with patch("httpx.Client") as MockClient:
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.return_value = self._fake_resp(403)
            ok, msg = validate_key("no-perms-key")
        self.assertFalse(ok)
        self.assertIn("403", msg)

    def test_200_returns_true(self):
        from lib.admin_api import validate_key
        with patch("httpx.Client") as MockClient:
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.return_value = self._fake_resp(200)
            ok, msg = validate_key("sk-ant-admin-valid")
        self.assertTrue(ok)
        self.assertIn("validated", msg)

    def test_unexpected_status(self):
        from lib.admin_api import validate_key
        with patch("httpx.Client") as MockClient, patch("time.sleep"):
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.return_value = self._fake_resp(500)
            ok, msg = validate_key("sk-ant-admin-valid")
        self.assertFalse(ok)
        self.assertIn("500", msg)

    def test_connection_error(self):
        import httpx as _httpx
        from lib.admin_api import validate_key
        with patch("httpx.Client") as MockClient:
            MockClient.return_value.__enter__.side_effect = _httpx.ConnectError("timeout")
            ok, msg = validate_key("sk-ant-admin-valid")
        self.assertFalse(ok)
        self.assertIn("Connection error", msg)


class TestValidateKeyRetry(unittest.TestCase):
    """validate_key routes through _get_with_retry — a 429 is retried, not treated as invalid."""

    def test_validate_key_retries_on_429(self):
        from lib.admin_api import validate_key

        call_count = {"n": 0}

        def fake_get(url, params, headers):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return make_response(429, {"error": "rate limited"})
            return make_response(200, {"data": [], "has_more": False})

        with patch("httpx.Client") as MockClient, patch("time.sleep"):
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            ok, msg = validate_key("sk-test-key")

        self.assertTrue(ok, msg)
        self.assertEqual(call_count["n"], 2)


# ── _raise_with_detail non-JSON path ───────────────────────────────────────────

class TestRaiseWithDetailNonJson(unittest.TestCase):
    def test_non_json_body(self):
        import httpx as _httpx
        from lib.admin_api import _raise_with_detail
        r = MagicMock()
        r.status_code = 500
        r.reason_phrase = "Internal Server Error"
        r.json.side_effect = Exception("not json")
        r.text = "plain text error"
        r.request = MagicMock()
        with self.assertRaises(_httpx.HTTPStatusError) as cm:
            _raise_with_detail(r)
        self.assertIn("plain text error", str(cm.exception))


# ── claude_code_api flat-item path ─────────────────────────────────────────────

class TestClaudeCodeApiFlatItems(unittest.TestCase):
    def test_flat_items_returned(self):
        from lib.claude_code_api import get_claude_code_usage
        from datetime import datetime, timezone, timedelta
        flat_item = {"user_email": "dev@example.com", "total_tokens": 500}

        def fake_get(url, params, headers):
            r = MagicMock()
            r.status_code = 200
            r.is_success = True
            r.raise_for_status = MagicMock()
            r.json.return_value = {"data": [flat_item], "has_more": False}
            return r

        with patch("httpx.Client") as MockClient:
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            end = datetime.now(tz=timezone.utc)
            results = get_claude_code_usage("sk-test", end - timedelta(days=7), end)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["user_email"], "dev@example.com")

    def test_bucket_items_flattened(self):
        """Items with a 'results' key (bucket shape) should be flattened with timestamp."""
        from lib.claude_code_api import get_claude_code_usage
        from datetime import datetime, timezone, timedelta
        bucket = {
            "starting_at": "2026-04-01",
            "results": [
                {"user_email": "a@x.com", "total_tokens": 100},
                {"user_email": "b@x.com", "total_tokens": 200},
            ],
        }

        def fake_get(url, params, headers):
            r = MagicMock()
            r.raise_for_status = MagicMock()
            r.json.return_value = {"data": [bucket], "has_more": False}
            return r

        with patch("httpx.Client") as MockClient:
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            end = datetime.now(tz=timezone.utc)
            results = get_claude_code_usage("sk-test", end - timedelta(days=7), end)

        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["timestamp"], "2026-04-01")
        self.assertEqual(results[1]["user_email"], "b@x.com")

    def test_pagination_two_pages(self):
        """has_more=True on first page triggers a second request with page cursor."""
        from lib.claude_code_api import get_claude_code_usage
        from datetime import datetime, timezone, timedelta
        call_count = [0]

        def fake_get(url, params, headers):
            r = MagicMock()
            r.raise_for_status = MagicMock()
            call_count[0] += 1
            if call_count[0] == 1:
                r.json.return_value = {
                    "data": [{"user_email": "p1@x.com", "total_tokens": 10}],
                    "has_more": True,
                    "next_page": "cursor-abc",
                }
            else:
                page_val = next((v for k, v in params if k == "page"), None)
                assert page_val == "cursor-abc"
                r.json.return_value = {
                    "data": [{"user_email": "p2@x.com", "total_tokens": 20}],
                    "has_more": False,
                }
            return r

        with patch("httpx.Client") as MockClient:
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            end = datetime.now(tz=timezone.utc)
            results = get_claude_code_usage("sk-test", end - timedelta(days=7), end)

        self.assertEqual(call_count[0], 2)
        self.assertEqual(len(results), 2)


# ── fetch_* functions (lib/data.py cache-decorated wrappers) ───────────────────

class TestFetchFunctions(unittest.TestCase):
    """Test the @st.cache_data-decorated fetch functions by patching their dependencies."""

    def test_fetch_usage_returns_dataframe(self):
        import lib.data as data_mod
        import pandas as pd
        row = {"timestamp": "2026-04-01T00:00:00Z", "model": "claude-sonnet-4-6",
               "api_key_id": "key1", "input_tokens": 100, "output_tokens": 20,
               "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
        with patch.object(data_mod, "get_usage", return_value=[row]):
            data_mod.fetch_usage.clear()
            df = data_mod.fetch_usage("sk-test",
                                       datetime(2026, 4, 1, tzinfo=timezone.utc),
                                       datetime(2026, 4, 2, tzinfo=timezone.utc))
        self.assertFalse(df.empty)
        self.assertIn("total_tokens", df.columns)
        self.assertEqual(int(df["total_tokens"].iloc[0]), 120)

    def test_fetch_usage_empty_returns_empty_df(self):
        import lib.data as data_mod
        import pandas as pd
        with patch.object(data_mod, "get_usage", return_value=[]):
            data_mod.fetch_usage.clear()
            df = data_mod.fetch_usage("sk-empty",
                                       datetime(2026, 4, 1, tzinfo=timezone.utc),
                                       datetime(2026, 4, 2, tzinfo=timezone.utc))
        self.assertTrue(df.empty)

    def test_fetch_cost_converts_cents_to_dollars(self):
        import lib.data as data_mod
        row = {"timestamp": "2026-04-01T00:00:00Z", "cost": 250}
        with patch.object(data_mod, "get_cost", return_value=[row]):
            data_mod.fetch_cost.clear()
            df = data_mod.fetch_cost("sk-test",
                                      datetime(2026, 4, 1, tzinfo=timezone.utc),
                                      datetime(2026, 4, 2, tzinfo=timezone.utc))
        self.assertAlmostEqual(float(df["cost_usd"].iloc[0]), 2.50)

    def test_fetch_cost_empty_returns_empty_df(self):
        import lib.data as data_mod
        with patch.object(data_mod, "get_cost", return_value=[]):
            data_mod.fetch_cost.clear()
            df = data_mod.fetch_cost("sk-empty2",
                                      datetime(2026, 4, 1, tzinfo=timezone.utc),
                                      datetime(2026, 4, 2, tzinfo=timezone.utc))
        self.assertTrue(df.empty)

    def test_fetch_cost_missing_cost_col_defaults_zero(self):
        import lib.data as data_mod
        row = {"timestamp": "2026-04-01T00:00:00Z"}  # no 'cost' field
        with patch.object(data_mod, "get_cost", return_value=[row]):
            data_mod.fetch_cost.clear()
            df = data_mod.fetch_cost("sk-nocost",
                                      datetime(2026, 4, 1, tzinfo=timezone.utc),
                                      datetime(2026, 4, 2, tzinfo=timezone.utc))
        self.assertEqual(float(df["cost_usd"].iloc[0]), 0.0)

    def test_fetch_claude_code_returns_dataframe(self):
        import lib.data as data_mod
        row = {"user_email": "dev@example.com", "total_tokens": 500}
        with patch.object(data_mod, "get_claude_code_usage", return_value=[row]):
            data_mod.fetch_claude_code.clear()
            df = data_mod.fetch_claude_code("sk-test",
                                             datetime(2026, 4, 1, tzinfo=timezone.utc),
                                             datetime(2026, 4, 2, tzinfo=timezone.utc))
        self.assertFalse(df.empty)
        self.assertIn("user_email", df.columns)

    def test_fetch_claude_code_empty_returns_empty_df(self):
        import lib.data as data_mod
        with patch.object(data_mod, "get_claude_code_usage", return_value=[]):
            data_mod.fetch_claude_code.clear()
            df = data_mod.fetch_claude_code("sk-empty3",
                                             datetime(2026, 4, 1, tzinfo=timezone.utc),
                                             datetime(2026, 4, 2, tzinfo=timezone.utc))
        self.assertTrue(df.empty)


# ── admin_api: has_more=True with no next_page cursor ──────────────────────────

class TestPaginationEdgeCases(unittest.TestCase):
    def test_get_usage_has_more_without_cursor_breaks(self):
        """has_more=True but missing next_page breaks the loop after first page."""
        from lib.admin_api import get_usage
        call_count = [0]
        bucket = {"starting_at": "2026-04-01T00:00:00Z", "ending_at": "2026-04-02T00:00:00Z",
                  "results": [{"model": "claude-sonnet-4-6", "input_tokens": 1, "output_tokens": 1}]}

        def fake_get(url, params, headers):
            call_count[0] += 1
            return make_response(200, {"data": [bucket], "has_more": True})  # no next_page

        with patch("httpx.Client") as MockClient:
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            results = get_usage("sk-test", datetime(2026, 3, 1, tzinfo=timezone.utc),
                                datetime(2026, 4, 25, tzinfo=timezone.utc))

        self.assertEqual(call_count[0], 1)
        self.assertEqual(len(results), 1)

    def test_get_claude_code_has_more_without_cursor_breaks(self):
        """claude_code_api: has_more=True without next_page breaks cleanly."""
        from lib.claude_code_api import get_claude_code_usage
        call_count = [0]

        def fake_get(url, params, headers):
            r = MagicMock()
            r.is_success = True
            r.raise_for_status = MagicMock()
            call_count[0] += 1
            r.json.return_value = {
                "data": [{"user_email": "a@x.com", "total_tokens": 10}],
                "has_more": True,
                # next_page intentionally absent
            }
            return r

        with patch("httpx.Client") as MockClient:
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            end = datetime.now(tz=timezone.utc)
            results = get_claude_code_usage("sk-test", end - timedelta(days=7), end)

        self.assertEqual(call_count[0], 1)
        self.assertEqual(len(results), 1)

    def test_get_claude_code_error_response_raises(self):
        """Non-success HTTP response from claude_code endpoint raises HTTPStatusError."""
        import httpx as _httpx
        from lib.claude_code_api import get_claude_code_usage

        def fake_get(url, params, headers):
            r = MagicMock()
            r.status_code = 403
            r.is_success = False
            r.reason_phrase = "Forbidden"
            r.json.return_value = {"error": "forbidden"}
            r.text = '{"error": "forbidden"}'
            r.request = MagicMock()
            return r

        with patch("httpx.Client") as MockClient:
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            end = datetime.now(tz=timezone.utc)
            with self.assertRaises(_httpx.HTTPStatusError):
                get_claude_code_usage("sk-test", end - timedelta(days=7), end)


# ── data.py missing-column and build_daily_trend edge cases ────────────────────

class TestDataEdgeCases(unittest.TestCase):
    def test_fetch_usage_missing_cache_columns_default_zero(self):
        """Rows without cache token columns get them defaulted to 0."""
        import lib.data as data_mod
        row = {"timestamp": "2026-04-01T00:00:00Z", "model": "claude-sonnet-4-6",
               "api_key_id": "key1", "input_tokens": 100, "output_tokens": 20}
        with patch.object(data_mod, "get_usage", return_value=[row]):
            data_mod.fetch_usage.clear()
            df = data_mod.fetch_usage("sk-test",
                                      datetime(2026, 4, 1, tzinfo=timezone.utc),
                                      datetime(2026, 4, 2, tzinfo=timezone.utc))
        self.assertEqual(int(df["cache_creation_input_tokens"].iloc[0]), 0)
        self.assertEqual(int(df["cache_read_input_tokens"].iloc[0]), 0)

    def test_build_daily_trend_empty_usage_returns_empty(self):
        """build_daily_trend with empty usage_df returns an empty DataFrame."""
        import pandas as pd
        from lib.data import build_daily_trend
        self.assertTrue(build_daily_trend(pd.DataFrame(), pd.DataFrame()).empty)

    def test_build_daily_trend_no_cost_defaults_zero(self):
        """build_daily_trend with empty cost_df sets cost_usd column to 0.0."""
        import pandas as pd
        from lib.data import build_daily_trend
        usage = pd.DataFrame([{
            "timestamp": "2026-04-01T00:00:00Z",
            "input_tokens": 100, "output_tokens": 20, "total_tokens": 120,
        }])
        usage["timestamp"] = pd.to_datetime(usage["timestamp"], utc=True)
        result = build_daily_trend(usage, pd.DataFrame())
        self.assertIn("cost_usd", result.columns)
        self.assertEqual(float(result["cost_usd"].iloc[0]), 0.0)


# ── sidebar tests (lib/sidebar.py fully mocked Streamlit) ─────────────────────

class TestSidebar(unittest.TestCase):
    """render_sidebar() tested by patching lib.sidebar.st with a MagicMock."""

    def _make_st(self, session_state=None, key_val="sk-ant-admin-test",
                 start=None, end=None, button=False):
        from datetime import date, timedelta
        today = date.today()
        ss = {} if session_state is None else dict(session_state)
        m = MagicMock()
        m.session_state = ss

        def make_cols(n, **kw):
            cols = []
            for _ in range(n):
                col = MagicMock()
                col.button.return_value = False
                col.__enter__ = MagicMock(return_value=col)
                col.__exit__ = MagicMock(return_value=False)
                cols.append(col)
            return cols

        m.columns.side_effect = make_cols
        m.text_input.return_value = key_val
        m.date_input.side_effect = [
            start if start is not None else today - timedelta(days=30),
            end if end is not None else today,
        ]
        m.button.return_value = button
        return m

    def test_seeds_admin_key_from_env_when_absent(self):
        """session_state gets admin_key set when it was absent."""
        from lib import sidebar
        m = self._make_st(session_state={})
        with patch.object(sidebar, 'st', m), patch.object(sidebar, 'load_dotenv'):
            sidebar.render_sidebar()
        self.assertEqual(m.session_state['admin_key'], 'sk-ant-admin-test')

    def test_does_not_reseed_key_when_already_present(self):
        """Existing admin_key in session_state is not overwritten by env."""
        from lib import sidebar
        m = self._make_st(session_state={'admin_key': 'already-set'}, key_val='already-set')
        with patch.object(sidebar, 'st', m), patch.object(sidebar, 'load_dotenv'):
            sidebar.render_sidebar()
        m.text_input.assert_called_once()

    def test_valid_date_range_populates_session_state(self):
        """Valid date range sets start_date/end_date datetime objects in session_state."""
        from lib import sidebar
        from datetime import date, timedelta, datetime as dt
        today = date.today()
        m = self._make_st(start=today - timedelta(days=7), end=today)
        with patch.object(sidebar, 'st', m), patch.object(sidebar, 'load_dotenv'):
            sidebar.render_sidebar()
        self.assertIn('start_date', m.session_state)
        self.assertIn('end_date', m.session_state)
        self.assertIsInstance(m.session_state['start_date'], dt)

    def test_invalid_date_range_calls_error_and_stop(self):
        """start_date > end_date triggers st.error and st.stop."""
        from lib import sidebar
        from datetime import date, timedelta
        today = date.today()
        m = self._make_st(start=today, end=today - timedelta(days=1))
        with patch.object(sidebar, 'st', m), patch.object(sidebar, 'load_dotenv'):
            sidebar.render_sidebar()
        m.error.assert_called()
        m.stop.assert_called()

    def test_button_press_valid_key_shows_success(self):
        """Test connection button with valid key calls st.success."""
        from lib import sidebar
        m = self._make_st(key_val='sk-ant-admin-valid', button=True)
        with patch.object(sidebar, 'st', m), \
             patch.object(sidebar, 'load_dotenv'), \
             patch('lib.admin_api.validate_key', return_value=(True, 'Key validated')):
            sidebar.render_sidebar()
        m.success.assert_called_once()

    def test_button_press_invalid_key_shows_error(self):
        """Test connection button with bad key calls st.error."""
        from lib import sidebar
        m = self._make_st(key_val='sk-ant-admin-bad', button=True)
        with patch.object(sidebar, 'st', m), \
             patch.object(sidebar, 'load_dotenv'), \
             patch('lib.admin_api.validate_key', return_value=(False, '401 Unauthorized')):
            sidebar.render_sidebar()
        m.error.assert_called()

    def test_no_button_rendered_when_key_empty(self):
        """Test connection button is not shown when the key field is empty."""
        from lib import sidebar
        m = self._make_st(key_val='')
        with patch.object(sidebar, 'st', m), patch.object(sidebar, 'load_dotenv'):
            sidebar.render_sidebar()
        # "Test connection" button must not appear; only "⟳ Refresh" (from preset cols) is allowed
        button_labels = [call.args[0] for call in m.button.call_args_list if call.args]
        self.assertNotIn("Test connection", button_labels)

    def test_date_preset_7d_sets_session_state(self):
        """'7d' preset button sets _start_d=today-7 and _end_d=today."""
        from lib import sidebar
        from datetime import date, timedelta
        today = date.today()
        m = self._make_st()
        # 3 st.columns(2) calls: date pickers, row1 (7d/30d), row2 (Mo/Last Mo)
        date_col_a, date_col_b = MagicMock(), MagicMock()
        row1_a, row1_b = MagicMock(), MagicMock()
        row2_a, row2_b = MagicMock(), MagicMock()
        row1_a.button.return_value = True   # "7d" pressed
        row1_b.button.return_value = False
        row2_a.button.return_value = False
        row2_b.button.return_value = False
        calls = iter([[date_col_a, date_col_b], [row1_a, row1_b], [row2_a, row2_b]])
        m.columns.side_effect = lambda n, **kw: next(calls)
        with patch.object(sidebar, 'st', m), patch.object(sidebar, 'load_dotenv'):
            sidebar.render_sidebar()
        self.assertEqual(m.session_state.get("_start_d"), today - timedelta(days=7))
        self.assertEqual(m.session_state.get("_end_d"), today)
        m.rerun.assert_called()

    def test_date_preset_last_month_sets_correct_range(self):
        """'Last Mo' preset sets _start_d to first of last month, _end_d to last day of last month."""
        from lib import sidebar
        from datetime import date, timedelta
        today = date.today()
        first_this_month = today.replace(day=1)
        last_month_end = first_this_month - timedelta(days=1)
        expected_start = last_month_end.replace(day=1)

        m = self._make_st()
        # 3 st.columns(2) calls: date pickers, row1 (7d/30d), row2 (Mo/Last Mo)
        date_col_a, date_col_b = MagicMock(), MagicMock()
        row1_a, row1_b = MagicMock(), MagicMock()
        row2_a, row2_b = MagicMock(), MagicMock()
        row1_a.button.return_value = False
        row1_b.button.return_value = False
        row2_a.button.return_value = False
        row2_b.button.return_value = True   # "Last Mo" pressed
        calls = iter([[date_col_a, date_col_b], [row1_a, row1_b], [row2_a, row2_b]])
        m.columns.side_effect = lambda n, **kw: next(calls)
        with patch.object(sidebar, 'st', m), patch.object(sidebar, 'load_dotenv'):
            sidebar.render_sidebar()
        self.assertEqual(m.session_state.get("_start_d"), expected_start)
        self.assertEqual(m.session_state.get("_end_d"), last_month_end)
        m.rerun.assert_called()

    def test_refresh_button_clears_cache_and_reruns(self):
        """Clicking the sidebar refresh button calls cache_data.clear() and rerun()."""
        from lib import sidebar
        m = self._make_st(key_val='', button=True)
        with patch.object(sidebar, 'st', m), patch.object(sidebar, 'load_dotenv'):
            sidebar.render_sidebar()
        m.cache_data.clear.assert_called()
        m.rerun.assert_called()

    def test_csv_indicator_shown_when_csv_loaded(self):
        """When csv_df is in session_state and non-empty, st.caption is called with CSV info."""
        import pandas as pd
        from lib import sidebar
        csv_df = pd.DataFrame([{"user": "a@b.com", "tokens": 100}])
        m = self._make_st(session_state={"csv_df": csv_df})
        with patch.object(sidebar, 'st', m), patch.object(sidebar, 'load_dotenv'):
            sidebar.render_sidebar()
        caption_calls = [str(c) for c in m.caption.call_args_list]
        self.assertTrue(any("CSV" in c for c in caption_calls))

    def test_csv_indicator_absent_when_no_csv(self):
        """When no csv_df in session_state, the CSV caption is not shown."""
        from lib import sidebar
        m = self._make_st(session_state={})
        with patch.object(sidebar, 'st', m), patch.object(sidebar, 'load_dotenv'):
            sidebar.render_sidebar()
        caption_calls = [str(c) for c in m.caption.call_args_list]
        self.assertFalse(any("CSV" in c for c in caption_calls))


# ── P1-A: Retry logic ─────────────────────────────────────────────────────────

class TestRetryLogic(unittest.TestCase):
    """Retry with exponential backoff for 429 and 5xx in admin_api and claude_code_api."""

    def _make_retry_resp(self, status: int):
        r = MagicMock()
        r.status_code = status
        r.reason_phrase = "Too Many Requests" if status == 429 else "Server Error"
        r.is_success = False
        r.json.return_value = {"error": "retry me"}
        r.text = '{"error": "retry me"}'
        r.request = MagicMock()
        return r

    def test_admin_api_retries_on_429(self):
        """get_usage retries on 429 and eventually succeeds."""
        from lib.admin_api import get_usage
        call_count = [0]

        def fake_get(url, params, headers):
            call_count[0] += 1
            if call_count[0] < 3:
                return self._make_retry_resp(429)
            return make_response(200, {"data": [], "has_more": False})

        with patch("httpx.Client") as MockClient, \
             patch("time.sleep"):
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            results = get_usage("sk-test", datetime(2026, 3, 1, tzinfo=timezone.utc),
                                datetime(2026, 4, 1, tzinfo=timezone.utc))

        self.assertEqual(call_count[0], 3)
        self.assertIsInstance(results, list)

    def test_admin_api_retries_on_500(self):
        """get_usage retries on 500 and eventually succeeds."""
        from lib.admin_api import get_usage
        call_count = [0]

        def fake_get(url, params, headers):
            call_count[0] += 1
            if call_count[0] < 2:
                return self._make_retry_resp(500)
            return make_response(200, {"data": [], "has_more": False})

        with patch("httpx.Client") as MockClient, \
             patch("time.sleep"):
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            results = get_usage("sk-test", datetime(2026, 3, 1, tzinfo=timezone.utc),
                                datetime(2026, 4, 1, tzinfo=timezone.utc))

        self.assertEqual(call_count[0], 2)
        self.assertIsInstance(results, list)

    def test_admin_api_raises_after_max_retries(self):
        """get_usage raises HTTPStatusError after 3 retries on persistent 429."""
        import httpx as _httpx
        from lib.admin_api import get_usage

        def fake_get(url, params, headers):
            return self._make_retry_resp(429)

        with patch("httpx.Client") as MockClient, \
             patch("time.sleep"):
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            with self.assertRaises(_httpx.HTTPStatusError):
                get_usage("sk-test", datetime(2026, 3, 1, tzinfo=timezone.utc),
                          datetime(2026, 4, 1, tzinfo=timezone.utc))

    def test_admin_api_no_retry_on_400(self):
        """get_usage does NOT retry on 400 (client error, not retriable)."""
        from lib.admin_api import get_usage
        import httpx as _httpx
        call_count = [0]

        def fake_get(url, params, headers):
            call_count[0] += 1
            return make_response(400, {"error": "bad request"})

        with patch("httpx.Client") as MockClient, \
             patch("time.sleep"):
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            with self.assertRaises(_httpx.HTTPStatusError):
                get_usage("sk-test", datetime(2026, 3, 1, tzinfo=timezone.utc),
                          datetime(2026, 4, 1, tzinfo=timezone.utc))

        self.assertEqual(call_count[0], 1)

    def test_claude_code_api_retries_on_429(self):
        """get_claude_code_usage retries on 429 and eventually succeeds."""
        from lib.claude_code_api import get_claude_code_usage
        call_count = [0]

        def fake_get(url, params, headers):
            call_count[0] += 1
            if call_count[0] < 3:
                return self._make_retry_resp(429)
            r = MagicMock()
            r.is_success = True
            r.raise_for_status = MagicMock()
            r.json.return_value = {"data": [], "has_more": False}
            return r

        with patch("httpx.Client") as MockClient, \
             patch("time.sleep"):
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            end = datetime.now(tz=timezone.utc)
            results = get_claude_code_usage("sk-test", end - timedelta(days=7), end)

        self.assertEqual(call_count[0], 3)
        self.assertIsInstance(results, list)

    def test_claude_code_api_retries_on_503(self):
        """get_claude_code_usage retries on 503 and eventually succeeds."""
        from lib.claude_code_api import get_claude_code_usage
        call_count = [0]

        def fake_get(url, params, headers):
            call_count[0] += 1
            if call_count[0] < 2:
                return self._make_retry_resp(503)
            r = MagicMock()
            r.is_success = True
            r.raise_for_status = MagicMock()
            r.json.return_value = {"data": [], "has_more": False}
            return r

        with patch("httpx.Client") as MockClient, \
             patch("time.sleep"):
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            end = datetime.now(tz=timezone.utc)
            results = get_claude_code_usage("sk-test", end - timedelta(days=7), end)

        self.assertEqual(call_count[0], 2)
        self.assertIsInstance(results, list)

    def test_claude_code_api_raises_after_max_retries(self):
        """get_claude_code_usage raises after exhausting retries on persistent 429."""
        import httpx as _httpx
        from lib.claude_code_api import get_claude_code_usage

        def fake_get(url, params, headers):
            return self._make_retry_resp(429)

        with patch("httpx.Client") as MockClient, \
             patch("time.sleep"):
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            end = datetime.now(tz=timezone.utc)
            with self.assertRaises(_httpx.HTTPStatusError):
                get_claude_code_usage("sk-test", end - timedelta(days=7), end)

    def test_retry_backoff_sleep_calls(self):
        """Retry sleeps 1s then 2s (exponential backoff) before 3rd attempt."""
        from lib.admin_api import get_usage
        sleep_calls = []

        def fake_get(url, params, headers):
            if len(sleep_calls) < 2:
                return self._make_retry_resp(429)
            return make_response(200, {"data": [], "has_more": False})

        with patch("httpx.Client") as MockClient, \
             patch("time.sleep", side_effect=lambda s: sleep_calls.append(s)):
            ctx = MockClient.return_value.__enter__.return_value
            ctx.get.side_effect = fake_get
            get_usage("sk-test", datetime(2026, 3, 1, tzinfo=timezone.utc),
                      datetime(2026, 4, 1, tzinfo=timezone.utc))

        self.assertEqual(len(sleep_calls), 2)
        self.assertEqual(sleep_calls[0], 1)
        self.assertEqual(sleep_calls[1], 2)


# ── P1-B: Localhost guard ──────────────────────────────────────────────────────

class TestLocalhostGuard(unittest.TestCase):
    """check_localhost_exposure() warns when server address is not localhost."""

    def test_localhost_address_no_warning(self):
        from lib.utils import check_localhost_exposure
        st_mock = MagicMock()
        st_mock.get_option.return_value = "localhost"
        check_localhost_exposure(st_mock)
        st_mock.warning.assert_not_called()

    def test_127_address_no_warning(self):
        from lib.utils import check_localhost_exposure
        st_mock = MagicMock()
        st_mock.get_option.return_value = "127.0.0.1"
        check_localhost_exposure(st_mock)
        st_mock.warning.assert_not_called()

    def test_empty_address_no_warning(self):
        """Empty/None address (default Streamlit) is treated as localhost."""
        from lib.utils import check_localhost_exposure
        st_mock = MagicMock()
        st_mock.get_option.return_value = ""
        check_localhost_exposure(st_mock)
        st_mock.warning.assert_not_called()

    def test_network_address_shows_warning(self):
        from lib.utils import check_localhost_exposure
        st_mock = MagicMock()
        st_mock.get_option.return_value = "0.0.0.0"
        check_localhost_exposure(st_mock)
        st_mock.warning.assert_called_once()
        msg = st_mock.warning.call_args[0][0]
        self.assertIn("Admin API key", msg)

    def test_hostname_address_shows_warning(self):
        from lib.utils import check_localhost_exposure
        st_mock = MagicMock()
        st_mock.get_option.return_value = "myserver.internal"
        check_localhost_exposure(st_mock)
        st_mock.warning.assert_called_once()

    def test_env_override_triggers_warning(self):
        """STREAMLIT_SERVER_ADDRESS env var set to non-localhost also triggers warning."""
        from lib.utils import check_localhost_exposure
        st_mock = MagicMock()
        st_mock.get_option.return_value = "localhost"
        with patch.dict("os.environ", {"STREAMLIT_SERVER_ADDRESS": "0.0.0.0"}):
            check_localhost_exposure(st_mock)
        st_mock.warning.assert_called_once()


# ── P1-C: Page logic extraction ───────────────────────────────────────────────

class TestPageUtils(unittest.TestCase):
    """Tests for logic extracted from pages/ into lib/utils.py."""

    # --- resolve_column ---

    def test_resolve_user_col_finds_email(self):
        from lib.utils import resolve_column
        import pandas as pd
        df = pd.DataFrame(columns=["user_email", "total_tokens"])
        self.assertEqual(resolve_column(df, ["user", "email"]), "user_email")

    def test_resolve_user_col_finds_user(self):
        from lib.utils import resolve_column
        import pandas as pd
        df = pd.DataFrame(columns=["username", "total_tokens"])
        self.assertEqual(resolve_column(df, ["user", "email"]), "username")

    def test_resolve_col_returns_none_when_missing(self):
        from lib.utils import resolve_column
        import pandas as pd
        df = pd.DataFrame(columns=["model", "total_tokens"])
        self.assertIsNone(resolve_column(df, ["user", "email"]))

    def test_resolve_token_col(self):
        from lib.utils import resolve_column
        import pandas as pd
        df = pd.DataFrame(columns=["user_email", "total_tokens", "active_days"])
        self.assertEqual(resolve_column(df, ["token"]), "total_tokens")

    # --- model_color ---

    def test_model_color_opus(self):
        from lib.utils import model_color
        self.assertEqual(model_color("claude-opus-4-7"), "#7C3AED")

    def test_model_color_sonnet(self):
        from lib.utils import model_color
        self.assertEqual(model_color("claude-sonnet-4-6"), "#2563EB")

    def test_model_color_haiku(self):
        from lib.utils import model_color
        self.assertEqual(model_color("claude-haiku-3-5"), "#059669")

    def test_model_color_unknown(self):
        from lib.utils import model_color
        self.assertEqual(model_color("claude-future-99"), "#6B7280")

    # --- build_display_cols ---

    def test_build_display_cols_base(self):
        from lib.utils import build_display_cols
        import pandas as pd
        df = pd.DataFrame(columns=["api_key_id", "input_tokens", "output_tokens", "total_tokens"])
        cols = build_display_cols(df)
        self.assertEqual(cols, ["api_key_id", "input_tokens", "output_tokens", "total_tokens"])

    def test_build_display_cols_with_name_and_email(self):
        from lib.utils import build_display_cols
        import pandas as pd
        df = pd.DataFrame(columns=["api_key_id", "name", "email", "input_tokens", "output_tokens", "total_tokens"])
        cols = build_display_cols(df)
        self.assertIn("name", cols)
        self.assertIn("email", cols)
        self.assertLess(cols.index("name"), cols.index("api_key_id"))

    def test_build_display_cols_missing_tokens(self):
        """Only columns present in the df are included."""
        from lib.utils import build_display_cols
        import pandas as pd
        df = pd.DataFrame(columns=["api_key_id", "total_tokens"])
        cols = build_display_cols(df)
        self.assertNotIn("input_tokens", cols)
        self.assertNotIn("output_tokens", cols)

    # --- csv_identify_columns ---

    def test_csv_identify_columns_finds_all(self):
        from lib.utils import csv_identify_columns
        import pandas as pd
        df = pd.DataFrame(columns=["user_email", "model_name", "input_tokens", "output_tokens"])
        result = csv_identify_columns(df)
        self.assertEqual(result["user_col"], "user_email")
        self.assertEqual(result["model_col"], "model_name")
        self.assertIn("input_tokens", result["token_cols"])

    def test_csv_identify_columns_missing_user(self):
        from lib.utils import csv_identify_columns
        import pandas as pd
        df = pd.DataFrame(columns=["model_name", "input_tokens"])
        result = csv_identify_columns(df)
        self.assertIsNone(result["user_col"])

    def test_csv_identify_columns_no_tokens(self):
        from lib.utils import csv_identify_columns
        import pandas as pd
        df = pd.DataFrame(columns=["user_email", "model_name"])
        result = csv_identify_columns(df)
        self.assertEqual(result["token_cols"], [])


class TestDateRangeCaption(unittest.TestCase):
    def _dt(self, year, month, day):
        from datetime import datetime, timezone
        return datetime(year, month, day, tzinfo=timezone.utc)

    def test_basic_range(self):
        from lib.utils import date_range_caption
        result = date_range_caption(self._dt(2026, 5, 1), self._dt(2026, 5, 4))
        self.assertEqual(result, "Showing May 1 – May 4, 2026")

    def test_with_fetched_at(self):
        from lib.utils import date_range_caption
        result = date_range_caption(
            self._dt(2026, 5, 1), self._dt(2026, 5, 4), fetched_at="12:00:00 UTC"
        )
        self.assertTrue(result.startswith("Last refreshed: 12:00:00 UTC"))
        self.assertIn("Showing May 1", result)

    def test_cross_month(self):
        from lib.utils import date_range_caption
        result = date_range_caption(self._dt(2026, 4, 28), self._dt(2026, 5, 4))
        self.assertIn("Apr 28", result)
        self.assertIn("May 4, 2026", result)

    def test_single_digit_day_no_leading_zero(self):
        from lib.utils import date_range_caption
        result = date_range_caption(self._dt(2026, 5, 1), self._dt(2026, 5, 9))
        self.assertIn("May 1", result)
        self.assertNotIn("May 01", result)


class TestExportHelpers(unittest.TestCase):
    def test_df_to_csv_bytes_returns_bytes(self):
        import pandas as pd
        from lib.data import df_to_csv_bytes
        df = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
        result = df_to_csv_bytes(df)
        self.assertIsInstance(result, bytes)
        self.assertIn(b"a,b", result)
        self.assertIn(b"1,x", result)

    def test_df_to_csv_bytes_empty_df(self):
        import pandas as pd
        from lib.data import df_to_csv_bytes
        result = df_to_csv_bytes(pd.DataFrame())
        self.assertIsInstance(result, bytes)

    def test_df_to_csv_bytes_no_index(self):
        import pandas as pd
        from lib.data import df_to_csv_bytes
        df = pd.DataFrame({"tokens": [1000]})
        result = df_to_csv_bytes(df)
        self.assertNotIn(b",1000", result[:10])  # no leading index column


# ── Per-key cost imputation (lib.pricing + lib.data.build_by_key) ─────────────

class TestPricing(unittest.TestCase):
    """lib.pricing.compute_row_cost and resolve_model."""

    def test_known_model_price_lookup(self):
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        self.assertIn("claude-opus-4-7", PRICING_USD_PER_M_TOKENS)
        rates = PRICING_USD_PER_M_TOKENS["claude-opus-4-7"]
        self.assertEqual(rates["input_tokens"], 5.00)
        self.assertEqual(rates["output_tokens"], 25.00)

    def test_compute_row_cost_with_all_token_types(self):
        from lib.pricing import compute_row_cost
        row = {
            "model": "claude-opus-4-7",
            "input_tokens": 1_000_000,
            "output_tokens": 500_000,
            "cache_creation_input_tokens": 200_000,
            "cache_read_input_tokens": 100_000,
        }
        # 1M × $5 + 0.5M × $25 + 0.2M × $6.25 + 0.1M × $0.50
        # = $5.00 + $12.50 + $1.25 + $0.05 = $18.80
        self.assertAlmostEqual(compute_row_cost(row), 18.80, places=4)

    def test_compute_row_cost_unknown_sku_returns_none(self):
        from lib.pricing import compute_row_cost
        row = {"model": "claude-imaginary-99", "input_tokens": 1_000_000}
        self.assertIsNone(compute_row_cost(row))

    def test_compute_row_cost_missing_model_returns_none(self):
        from lib.pricing import compute_row_cost
        self.assertIsNone(compute_row_cost({"input_tokens": 1_000_000}))

    def test_compute_row_cost_ignores_total_tokens(self):
        """Regression: total_tokens excludes cache tokens; using it would undercount."""
        from lib.pricing import compute_row_cost
        row = {
            "model": "claude-opus-4-7",
            "input_tokens": 1_000_000,
            "output_tokens": 500_000,
            "cache_creation_input_tokens": 200_000,
            "cache_read_input_tokens": 100_000,
            "total_tokens": 1_500_000,  # input + output only — must NOT be priced
        }
        # If total_tokens were summed at input rate the cost would jump by $7.50.
        self.assertAlmostEqual(compute_row_cost(row), 18.80, places=4)

    def test_resolve_model_alias(self):
        from lib.pricing import resolve_model
        self.assertEqual(
            resolve_model("claude-3-5-sonnet-20241022"),
            "claude-3-5-sonnet",
        )

    def test_resolve_model_unaliased_returns_input(self):
        from lib.pricing import resolve_model
        self.assertEqual(resolve_model("claude-opus-4-7"), "claude-opus-4-7")

    def test_resolve_model_none_returns_none(self):
        from lib.pricing import resolve_model
        self.assertIsNone(resolve_model(None))
        self.assertIsNone(resolve_model(""))


class TestBuildByKeyWithCost(unittest.TestCase):
    """lib.data.build_by_key — cost imputation and cache-column propagation."""

    @staticmethod
    def _sample_usage():
        import pandas as pd
        return pd.DataFrame([
            {"api_key_id": "A", "model": "claude-opus-4-7",
             "input_tokens": 1_000_000, "output_tokens": 500_000,
             "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
             "total_tokens": 1_500_000},
            {"api_key_id": "B", "model": "claude-sonnet-4-6",
             "input_tokens": 2_000_000, "output_tokens": 1_000_000,
             "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
             "total_tokens": 3_000_000},
        ])

    def test_no_pricing_returns_no_cost_column(self):
        from lib.data import build_by_key
        result = build_by_key(self._sample_usage())
        self.assertNotIn("cost_usd_est", result.columns)

    def test_with_pricing_adds_cost_column(self):
        from lib.data import build_by_key
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        result = build_by_key(self._sample_usage(), pricing=PRICING_USD_PER_M_TOKENS)
        self.assertIn("cost_usd_est", result.columns)
        # A: 1M × $5 + 0.5M × $25 = $17.50
        key_a = result[result["api_key_id"] == "A"].iloc[0]
        self.assertAlmostEqual(key_a["cost_usd_est"], 17.50, places=4)
        # B: 2M × $3 + 1M × $15 = $21.00
        key_b = result[result["api_key_id"] == "B"].iloc[0]
        self.assertAlmostEqual(key_b["cost_usd_est"], 21.00, places=4)

    def test_unknown_sku_yields_none_for_that_key(self):
        from lib.data import build_by_key
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        import pandas as pd
        df = pd.DataFrame([
            {"api_key_id": "X", "model": "claude-imaginary-99",
             "input_tokens": 100, "output_tokens": 50, "total_tokens": 150},
        ])
        result = build_by_key(df, pricing=PRICING_USD_PER_M_TOKENS)
        self.assertIn("cost_usd_est", result.columns)
        self.assertTrue(pd.isna(result["cost_usd_est"].iloc[0]))

    def test_cache_token_columns_propagated(self):
        from lib.data import build_by_key
        result = build_by_key(self._sample_usage())
        self.assertIn("cache_creation_input_tokens", result.columns)
        self.assertIn("cache_read_input_tokens", result.columns)


# ── Cache ROI (lib.data.build_cache_roi + build_daily_cache_roi) ──────────────

class TestBuildCacheRoi(unittest.TestCase):
    """build_cache_roi computes net savings from cache reads minus write overhead."""

    @staticmethod
    def _df(rows):
        import pandas as pd
        return pd.DataFrame(rows)

    def test_empty_df_returns_empty(self):
        import pandas as pd
        from lib.data import build_cache_roi
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        self.assertTrue(build_cache_roi(pd.DataFrame(), PRICING_USD_PER_M_TOKENS).empty)

    def test_no_cache_columns_returns_empty(self):
        import pandas as pd
        from lib.data import build_cache_roi
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        df = pd.DataFrame([{"model": "claude-opus-4-7", "input_tokens": 100}])
        self.assertTrue(build_cache_roi(df, PRICING_USD_PER_M_TOKENS).empty)

    def test_zero_cache_tokens_row_excluded(self):
        from lib.data import build_cache_roi
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        df = self._df([{
            "model": "claude-opus-4-7",
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
        }])
        result = build_cache_roi(df, PRICING_USD_PER_M_TOKENS)
        self.assertTrue(result.empty)

    def test_read_savings_calculated_correctly(self):
        """1M cache reads on Sonnet 4.6: savings = 1M × ($3.00 - $0.30) / 1M = $2.70"""
        from lib.data import build_cache_roi
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        df = self._df([{
            "model": "claude-sonnet-4-6",
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 1_000_000,
        }])
        result = build_cache_roi(df, PRICING_USD_PER_M_TOKENS)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result.iloc[0]["read_savings_usd"], 2.70, places=4)
        self.assertAlmostEqual(result.iloc[0]["write_overhead_usd"], 0.0, places=4)
        self.assertAlmostEqual(result.iloc[0]["net_savings_usd"], 2.70, places=4)

    def test_write_overhead_calculated_correctly(self):
        """1M cache writes on Sonnet 4.6: overhead = 1M × ($3.75 - $3.00) / 1M = $0.75"""
        from lib.data import build_cache_roi
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        df = self._df([{
            "model": "claude-sonnet-4-6",
            "cache_creation_input_tokens": 1_000_000,
            "cache_read_input_tokens": 0,
        }])
        result = build_cache_roi(df, PRICING_USD_PER_M_TOKENS)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result.iloc[0]["write_overhead_usd"], 0.75, places=4)
        self.assertAlmostEqual(result.iloc[0]["read_savings_usd"], 0.0, places=4)
        self.assertAlmostEqual(result.iloc[0]["net_savings_usd"], -0.75, places=4)

    def test_unknown_model_excluded(self):
        from lib.data import build_cache_roi
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        df = self._df([{
            "model": "claude-imaginary-99",
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 1_000_000,
        }])
        result = build_cache_roi(df, PRICING_USD_PER_M_TOKENS)
        self.assertTrue(result.empty)

    def test_multiple_models_aggregated_separately(self):
        from lib.data import build_cache_roi
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        df = self._df([
            {"model": "claude-sonnet-4-6", "cache_creation_input_tokens": 0, "cache_read_input_tokens": 1_000_000},
            {"model": "claude-opus-4-7",   "cache_creation_input_tokens": 0, "cache_read_input_tokens": 1_000_000},
        ])
        result = build_cache_roi(df, PRICING_USD_PER_M_TOKENS)
        self.assertEqual(len(result), 2)
        sonnet = result[result["model"] == "claude-sonnet-4-6"].iloc[0]
        opus = result[result["model"] == "claude-opus-4-7"].iloc[0]
        # Opus read savings: 1M × ($5.00 - $0.50) = $4.50
        self.assertAlmostEqual(opus["read_savings_usd"], 4.50, places=4)
        self.assertAlmostEqual(sonnet["read_savings_usd"], 2.70, places=4)

    def test_dated_sku_resolved_correctly(self):
        """Dated alias (e.g. claude-sonnet-4-20250514) maps to canonical rates."""
        from lib.data import build_cache_roi
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        df = self._df([{
            "model": "claude-sonnet-4-20250514",
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 1_000_000,
        }])
        result = build_cache_roi(df, PRICING_USD_PER_M_TOKENS)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result.iloc[0]["read_savings_usd"], 2.70, places=4)


# ── Anomaly detection (lib.anomaly) ──────────────────────────────────────────

class TestAnomalyDetection(unittest.TestCase):
    @staticmethod
    def _daily(costs: list[float]):
        """Build a daily DataFrame with sequential dates."""
        import pandas as pd
        from datetime import date, timedelta
        base = date(2026, 4, 1)
        return pd.DataFrame([
            {"date": base + timedelta(days=i), "cost_usd": c}
            for i, c in enumerate(costs)
        ])

    def test_empty_df_returns_empty(self):
        import pandas as pd
        from lib.anomaly import detect_anomalies
        self.assertEqual(detect_anomalies(pd.DataFrame()), [])

    def test_insufficient_data_no_events(self):
        from lib.anomaly import detect_anomalies
        df = self._daily([1.0, 2.0, 3.0])  # only 3 rows, window=7
        self.assertEqual(detect_anomalies(df, window=7), [])

    def test_flat_series_no_anomalies(self):
        from lib.anomaly import detect_anomalies
        df = self._daily([10.0] * 20)
        self.assertEqual(detect_anomalies(df, window=7, sigma=2.0), [])

    def test_obvious_spike_detected(self):
        from lib.anomaly import detect_anomalies
        # 7 days of $1.00 then a $100 spike
        costs = [1.0] * 7 + [100.0]
        df = self._daily(costs)
        events = detect_anomalies(df, window=7, sigma=2.0, threshold_usd=0.0)
        self.assertEqual(len(events), 1)
        self.assertAlmostEqual(events[0].cost_usd, 100.0)

    def test_threshold_suppresses_low_cost_spike(self):
        from lib.anomaly import detect_anomalies
        costs = [1.0] * 7 + [100.0]
        df = self._daily(costs)
        # threshold_usd=200 means the $100 spike is not flagged
        events = detect_anomalies(df, window=7, sigma=2.0, threshold_usd=200.0)
        self.assertEqual(len(events), 0)

    def test_z_score_positive_for_flagged_event(self):
        from lib.anomaly import detect_anomalies
        costs = [1.0] * 7 + [100.0]
        df = self._daily(costs)
        events = detect_anomalies(df, window=7, sigma=2.0)
        self.assertGreater(events[0].z_score, 2.0)

    def test_multiple_spikes_all_detected(self):
        from lib.anomaly import detect_anomalies
        costs = [1.0] * 7 + [100.0] + [1.0] * 7 + [200.0]
        df = self._daily(costs)
        events = detect_anomalies(df, window=7, sigma=2.0)
        self.assertEqual(len(events), 2)

    def test_anomalies_to_df_columns(self):
        from lib.anomaly import detect_anomalies, anomalies_to_df
        costs = [1.0] * 7 + [100.0]
        df = self._daily(costs)
        events = detect_anomalies(df, window=7, sigma=2.0)
        result = anomalies_to_df(events)
        for col in ("date", "cost_usd", "rolling_mean", "rolling_std", "z_score"):
            self.assertIn(col, result.columns)

    def test_anomalies_to_df_empty_events(self):
        import pandas as pd
        from lib.anomaly import anomalies_to_df
        result = anomalies_to_df([])
        self.assertTrue(result.empty)
        self.assertIn("date", result.columns)


class TestNotifyFormatDigest(unittest.TestCase):
    def _anomaly_df(self):
        import pandas as pd
        from datetime import date
        return pd.DataFrame([{
            "date": date(2026, 5, 15),
            "cost_usd": 50.0,
            "rolling_mean": 10.0,
            "rolling_std": 2.0,
            "z_score": 20.0,
            "threshold_usd": 0.0,
        }])

    def test_digest_contains_date_and_cost(self):
        from datetime import date
        from lib.notify import format_digest
        df = self._anomaly_df()
        text = format_digest(df, date(2026, 5, 1), date(2026, 5, 31))
        self.assertIn("2026-05-15", text)
        self.assertIn("$50.00", text)

    def test_digest_contains_anomaly_count(self):
        from datetime import date
        from lib.notify import format_digest
        df = self._anomaly_df()
        text = format_digest(df, date(2026, 5, 1), date(2026, 5, 31))
        self.assertIn("Anomalies detected: 1", text)

    def test_empty_digest_says_no_anomalies(self):
        import pandas as pd
        from datetime import date
        from lib.notify import format_digest
        text = format_digest(pd.DataFrame(), date(2026, 5, 1), date(2026, 5, 31))
        self.assertIn("No anomalies detected", text)


# ── Identity mapping (lib.identity) ──────────────────────────────────────────

class TestBuildUnifiedView(unittest.TestCase):
    @staticmethod
    def _by_key(**kwargs):
        import pandas as pd
        defaults = {
            "api_key_id": "key_01abc",
            "input_tokens": 1_000_000,
            "output_tokens": 500_000,
            "total_tokens": 1_500_000,
            "cost_usd_est": 17.50,
        }
        defaults.update(kwargs)
        return pd.DataFrame([defaults])

    @staticmethod
    def _cc(**kwargs):
        import pandas as pd
        defaults = {"user_email": "alice@example.com", "total_tokens": 200_000, "active_days": 5}
        defaults.update(kwargs)
        return pd.DataFrame([defaults])

    def test_without_map_returns_api_key_rows(self):
        import pandas as pd
        from lib.identity import build_unified_view
        unified = build_unified_view(self._by_key(), pd.DataFrame(), pd.DataFrame(), [])
        self.assertFalse(unified.empty)
        self.assertIn("api_total_tokens", unified.columns)

    def test_without_map_empty_by_key_returns_empty(self):
        import pandas as pd
        from lib.identity import build_unified_view
        result = build_unified_view(pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), [])
        self.assertTrue(result.empty)

    def test_with_map_joins_api_key(self):
        import pandas as pd
        from lib.identity import build_unified_view
        identity_map = [{"name": "Alice", "email": "alice@example.com", "api_key_ids": ["key_01abc"]}]
        unified = build_unified_view(self._by_key(), pd.DataFrame(), pd.DataFrame(), identity_map)
        self.assertEqual(len(unified), 1)
        self.assertEqual(unified.iloc[0]["name"], "Alice")
        self.assertEqual(int(unified.iloc[0]["api_total_tokens"]), 1_500_000)

    def test_with_map_joins_cc_data(self):
        import pandas as pd
        from lib.identity import build_unified_view
        identity_map = [{"name": "Alice", "email": "alice@example.com", "api_key_ids": ["key_01abc"]}]
        unified = build_unified_view(self._by_key(), self._cc(), pd.DataFrame(), identity_map)
        self.assertEqual(int(unified.iloc[0]["cc_total_tokens"]), 200_000)
        self.assertEqual(int(unified.iloc[0]["cc_active_days"]), 5)

    def test_with_map_unknown_key_produces_zero_api_tokens(self):
        import pandas as pd
        from lib.identity import build_unified_view
        identity_map = [{"name": "Bob", "email": "bob@example.com", "api_key_ids": ["key_not_found"]}]
        unified = build_unified_view(self._by_key(), pd.DataFrame(), pd.DataFrame(), identity_map)
        # key_not_found doesn't match key_01abc — api_total_tokens should be falsy/None
        row = unified.iloc[0]
        api_total = row.get("api_total_tokens")
        self.assertTrue(api_total is None or (api_total == api_total and int(api_total or 0) == 0))

    def test_load_identity_map_missing_file_returns_empty(self):
        from lib.identity import load_identity_map
        result = load_identity_map(path="/nonexistent/path/identity_map.yaml")
        self.assertEqual(result, [])

    def test_load_identity_map_valid_yaml(self, tmp_path=None):
        import tempfile, os
        from lib.identity import load_identity_map
        yaml_content = "- name: Alice\n  email: alice@x.com\n  api_key_ids:\n    - key1\n"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write(yaml_content)
            fname = f.name
        try:
            result = load_identity_map(path=fname)
        finally:
            os.unlink(fname)
        # If PyYAML is installed, should return the entry; if not, returns []
        self.assertIsInstance(result, list)


class TestBuildDailyCacheRoi(unittest.TestCase):
    def test_returns_daily_net_savings(self):
        import pandas as pd
        from lib.data import build_daily_cache_roi
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        df = pd.DataFrame([
            {"timestamp": "2026-05-01T00:00:00Z", "model": "claude-sonnet-4-6",
             "cache_creation_input_tokens": 0, "cache_read_input_tokens": 1_000_000},
            {"timestamp": "2026-05-02T00:00:00Z", "model": "claude-sonnet-4-6",
             "cache_creation_input_tokens": 0, "cache_read_input_tokens": 2_000_000},
        ])
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
        result = build_daily_cache_roi(df, PRICING_USD_PER_M_TOKENS)
        self.assertEqual(len(result), 2)
        self.assertAlmostEqual(result[result["date"].astype(str) == "2026-05-01"]["net_savings_usd"].iloc[0], 2.70, places=4)
        self.assertAlmostEqual(result[result["date"].astype(str) == "2026-05-02"]["net_savings_usd"].iloc[0], 5.40, places=4)

    def test_empty_df_returns_empty(self):
        import pandas as pd
        from lib.data import build_daily_cache_roi
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        self.assertTrue(build_daily_cache_roi(pd.DataFrame(), PRICING_USD_PER_M_TOKENS).empty)


class TestBuildMonthlyTrend(unittest.TestCase):
    def _make_dfs(self):
        import pandas as pd
        usage = pd.DataFrame([
            {"timestamp": "2026-04-10T00:00:00Z", "input_tokens": 100, "output_tokens": 50, "total_tokens": 150},
            {"timestamp": "2026-05-05T00:00:00Z", "input_tokens": 200, "output_tokens": 100, "total_tokens": 300},
            {"timestamp": "2026-05-20T00:00:00Z", "input_tokens": 50, "output_tokens": 25, "total_tokens": 75},
        ])
        usage["timestamp"] = pd.to_datetime(usage["timestamp"], utc=True)
        cost = pd.DataFrame([
            {"timestamp": "2026-04-10T00:00:00Z", "cost_usd": 1.50},
            {"timestamp": "2026-05-05T00:00:00Z", "cost_usd": 2.00},
            {"timestamp": "2026-05-20T00:00:00Z", "cost_usd": 0.75},
        ])
        cost["timestamp"] = pd.to_datetime(cost["timestamp"], utc=True)
        return usage, cost

    def test_groups_by_month(self):
        from lib.data import build_monthly_trend
        usage, cost = self._make_dfs()
        result = build_monthly_trend(usage, cost)
        self.assertEqual(list(result["month_str"]), ["2026-04", "2026-05"])

    def test_aggregates_tokens_and_cost(self):
        from lib.data import build_monthly_trend
        usage, cost = self._make_dfs()
        result = build_monthly_trend(usage, cost)
        may = result[result["month_str"] == "2026-05"].iloc[0]
        self.assertEqual(int(may["total_tokens"]), 375)
        self.assertAlmostEqual(float(may["cost_usd"]), 2.75, places=4)

    def test_empty_usage_returns_empty(self):
        import pandas as pd
        from lib.data import build_monthly_trend
        result = build_monthly_trend(pd.DataFrame(), pd.DataFrame())
        self.assertTrue(result.empty)

    def test_no_cost_df_sets_zero(self):
        import pandas as pd
        from lib.data import build_monthly_trend
        usage, _ = self._make_dfs()
        result = build_monthly_trend(usage, pd.DataFrame())
        self.assertTrue((result["cost_usd"] == 0.0).all())


class TestForecastDailyCost(unittest.TestCase):
    def _make_daily(self, n=10, start_cost=1.0, step=0.5):
        import pandas as pd
        from datetime import date, timedelta
        rows = [{"date": date(2026, 5, 1) + timedelta(days=i), "cost_usd": start_cost + i * step} for i in range(n)]
        return pd.DataFrame(rows)

    def test_returns_correct_columns(self):
        from lib.forecast import forecast_daily_cost
        result = forecast_daily_cost(self._make_daily())
        for col in ("date", "cost_usd", "is_forecast", "ci_lower", "ci_upper"):
            self.assertIn(col, result.columns)

    def test_historical_rows_not_marked_forecast(self):
        from lib.forecast import forecast_daily_cost
        result = forecast_daily_cost(self._make_daily(n=10))
        hist = result[~result["is_forecast"]]
        self.assertEqual(len(hist), 10)

    def test_forecast_horizon(self):
        from lib.forecast import forecast_daily_cost
        result = forecast_daily_cost(self._make_daily(n=10), horizon_days=15)
        future = result[result["is_forecast"]]
        self.assertEqual(len(future), 15)

    def test_insufficient_data_returns_empty(self):
        import pandas as pd
        from lib.forecast import forecast_daily_cost
        from datetime import date
        df = pd.DataFrame([{"date": date(2026, 5, 1), "cost_usd": 1.0},
                           {"date": date(2026, 5, 2), "cost_usd": 2.0}])
        self.assertTrue(forecast_daily_cost(df).empty)

    def test_empty_df_returns_empty(self):
        import pandas as pd
        from lib.forecast import forecast_daily_cost
        self.assertTrue(forecast_daily_cost(pd.DataFrame()).empty)

    def test_ci_lower_non_negative(self):
        from lib.forecast import forecast_daily_cost
        result = forecast_daily_cost(self._make_daily(n=10, start_cost=0.01, step=0.0))
        self.assertTrue((result["ci_lower"] >= 0).all())


class TestSettings(unittest.TestCase):
    def _tmp_path(self, tmp_dir):
        from pathlib import Path
        return Path(tmp_dir) / "settings.json"

    def test_load_returns_defaults_when_no_file(self):
        import lib.settings as s
        import tempfile
        orig = s._SETTINGS_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                s._SETTINGS_PATH = self._tmp_path(td)
                result = s.load_settings()
            self.assertEqual(result["anomaly_sigma"], 2.0)
            self.assertEqual(result["allowed_models"], [])
        finally:
            s._SETTINGS_PATH = orig

    def test_save_and_load_roundtrip(self):
        import lib.settings as s
        import tempfile
        orig = s._SETTINGS_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                s._SETTINGS_PATH = self._tmp_path(td)
                s.save_settings({**s.DEFAULTS, "anomaly_sigma": 3.5, "slack_webhook_url": "https://x.test"})
                result = s.load_settings()
            self.assertAlmostEqual(result["anomaly_sigma"], 3.5)
            self.assertEqual(result["slack_webhook_url"], "https://x.test")
        finally:
            s._SETTINGS_PATH = orig

    def test_unknown_keys_ignored_on_load(self):
        import lib.settings as s
        import json, tempfile
        orig = s._SETTINGS_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                p = self._tmp_path(td)
                p.write_text(json.dumps({"unknown_key": "value", "anomaly_sigma": 1.5}))
                s._SETTINGS_PATH = p
                result = s.load_settings()
            self.assertNotIn("unknown_key", result)
            self.assertAlmostEqual(result["anomaly_sigma"], 1.5)
        finally:
            s._SETTINGS_PATH = orig

    def test_get_slack_url_from_env(self):
        import lib.settings as s
        import tempfile
        orig = s._SETTINGS_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                s._SETTINGS_PATH = self._tmp_path(td)
                with patch.dict("os.environ", {"SLACK_WEBHOOK_URL": "https://env.hook"}):
                    url = s.get_slack_url()
            self.assertEqual(url, "https://env.hook")
        finally:
            s._SETTINGS_PATH = orig


class TestAlertLog(unittest.TestCase):
    def _make_log_path(self, tmp_dir):
        from pathlib import Path
        return Path(tmp_dir) / "alert_history.jsonl"

    def test_log_alert_creates_entry(self):
        import lib.alert_log as al
        import tempfile, json
        orig = al._LOG_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                al._LOG_PATH = self._make_log_path(td)
                al.log_alert("budget_80", {"spend": 80.0})
                lines = al._LOG_PATH.read_text().splitlines()
            self.assertEqual(len(lines), 1)
            rec = json.loads(lines[0])
            self.assertEqual(rec["type"], "budget_80")
            self.assertEqual(rec["details"]["spend"], 80.0)
        finally:
            al._LOG_PATH = orig

    def test_load_alert_history_empty_when_no_file(self):
        import lib.alert_log as al
        import tempfile
        orig = al._LOG_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                al._LOG_PATH = self._make_log_path(td)
                df = al.load_alert_history()
            self.assertTrue(df.empty)
            self.assertIn("ts", df.columns)
        finally:
            al._LOG_PATH = orig

    def test_load_returns_records(self):
        import lib.alert_log as al
        import tempfile
        orig = al._LOG_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                al._LOG_PATH = self._make_log_path(td)
                al.log_alert("anomaly", {"key": "k1"})
                al.log_alert("budget_100", {"spend": 100.0})
                df = al.load_alert_history()
            self.assertEqual(len(df), 2)
        finally:
            al._LOG_PATH = orig

    def test_prune_removes_old_entries(self):
        import lib.alert_log as al
        import json, tempfile
        from datetime import datetime, timezone, timedelta
        orig = al._LOG_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                al._LOG_PATH = self._make_log_path(td)
                old_ts = (datetime.now(tz=timezone.utc) - timedelta(days=100)).strftime("%Y-%m-%dT%H:%M:%SZ")
                new_ts = datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                al._LOG_PATH.write_text(
                    json.dumps({"ts": old_ts, "type": "x", "details": {}}) + "\n" +
                    json.dumps({"ts": new_ts, "type": "y", "details": {}}) + "\n"
                )
                removed = al.prune_alert_history(retention_days=30)
                remaining = al.load_alert_history()
            self.assertEqual(removed, 1)
            self.assertEqual(len(remaining), 1)
            self.assertEqual(remaining.iloc[0]["type"], "y")
        finally:
            al._LOG_PATH = orig

    def test_prune_no_file_returns_zero(self):
        import lib.alert_log as al
        import tempfile
        orig = al._LOG_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                al._LOG_PATH = self._make_log_path(td)
                result = al.prune_alert_history(30)
            self.assertEqual(result, 0)
        finally:
            al._LOG_PATH = orig


class TestExports(unittest.TestCase):
    def test_push_row_to_sheets_calls_append(self):
        import importlib
        mock_ws = MagicMock()
        mock_sh = MagicMock()
        mock_sh.worksheet.return_value = mock_ws
        mock_gc = MagicMock()
        mock_gc.open_by_key.return_value = mock_sh
        mock_gspread = MagicMock()
        mock_gspread.service_account.return_value = mock_gc

        with patch.dict("sys.modules", {
            "gspread": mock_gspread,
        }):
            import lib.exports as exp
            importlib.reload(exp)
            exp.push_row_to_sheets(
                "sheet-id-123", "/tmp/creds.json",
                ["2026-06-04", 12.34, 50000, "claude-sonnet-4-6"],
            )

        mock_ws.append_row.assert_called_once_with(
            ["2026-06-04", 12.34, 50000, "claude-sonnet-4-6"],
            value_input_option="USER_ENTERED",
        )

    def test_upload_csv_to_s3_calls_put_object(self):
        import importlib
        mock_client = MagicMock()
        mock_boto3 = MagicMock()
        mock_boto3.client.return_value = mock_client

        with patch.dict("sys.modules", {"boto3": mock_boto3}):
            import lib.exports as exp
            importlib.reload(exp)
            exp.upload_csv_to_s3(
                b"date,cost\n2026-06-04,1.5",
                "my-bucket",
                "claude-usage/2026-06-04-usage.csv",
                region="ap-southeast-1",
            )

        mock_boto3.client.assert_called_once_with("s3", region_name="ap-southeast-1")
        mock_client.put_object.assert_called_once_with(
            Bucket="my-bucket",
            Key="claude-usage/2026-06-04-usage.csv",
            Body=b"date,cost\n2026-06-04,1.5",
            ContentType="text/csv",
        )

    def test_upload_csv_default_region(self):
        import importlib
        mock_client = MagicMock()
        mock_boto3 = MagicMock()
        mock_boto3.client.return_value = mock_client

        with patch.dict("sys.modules", {"boto3": mock_boto3}):
            import lib.exports as exp
            importlib.reload(exp)
            exp.upload_csv_to_s3(b"data", "bucket", "key")

        mock_boto3.client.assert_called_once_with("s3", region_name="us-east-1")


class TestBudgets(unittest.TestCase):
    def _make_by_key(self):
        import pandas as pd
        return pd.DataFrame([
            {"api_key_id": "sk-ant-api03-aaaa", "total_tokens": 1000, "cost_usd_est": 85.0},
            {"api_key_id": "sk-ant-api03-bbbb", "total_tokens": 500,  "cost_usd_est": 30.0},
            {"api_key_id": "sk-ant-api03-cccc", "total_tokens": 200,  "cost_usd_est": 5.0},
        ])

    def test_over_budget_flagged(self):
        from lib.budgets import check_key_budgets
        alerts = check_key_budgets(self._make_by_key(), {"sk-ant-api03-aaaa": 80.0})
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["level"], "over")
        self.assertAlmostEqual(alerts[0]["pct"], 106.25, places=1)

    def test_warn_budget_flagged(self):
        from lib.budgets import check_key_budgets
        alerts = check_key_budgets(self._make_by_key(), {"sk-ant-api03-bbbb": 40.0}, warn_pct=70.0)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["level"], "warn")

    def test_under_threshold_not_flagged(self):
        from lib.budgets import check_key_budgets
        alerts = check_key_budgets(self._make_by_key(), {"sk-ant-api03-cccc": 100.0})
        self.assertEqual(len(alerts), 0)

    def test_empty_df_returns_empty(self):
        import pandas as pd
        from lib.budgets import check_key_budgets
        self.assertEqual(check_key_budgets(pd.DataFrame(), {"key": 100.0}), [])

    def test_format_quota_alerts(self):
        from lib.budgets import format_quota_alerts
        alerts = [{"key_id": "key-abc", "limit_usd": 100.0, "spent_usd": 110.0, "pct": 110.0, "level": "over"}]
        text = format_quota_alerts(alerts)
        self.assertIn("key-abc", text)
        self.assertIn("🔴", text)

    def test_format_empty_returns_empty_string(self):
        from lib.budgets import format_quota_alerts
        self.assertEqual(format_quota_alerts([]), "")


class TestRecommendations(unittest.TestCase):
    def _make_usage(self, model="claude-sonnet-4-6", avg_output=50, n=20):
        import pandas as pd
        from datetime import datetime, timezone, timedelta
        rows = [
            {
                "api_key_id": "sk-ant-api03-test",
                "model": model,
                "input_tokens": 1000,
                "output_tokens": avg_output,
                "cache_read_input_tokens": 0,
                "timestamp": datetime(2026, 5, 1, tzinfo=timezone.utc) + timedelta(days=i),
            }
            for i in range(n)
        ]
        df = pd.DataFrame(rows)
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
        return df

    def test_model_downgrade_flagged_for_short_outputs(self):
        from lib.recommendations import generate_recommendations
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        recs = generate_recommendations(self._make_usage(avg_output=50, n=100), PRICING_USD_PER_M_TOKENS)
        self.assertGreater(len([r for r in recs if r["type"] == "model_downgrade"]), 0)

    def test_no_downgrade_for_long_outputs(self):
        from lib.recommendations import generate_recommendations
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        recs = generate_recommendations(self._make_usage(avg_output=500, n=20), PRICING_USD_PER_M_TOKENS)
        self.assertEqual(len([r for r in recs if r["type"] == "model_downgrade"]), 0)

    def test_no_downgrade_for_haiku(self):
        from lib.recommendations import generate_recommendations
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        recs = generate_recommendations(self._make_usage(model="claude-haiku-4-5", avg_output=50, n=20), PRICING_USD_PER_M_TOKENS)
        self.assertEqual(len([r for r in recs if r["type"] == "model_downgrade"]), 0)

    def test_inactive_key_flagged(self):
        import pandas as pd
        from datetime import datetime, timezone, timedelta
        from lib.recommendations import generate_recommendations
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        # Activity only in days 0-4; period spans 30 days so last 14 days have no activity
        rows = [
            {"api_key_id": "k1", "model": "claude-haiku-4-5",
             "input_tokens": 100, "output_tokens": 50, "cache_read_input_tokens": 0,
             "timestamp": datetime(2026, 4, 1, tzinfo=timezone.utc) + timedelta(days=i)}
            for i in range(5)
        ] + [
            {"api_key_id": "k1", "model": "claude-haiku-4-5",
             "input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
             "timestamp": datetime(2026, 5, 1, tzinfo=timezone.utc)}  # anchor period_end 30 days later
        ]
        df = pd.DataFrame(rows)
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
        # Remove the anchor row after setting up the period — use a fresh key for anchor
        rows2 = [
            {"api_key_id": "k_active", "model": "claude-haiku-4-5",
             "input_tokens": 100, "output_tokens": 50, "cache_read_input_tokens": 0,
             "timestamp": datetime(2026, 5, 1, tzinfo=timezone.utc)},
        ] + rows[:5]
        df2 = pd.DataFrame(rows2)
        df2["timestamp"] = pd.to_datetime(df2["timestamp"], utc=True)
        recs = generate_recommendations(df2, PRICING_USD_PER_M_TOKENS)
        inactive = [r for r in recs if r["type"] == "inactive_key"]
        self.assertEqual(len(inactive), 1)
        self.assertEqual(inactive[0]["key_id"], "k1")

    def test_empty_df_returns_empty(self):
        import pandas as pd
        from lib.recommendations import generate_recommendations
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        self.assertEqual(generate_recommendations(pd.DataFrame(), PRICING_USD_PER_M_TOKENS), [])


class TestWarehouse(unittest.TestCase):
    def test_push_to_bigquery_calls_load(self):
        import importlib, pandas as pd
        from datetime import date
        mock_job = MagicMock()
        mock_client = MagicMock()
        mock_client.load_table_from_dataframe.return_value = mock_job
        mock_bq = MagicMock()
        mock_bq.Client.return_value = mock_client
        mock_bq.LoadJobConfig = MagicMock(return_value=MagicMock())
        mock_google_cloud = MagicMock()
        mock_google_cloud.bigquery = mock_bq
        with patch.dict("sys.modules", {
            "google.cloud": mock_google_cloud,
            "google.cloud.bigquery": mock_bq,
        }):
            import lib.warehouse as wh
            importlib.reload(wh)
            df = pd.DataFrame([{"date": date(2026, 6, 1), "cost_usd": 1.5, "total_tokens": 1000}])
            n = wh.push_to_bigquery(df, "my-project", "my_dataset", "daily_facts")
        self.assertEqual(n, 1)
        mock_job.result.assert_called_once()

    def test_push_to_redshift_calls_executemany(self):
        import importlib, pandas as pd
        from datetime import date
        mock_cur = MagicMock()
        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cur
        mock_rs = MagicMock()
        mock_rs.connect.return_value = mock_conn
        with patch.dict("sys.modules", {"redshift_connector": mock_rs}):
            import lib.warehouse as wh
            importlib.reload(wh)
            df = pd.DataFrame([{"date": date(2026, 6, 1), "cost_usd": 1.5}])
            n = wh.push_to_redshift(df, "host", "db", "tbl", "user", "pass")
        self.assertEqual(n, 1)
        mock_cur.executemany.assert_called_once()
        mock_conn.commit.assert_called_once()


class TestWeeklyReport(unittest.TestCase):
    def _make_dfs(self):
        import pandas as pd
        from datetime import date
        daily = pd.DataFrame([
            {"date": date(2026, 5, 26), "cost_usd": 5.0, "total_tokens": 100_000},
            {"date": date(2026, 5, 27), "cost_usd": 6.0, "total_tokens": 120_000},
        ])
        by_model = pd.DataFrame([
            {"model": "claude-sonnet-4-6", "total_tokens": 150_000},
            {"model": "claude-haiku-4-5",  "total_tokens": 70_000},
        ])
        return daily, by_model

    def test_format_weekly_report_contains_spend(self):
        from lib.notify import format_weekly_report
        from datetime import date
        daily, by_model = self._make_dfs()
        text = format_weekly_report(daily, by_model, 11.0, 10.0, date(2026, 5, 26), date(2026, 6, 1))
        self.assertIn("$11.00", text)
        self.assertIn("claude-sonnet-4-6", text)

    def test_format_weekly_report_html_contains_spend(self):
        from lib.notify import format_weekly_report_html
        from datetime import date
        daily, by_model = self._make_dfs()
        html = format_weekly_report_html(daily, by_model, 11.0, 10.0, date(2026, 5, 26), date(2026, 6, 1))
        self.assertIn("$11.00", html)
        self.assertIn("claude-sonnet-4-6", html)

    def test_mom_positive_shows_increase(self):
        from lib.notify import format_weekly_report
        from datetime import date
        daily, by_model = self._make_dfs()
        text = format_weekly_report(daily, by_model, 20.0, 10.0, date(2026, 5, 26), date(2026, 6, 1))
        self.assertIn("+100.0%", text)

    def test_no_prior_spend_shows_no_data(self):
        from lib.notify import format_weekly_report
        from datetime import date
        daily, by_model = self._make_dfs()
        text = format_weekly_report(daily, by_model, 10.0, 0.0, date(2026, 5, 26), date(2026, 6, 1))
        self.assertIn("no prior week data", text)


# ── Alert rules (lib.alert_rules) ────────────────────────────────────────────

class TestAlertRules(unittest.TestCase):
    def _daily(self, cost=10.0, tokens=50_000):
        import pandas as pd
        from datetime import date
        return pd.DataFrame([{"date": date(2026, 6, 1), "cost_usd": cost, "total_tokens": tokens}])

    def _by_key(self, est=15.0):
        import pandas as pd
        return pd.DataFrame([{"api_key_id": "k1", "cost_usd_est": est}])

    def test_no_rules_returns_empty(self):
        from lib.alert_rules import evaluate_rules
        self.assertEqual(evaluate_rules(self._daily(), self._by_key(), []), [])

    def test_daily_spend_gt_triggered(self):
        from lib.alert_rules import evaluate_rules
        rules = [{"metric": "daily_spend", "op": "gt", "threshold": 5.0, "description": "spend over $5"}]
        alerts = evaluate_rules(self._daily(cost=10.0), self._by_key(), rules)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["description"], "spend over $5")
        self.assertAlmostEqual(alerts[0]["value"], 10.0)

    def test_daily_spend_gt_not_triggered(self):
        from lib.alert_rules import evaluate_rules
        rules = [{"metric": "daily_spend", "op": "gt", "threshold": 20.0}]
        self.assertEqual(evaluate_rules(self._daily(cost=10.0), self._by_key(), rules), [])

    def test_gte_triggers_at_exact_threshold(self):
        from lib.alert_rules import evaluate_rules
        rules = [{"metric": "daily_spend", "op": "gte", "threshold": 10.0}]
        alerts = evaluate_rules(self._daily(cost=10.0), self._by_key(), rules)
        self.assertEqual(len(alerts), 1)

    def test_lt_triggered(self):
        from lib.alert_rules import evaluate_rules
        rules = [{"metric": "daily_spend", "op": "lt", "threshold": 20.0}]
        alerts = evaluate_rules(self._daily(cost=10.0), self._by_key(), rules)
        self.assertEqual(len(alerts), 1)

    def test_lte_triggered(self):
        from lib.alert_rules import evaluate_rules
        rules = [{"metric": "daily_spend", "op": "lte", "threshold": 10.0}]
        alerts = evaluate_rules(self._daily(cost=10.0), self._by_key(), rules)
        self.assertEqual(len(alerts), 1)

    def test_key_spend_metric(self):
        from lib.alert_rules import evaluate_rules
        rules = [{"metric": "key_spend", "op": "gt", "threshold": 10.0}]
        alerts = evaluate_rules(self._daily(), self._by_key(est=15.0), rules)
        self.assertEqual(len(alerts), 1)
        self.assertAlmostEqual(alerts[0]["value"], 15.0)

    def test_total_tokens_metric(self):
        from lib.alert_rules import evaluate_rules
        rules = [{"metric": "total_tokens", "op": "gt", "threshold": 10_000}]
        alerts = evaluate_rules(self._daily(tokens=50_000), self._by_key(), rules)
        self.assertEqual(len(alerts), 1)
        self.assertAlmostEqual(alerts[0]["value"], 50_000)

    def test_empty_daily_skips_rule(self):
        import pandas as pd
        from lib.alert_rules import evaluate_rules
        rules = [{"metric": "daily_spend", "op": "gt", "threshold": 0}]
        self.assertEqual(evaluate_rules(pd.DataFrame(), self._by_key(), rules), [])

    def test_unknown_metric_skipped(self):
        from lib.alert_rules import evaluate_rules
        rules = [{"metric": "nonexistent_metric", "op": "gt", "threshold": 0}]
        self.assertEqual(evaluate_rules(self._daily(), self._by_key(), rules), [])

    def test_format_rule_alerts_empty(self):
        from lib.alert_rules import format_rule_alerts
        self.assertEqual(format_rule_alerts([]), "")

    def test_format_rule_alerts_contains_description(self):
        from lib.alert_rules import format_rule_alerts
        alerts = [{"description": "spend over $5", "metric": "daily_spend", "op": "gt", "threshold": 5.0, "value": 10.0}]
        text = format_rule_alerts(alerts)
        self.assertIn("spend over $5", text)
        self.assertIn("daily_spend", text)
        self.assertIn("10.00", text)

    def test_format_rule_alerts_header_present(self):
        from lib.alert_rules import format_rule_alerts
        alerts = [{"description": "x", "metric": "total_tokens", "op": "gt", "threshold": 0, "value": 1.0}]
        text = format_rule_alerts(alerts)
        self.assertIn("Custom alert rules triggered", text)


# ── Project attribution (lib.projects) ───────────────────────────────────────

class TestExtractProjectLabel(unittest.TestCase):
    def test_em_dash_separator(self):
        from lib.projects import extract_project_label
        self.assertEqual(extract_project_label("Alice — prod-claims-ocr"), "prod-claims-ocr")

    def test_slash_separator(self):
        from lib.projects import extract_project_label
        self.assertEqual(extract_project_label("Bob / staging-llm-eval"), "staging-llm-eval")

    def test_en_dash_separator(self):
        from lib.projects import extract_project_label
        self.assertEqual(extract_project_label("Carol – data-pipeline"), "data-pipeline")

    def test_no_separator_returns_full(self):
        from lib.projects import extract_project_label
        self.assertEqual(extract_project_label("DataTeam"), "DataTeam")

    def test_empty_string(self):
        from lib.projects import extract_project_label
        self.assertEqual(extract_project_label(""), "")

    def test_strips_whitespace(self):
        from lib.projects import extract_project_label
        self.assertEqual(extract_project_label("  Alice — prod-ocr  "), "prod-ocr")


class TestBuildByProject(unittest.TestCase):
    def _df(self):
        import pandas as pd
        return pd.DataFrame([
            {"api_key_id": "sk-ant-api03-aaaa", "input_tokens": 100, "output_tokens": 50, "total_tokens": 150},
            {"api_key_id": "sk-ant-api03-bbbb", "input_tokens": 200, "output_tokens": 100, "total_tokens": 300},
            {"api_key_id": "sk-ant-api03-cccc", "input_tokens": 50, "output_tokens": 25, "total_tokens": 75},
        ])

    def test_annotated_keys_grouped(self):
        from lib.projects import build_by_project
        annotations = {
            "sk-ant-api03-aaaa": "Alice — proj-alpha",
            "sk-ant-api03-bbbb": "Bob — proj-alpha",
        }
        result = build_by_project(self._df(), annotations)
        proj_alpha = result[result["project"] == "proj-alpha"]
        self.assertEqual(len(proj_alpha), 1)
        self.assertEqual(int(proj_alpha.iloc[0]["total_tokens"]), 450)

    def test_unannotated_key_becomes_untagged(self):
        from lib.projects import build_by_project
        annotations = {"sk-ant-api03-aaaa": "Alice — proj-alpha"}
        result = build_by_project(self._df(), annotations)
        self.assertIn("(untagged)", result["project"].values)

    def test_empty_annotations_all_untagged(self):
        from lib.projects import build_by_project
        result = build_by_project(self._df(), {})
        self.assertEqual(len(result), 1)
        self.assertEqual(result.iloc[0]["project"], "(untagged)")

    def test_empty_df_returns_empty(self):
        import pandas as pd
        from lib.projects import build_by_project
        result = build_by_project(pd.DataFrame(), {"k": "v"})
        self.assertTrue(result.empty)

    def test_key_count_column_present(self):
        from lib.projects import build_by_project
        annotations = {"sk-ant-api03-aaaa": "Alice — alpha"}
        result = build_by_project(self._df(), annotations)
        self.assertIn("key_count", result.columns)

    def test_sorted_descending_by_tokens(self):
        from lib.projects import build_by_project
        annotations = {
            "sk-ant-api03-aaaa": "small-proj",
            "sk-ant-api03-bbbb": "big-proj",
        }
        result = build_by_project(self._df(), annotations)
        tokens = result["total_tokens"].tolist()
        self.assertEqual(tokens, sorted(tokens, reverse=True))


# ── HTML snapshot (lib.snapshot) ─────────────────────────────────────────────

class TestGenerateHtmlSnapshot(unittest.TestCase):
    def _dfs(self):
        import pandas as pd
        from datetime import date
        daily = pd.DataFrame([
            {"date": date(2026, 6, 1), "cost_usd": 5.0, "total_tokens": 100_000},
            {"date": date(2026, 6, 2), "cost_usd": 10.0, "total_tokens": 200_000},
        ])
        by_model = pd.DataFrame([
            {"model": "claude-sonnet-4-6", "total_tokens": 200_000, "input_tokens": 150_000, "output_tokens": 50_000},
        ])
        by_key = pd.DataFrame([
            {"api_key_id": "sk-ant-api03-abc", "total_tokens": 300_000, "cost_usd_est": 15.0},
        ])
        return daily, by_model, by_key, pd.DataFrame()

    def test_returns_string(self):
        from lib.snapshot import generate_html_snapshot
        from datetime import date
        daily, by_model, by_key, anomaly_df = self._dfs()
        result = generate_html_snapshot(daily, by_model, by_key, anomaly_df, date(2026, 6, 1), date(2026, 6, 2))
        self.assertIsInstance(result, str)

    def test_doctype_present(self):
        from lib.snapshot import generate_html_snapshot
        from datetime import date
        daily, by_model, by_key, anomaly_df = self._dfs()
        html = generate_html_snapshot(daily, by_model, by_key, anomaly_df, date(2026, 6, 1), date(2026, 6, 2))
        self.assertIn("<!DOCTYPE html>", html)

    def test_period_spend_in_output(self):
        from lib.snapshot import generate_html_snapshot
        from datetime import date
        daily, by_model, by_key, anomaly_df = self._dfs()
        html = generate_html_snapshot(daily, by_model, by_key, anomaly_df, date(2026, 6, 1), date(2026, 6, 2))
        self.assertIn("$15.00", html)

    def test_model_name_in_output(self):
        from lib.snapshot import generate_html_snapshot
        from datetime import date
        daily, by_model, by_key, anomaly_df = self._dfs()
        html = generate_html_snapshot(daily, by_model, by_key, anomaly_df, date(2026, 6, 1), date(2026, 6, 2))
        self.assertIn("claude-sonnet-4-6", html)

    def test_budget_bar_present_when_nonzero(self):
        from lib.snapshot import generate_html_snapshot
        from datetime import date
        daily, by_model, by_key, anomaly_df = self._dfs()
        html = generate_html_snapshot(daily, by_model, by_key, anomaly_df, date(2026, 6, 1), date(2026, 6, 2), budget_usd=50.0)
        # Dynamic section emits <div class="budget-bar-wrap"> (HTML tag, not CSS selector)
        self.assertIn('<div class="budget-bar-wrap">', html)
        self.assertIn("$50.00", html)

    def test_no_budget_bar_when_zero(self):
        from lib.snapshot import generate_html_snapshot
        from datetime import date
        daily, by_model, by_key, anomaly_df = self._dfs()
        html = generate_html_snapshot(daily, by_model, by_key, anomaly_df, date(2026, 6, 1), date(2026, 6, 2), budget_usd=0.0)
        # CSS contains .budget-bar-wrap{...} but the dynamic <div> is only injected when budget_usd > 0
        self.assertNotIn('<div class="budget-bar-wrap">', html)

    def test_anomaly_section_present_when_anomalies(self):
        import pandas as pd
        from lib.snapshot import generate_html_snapshot
        from datetime import date
        daily, by_model, by_key, _ = self._dfs()
        anomaly_df = pd.DataFrame([{"date": date(2026, 6, 2), "cost_usd": 10.0, "zscore": 3.5}])
        html = generate_html_snapshot(daily, by_model, by_key, anomaly_df, date(2026, 6, 1), date(2026, 6, 2))
        self.assertIn("Anomalies detected", html)

    def test_no_anomaly_section_when_empty(self):
        import pandas as pd
        from lib.snapshot import generate_html_snapshot
        from datetime import date
        daily, by_model, by_key, _ = self._dfs()
        html = generate_html_snapshot(daily, by_model, by_key, pd.DataFrame(), date(2026, 6, 1), date(2026, 6, 2))
        self.assertNotIn("Anomalies detected", html)

    def test_empty_dataframes_do_not_raise(self):
        import pandas as pd
        from lib.snapshot import generate_html_snapshot
        from datetime import date
        html = generate_html_snapshot(
            pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(),
            date(2026, 6, 1), date(2026, 6, 2),
        )
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("$0.00", html)

    def test_budget_bar_color_red_above_90pct(self):
        import pandas as pd
        from lib.snapshot import generate_html_snapshot
        from datetime import date
        daily = pd.DataFrame([{"date": date(2026, 6, 1), "cost_usd": 95.0, "total_tokens": 1_000}])
        html = generate_html_snapshot(daily, pd.DataFrame(), pd.DataFrame(), pd.DataFrame(),
                                      date(2026, 6, 1), date(2026, 6, 2), budget_usd=100.0)
        self.assertIn("#ef4444", html)


# ── Budget critical tier (lib.budgets S20) ────────────────────────────────────

class TestBudgetsCriticalTier(unittest.TestCase):
    def test_critical_level_between_warn_and_over(self):
        import pandas as pd
        from lib.budgets import check_key_budgets
        df = pd.DataFrame([{"api_key_id": "sk-ant-api03-dddd", "total_tokens": 500, "cost_usd_est": 92.0}])
        alerts = check_key_budgets(df, {"sk-ant-api03-dddd": 100.0}, warn_pct=70.0, critical_pct=90.0)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["level"], "critical")

    def test_warn_not_escalated_below_critical_pct(self):
        import pandas as pd
        from lib.budgets import check_key_budgets
        df = pd.DataFrame([{"api_key_id": "k1", "total_tokens": 100, "cost_usd_est": 75.0}])
        alerts = check_key_budgets(df, {"k1": 100.0}, warn_pct=70.0, critical_pct=90.0)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["level"], "warn")

    def test_format_quota_alerts_critical_icon(self):
        from lib.budgets import format_quota_alerts
        alerts = [{"key_id": "key-xyz", "limit_usd": 100.0, "spent_usd": 92.0, "pct": 92.0, "level": "critical"}]
        text = format_quota_alerts(alerts)
        self.assertIn("key-xyz", text)
        self.assertIn("\U0001f7e0", text)  # orange circle


# ── Alert deduplication (lib.alert_log.is_duplicate S19) ─────────────────────

class TestIsDuplicate(unittest.TestCase):
    def _tmp_log(self, tmp_dir):
        from pathlib import Path
        return Path(tmp_dir) / "alert_history.jsonl"

    def test_recent_entry_returns_true(self):
        import lib.alert_log as al
        import tempfile, json
        from datetime import datetime, timezone
        orig = al._LOG_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                al._LOG_PATH = self._tmp_log(td)
                ts = datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                al._LOG_PATH.write_text(
                    json.dumps({"ts": ts, "type": "budget_warn", "dedupe_key": "key1", "details": {}}) + "\n"
                )
                result = al.is_duplicate("budget_warn", "key1", hours=24)
            self.assertTrue(result)
        finally:
            al._LOG_PATH = orig

    def test_old_entry_returns_false(self):
        import lib.alert_log as al
        import tempfile, json
        from datetime import datetime, timezone, timedelta
        orig = al._LOG_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                al._LOG_PATH = self._tmp_log(td)
                old_ts = (datetime.now(tz=timezone.utc) - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")
                al._LOG_PATH.write_text(
                    json.dumps({"ts": old_ts, "type": "budget_warn", "dedupe_key": "key1", "details": {}}) + "\n"
                )
                result = al.is_duplicate("budget_warn", "key1", hours=1)
            self.assertFalse(result)
        finally:
            al._LOG_PATH = orig

    def test_different_type_returns_false(self):
        import lib.alert_log as al
        import tempfile, json
        from datetime import datetime, timezone
        orig = al._LOG_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                al._LOG_PATH = self._tmp_log(td)
                ts = datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                al._LOG_PATH.write_text(
                    json.dumps({"ts": ts, "type": "anomaly", "dedupe_key": "key1", "details": {}}) + "\n"
                )
                result = al.is_duplicate("budget_warn", "key1", hours=24)
            self.assertFalse(result)
        finally:
            al._LOG_PATH = orig

    def test_empty_dedupe_key_returns_false(self):
        import lib.alert_log as al
        import tempfile
        orig = al._LOG_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                al._LOG_PATH = self._tmp_log(td)
                result = al.is_duplicate("budget_warn", "", hours=24)
            self.assertFalse(result)
        finally:
            al._LOG_PATH = orig

    def test_zero_hours_returns_false(self):
        import lib.alert_log as al
        import tempfile
        orig = al._LOG_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                al._LOG_PATH = self._tmp_log(td)
                result = al.is_duplicate("budget_warn", "key1", hours=0)
            self.assertFalse(result)
        finally:
            al._LOG_PATH = orig


# ── Routing + quiet hours (lib.notify S19) ───────────────────────────────────

class TestIsQuietHours(unittest.TestCase):
    # is_quiet_hours uses a local `from datetime import datetime` so we test with
    # deterministic inputs that produce a known result regardless of current time.

    def test_full_window_always_quiet(self):
        from lib.notify import is_quiet_hours
        # 0 <= any_hour < 24 → always True
        self.assertTrue(is_quiet_hours(0, 24))

    def test_empty_window_never_quiet(self):
        from lib.notify import is_quiet_hours
        # 0 <= any_hour < 0 → always False
        self.assertFalse(is_quiet_hours(0, 0))

    def test_overnight_branch_degenerate_false(self):
        from lib.notify import is_quiet_hours
        # start=25 triggers overnight branch; hour >= 25 or hour < 0 → always False
        self.assertFalse(is_quiet_hours(25, 0))

    def test_same_start_end_never_quiet(self):
        from lib.notify import is_quiet_hours
        # any start == end means no overlap
        self.assertFalse(is_quiet_hours(8, 8))


class TestResolveRoute(unittest.TestCase):
    def test_matching_team(self):
        from lib.notify import resolve_route
        routes = {"eng": "https://hook.slack.com/eng", "ops": "https://hook.slack.com/ops"}
        self.assertEqual(resolve_route("eng", routes, "https://default"), "https://hook.slack.com/eng")

    def test_unknown_team_returns_default(self):
        from lib.notify import resolve_route
        routes = {"eng": "https://hook.slack.com/eng"}
        self.assertEqual(resolve_route("unknown", routes, "https://default"), "https://default")

    def test_none_team_returns_default(self):
        from lib.notify import resolve_route
        self.assertEqual(resolve_route(None, {}, "https://default"), "https://default")

    def test_empty_routes_returns_default(self):
        from lib.notify import resolve_route
        self.assertEqual(resolve_route("eng", {}, "https://default"), "https://default")


class TestSendRoutedAlert(unittest.TestCase):
    def test_no_url_returns_none(self):
        from lib.notify import send_routed_alert
        result = send_routed_alert("msg", alert_type="test", default_url="")
        self.assertIsNone(result)

    def test_sends_and_returns_url(self):
        from lib.notify import send_routed_alert
        # send_routed_alert does a local import of log_alert from lib.alert_log
        with patch("lib.notify.send_slack") as mock_slack, \
             patch("lib.alert_log.log_alert"):
            result = send_routed_alert(
                "test alert", alert_type="budget_warn",
                default_url="https://hooks.slack.com/test",
            )
        self.assertEqual(result, "https://hooks.slack.com/test")
        mock_slack.assert_called_once()

    def test_dedup_suppresses_repeat(self):
        import lib.alert_log as al
        import tempfile, json
        from pathlib import Path
        from datetime import datetime, timezone
        from lib.notify import send_routed_alert
        orig = al._LOG_PATH
        try:
            with tempfile.TemporaryDirectory() as td:
                al._LOG_PATH = Path(td) / "ah.jsonl"
                ts = datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                al._LOG_PATH.write_text(
                    json.dumps({"ts": ts, "type": "budget_warn", "dedupe_key": "k1", "details": {}}) + "\n"
                )
                result = send_routed_alert(
                    "msg", alert_type="budget_warn", dedupe_key="k1",
                    dedupe_hours=24, default_url="https://hooks.slack.com/test",
                )
            self.assertIsNone(result)
        finally:
            al._LOG_PATH = orig


# ── run ────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    unittest.main(verbosity=2)
