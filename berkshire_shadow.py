"""Read-only prospective AI Berkshire / paper-trader bridge (no order execution).
Run with a dated Berkshire screen.json and optional completed-session OHLCV JSON.
Outputs JSON to stdout only; never writes to the simulated account or the repository.
"""
import argparse
import csv
import datetime as dt
import json
import math
from pathlib import Path

# These are currently identified leveraged/inverse exchange-traded products,
# not corporate equity eligible for the seven Berkshire ratios.
LEVERAGED = frozenset("TQQQ SQQQ SOXL SOXS UPRO SPXL TSLL NVDL FNGU LABU".split())
METRICS = ("roe", "fcf", "cover", "gross", "conversion", "net", "dilution")
BASE_DATE = "2026-12-28"
BASE_EQUITY = 1692.87
END_DATE = "2027-01-29"
TARGET = 0.30
# NYSE holiday closures within this fixed study window (not a general calendar).
CHALLENGE_CLOSED = {"2027-01-01", "2027-01-18"}

def number(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None

def valid_date(x):
    try:
        return dt.date.fromisoformat(x)
    except (TypeError, ValueError):
        return None

def progress(history, as_of, base_date=BASE_DATE, base_equity=BASE_EQUITY):
    # Only use the last observed row at/before as_of, never impute a missing price.
    # Do not use the CSV's precomputed drawdown: older rows may include holidays.
    rows = {}
    for r in history:
        date = valid_date(r.get("date"))
        val = number(r.get("equity_usd"))
        if not date or val is None or val <= 0 or date > as_of or date.weekday() >= 5 or date.isoformat() in CHALLENGE_CLOSED:
            continue
        if date in rows:
            raise ValueError("duplicate account history date; resolve before scoring")
        rows[date] = val
    base = valid_date(base_date)
    if rows.get(base) is None or not math.isclose(rows[base],base_equity,abs_tol=.005):
        raise ValueError("challenge baseline is missing or different; do not silently reset it")
    window = sorted((d,v) for d,v in rows.items() if base<=d<=min(as_of,valid_date(END_DATE)))
    peak=base_equity; max_dd=0
    for _,v in window:
        peak=max(peak,v)
        max_dd=max(max_dd,1-v/peak)
    date,equity=window[-1]
    return {"baseline_date":base_date,"baseline_equity_usd":base_equity,
            "latest_history_date":date.isoformat(),"latest_equity_usd":equity,
            "period_return_pct":round((equity/base_equity-1)*100,4),
            "target_equity_usd":round(base_equity*(1+TARGET),2),
            "remaining_return_pct":round((base_equity*(1+TARGET)/equity-1)*100,4),
            "observed_max_drawdown_pct":round(max_dd*100,4),
            "history_note":"Observed ledger marks only; check exchange calendar, stale or incomplete dates before interpreting. No missing-day imputation.",
            "end_date":END_DATE}

def rsi_wilder(closes, period=14):
    if len(closes) <= period:
        return None
    deltas = [b-a for a,b in zip(closes,closes[1:])]
    gain=sum(max(x,0) for x in deltas[:period])/period
    loss=sum(max(-x,0) for x in deltas[:period])/period
    for x in deltas[period:]:
        gain=(gain*(period-1)+max(x,0))/period
        loss=(loss*(period-1)+max(-x,0))/period
    return 100.0 if loss==0 else 100-100/(1+gain/loss)

def technical(bars, session):
    # All OHLCV records must be explicit completed daily sessions. Use the
    # latest close as the observation, not an intraday quote or future bar.
    if not session:
        return None
    clean={}
    for b in bars:
        d=valid_date(b.get("date"))
        if d is None or d>session:
            continue
        c,h,v=map(number,(b.get("close"),b.get("high"),b.get("volume")))
        if d in clean or c is None or h is None or v is None or c<=0 or h<c or v<0:
            return None
        clean[d]=(c,h,v)
    if session not in clean or len(clean)<22:
        return None
    seq=[clean[d] for d in sorted(clean)]
    # Match engine semantics using current close as proxy for live price.
    previous=seq[:-1]
    live=seq[-1][0]
    closes=[b[0] for b in previous]
    h20=max(b[1] for b in previous[-20:])
    base=[b[2] for b in previous[-21:-1]]
    vr=previous[-1][2]/(sum(base)/len(base)) if sum(base)>0 else None
    rs=rsi_wilder(closes+[live])
    dist=(live/h20-1)*100
    mom=(live/closes[-6]-1)*100
    core=dist>-3 and mom>3 and 55<=rs<=78
    grade="A" if core and vr is not None and vr>1.3 else "B" if core else None
    return {"session":session.isoformat(),"dist20":dist,"mom5":mom,"rsi":rs,
            "volratio":vr,"grade":grade,"close":live}

def gate(symbol,row,as_of):
    if symbol in LEVERAGED:
        return "SEPARATE_LEVERAGED", "杠杆/反向 ETP，非 Berkshire 企业财务筛选对象"
    if row is None:
        return "NO_RESEARCH", "缺 Berkshire 研究包"
    stamp=valid_date(row.get("as_of"))
    if not stamp or stamp>as_of or (as_of-stamp).days>30:
        return "STALE_OR_FUTURE", "研究包过期/时间不成立"
    verdict=row.get("verdict")
    if verdict!="QUALITY_PASS":
        return verdict or "NO_RESEARCH", "质量筛选未完整通过"
    if row.get("evidence_level")!="two_source_latest" or not row.get("evidence_audit",{}).get("latest_core_complete"):
        return "NEEDS_EVIDENCE", "关键指标未达到两源核验要求"
    metrics=row.get("metrics",{})
    if any(metrics.get(k,{}).get("status")!="PASS" for k in METRICS):
        return "NEEDS_EVIDENCE", "七项质量指标准入不完整"
    annual=row.get("annual",[])
    if not annual or any(not valid_date(x.get("filed_at")) or valid_date(x["filed_at"])>as_of for x in annual):
        return "NEEDS_EVIDENCE", "财报披露日未证实或晚于研究日"
    # Even full quantitative passes need primary-report and valuation review.
    return "RESEARCH_REVIEW", "质量初筛通过，仍须核对历史财报、估值、催化剂与四视角反证"

def build(config,state,history,screens,bars,as_of,session=None):
    indexed={}
    for row in screens:
        sec=row.get("security",{})
        if sec.get("market")!="US":
            continue
        sym=sec.get("ticker")
        if not isinstance(sym,str) or not sym:
            continue
        if sym in indexed:
            # Choose newest only, reject ambiguous same-day duplications.
            old=indexed[sym]
            if row.get("as_of")==old.get("as_of"):
                raise ValueError("duplicate US research row: "+sym)
            if str(row.get("as_of"))<str(old.get("as_of")):
                continue
        indexed[sym]=row
    universe=list(dict.fromkeys(config["universe"]+list(state.get("positions",{}))))
    candidates=[]
    for sym in universe:
        row=indexed.get(sym)
        status,reason=gate(sym,row,as_of)
        m=technical(bars.get(sym,[]),session)
        candidates.append({"symbol":sym,"held":sym in state.get("positions",{}),
            "research_status":status,"reason":reason,
            "triage_score":number(row.get("triage_score")) if row else None,
            "financial_years":row.get("financial_years",0) if row else 0,
            "research_as_of":row.get("as_of") if row else None,"technical":m,
            "next_step":"REVIEW_ONLY" if status=="RESEARCH_REVIEW" else "OBSERVE_ONLY"})
    obs = sorted([x for x in candidates if x["research_status"]=="NEEDS_EVIDENCE" and x["triage_score"] is not None],
        key=lambda x: (-x["triage_score"], -(x["technical"] or {}).get("mom5",-1000),x["symbol"]))
    p=progress(history,as_of)
    eq=p["latest_equity_usd"]
    peak=number(state.get("peak_equity_usd"))
    # Not the study-period drawdown; only as reliable as current engine state.
    benchmark={}
    for ticker in ("SPY","QQQ"):
        closes={b["date"]:number(b.get("close")) for b in bars.get(ticker,[]) if valid_date(b.get("date"))}
        start=closes.get(BASE_DATE)
        end=closes.get(p["latest_history_date"])
        benchmark[ticker]=round((end/start-1)*100,4) if start and end and start>0 and end>0 else None
    risk={"kill_switch":bool(state.get("kill_switch")),
          "state_last_close":state.get("last_close_run"),
          "cash_usd":state.get("cash_usd"),
          "configured_max_drawdown_pct":config["risk"]["max_drawdown_pct"],
          "estimated_from_state_peak_pct":round(max(0,1-eq/peak)*100,4) if peak and peak>0 and state.get("last_close_run")==p["latest_history_date"] else None,
          "position_count":len(state.get("positions",{}))}
    return {"mode":"READ_ONLY_SHADOW_NO_ORDERS","as_of":as_of.isoformat(),
            "technical_session":session.isoformat() if session else None,"progress":p,"risk":risk,
            "benchmark_total_return_pct":benchmark,
            "all_candidates":candidates,"research_queue":[x["symbol"] for x in obs],
            "review_ready":[x["symbol"] for x in candidates if x["research_status"]=="RESEARCH_REVIEW"],
            "caveats":["30% 是挑战目标，不是收益预测。","收盘扫描不等于下一交易时段成交；不生成或伪造模拟收益。",
            "初筛不等于买入信号；执行需另行审查。杠杆及反向产品单独研究。"]}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--account-dir",type=Path,default=Path("."))
    p.add_argument("--screen",type=Path,action="append",required=True)
    p.add_argument("--as-of",required=True)
    p.add_argument("--bars",type=Path)
    p.add_argument("--session",help="confirmed completed NYSE session date; required with --bars")
    a=p.parse_args()
    as_of=valid_date(a.as_of)
    session=valid_date(a.session)
    if not as_of or (a.bars and not session) or (session and session>as_of):
        p.error("invalid as-of/session")
    root=a.account_dir
    with (root/"history.csv").open(newline="",encoding="utf-8-sig") as f:
        history=list(csv.DictReader(f))
    load=lambda x:json.loads(x.read_text(encoding="utf-8-sig"))
    screens=[]
    for f in a.screen:
        screens.extend(load(f))
    report=build(load(root/"config.json"),load(root/"state.json"),history,
                 screens,load(a.bars) if a.bars else {},as_of,session)
    print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
