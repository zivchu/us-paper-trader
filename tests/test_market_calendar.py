"""离线回归：通过 cloud_engine.main() + 临时模拟盘账本，不接触真实仓库。"""
import contextlib
import datetime as dt
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import cloud_engine as engine
import market_calendar as calendar
import paper


def clock(value):
    return dt.datetime.fromisoformat(value).replace(tzinfo=calendar.NY)


def bar(day, close=100):
    return {"date": day, "close": close, "open": close, "high": close,
            "low": close, "volume": 1000}


def quote(day, price=100, prev_close=99):
    return {"datetime": day + " 10:00:00", "price": price,
            "prev_close": prev_close, "open": price, "volume": 1000}


class CalendarTests(unittest.TestCase):
    def test_closed(self):
        for day in ["2026-11-26", "2026-12-12", "2026-12-25", "2027-01-01", "2027-03-26", "2027-06-18"]:
            with self.subTest(day=day):
                self.assertIsNone(calendar.session_close(day))

    def test_early_and_regular_close_dst(self):
        for day, expected in [("2026-12-24", 18), ("2026-12-28", 21),
                              ("2027-07-02", 20), ("2027-11-26", 18),
                              ("2028-07-03", 17), ("2027-12-31", 21)]:
            with self.subTest(day=day):
                self.assertEqual(calendar.session_close(day).astimezone(dt.timezone.utc).hour, expected)

    def test_position_age_skips_holiday_and_weekend(self):
        self.assertEqual(engine.weekdays_between("2026-12-23", "2026-12-28"), 2)

    def test_unknown_year_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "2030"):
            calendar.session_close("2030-01-02")

    def test_ny_date_at_utc_boundary(self):
        with patch.object(engine, "ny_now", return_value=clock("2026-12-24T23:30:00")):
            self.assertEqual(engine.us_today(), "2026-12-24")

    def test_current_quote_date_even_if_price_unchanged(self):
        with patch.object(engine, "ny_now", return_value=clock("2026-12-28T10:05:00")):
            self.assertFalse(engine.current_quote(quote("2026-12-24"), "2026-12-28"))
            self.assertTrue(engine.current_quote(quote("2026-12-28", 100, 100), "2026-12-28"))
            self.assertFalse(engine.current_quote({"datetime": "invalid", "price": 100}, "2026-12-28"))
            self.assertFalse(engine.current_quote(quote("2026-12-28", float("nan")), "2026-12-28"))


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.reports = self.root / "reports"
        self.reports.mkdir()
        self.paths = {name: self.root / fname for name, fname in
                      {"CFG_P": "config.json", "STATE_P": "state.json",
                       "TRADES_P": "trades.csv", "HIST_P": "history.csv",
                       "STRATLOG_P": "strategy_log.json"}.items()}
        # 复制配置后清除不相干的推送设置；所有交易账本都是合成数据。
        cfg = json.loads((Path(engine.__file__).parent / "config.json").read_text())
        cfg["universe"] = ["AAA"]
        cfg.pop("push", None)
        state = {"cash_usd": 900, "positions": {"AAA": {"qty": 1, "avg_cost": 100,
                 "entry_date": "2026-12-23", "high_since_entry": 100}},
                 "peak_equity_usd": 1000, "kill_switch": False,
                 "consecutive_miss": 2, "strategy_version": 3}
        self.paths["CFG_P"].write_text(json.dumps(cfg))
        self.paths["STATE_P"].write_text(json.dumps(state))
        self.paths["STRATLOG_P"].write_text("[]")
        self.paths["TRADES_P"].write_text(",".join(paper.TRADES_HEADER) + "\n")
        self.paths["HIST_P"].write_text(",".join(paper.HIST_HEADER) + "\n"
            "2026-12-23,900,100,1000,6706,0,0,0,-\n")
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.multiple(paper, REPORTS_D=self.reports, **self.paths))
        self.stack.enter_context(patch.object(engine, "fetch", side_effect=AssertionError("network forbidden")))
        self.issue = self.stack.enter_context(patch.object(engine, "create_issue"))
        self.workflow = self.stack.enter_context(patch.object(engine, "ensure_close_workflow"))
        self.quotes = self.stack.enter_context(patch.object(engine, "get_quotes", return_value={"SPY": quote("2026-12-24")}))
        self.daily = self.stack.enter_context(patch.object(engine, "get_daily", return_value=[bar("2026-12-23"), bar("2026-12-24", 101)]))

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def run_engine(self, mode, now):
        with patch.object(engine, "ny_now", return_value=clock(now)), patch.object(sys, "argv", ["cloud_engine.py", mode]):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(engine.main(), 0)

    def assert_unchanged(self, before):
        self.assertEqual(before, self.snapshot())
        self.issue.assert_not_called()

    def test_holiday_main_never_fetches_or_writes(self):
        before = self.snapshot()
        for day in ("2026-12-25", "2027-01-01", "2026-12-12", "2026-11-26"):
            for mode in ("intraday", "close"):
                with self.subTest(day=day, mode=mode):
                    self.run_engine(mode, day + "T16:30:00")
                    self.assert_unchanged(before)
        self.quotes.assert_not_called()
        self.daily.assert_not_called()
        self.workflow.assert_not_called()

    def test_holiday_backfill_never_writes(self):
        before = self.snapshot()
        cfg = paper.load_json(paper.CFG_P)
        with patch.object(engine, "ny_now", return_value=clock("2026-12-28T16:30:00")):
            engine.do_close(cfg, "2026-12-25", False, backfill=True)
        self.assert_unchanged(before)
        self.daily.assert_not_called()

    def test_backfill_candidates_exclude_spurious_holiday_bars(self):
        self.daily.return_value = [bar("2026-12-24"), bar("2026-12-25"), bar("2026-12-26")]
        with patch.object(engine, "first_trade_date", return_value="2026-12-23"):
            self.assertEqual(engine.pending_close_dates("2026-12-28"), ["2026-12-24"])

    def test_stale_quotes_cannot_trigger_open_session_intraday(self):
        before = self.snapshot()
        self.run_engine("intraday", "2026-12-28T10:05:00")
        self.assert_unchanged(before)
        self.workflow.assert_not_called()

    def test_normal_winter_close_not_before_16_et(self):
        before = self.snapshot()
        self.run_engine("close", "2026-12-28T15:45:00")
        self.assert_unchanged(before)
        self.daily.assert_not_called()

    def test_missing_current_bar_does_not_use_quote_fallback(self):
        before = self.snapshot()
        self.daily.side_effect = lambda sym, *a: ([bar("2026-12-24"), bar("2026-12-28")]
            if sym == "SPY" else [bar("2026-12-24")])
        self.run_engine("close", "2026-12-28T16:15:00")
        self.assert_unchanged(before)
        self.quotes.assert_not_called()

    def test_missing_benchmark_does_not_increment_miss(self):
        before = self.snapshot()
        self.daily.side_effect = lambda sym, *a: ([bar("2026-12-23")]
            if sym == "SPY" else [bar("2026-12-24")])
        self.run_engine("close", "2026-12-24T13:15:00")
        self.assert_unchanged(before)

    def test_valid_intraday_writes_only_today(self):
        self.quotes.return_value = {"SPY": quote("2026-12-24", 100, 100),
                                    "AAA": quote("2026-12-24", 100, 100),
                                    "OLD": quote("2026-12-23")}
        self.run_engine("intraday", "2026-12-24T10:30:00")
        self.assertEqual(paper.load_json(paper.STATE_P)["last_intraday_run"], "2026-12-24")
        self.assertTrue((self.reports / "2026-12-24_decision.html").exists())
        self.assertEqual(len(paper.read_csv_rows(paper.TRADES_P)), 0)
        self.issue.assert_not_called()

    def test_normal_close_after_holiday(self):
        self.daily.return_value = [bar("2026-12-24"), bar("2026-12-28", 102)]
        self.run_engine("close", "2026-12-28T16:15:00")
        rows = paper.read_csv_rows(paper.HIST_P)
        self.assertEqual(rows[-1]["date"], "2026-12-28")
        self.assertEqual(paper.load_json(paper.STATE_P)["last_close_run"], "2026-12-28")
        self.issue.assert_called_once()

    def test_early_close_records_once(self):
        before = self.snapshot()
        self.run_engine("close", "2026-12-24T12:59:00")
        self.assert_unchanged(before)
        self.run_engine("close", "2026-12-24T13:15:00")
        state = paper.load_json(paper.STATE_P)
        rows = paper.read_csv_rows(paper.HIST_P)
        self.assertEqual(state["last_close_run"], "2026-12-24")
        self.assertEqual(state["consecutive_miss"], 3)
        self.assertEqual(rows[-1]["date"], "2026-12-24")
        self.assertEqual(len(rows), 2)
        self.assertTrue((self.reports / "2026-12-24_pnl.html").exists())
        self.issue.assert_called_once()
        after = self.snapshot()
        self.run_engine("close", "2026-12-24T13:30:00")
        self.assertEqual(after, self.snapshot())
        self.issue.assert_called_once()


if __name__ == "__main__":
    unittest.main()
