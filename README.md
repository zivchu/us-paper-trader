# us-paper-trader

美股 1% 目标模拟盘 · 云端自动交易系统（模拟盘实验，非真实资金）

- 本金：¥12,000 ≈ $1,789.44（USDCNY 6.706）
- 目标：日收益 +1%（极激进的实验目标，全程如实记录）
- 架构：GitHub Actions 云端保底执行（cloud_engine.py，纯标准库零依赖）+ 本地 WorkBuddy AI 分析增强层
- 定时（UTC，周一至五）：intraday 14:00/14:15/14:30（原调度不变）；close 20:15/20:30/20:45、21:15/21:30/21:45（兼顾夏/冬令时，由引擎按纽约时间确认收盘）。交易日历覆盖 2026–2029，休市不交易、不记账；到期须更新 `market_calendar.py`。收盘须有持仓及 SPY 当日有效日K，缺数据等待下一窗口。
- 数据源：腾讯行情（qt.gtimg.cn 实时报价）+ stockanalysis.com 日K + CNBC 报价交叉验证
- 策略：momentum_breakout v1（见 config.json）——出场：止损 -6% / 止盈 +9% / 时间止损 5 日 / 移动止盈 5%；入场：20日新高 + 5日动量 + RSI + 量比
- 风控：单仓 ≤35%、最多 4 仓、现金 ≥5%、净值回撤 >20% 触发 kill-switch 强制清仓
- 状态文件：state.json / history.csv / trades.csv / strategy_log.json（本仓库为唯一事实源；本地副本运行时先同步）
- 报告：reports/YYYY-MM-DD_decision.html（盘中决策）与 reports/YYYY-MM-DD_pnl.html（收盘收益）；收盘后自动创建 GitHub Issue 摘要

⚠️ 模拟盘实验，仅供学习研究，不构成任何投资建议。

## 离线回归测试

```bash
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -v
```

使用合成临时账本与模拟行情，验证休市、提前收盘、冬令时、陈旧行情和幂等保护，不访问网络或更改既有账本。
