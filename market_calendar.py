"""美股核心交易日历（NYSE 股票/ETF；仅标准库）。

来源：
https://www.nyse.com/publicdocs/nyse/ICE_NYSE_2026_Yearly_Trading_Calendar.pdf
https://www.nyse.com/trade/hours-calendars
核对日期：2026-12-28。覆盖 2026–2029；超出范围拒绝运行，须更新日历。
临时休市仍需行情日期验证；不能单靠价格是否变动判定。
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
HOLIDAYS = {
    2026: "01-01 01-19 02-16 04-03 05-25 06-19 07-03 09-07 11-26 12-25",
    2027: "01-01 01-18 02-15 03-26 05-31 06-18 07-05 09-06 11-25 12-24",
    2028: "01-17 02-21 04-14 05-29 06-19 07-04 09-04 11-23 12-25",
    2029: "01-01 01-15 02-19 03-30 05-28 06-19 07-04 09-03 11-22 12-25",
}
EARLY_CLOSE = {
    2026: "11-27 12-24",
    2027: "11-26",
    2028: "07-03 11-24",
    2029: "07-03 11-23 12-24",
}


def session_close(day):
    """返回美东核心收盘时间；周末/法定休市返回 None。"""
    d = date.fromisoformat(day)
    if d.year not in HOLIDAYS:
        raise ValueError(f"未覆盖 {d.year} 年交易日历；请先更新 market_calendar.py")
    key = d.strftime("%m-%d")
    if d.weekday() >= 5 or key in HOLIDAYS[d.year].split():
        return None
    hour = 13 if key in EARLY_CLOSE[d.year].split() else 16
    return datetime.combine(d, time(hour), tzinfo=NY)


def sessions_between(start, end):
    """不含建仓日、含结束日；仅计算交易所开市日。"""
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    count = 0
    while a < b:
        a += timedelta(days=1)
        if session_close(a.isoformat()) is not None:
            count += 1
    return count
