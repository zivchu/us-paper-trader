# AI Berkshire × 美股模拟盘：一月挑战（影子研究 V1）

## 实验边界

2026-12-29 至 2027-01-29 美东，使用 12-28 最后一笔有效模拟账本收盘净值 USD 1,692.87 作固定基线。目标 +30% = USD 2,200.73。收益不保证；不以增加杠杆、放宽止损或改写历史追绩效。当前生产策略、自动化 workflow、配置、持仓、成交、历史均未改动。休市/陈旧行情修复 PR #66 独立审查。

现有策略使用短周期动量；Berkshire 的 7 项长期财务指标是企业质量的研究入口，不保证一个月涨幅。10 个杠杆/反向 ETP 与 10 个个股分开，前者不能套用企业 ROE/利润率筛选。对杠杆日重置风险见 [SEC 投资者公告](https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-alerts/sec)。

## 运行方法（只读）

先在独立的 AI Berkshire 项目生成**当期** screen.json。初始 24 只美股池仅覆盖 NVDA、AMD、AVGO 三只当前模拟盘个股；扩展筛选 TSLA、PLTR、COIN、MSTR、MU、HOOD、SMCI，使个股覆盖 10/10。财务/加密资产特殊模式 COIN、HOOD、MSTR 单独评审。数据源不足或不足十年则 NEEDS_EVIDENCE，不晋级。

本桥接器不包含财务数据下载；接受 Berkshire 真实生成的 screen.json（可重复 --screen）；只接美国市场，安全地处理过时/未来/缺失数据。可选 OHLCV JSON 为 {ticker: [{date, close, high, volume}, ...]}；必须由外部提供已完成交易日数据，包括 SPY、QQQ 和至少 22 根价格口径一致的日线；--session 是已核实的最新完整交易日。当前收盘价作为观察价，估算现有动量 A/B 信号，**不是**实盘入场，也不产生新的成交或假设回报。

```bash
python berkshire_shadow.py --account-dir . \
  --screen /path/to/berkshire/initial-run/screen.json \
  --screen /path/to/additional/screen.json \
  --as-of 2026-12-29 \
  --bars /path/to/completed-bars.json --session 2026-12-28
python -m unittest discover -s tests -v
```

输出仅 stdout；不会调用 cloud_engine.py 或 paper.py。数据过期、质量不达标、单源或披露日期不明一律仅观察。完全通过 7 项、最新核心两源、披露时间约束，也只进入 RESEARCH_REVIEW，须补原财报、合理估值、最新催化与反证，不能自动下单。禁止用今天的筛选结果回测过去。

## 迭代及验收

- 日度（美股正常收盘后）：净值、固定基线累计收益、目标差距、SPY/QQQ 同期复权收盘总回报、区间观测最大回撤、现有持仓与风控；核对收盘日期，不把休市或缺行情算 0%。
- 周度：复核模拟盘交易/遗漏信号、财务质量/最新公告、估值与催化剂、动量过滤效果，比较基准，不重设目标起点。不因连续未达标自动加杠杆或调整阈值。
- 仍使用原配置风险上限；若靠近 20% 峰值回撤、行情数据失效或 kill_switch 触发，优先复查风险。建议单独审查更严格风险预算（不在本 PR 中改策略）。
- 持续积累前瞻记录；有足够新样本才考虑下一 PR 将研究门槛纳入模拟盘执行。先审查、再合并；不能保证达成 30%。
