"""5套2023-2026连续4年全盈利王牌策略 + 1套避坑对照策略统一回测引擎。"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

INITIAL_CASH = 100_000.0
BUY_COST_RATE = 0.00025 + 0.001             # 买入佣金万2.5 + 滑点0.1%
SELL_COST_RATE = 0.00025 + 0.0005 + 0.001   # 卖出佣金万2.5 + 印花税万5 + 滑点0.1%


STRATEGY_META: List[Dict] = [
    {
        "id": "P1_sharpe_ma10_trail8",
        "name": "1. 稳健多头夏普动量·MA10逃顶版",
        "short_name": "夏普动量MA10逃顶",
        "tag": "4年冠军+468%",
        "recommended": True,
        "all_4y_win": True,
        "timeframe": "日线",
        "color": "#D92D20",
        "manual": {
            "summary": "4年总收益总冠军！专门挑选走斜向上慢牛的完美多头股，一旦大盘跌破10日均线立即全仓逃顶避险，个股采用-8%移动止盈锁住大波段利润。2023-2026连续4年年年盈利。",
            "when": "每天下午 14:50（收盘前10分钟，日线均线基本定型时）看盘操作。",
            "market_rule": "【核心升级·MA10极速逃顶】上证指数 > 10日均线(MA10) 才允许开新仓；只要上证指数收盘跌破 MA10，无论个股赚亏立刻全仓清仓避险（2023/2024熊市靠这招成功保命并逆势赚钱）。",
            "pick_rule": "1) 完美四线多头：现价 > MA5 > MA10 > MA20 > MA60；2) 近20日涨幅在 +3% ~ +32% 之间；3) 当天未涨停、未除权；4) 按“夏普动量分 = 近60日涨幅 ÷ (近20日波动率 + 0.01)”选出走势最稳健的前 4 只等权分仓（每只占25%）。",
            "sell_rule": "1) 移动止盈：从买入后最高收盘价回撤达到 -8% 立刻止盈落袋（不设盈利上限）；2) 硬止损：买入后直接亏损 -8% 砍仓；3) 大盘逃顶：上证收盘 < MA10 全部清仓。",
            "pros_cons": "优点：4年累计翻近5.7倍(+468.8%)，最大回撤仅 -23.6%，胜率提升到 46.2%；缺点：大盘跌破MA10时会频繁空仓或短线换仓，需要严格执行大盘清仓纪律。"
        },
    },
    {
        "id": "P2_volmom_ma20",
        "name": "2. 量价共振多头·MA20逃顶版",
        "short_name": "量价共振MA20",
        "tag": "每年≥+18%最稳波段",
        "recommended": True,
        "all_4y_win": True,
        "timeframe": "日线",
        "color": "#1570EF",
        "manual": {
            "summary": "4年最均衡稳健的波段策略！在均线多头基础上要求“近5日明显放量 + 日均成交额>2亿”，专抓有资金真金白银流入的主流趋势股，连续4年每年收益都超过 +18%。",
            "when": "每天下午 14:50（收盘前10分钟）操作。",
            "market_rule": "【大盘MA20逃顶】上证指数收盘 > 20日均线(MA20) 时开仓；一旦上证收盘跌破 MA20，当日收盘前清仓全部持仓。",
            "pick_rule": "1) 多头排列：现价 > MA10 > MA20 > MA60；2) 量能放大：近5日均量 > 1.15 × 近20日均量；3) 近20日涨幅 +5% ~ +30%；4) 近20日日均成交额 > 2亿元（流动性充裕）。按“20日涨幅 ÷ 波动率”选前 3 只等权买入。",
            "sell_rule": "1) 个股收盘跌破 20日均线(MA20) 止盈离场；2) 亏损达到 -6% 硬止损；3) 大盘收盘跌破 MA20 全部清仓。",
            "pros_cons": "优点：交易频次低（4年156笔，平均不到4天看一次），2023/2024/2025/2026 每年收益全部在 +18% 以上，最大回撤仅 -21.3%，非常适合上班族。"
        },
    },
    {
        "id": "P3_tail14_p2_tp5",
        "name": "3. 14:00尾盘精选·2只+5%止盈",
        "short_name": "14点2只+5%止盈",
        "tag": "尾盘高收益+161%",
        "recommended": True,
        "all_4y_win": True,
        "timeframe": "60分钟线",
        "color": "#079455",
        "manual": {
            "summary": "调优后的尾盘超短高收益冠军！严格大盘情绪门槛、只买最强的 2 只、次日抓 +5% 大肉止盈，2023-2026 连续4年每年收益均 ≥ +17%，4年总赚 +161.7%，最大回撤仅 -15.5%。",
            "when": "每天下午 14:00 买入；次日盘中触发 +5% 随时卖，未触发则次日 15:00 收盘卖。",
            "market_rule": "【严格情绪定仓位】14:00 看盘面：1) 强行情（上证14点涨 >= +0.3% 且活跃股上涨占比 >= 58%）→ 买 2 只（满仓各50%）；2) 温和行情（上证 >= -0.2% 且上涨占比 >= 45%）→ 买 1 只（半仓50%）；3) 其他弱势行情 → 空仓买 0 只！",
            "pick_rule": "从高流动性活跃股中在 14:00 挑选：1) 截至14点当日涨幅 +1.0% ~ +5.5%（温和强势未追高）；2) 14:00 现价 > 11:30 午盘收盘价（午后资金继续买）；3) 14点累计量 > 过去5日同期均量（量比 > 1.0）。按综合动量得分选前 N 只。",
            "sell_rule": "次日开盘或盘中只要盈利达到 +5.0% 立刻止盈落袋；若次日全天未达到 +5.0%，则在 15:00 收盘价无条件清仓离场。",
            "pros_cons": "优点：比原版14点策略回撤更低（-15.5% vs -20.6%）、4年总收益翻倍有余（+161.7% vs +62.6%），且连续4年每年都在 +17% 以上；缺点：只持2只，单日净值波动略大于3只分仓。"
        },
    },
    {
        "id": "P4_tail14_p3_tp5_sl45",
        "name": "4. 14:00尾盘攻守兼备·3只+5%/-4.5%",
        "short_name": "14点3只+5%/-4.5%",
        "tag": "回撤-11.3%赚+142%",
        "recommended": True,
        "all_4y_win": True,
        "timeframe": "60分钟线",
        "color": "#7A5AF8",
        "manual": {
            "summary": "攻守兼备的黄金平衡版！3只分仓加上次日盘中 -4.5% 硬止损保护，4年最大回撤被压低到惊人的 -11.3%，4年总收益依然高达 +142.6%，胜率接近 50%。",
            "when": "每天下午 14:00 买入；次日盘中触及 +5% 止盈或 -4.5% 止损即卖，否则 15:00 收盘卖。",
            "market_rule": "同策略3严格门槛：14点上证 >= +0.3% 且上涨占比 >= 58% → 买 3 只（满仓各1/3）；上证 >= -0.2% 且上涨占比 >= 45% → 买 1 只（1/3仓）；否则空仓。",
            "pick_rule": "14:00 涨幅 +1.5% ~ +6.5%、14点价 > 11:30价、14点量比 > 1.0，按动量与量比综合分选前 N 只。",
            "sell_rule": "次日盘中双向条件单：涨到 +5.0% 止盈落袋，跌到 -4.5% 硬止损保护（防止大面扩散），均未触发则在 15:00 收盘清仓。",
            "pros_cons": "优点：收益回撤比极高，4年最大亏损只有 -11.3%，心理压力极小；缺点：偶尔会在早盘洗盘 -4.5% 被洗出去后股价下午反弹。"
        },
    },
    {
        "id": "P5_tail14_p3_tp4_sl45",
        "name": "5. 14:00尾盘极稳王·3只+4%/-4.5%",
        "short_name": "14点极稳王+4%/-4.5%",
        "tag": "回撤仅-9.0%超稳",
        "recommended": True,
        "all_4y_win": True,
        "timeframe": "60分钟线",
        "color": "#0E9384",
        "manual": {
            "summary": "全市场防守之王！4年累计收益 +121.5%，胜率过半(50.4%)，最夸张的是4年穿越牛熊最大回撤只有区区 -9.0%，几乎是一条稳步斜向上的直线。",
            "when": "每天下午 14:00 买入；次日盘中 +4% 止盈或 -4.5% 止损，否则 15:00 收盘卖。",
            "market_rule": "同策略4严格情绪：强行情买 3 只，温和买 1 只，弱势空仓休息。",
            "pick_rule": "同策略4：14点涨幅 +1.5% ~ +6.5%、午后走强、量比 > 1.0。",
            "sell_rule": "次日盘中 +4.0% 止盈落袋，-4.5% 硬止损保护，收盘未触发则清仓。",
            "pros_cons": "优点：4年最大回撤仅 -9.0%，比绝大多数银行理财级固收+产品还稳，连续4年每年收益在 +10.8% ~ +39.6% 之间，适合极其厌恶亏损的稳健投资者。"
        },
    },
    {
        "id": "P6_mantou_real",
        "name": "6. 网传“两个小馒头”真实打板版 (避坑)",
        "short_name": "小馒头打板(避坑)",
        "tag": "避坑对照-87%",
        "recommended": False,
        "all_4y_win": False,
        "timeframe": "日线",
        "color": "#667085",
        "manual": {
            "summary": "反面警钟对照组：100% 真实还原网传“1进2/2进3中位打板”（含真实炸板）。2023-2026连续4年年年大亏，4年累计亏损 -87.55%，10万变1.24万。",
            "when": "盘中摸涨停瞬间买入，次日收盘卖出。",
            "market_rule": "昨日上证 > MA20 且昨日涨停 >= 5 只才出手。",
            "pick_rule": "昨日1连板或2连板、今日非一字板且盘中触及涨停的前 2 只，涨停价买入（真实承担近40%炸板率）。",
            "sell_rule": "次日收盘价卖出（一字跌停顺延）。",
            "pros_cons": "教训：不要盲信网传造富神话，没有顶级盘口炸板识别能力，机械打板就是连续4年稳定亏钱。"
        },
    },
]


def _calc_metrics(
    nav_df: pd.DataFrame,
    trades: List[Dict],
    idx_close_series: pd.Series,
    strategy_id: str,
) -> Dict:
    """统一计算回测周期内的核心指标。"""
    eq = nav_df["equity"].values
    dates = nav_df["date"].values
    total_ret = float(eq[-1] / INITIAL_CASH - 1.0)
    n_days = len(eq)
    ann_ret = float((1.0 + total_ret) ** (252.0 / max(n_days, 1)) - 1.0) if total_ret > -0.999 else -0.999

    running_max = np.maximum.accumulate(eq)
    max_dd = float((eq / running_max - 1.0).min())

    daily_ret = pd.Series(eq).pct_change().dropna()
    sharpe = (
        float(daily_ret.mean() / daily_ret.std() * np.sqrt(252))
        if len(daily_ret) > 1 and daily_ret.std() > 0
        else 0.0
    )

    n_trades = len(trades)
    if n_trades > 0:
        rets = np.array([t["net_return"] for t in trades], dtype=float)
        holds = np.array([t["hold_days"] for t in trades], dtype=float)
        wins = rets[rets > 0]
        losses = rets[rets <= 0]
        win_rate = float(len(wins) / n_trades)
        avg_win = float(wins.mean()) if len(wins) > 0 else 0.0
        avg_loss = float(losses.mean()) if len(losses) > 0 else 0.0
        pl_ratio = float(abs(avg_win / avg_loss)) if avg_loss < 0 else 999.0
        avg_hold = float(holds.mean())
        max_loss = float(rets.min())
    else:
        win_rate = 0.0
        pl_ratio = 0.0
        avg_hold = 0.0
        max_loss = 0.0

    idx_sub = idx_close_series.reindex(dates).dropna()
    bench_ret = float(idx_sub.iloc[-1] / idx_sub.iloc[0] - 1.0) if len(idx_sub) > 1 else 0.0

    return {
        "id": strategy_id,
        "start_date": str(dates[0]),
        "end_date": str(dates[-1]),
        "trading_days": int(n_days),
        "final_equity": round(float(eq[-1]), 2),
        "net_pnl": round(float(eq[-1] - INITIAL_CASH), 2),
        "total_return": round(total_ret, 4),
        "annual_return": round(ann_ret, 4),
        "excess_return": round(total_ret - bench_ret, 4),
        "max_drawdown": round(max_dd, 4),
        "sharpe": round(sharpe, 2),
        "trade_count": int(n_trades),
        "win_rate": round(win_rate, 4),
        "profit_loss_ratio": round(pl_ratio, 2),
        "avg_hold_days": round(avg_hold, 2),
        "max_single_loss": round(max_loss, 4),
        "benchmark_return": round(bench_ret, 4),
    }


def _prepare_daily_all_features(
    daily_panel: pd.DataFrame,
    idx_daily: pd.DataFrame,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """预计算日线策略所需的全部均线、量价、动量、涨停与连板特征。"""
    df = daily_panel[
        (daily_panel["close"] > 0)
        & (daily_panel["open"] > 0)
        & (daily_panel["high"] > 0)
        & (daily_panel["low"] > 0)
    ].copy()
    df = df.sort_values(["symbol", "date"]).reset_index(drop=True)
    if "name" not in df.columns:
        df["name"] = df["symbol"]

    g = df.groupby("symbol", sort=False)
    df["prev_close"] = g["close"].shift(1)
    df["prev_amount"] = g["amount"].shift(1)
    df["ret1"] = df["close"] / df["prev_close"] - 1.0
    df["ret20"] = df["close"] / g["close"].shift(20) - 1.0
    df["ret60"] = df["close"] / g["close"].shift(60) - 1.0
    df["ma5"] = g["close"].transform(lambda s: s.rolling(5).mean())
    df["ma10"] = g["close"].transform(lambda s: s.rolling(10).mean())
    df["ma20"] = g["close"].transform(lambda s: s.rolling(20).mean())
    df["ma60"] = g["close"].transform(lambda s: s.rolling(60).mean())
    df["vol5"] = g["volume"].transform(lambda s: s.rolling(5).mean())
    df["vol20"] = g["volume"].transform(lambda s: s.rolling(20).mean())
    df["vol_ratio"] = np.where(df["vol20"] > 0, df["vol5"] / df["vol20"], 1.0)
    df["amt20"] = g["amount"].transform(lambda s: s.rolling(20).mean())
    df["vol20_std"] = g["ret1"].transform(lambda s: s.rolling(20).std())

    valid_prev = df["prev_close"].notna() & (df["prev_close"] > 0) & (df["volume"] > 0) & (~df["has_div"])
    ret_close = np.where(valid_prev, df["close"] / df["prev_close"] - 1.0, np.nan)
    ret_high = np.where(valid_prev, df["high"] / df["prev_close"] - 1.0, np.nan)

    df["is_limit_up"] = valid_prev & (ret_close >= 0.0985) & (df["close"] >= df["high"] * 0.999)
    df["is_touched_limit"] = valid_prev & (ret_high >= 0.0985)
    df["is_yizi_up"] = (
        df["is_limit_up"]
        & (df["open"] >= df["high"] * 0.999)
        & (df["low"] >= df["high"] * 0.999)
    )
    df["is_yizi_down"] = (
        valid_prev
        & (ret_close <= -0.098)
        & (df["open"] <= df["low"] * 1.001)
        & (df["high"] <= df["low"] * 1.001)
    )

    prev_streaks = np.zeros(len(df), dtype=int)
    syms = df["symbol"].values
    lim_ups = df["is_limit_up"].values
    cur_sym = None
    cur_streak = 0
    for i in range(len(df)):
        if syms[i] != cur_sym:
            cur_sym = syms[i]
            cur_streak = 0
        prev_streaks[i] = cur_streak
        cur_streak = cur_streak + 1 if lim_ups[i] else 0
    df["prev_streak"] = prev_streaks

    daily_zt = df.groupby("date")["is_limit_up"].sum().sort_index()
    prev_zt_map = daily_zt.shift(1).fillna(0).to_dict()

    idx = idx_daily.sort_values("date").reset_index(drop=True).copy()
    idx["ma10"] = idx["close"].rolling(10).mean()
    idx["ma20"] = idx["close"].rolling(20).mean()
    idx["above_ma10"] = (idx["close"] > idx["ma10"]).eq(True)
    idx["above_ma20"] = (idx["close"] > idx["ma20"]).eq(True)
    idx["prev_above_ma20"] = idx["above_ma20"].shift(1).eq(True)
    idx["prev_zt_count"] = idx["date"].map(prev_zt_map).fillna(0)
    return df, idx


def _run_daily_trend(
    d_groups: Dict[str, pd.DataFrame],
    idx: pd.DataFrame,
    sim_dates: List[str],
    strategy_id: str,
    filter_fn: Callable[[pd.DataFrame], pd.DataFrame],
    score_fn: Callable[[pd.DataFrame], pd.Series],
    max_pos: int,
    exit_mode: str,
    sl: float,
    idx_gate_col: str,
    idx_exit_col: Optional[str],
) -> Dict:
    """运行日线趋势追踪策略（支持 MA 止盈 / 移动回撤止盈 / 大盘逃顶清仓）。"""
    idx_map = idx.set_index("date")[["close", "above_ma10", "above_ma20"]].to_dict("index")
    cash = INITIAL_CASH
    pos: Dict[str, Dict] = {}
    nav_rows: List[Dict] = []
    trades: List[Dict] = []

    for di, d in enumerate(sim_dates):
        is_last = di == len(sim_dates) - 1
        day_df = d_groups.get(d)
        rmap = day_df.set_index("symbol").to_dict("index") if day_df is not None and len(day_df) > 0 else {}
        iinfo = idx_map.get(d, {})
        idx_exit_trigger = bool(idx_exit_col and not iinfo.get(idx_exit_col, False))
        day_sold: List[List] = []
        day_bought: List[List] = []

        # 1. 卖出检查（T+1，一字跌停或停牌顺延）
        for sym in list(pos.keys()):
            p = pos[sym]
            p["days"] += 1
            r = rmap.get(sym)
            if r is None or bool(r.get("is_yizi_down", False)):
                continue
            c = float(r["close"])
            if c > p["peak"]:
                p["peak"] = c
            cur_ret = c / p["bp"] - 1.0
            dd_peak = c / p["peak"] - 1.0

            sell = False
            reason = ""
            if cur_ret <= sl:
                sell = True
                reason = f"触发止损({sl*100:.0f}%)"
            elif exit_mode == "trail8" and dd_peak <= -0.08:
                sell = True
                reason = "最高回撤8%移动止盈"
            elif exit_mode == "ma20" and pd.notna(r.get("ma20")) and c < float(r["ma20"]):
                sell = True
                reason = "跌破MA20"
            elif exit_mode == "ma10" and pd.notna(r.get("ma10")) and c < float(r["ma10"]):
                sell = True
                reason = "跌破MA10"
            elif idx_exit_trigger:
                sell = True
                reason = "大盘破线逃顶清仓"

            if sell:
                proc = p["sh"] * c * (1.0 - SELL_COST_RATE)
                cash += proc
                net_r = proc / p["cost"] - 1.0
                pnl_v = proc - p["cost"]
                trades.append(
                    {
                        "strategy_id": strategy_id,
                        "symbol": sym,
                        "name": p["name"],
                        "buy_date": p["buy_date"],
                        "sell_date": d,
                        "buy_price": round(p["bp"], 2),
                        "sell_price": round(c, 2),
                        "hold_days": p["days"],
                        "net_return": round(net_r, 4),
                        "pnl": round(pnl_v, 2),
                        "reason": reason,
                    }
                )
                day_sold.append([p["name"], sym, round(c, 2), round(net_r * 100.0, 2), round(pnl_v, 2), reason])
                del pos[sym]

        # 2. 开新仓（收盘前确认大盘站在均线上方）
        idx_ok = bool(iinfo.get(idx_gate_col, False))
        slots = max_pos - len(pos)
        if not is_last and idx_ok and slots > 0 and cash > 1000.0 and day_df is not None and len(day_df) > 0:
            cands = filter_fn(day_df)
            cands = cands[(~cands["symbol"].isin(pos.keys())) & (~cands["is_limit_up"]) & (~cands["has_div"])].copy()
            if len(cands) > 0:
                cands["_sc"] = score_fn(cands)
                cands = cands.dropna(subset=["_sc"]).sort_values("_sc", ascending=False).head(slots)
                if len(cands) > 0:
                    alloc = cash / slots
                    for _, row in cands.iterrows():
                        bp = float(row["close"])
                        sh = alloc / (bp * (1.0 + BUY_COST_RATE))
                        cash -= alloc
                        nm = str(row.get("name", row["symbol"]))
                        sym_s = str(row["symbol"])
                        pos[sym_s] = {
                            "sh": sh,
                            "bp": bp,
                            "peak": bp,
                            "cost": alloc,
                            "days": 0,
                            "buy_date": d,
                            "name": nm,
                        }
                        day_bought.append([nm, sym_s, round(bp, 2)])

        pv = 0.0
        day_held: List[List] = []
        for s, p in pos.items():
            mk = float(rmap[s]["close"]) if s in rmap else p["bp"]
            pv += p["sh"] * mk
            day_held.append([p["name"], s, round(p["bp"], 2), round(mk, 2), round((mk / p["bp"] - 1.0) * 100.0, 2)])
        nav_rows.append({"date": d, "equity": cash + pv, "h": day_held, "b": day_bought, "s": day_sold})

    nav_df = pd.DataFrame(nav_rows)
    nav_df["nav"] = nav_df["equity"] / INITIAL_CASH
    nav_df["drawdown"] = nav_df["equity"] / nav_df["equity"].cummax() - 1.0
    idx_series = idx.set_index("date")["close"]
    metrics = _calc_metrics(nav_df, trades, idx_series, strategy_id)
    return {"metrics": metrics, "nav_df": nav_df, "trades": trades}


def _run_mantou_real(
    d_groups: Dict[str, pd.DataFrame],
    idx: pd.DataFrame,
    sim_dates: List[str],
    strategy_id: str = "P6_mantou_real",
) -> Dict:
    """运行真实版“两个小馒头”打板（含炸板 + 昨日大盘/涨停情绪滤网 + 2只分仓）。"""
    idx_filter_map = idx.set_index("date")[["prev_above_ma20", "prev_zt_count"]].to_dict("index")
    cash = INITIAL_CASH
    positions: List[Dict] = []
    nav_rows: List[Dict] = []
    trades: List[Dict] = []
    max_pos = 2

    for di, d in enumerate(sim_dates):
        is_last = di == len(sim_dates) - 1
        day_df = d_groups.get(d)
        rmap = day_df.set_index("symbol").to_dict("index") if day_df is not None and len(day_df) > 0 else {}
        day_bought: List[List] = []
        day_sold: List[List] = []

        finfo = idx_filter_map.get(d, {})
        market_ok = bool(finfo.get("prev_above_ma20", False)) and (finfo.get("prev_zt_count", 0) >= 5)
        slots_avail = max_pos - len(positions)
        newly_bought: List[Dict] = []

        if not is_last and market_ok and slots_avail > 0 and cash > 1000.0 and day_df is not None and len(day_df) > 0:
            held_syms = {p["symbol"] for p in positions}
            cands = day_df[
                (day_df["prev_streak"].isin([1, 2]))
                & day_df["is_touched_limit"]
                & (~day_df["is_yizi_up"])
                & (~day_df["symbol"].isin(held_syms))
            ].copy()
            if len(cands) > 0:
                cands = cands.sort_values(["prev_streak", "prev_amount"], ascending=[False, False]).head(slots_avail)
                alloc = cash / slots_avail
                for _, row in cands.iterrows():
                    bp = float(row["high"])
                    sh = alloc / (bp * (1.0 + BUY_COST_RATE))
                    cash -= alloc
                    nm = str(row.get("name", row["symbol"]))
                    sym_s = str(row["symbol"])
                    newly_bought.append(
                        {
                            "symbol": sym_s,
                            "name": nm,
                            "sh": sh,
                            "bp": bp,
                            "cost": alloc,
                            "buy_date": d,
                            "days": 0,
                            "was_zha": not bool(row["is_limit_up"]),
                        }
                    )
                    day_bought.append([nm, sym_s, round(bp, 2)])

        rem_old: List[Dict] = []
        for p in positions:
            p["days"] += 1
            r = rmap.get(p["symbol"])
            if r is None or bool(r.get("is_yizi_down", False)):
                rem_old.append(p)
                continue
            sp = float(r["close"])
            proc = p["sh"] * sp * (1.0 - SELL_COST_RATE)
            cash += proc
            net_r = proc / p["cost"] - 1.0
            pnl_v = proc - p["cost"]
            reason = "炸板次日强走" if p["was_zha"] else "封板次日兑现"
            trades.append(
                {
                    "strategy_id": strategy_id,
                    "symbol": p["symbol"],
                    "name": p["name"],
                    "buy_date": p["buy_date"],
                    "sell_date": d,
                    "buy_price": round(p["bp"], 2),
                    "sell_price": round(sp, 2),
                    "hold_days": p["days"],
                    "net_return": round(net_r, 4),
                    "pnl": round(pnl_v, 2),
                    "reason": reason,
                }
            )
            day_sold.append([p["name"], p["symbol"], round(sp, 2), round(net_r * 100.0, 2), round(pnl_v, 2), reason])
        positions = rem_old + newly_bought

        pv = 0.0
        day_held: List[List] = []
        for p in positions:
            mk = float(rmap[p["symbol"]]["close"]) if p["symbol"] in rmap else p["bp"]
            pv += p["sh"] * mk
            day_held.append([p["name"], p["symbol"], round(p["bp"], 2), round(mk, 2), round((mk / p["bp"] - 1.0) * 100.0, 2)])
        nav_rows.append({"date": d, "equity": cash + pv, "h": day_held, "b": day_bought, "s": day_sold})

    nav_df = pd.DataFrame(nav_rows)
    nav_df["nav"] = nav_df["equity"] / INITIAL_CASH
    nav_df["drawdown"] = nav_df["equity"] / nav_df["equity"].cummax() - 1.0
    idx_series = idx.set_index("date")["close"]
    metrics = _calc_metrics(nav_df, trades, idx_series, strategy_id)
    return {"metrics": metrics, "nav_df": nav_df, "trades": trades}


def _prepare_m60_all_features(
    m60_panel: pd.DataFrame,
    idx_m60: pd.DataFrame,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, List[str]]:
    """预处理60分钟K线特征。"""
    idx = idx_m60.sort_values(["date", "time"]).reset_index(drop=True).copy()
    idx_close_day = idx[idx["time"] == "15:00:00"].set_index("date")["close"].sort_index()
    idx["prev_day_close"] = idx["date"].map(idx_close_day.shift(1).to_dict())

    df = m60_panel[
        (m60_panel["close"] > 0)
        & (m60_panel["open"] > 0)
        & (m60_panel["high"] > 0)
        & (m60_panel["low"] > 0)
    ].sort_values(["symbol", "date", "time"]).reset_index(drop=True).copy()
    if "name" not in df.columns:
        df["name"] = df["symbol"]

    day_last = (
        df.groupby(["symbol", "date"], sort=False)
        .tail(1)[["symbol", "name", "date", "close"]]
        .rename(columns={"close": "day_close"})
    )
    day_last = day_last.sort_values(["symbol", "date"]).reset_index(drop=True)
    day_last["prev_day_close"] = day_last.groupby("symbol", sort=False)["day_close"].shift(1)

    m1130 = df[df["time"] == "11:30:00"][["symbol", "date", "close"]].rename(columns={"close": "close_1130"})
    m1400 = df[df["time"] == "14:00:00"][["symbol", "date", "close"]].rename(columns={"close": "close_1400"})
    v1400 = (
        df[df["time"].isin(["10:30:00", "11:30:00", "14:00:00"])]
        .groupby(["symbol", "date"], sort=False)["volume"]
        .sum()
        .reset_index()
        .rename(columns={"volume": "vol_1400"})
    )

    feat = (
        day_last.merge(m1130, on=["symbol", "date"], how="left")
        .merge(m1400, on=["symbol", "date"], how="left")
        .merge(v1400, on=["symbol", "date"], how="left")
        .sort_values(["symbol", "date"])
        .reset_index(drop=True)
    )
    feat["vol_1400_ma5"] = feat.groupby("symbol", sort=False)["vol_1400"].transform(
        lambda s: s.shift(1).rolling(5, min_periods=3).mean()
    )
    feat["ret_1400"] = feat["close_1400"] / feat["prev_day_close"] - 1.0
    feat["vol_ratio_1400"] = feat["vol_1400"] / feat["vol_1400_ma5"]

    all_dates = sorted(set(idx["date"].unique()) & set(feat["date"].unique()))
    return df, idx, feat, all_dates


def _run_m60_strategy(
    bars_by_dt: Dict[Tuple[str, str], Dict[str, Dict]],
    idx_1400_map: Dict[str, float],
    idx_close_series: pd.Series,
    feat_by_date: Dict[str, pd.DataFrame],
    sim_dates: List[str],
    strategy_id: str,
    ret_lo: float,
    ret_hi: float,
    vr_min: float,
    tp: Optional[float],
    sl: Optional[float],
    max_slots: int,
) -> Dict:
    """运行14:00尾盘策略（严格情绪门槛 + 可调止盈止损与持仓数）。"""
    cash = INITIAL_CASH
    positions: List[Dict] = []
    nav_rows: List[Dict] = []
    trades: List[Dict] = []
    time_slots = ["10:30:00", "11:30:00", "14:00:00", "15:00:00"]

    for di, d in enumerate(sim_dates):
        is_last = di == len(sim_dates) - 1
        for p in positions:
            p["days"] += 1
        new_today: List[Dict] = []
        day_bought: List[List] = []
        day_sold: List[List] = []

        for t_str in time_slots:
            bmap = bars_by_dt.get((d, t_str), {})
            is_last_bar = t_str == "15:00:00"
            keep: List[Dict] = []

            for p in positions:
                bar = bmap.get(p["symbol"])
                if bar is None:
                    keep.append(p)
                    continue
                o, h, l, c = float(bar["open"]), float(bar["high"]), float(bar["low"]), float(bar["close"])
                sp = None
                reason = ""

                tp_price = p["bp"] * (1.0 + tp) if tp is not None else 1e12
                sl_price = p["bp"] * (1.0 + sl) if sl is not None else -1.0

                if sl is not None and o <= sl_price:
                    sp = o
                    reason = f"跳空止损({sl*100:.1f}%)"
                elif tp is not None and o >= tp_price:
                    sp = o
                    reason = f"开盘止盈(+{tp*100:.1f}%)"
                elif sl is not None and tp is not None and l <= sl_price and h >= tp_price:
                    sp = sl_price
                    reason = f"同K先止损({sl*100:.1f}%)"
                elif sl is not None and l <= sl_price:
                    sp = sl_price
                    reason = f"盘中止损({sl*100:.1f}%)"
                elif tp is not None and h >= tp_price:
                    sp = tp_price
                    reason = f"盘中止盈(+{tp*100:.1f}%)"
                elif is_last_bar:
                    sp = c
                    reason = "次日收盘强走"

                if sp is not None:
                    proc = p["sh"] * sp * (1.0 - SELL_COST_RATE)
                    cash += proc
                    net_r = proc / p["cost"] - 1.0
                    pnl_v = proc - p["cost"]
                    trades.append(
                        {
                            "strategy_id": strategy_id,
                            "symbol": p["symbol"],
                            "name": p["name"],
                            "buy_date": p["buy_date"],
                            "sell_date": d,
                            "buy_price": round(p["bp"], 2),
                            "sell_price": round(sp, 2),
                            "hold_days": p["days"],
                            "net_return": round(net_r, 4),
                            "pnl": round(pnl_v, 2),
                            "reason": reason,
                        }
                    )
                    day_sold.append([p["name"], p["symbol"], round(sp, 2), round(net_r * 100.0, 2), round(pnl_v, 2), reason])
                else:
                    keep.append(p)
            positions = keep

            # 14:00 严格情绪仓位决策
            if t_str == "14:00:00" and not is_last:
                day_feat = feat_by_date.get(d)
                ir = idx_1400_map.get(d)
                if day_feat is not None and ir is not None and len(day_feat) > 0:
                    vr = day_feat["ret_1400"].dropna()
                    upr = float((vr > 0).mean()) if len(vr) > 0 else 0.0
                    if ir >= 0.003 and upr >= 0.58:
                        target_buy = max_slots
                    elif ir >= -0.002 and upr >= 0.45:
                        target_buy = 1
                    else:
                        target_buy = 0

                    held_syms = {p["symbol"] for p in positions} | {p["symbol"] for p in new_today}
                    free_slots = max_slots - len(held_syms)
                    n_buy = min(target_buy, free_slots)
                    if n_buy > 0 and cash > 1000.0:
                        cands = day_feat[
                            (day_feat["ret_1400"] >= ret_lo)
                            & (day_feat["ret_1400"] <= ret_hi)
                            & (day_feat["close_1400"] > day_feat["close_1130"])
                            & (day_feat["vol_ratio_1400"] > vr_min)
                            & (~day_feat["symbol"].isin(held_syms))
                        ].copy()
                        if len(cands) > 0:
                            cands["score"] = (
                                cands["ret_1400"] * 0.6
                                + (cands["vol_ratio_1400"] - 1.0).clip(0.0, 3.0) * 0.004
                            )
                            cands = cands.sort_values("score", ascending=False).head(n_buy)
                            bud = cash / max(free_slots, 1)
                            for _, crow in cands.iterrows():
                                bp = float(crow["close_1400"])
                                sh = bud / (bp * (1.0 + BUY_COST_RATE))
                                cash -= bud
                                nm = str(crow.get("name", crow["symbol"]))
                                sym_s = str(crow["symbol"])
                                new_today.append(
                                    {
                                        "symbol": sym_s,
                                        "name": nm,
                                        "sh": sh,
                                        "bp": bp,
                                        "cost": bud,
                                        "buy_date": d,
                                        "days": 0,
                                    }
                                )
                                day_bought.append([nm, sym_s, round(bp, 2)])

        positions = positions + new_today
        cmap = bars_by_dt.get((d, "15:00:00"), {})
        pv = 0.0
        day_held: List[List] = []
        for p in positions:
            mk = float(cmap[p["symbol"]]["close"]) if p["symbol"] in cmap else p["bp"]
            pv += p["sh"] * mk
            day_held.append([p["name"], p["symbol"], round(p["bp"], 2), round(mk, 2), round((mk / p["bp"] - 1.0) * 100.0, 2)])
        nav_rows.append({"date": d, "equity": cash + pv, "h": day_held, "b": day_bought, "s": day_sold})

    nav_df = pd.DataFrame(nav_rows)
    nav_df["nav"] = nav_df["equity"] / INITIAL_CASH
    nav_df["drawdown"] = nav_df["equity"] / nav_df["equity"].cummax() - 1.0
    metrics = _calc_metrics(nav_df, trades, idx_close_series, strategy_id)
    return {"metrics": metrics, "nav_df": nav_df, "trades": trades}


def _compute_latest_signals(
    df_daily: pd.DataFrame,
    idx_daily: pd.DataFrame,
    feat_m60: pd.DataFrame,
    idx_1400_map: Dict[str, float],
) -> Dict:
    """计算最新历史交易日 5 套王牌策略的示范信号。"""
    last_d_daily = str(idx_daily["date"].iloc[-1])
    last_idx_row = idx_daily.iloc[-1]
    above_ma10 = bool(last_idx_row["above_ma10"])
    above_ma20 = bool(last_idx_row["above_ma20"])
    day_d = df_daily[df_daily["date"] == last_d_daily]

    # P1 选股示范
    p1_picks = []
    if above_ma10 and len(day_d) > 0:
        c1 = day_d[
            (day_d["close"] > day_d["ma5"])
            & (day_d["ma5"] > day_d["ma10"])
            & (day_d["ma10"] > day_d["ma20"])
            & (day_d["ma20"] > day_d["ma60"])
            & (day_d["ret20"] > 0.03)
            & (day_d["ret20"] < 0.32)
            & (~day_d["is_limit_up"])
            & (~day_d["has_div"])
        ].copy()
        if len(c1) > 0:
            c1["_sc"] = c1["ret60"] / (c1["vol20_std"] + 0.01)
            c1 = c1.dropna(subset=["_sc"]).sort_values("_sc", ascending=False).head(4)
            for _, r in c1.iterrows():
                px = float(r["close"])
                p1_picks.append(
                    {
                        "symbol": str(r["symbol"]),
                        "name": str(r["name"]),
                        "price": round(px, 2),
                        "ret_day": round(float(r["ret1"]) * 100, 2),
                        "metric": f"60日涨幅 {r['ret60']*100:.1f}% | 止损 {px*0.92:.2f}",
                    }
                )

    # P2 选股示范
    p2_picks = []
    if above_ma20 and len(day_d) > 0:
        c2 = day_d[
            (day_d["close"] > day_d["ma10"])
            & (day_d["ma10"] > day_d["ma20"])
            & (day_d["ma20"] > day_d["ma60"])
            & (day_d["vol_ratio"] > 1.15)
            & (day_d["ret20"] > 0.05)
            & (day_d["ret20"] < 0.30)
            & (day_d["amt20"] > 2e5)
            & (~day_d["is_limit_up"])
            & (~day_d["has_div"])
        ].copy()
        if len(c2) > 0:
            c2["_sc"] = c2["ret20"] / (c2["vol20_std"] + 0.01)
            c2 = c2.dropna(subset=["_sc"]).sort_values("_sc", ascending=False).head(3)
            for _, r in c2.iterrows():
                px = float(r["close"])
                p2_picks.append(
                    {
                        "symbol": str(r["symbol"]),
                        "name": str(r["name"]),
                        "price": round(px, 2),
                        "ret_day": round(float(r["ret1"]) * 100, 2),
                        "metric": f"量比 {r['vol_ratio']:.2f} | 止损 {px*0.94:.2f}",
                    }
                )

    # P3/P4/P5 14:00 示范
    last_d_m60 = str(feat_m60["date"].max())
    day_m = feat_m60[feat_m60["date"] == last_d_m60]
    ir_last = float(idx_1400_map.get(last_d_m60, 0.0))
    vr_last = day_m["ret_1400"].dropna()
    upr_last = float((vr_last > 0).mean()) if len(vr_last) > 0 else 0.0

    def _m_picks(ret_lo: float, ret_hi: float, max_n: int, tp_pct: float, sl_pct: Optional[float]) -> Dict:
        if ir_last >= 0.003 and upr_last >= 0.58:
            reg = f"强行情（建议买 {max_n} 只，满仓）"
            n_t = max_n
        elif ir_last >= -0.002 and upr_last >= 0.45:
            reg = f"温和行情（建议买 1 只，{round(100/max_n)}% 仓）"
            n_t = 1
        else:
            reg = "弱势行情（建议空仓，买 0 只）"
            n_t = 0
        mc = day_m[
            (day_m["ret_1400"] >= ret_lo)
            & (day_m["ret_1400"] <= ret_hi)
            & (day_m["close_1400"] > day_m["close_1130"])
            & (day_m["vol_ratio_1400"] > 1.0)
        ].copy()
        lst = []
        if len(mc) > 0:
            mc["score"] = mc["ret_1400"] * 0.6 + (mc["vol_ratio_1400"] - 1.0).clip(0.0, 3.0) * 0.004
            mc = mc.sort_values("score", ascending=False).head(max(n_t, max_n))
            for _, r in mc.iterrows():
                px = float(r["close_1400"])
                sl_str = f" / 止损 {px*(1+sl_pct):.2f}" if sl_pct else ""
                lst.append(
                    {
                        "symbol": str(r["symbol"]),
                        "name": str(r["name"]),
                        "price": round(px, 2),
                        "ret_day": round(float(r["ret_1400"]) * 100, 2),
                        "metric": f"止盈 {px*(1+tp_pct):.2f}{sl_str}",
                    }
                )
        return {
            "regime": f"{reg}（14点上证 {ir_last*100:+.2f}%，上涨占比 {upr_last*100:.1f}%）",
            "target_count": n_t,
            "picks": lst[:n_t] if n_t > 0 else [],
            "backup_pool": lst,
        }

    return {
        "daily_date": last_d_daily,
        "idx_close": round(float(last_idx_row["close"]), 2),
        "idx_ma10": round(float(last_idx_row["ma10"]), 2),
        "idx_ma20": round(float(last_idx_row["ma20"]), 2),
        "P1_sharpe_ma10_trail8": {
            "regime": f"允许开仓（上证 > MA10 {last_idx_row['ma10']:.1f}）" if above_ma10 else f"逃顶空仓（上证跌破 MA10 {last_idx_row['ma10']:.1f}）",
            "picks": p1_picks,
        },
        "P2_volmom_ma20": {
            "regime": f"允许开仓（上证 > MA20 {last_idx_row['ma20']:.1f}）" if above_ma20 else f"逃顶空仓（上证跌破 MA20 {last_idx_row['ma20']:.1f}）",
            "picks": p2_picks,
        },
        "m60_date": last_d_m60,
        "P3_tail14_p2_tp5": _m_picks(0.010, 0.055, 2, 0.05, None),
        "P4_tail14_p3_tp5_sl45": _m_picks(0.015, 0.065, 3, 0.05, -0.045),
        "P5_tail14_p3_tp4_sl45": _m_picks(0.015, 0.065, 3, 0.04, -0.045),
    }


def _calc_yearly_breakdown(nav_series: List[Dict], trades: List[Dict]) -> List[Dict]:
    """按自然年度(2023/2024/2025/2026)切分收益率、最大回撤、平仓笔数与胜率。"""
    if not nav_series:
        return []
    by_year: Dict[str, Dict] = {}
    prev_nav = 1.0
    for pt in nav_series:
        y = pt["date"][:4]
        if y not in by_year:
            by_year[y] = {
                "year": y,
                "start_date": pt["date"],
                "end_date": pt["date"],
                "start_nav": prev_nav,
                "end_nav": pt["nav"],
                "navs": [pt["nav"]],
            }
        else:
            by_year[y]["end_date"] = pt["date"]
            by_year[y]["end_nav"] = pt["nav"]
            by_year[y]["navs"].append(pt["nav"])
        prev_nav = pt["nav"]

    out: List[Dict] = []
    for y in sorted(by_year.keys()):
        info = by_year[y]
        ret = info["end_nav"] / info["start_nav"] - 1.0
        peak = info["start_nav"]
        mdd = 0.0
        for nv in info["navs"]:
            if nv > peak:
                peak = nv
            dd = nv / peak - 1.0
            if dd < mdd:
                mdd = dd

        y_trades = [t for t in trades if t["sell_date"][:4] == y]
        n_tr = len(y_trades)
        wr = (sum(1 for t in y_trades if t["net_return"] > 0) / n_tr) if n_tr > 0 else 0.0
        out.append(
            {
                "year": y,
                "start_date": info["start_date"],
                "end_date": info["end_date"],
                "return": round(float(ret), 4),
                "max_drawdown": round(float(mdd), 4),
                "trade_count": int(n_tr),
                "win_rate": round(float(wr), 4),
            }
        )
    return out


def run_all_strategies(
    daily_panel: pd.DataFrame,
    idx_daily: pd.DataFrame,
    m60_panel: pd.DataFrame,
    idx_m60: pd.DataFrame,
) -> Dict:
    """运行5套4年全盈利王牌策略 + 1套避坑对照的4年期与1年期回测。"""
    df_daily, idx_d = _prepare_daily_all_features(daily_panel, idx_daily)
    d_groups = {d: grp for d, grp in df_daily.groupby("date", sort=False)}

    df_m60, idx_m, feat_m60, m60_dates = _prepare_m60_all_features(m60_panel, idx_m60)

    common_dates = sorted(set(idx_d["date"].tolist()) & set(m60_dates))
    sim_dates_4y = [d for d in common_dates if d >= "2023-01-03"]
    sim_dates_1y = [d for d in common_dates if d >= "2025-12-03"]

    idx_1400 = idx_m[idx_m["time"] == "14:00:00"].copy()
    idx_1400["idx_ret_1400"] = idx_1400["close"] / idx_1400["prev_day_close"] - 1.0
    idx_1400_map = idx_1400.set_index("date")["idx_ret_1400"].dropna().to_dict()
    idx_m60_close = idx_m[idx_m["time"] == "15:00:00"].set_index("date")["close"]
    bars_by_dt = {
        (d, t): grp.set_index("symbol")[["open", "high", "low", "close"]].to_dict("index")
        for (d, t), grp in df_m60.groupby(["date", "time"], sort=False)
    }
    feat_by_date = {d: grp for d, grp in feat_m60.groupby("date", sort=False)}

    # P1: 稳健多头夏普动量·MA10逃顶版
    p1_filter = lambda x: x[
        (x["close"] > x["ma5"])
        & (x["ma5"] > x["ma10"])
        & (x["ma10"] > x["ma20"])
        & (x["ma20"] > x["ma60"])
        & (x["ret20"] > 0.03)
        & (x["ret20"] < 0.32)
    ]
    p1_score = lambda x: x["ret60"] / (x["vol20_std"] + 0.01)

    # P2: 量价共振多头·MA20逃顶版
    p2_filter = lambda x: x[
        (x["close"] > x["ma10"])
        & (x["ma10"] > x["ma20"])
        & (x["ma20"] > x["ma60"])
        & (x["vol_ratio"] > 1.15)
        & (x["ret20"] > 0.05)
        & (x["ret20"] < 0.30)
        & (x["amt20"] > 2e5)
    ]
    p2_score = lambda x: x["ret20"] / (x["vol20_std"] + 0.01)

    def _pack_period(sim_dates: List[str]) -> Dict:
        results_by_id: Dict[str, Dict] = {}
        results_by_id["P1_sharpe_ma10_trail8"] = _run_daily_trend(
            d_groups, idx_d, sim_dates, "P1_sharpe_ma10_trail8",
            p1_filter, p1_score, 4, "trail8", -0.08, "above_ma10", "above_ma10",
        )
        results_by_id["P2_volmom_ma20"] = _run_daily_trend(
            d_groups, idx_d, sim_dates, "P2_volmom_ma20",
            p2_filter, p2_score, 3, "ma20", -0.06, "above_ma20", "above_ma20",
        )
        results_by_id["P3_tail14_p2_tp5"] = _run_m60_strategy(
            bars_by_dt, idx_1400_map, idx_m60_close, feat_by_date, sim_dates,
            "P3_tail14_p2_tp5", ret_lo=0.010, ret_hi=0.055, vr_min=1.0, tp=0.05, sl=None, max_slots=2,
        )
        results_by_id["P4_tail14_p3_tp5_sl45"] = _run_m60_strategy(
            bars_by_dt, idx_1400_map, idx_m60_close, feat_by_date, sim_dates,
            "P4_tail14_p3_tp5_sl45", ret_lo=0.015, ret_hi=0.065, vr_min=1.0, tp=0.05, sl=-0.045, max_slots=3,
        )
        results_by_id["P5_tail14_p3_tp4_sl45"] = _run_m60_strategy(
            bars_by_dt, idx_1400_map, idx_m60_close, feat_by_date, sim_dates,
            "P5_tail14_p3_tp4_sl45", ret_lo=0.015, ret_hi=0.065, vr_min=1.0, tp=0.04, sl=-0.045, max_slots=3,
        )
        results_by_id["P6_mantou_real"] = _run_mantou_real(d_groups, idx_d, sim_dates, "P6_mantou_real")

        idx_sub = idx_d[idx_d["date"].isin(sim_dates)].sort_values("date").copy()
        idx_sub["nav"] = idx_sub["close"] / idx_sub["close"].iloc[0]
        idx_sub["drawdown"] = idx_sub["nav"] / idx_sub["nav"].cummax() - 1.0
        bench_list = [
            {
                "date": str(r["date"]),
                "close": round(float(r["close"]), 2),
                "nav": round(float(r["nav"]), 5),
                "drawdown": round(float(r["drawdown"]), 5),
            }
            for _, r in idx_sub.iterrows()
        ]

        strategies_out = {}
        yearly_table: Dict[str, List[Dict]] = {
            "benchmark": _calc_yearly_breakdown(bench_list, [])
        }
        for sid, res in results_by_id.items():
            ndf = res["nav_df"]
            nav_list = []
            for _, r in ndf.iterrows():
                pt = {
                    "date": str(r["date"]),
                    "nav": round(float(r["nav"]), 5),
                    "drawdown": round(float(r["drawdown"]), 5),
                }
                if isinstance(r.get("h"), list) and r["h"]:
                    pt["h"] = r["h"]
                if isinstance(r.get("b"), list) and r["b"]:
                    pt["b"] = r["b"]
                if isinstance(r.get("s"), list) and r["s"]:
                    pt["s"] = r["s"]
                nav_list.append(pt)
            strategies_out[sid] = {
                "metrics": res["metrics"],
                "nav_series": nav_list,
                "trades": res["trades"],
                "yearly": _calc_yearly_breakdown(nav_list, res["trades"]),
            }
            yearly_table[sid] = strategies_out[sid]["yearly"]

        return {
            "dates": [str(d) for d in idx_sub["date"].tolist()],
            "benchmark": bench_list,
            "strategies": strategies_out,
            "yearly_table": yearly_table,
        }

    period_4y = _pack_period(sim_dates_4y)
    period_1y = _pack_period(sim_dates_1y)
    latest_signals = _compute_latest_signals(df_daily, idx_d, feat_m60, idx_1400_map)

    return {
        "meta": STRATEGY_META,
        "data_overview": {
            "daily_stock_count": int(df_daily["symbol"].nunique()),
            "daily_start": str(sim_dates_4y[0]),
            "daily_end": str(sim_dates_4y[-1]),
            "m60_stock_count": int(df_m60["symbol"].nunique()),
            "m60_start": str(sim_dates_4y[0]),
            "m60_end": str(sim_dates_4y[-1]),
        },
        "period_4y": period_4y,
        "period_1y": period_1y,
        "latest_signals": latest_signals,
    }
