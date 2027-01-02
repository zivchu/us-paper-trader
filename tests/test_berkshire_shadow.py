import copy
import datetime as dt
import unittest
import berkshire_shadow as b

D=dt.date(2026,12,29)

def verified(symbol="AAA",market="US"):
    return {"security":{"ticker":symbol,"market":market},"as_of":"2026-12-29",
            "verdict":"QUALITY_PASS","evidence_level":"two_source_latest",
            "evidence_audit":{"latest_core_complete":True},
            "metrics":{k:{"status":"PASS"} for k in b.METRICS},
            "annual":[{"filed_at":"2026-11-01"}],"triage_score":"7"}

def history():
    return [{"date":"2026-12-28","equity_usd":"1692.87"},
            {"date":"2026-12-29","equity_usd":"1700"}]

class ShadowTests(unittest.TestCase):
    def test_fixed_baseline(self):
        x=b.progress(history(),D)
        self.assertEqual(x["target_equity_usd"],2200.73)
        self.assertEqual(x["latest_equity_usd"],1700)
        with self.assertRaises(ValueError):
            b.progress(history()[1:],D)
    def test_holiday_and_future_not_marked(self):
        h=history()+[{"date":"2027-01-01","equity_usd":9999},{"date":"2027-01-02","equity_usd":9999},{"date":"2027-01-04","equity_usd":9999}]
        self.assertEqual(b.progress(h,dt.date(2027,1,3))["latest_equity_usd"],1700)
    def test_duplicate_history(self):
        with self.assertRaises(ValueError):
            b.progress(history()+[history()[0]],D)
    def test_max_drawdown_observed(self):
        h=history()+[{"date":"2026-12-30","equity_usd":1530}]
        self.assertAlmostEqual(b.progress(h,dt.date(2026,12,30))["observed_max_drawdown_pct"],10)
    def test_quality_pass_is_only_review(self):
        self.assertEqual(b.gate("AAA",verified(),D)[0],"RESEARCH_REVIEW")
    def test_fixture_rejected(self):
        r=verified();r["evidence_level"]="fixture"
        self.assertEqual(b.gate("AAA",r,D)[0],"NEEDS_EVIDENCE")
    def test_future_and_stale_block(self):
        for x in ("2026-12-30","2026-10-01",None):
            r=verified();r["as_of"]=x
            self.assertEqual(b.gate("AAA",r,D)[0],"STALE_OR_FUTURE")
    def test_future_filing_block(self):
        r=verified();r["annual"][0]["filed_at"]="2027-01-01"
        self.assertEqual(b.gate("AAA",r,D)[0],"NEEDS_EVIDENCE")
    def test_missing_metric_block(self):
        r=verified();del r["metrics"]["dilution"]
        self.assertEqual(b.gate("AAA",r,D)[0],"NEEDS_EVIDENCE")
    def test_leverage_excluded_even_with_pass(self):
        self.assertEqual(b.gate("FNGU",verified("FNGU"),D)[0],"SEPARATE_LEVERAGED")
    def test_non_us_and_no_mutation(self):
        cfg={"universe":["AAA","FNGU"],"risk":{"max_drawdown_pct":20}}
        state={"positions":{"ZZZ":{}},"cash_usd":1000,"kill_switch":True}
        rows=[verified("AAA","HK"),verified("FNGU")]
        args=(cfg,state,history(),rows,{})
        old=copy.deepcopy(args)
        out=b.build(*args,D)
        self.assertEqual(args,old)
        self.assertTrue(out["risk"]["kill_switch"])
        self.assertEqual(out["review_ready"],[])
        self.assertEqual([r["research_status"] for r in out["all_candidates"]],["NO_RESEARCH","SEPARATE_LEVERAGED","NO_RESEARCH"])
    def test_bars_no_future_and_no_stale(self):
        session=dt.date(2026,12,28)
        rows=[{"date":(session-dt.timedelta(days=22-i)).isoformat(),"close":100+i,"high":100+i,"volume":1000} for i in range(23)]
        a=b.technical(rows,session)
        self.assertIsNotNone(a)
        self.assertEqual(a,b.technical(rows+[{"date":"2026-12-29","close":1000,"high":1000,"volume":1000}],session))
        self.assertIsNone(b.technical(rows[:-1],session))
        self.assertIsNone(b.technical(rows+[rows[-1]],session))
    def test_end_date_frozen(self):
        h=history()+[{"date":"2027-02-01","equity_usd":3000}]
        self.assertEqual(b.progress(h,dt.date(2027,2,1))["latest_equity_usd"],1700)
    def test_benchmark_missing_not_zero(self):
        cfg={"universe":[],"risk":{"max_drawdown_pct":20}}
        state={"positions":{}}
        bars={"SPY":[{"date":"2026-12-28","close":100},{"date":"2026-12-29","close":103}]}
        out=b.build(cfg,state,history(),[],bars,D)
        self.assertEqual(out["benchmark_total_return_pct"],{"SPY":3,"QQQ":None})

if __name__=="__main__":
    unittest.main()
