"""策略1：网传“两个小馒头”中位连板打板策略（1进2、2进3）回测模块。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

INITIAL_CASH = 100_000.0
BUY_COST_RATE = 0.00025 + 0.001   # 买入佣金万2.5 + 滑点0.1%
SELL_COST_RATE = 0.00025 + 0.0005 + 0.001  # 卖出佣金万2.5 + 印花税万5 + 滑点0.1%


@dataclass
class Position:
    symbol: str
    shares: float
    buy_price: float
    buy_cost_total: float
    buy_date: str
    streak_at_buy: int
    was_zha_ban: bool


def prepare_daily_features(
    daily_panel: pd.DataFrame,
    idx_daily: pd.DataFrame,
) -> Tuple[pd.DataFrame, pd.DataFrame, Dict]:
    """预处理日线数据：严格使用历史信息计算涨停、摸板(含炸板)、一字板及前一日连板天数。"""
    df = daily_panel.copy()
    df = df[(df["close"] > 0) & (df["open"] > 0) & (df["high"] > 0) & (df["low"] > 0)].copy()
    df = df.sort_values(["symbol", "date"]).reset_index(drop=True)

    grp = df.groupby("symbol", sort=False)
    df["prev_close"] = grp["close"].shift(1)
    df["prev_amount"] = grp["amount"].shift(1)
    df["prev_date"] = grp["date"].shift(1)

    valid_prev = df["prev_close"].notna() & (df["prev_close"] > 0) & (df["volume"] > 0) & (~df["has_div"])
    ret_close = np.where(valid_prev, df["close"] / df["prev_close"] - 1.0, np.nan)
    ret_high = np.where(valid_prev, df["high"] / df["prev_close"] - 1.0, np.nan)

    # 主板10%涨跌停判定（前复权下留0.0015容差）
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

    # 计算连板天数（按个股连续涨停计数）
    streaks = np.zeros(len(df), dtype=int)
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
        if lim_ups[i]:
            cur_streak += 1
        else:
            cur_streak = 0
        streaks[i] = cur_streak

    df["streak"] = streaks
    df["prev_streak"] = prev_streaks

    # 统计全样本每日涨停家数（供 T 日使用 T-1 日数据）
    daily_zt = df.groupby("date")["is_limit_up"].sum().sort_index()
    prev_zt_map = daily_zt.shift(1).fillna(0).to_dict()

    # 上证指数趋势滤网（严格用 T-1 日收盘 > T-1 日 MA20）
    idx = idx_daily.sort_values("date").reset_index(drop=True).copy()
    idx["ma20"] = idx["close"].rolling(20).mean()
    idx["prev_above_ma20"] = (idx["close"] > idx["ma20"]).shift(1).eq(True)
    idx["prev_zt_count"] = idx["date"].map(prev_zt_map).fillna(0)

    # 统计候选池（prev_streak in (1, 2) 且盘中摸板但非一字板）的真实封板率与炸板率
    cand_touch = df[(df["prev_streak"].isin([1, 2])) & df["is_touched_limit"] & (~df["is_yizi_up"])]
    touch_cnt = int(len(cand_touch))
    sealed_cnt = int(cand_touch["is_limit_up"].sum())
    zha_cnt = touch_cnt - sealed_cnt
    seal_rate = float(sealed_cnt / touch_cnt) if touch_cnt > 0 else 0.0
    zha_rate = float(zha_cnt / touch_cnt) if touch_cnt > 0 else 0.0

    pool_stats = {
        "candidate_touch_count": touch_cnt,
        "candidate_sealed_count": sealed_cnt,
        "candidate_zha_ban_count": zha_cnt,
        "seal_rate": round(seal_rate, 4),
        "zha_ban_rate": round(zha_rate, 4),
    }
    return df, idx, pool_stats


def _calc_metrics(
    nav_df: pd.DataFrame,
    trades: List[Dict],
    idx_df: pd.DataFrame,
    name: str,
) -> Dict:
    """计算回测核心评价指标。"""
    eq = nav_df["equity"].values
    dates = nav_df["date"].values
    total_ret = eq[-1] / INITIAL_CASH - 1.0
    n_days = len(eq)
    ann_ret = (1.0 + total_ret) ** (252.0 / max(n_days, 1)) - 1.0

    running_max = np.maximum.accumulate(eq)
    drawdown = eq / running_max - 1.0
    max_dd = float(drawdown.min())

    daily_ret = pd.Series(eq).pct_change().dropna()
    sharpe = (
        float(daily_ret.mean() / daily_ret.std() * np.sqrt(252))
        if len(daily_ret) > 1 and daily_ret.std() > 0
        else 0.0
    )

    n_trades = len(trades)
    if n_trades > 0:
        rets = np.array([t["net_return"] for t in trades], dtype=float)
        wins = rets[rets > 0]
        losses = rets[rets <= 0]
        win_rate = float(len(wins) / n_trades)
        avg_win = float(wins.mean()) if len(wins) > 0 else 0.0
        avg_loss = float(losses.mean()) if len(losses) > 0 else 0.0
        profit_loss_ratio = float(abs(avg_win / avg_loss)) if avg_loss < 0 else float("inf")
        max_single_loss = float(rets.min())
        max_single_win = float(rets.max())
        zha_trades = sum(1 for t in trades if t.get("was_zha_ban", False))
    else:
        win_rate = 0.0
        avg_win = 0.0
        avg_loss = 0.0
        profit_loss_ratio = 0.0
        max_single_loss = 0.0
        max_single_win = 0.0
        zha_trades = 0

    idx_sub = idx_df[idx_df["date"].isin(dates)]
    idx_ret = float(idx_sub["close"].iloc[-1] / idx_sub["close"].iloc[0] - 1.0) if len(idx_sub) > 1 else 0.0

    return {
        "strategy": name,
        "start_date": str(dates[0]),
        "end_date": str(dates[-1]),
        "trading_days": int(n_days),
        "initial_cash": INITIAL_CASH,
        "final_equity": round(float(eq[-1]), 2),
        "total_return": round(float(total_ret), 4),
        "annual_return": round(float(ann_ret), 4),
        "max_drawdown": round(float(max_dd), 4),
        "sharpe": round(float(sharpe), 2),
        "trade_count": int(n_trades),
        "win_rate": round(float(win_rate), 4),
        "profit_loss_ratio": round(float(profit_loss_ratio), 2) if np.isfinite(profit_loss_ratio) else 999.0,
        "max_single_win": round(float(max_single_win), 4),
        "max_single_loss": round(float(max_single_loss), 4),
        "zha_ban_trades": int(zha_trades),
        "benchmark_return": round(float(idx_ret), 4),
    }


def _run_single_variant(
    df: pd.DataFrame,
    idx: pd.DataFrame,
    date_groups: Dict[str, pd.DataFrame],
    mode: str,
    name: str,
    ideal_only_sealed: bool,
    use_market_filter: bool,
    max_positions: int,
) -> Tuple[Dict, pd.DataFrame, List[Dict]]:
    """按严格时间顺序运行单个打板策略变体。
    时间顺序：T日盘中只可用空闲现金买入符合条件的涨停价标的；T-1日买入的持仓在T日收盘卖出（T+1日起可用）。
    """
    dates = idx["date"].tolist()
    # 跳过前25天保证 MA20 与前期数据充分
    sim_dates = dates[25:]
    idx_filter_map = idx.set_index("date")[["prev_above_ma20", "prev_zt_count"]].to_dict("index")

    cash = INITIAL_CASH
    positions: List[Position] = []
    nav_rows: List[Dict] = []
    trades: List[Dict] = []

    for d in sim_dates:
        day_df = date_groups.get(d)
        row_by_sym = day_df.set_index("symbol").to_dict("index") if day_df is not None and len(day_df) > 0 else {}

        # 1. 先检查今日是否有符合条件的买入标的（只能使用盘中已经空闲的 cash）
        #    注意：昨日买入的持仓在今日收盘才卖出，所以资金占用至少跨越 T 与 T+1 两个交易日收盘。
        market_ok = True
        if use_market_filter:
            finfo = idx_filter_map.get(d, {})
            market_ok = bool(finfo.get("prev_above_ma20", False)) and (finfo.get("prev_zt_count", 0) >= 5)

        newly_bought: List[Position] = []
        slots_avail = max_positions - len(positions)
        if market_ok and slots_avail > 0 and cash > 1000.0 and day_df is not None and len(day_df) > 0:
            if ideal_only_sealed:
                cond = (day_df["prev_streak"].isin([1, 2])) & day_df["is_limit_up"] & (~day_df["is_yizi_up"])
            else:
                cond = (day_df["prev_streak"].isin([1, 2])) & day_df["is_touched_limit"] & (~day_df["is_yizi_up"])

            cands = day_df[cond].copy()
            if len(cands) > 0:
                # 排除已持有同股
                held_syms = {p.symbol for p in positions}
                cands = cands[~cands["symbol"].isin(held_syms)]
                if len(cands) > 0:
                    # 2进3 优先，其次按昨日成交额降序挑选人气核心
                    cands = cands.sort_values(["prev_streak", "prev_amount"], ascending=[False, False])
                    picks = cands.head(slots_avail)
                    # 按剩余槽位等分资金（确保单吊时用100%，分仓2只且只选出1只时用50%）
                    alloc_per_slot = cash / slots_avail
                    for _, crow in picks.iterrows():
                        buy_price = float(crow["high"])  # 涨停价成交
                        eff_price = buy_price * (1.0 + BUY_COST_RATE)
                        shares = alloc_per_slot / eff_price
                        if shares <= 0:
                            continue
                        cash -= alloc_per_slot
                        newly_bought.append(
                            Position(
                                symbol=str(crow["symbol"]),
                                shares=shares,
                                buy_price=buy_price,
                                buy_cost_total=alloc_per_slot,
                                buy_date=d,
                                streak_at_buy=int(crow["prev_streak"]) + 1,
                                was_zha_ban=not bool(crow["is_limit_up"]),
                            )
                        )

        # 2. 今日收盘处理昨日及更早买入的旧持仓（次日收盘卖出，一字跌停顺延）
        remaining_old: List[Position] = []
        for pos in positions:
            sdata = row_by_sym.get(pos.symbol)
            if sdata is None:
                # 停牌顺延
                remaining_old.append(pos)
                continue
            if bool(sdata.get("is_yizi_down", False)):
                # 一字跌停卖不出，被迫顺延
                remaining_old.append(pos)
                continue
            sell_price = float(sdata["close"])
            net_proceeds = pos.shares * sell_price * (1.0 - SELL_COST_RATE)
            cash += net_proceeds
            net_ret = net_proceeds / pos.buy_cost_total - 1.0
            trades.append(
                {
                    "strategy": mode,
                    "symbol": pos.symbol,
                    "buy_date": pos.buy_date,
                    "sell_date": d,
                    "streak_target": pos.streak_at_buy,
                    "was_zha_ban": pos.was_zha_ban,
                    "buy_price": pos.buy_price,
                    "sell_price": sell_price,
                    "net_return": net_ret,
                }
            )

        positions = remaining_old + newly_bought

        # 3. 收盘计算当日净值
        pos_val = 0.0
        for pos in positions:
            sdata = row_by_sym.get(pos.symbol)
            mark_price = float(sdata["close"]) if sdata is not None else pos.buy_price
            pos_val += pos.shares * mark_price
        total_eq = cash + pos_val
        nav_rows.append({"date": d, "equity": total_eq, "cash": cash, "pos_count": len(positions)})

    nav_df = pd.DataFrame(nav_rows)
    running_max = nav_df["equity"].cummax()
    nav_df["drawdown"] = nav_df["equity"] / running_max - 1.0
    nav_df["nav"] = nav_df["equity"] / INITIAL_CASH
    metrics = _calc_metrics(nav_df, trades, idx, name)
    return metrics, nav_df, trades


def run_mantou_backtest(
    daily_panel: pd.DataFrame,
    idx_daily: pd.DataFrame,
) -> Dict:
    """运行策略1的4个对照版本，返回指标、净值曲线、交易明细与候选池统计。"""
    df, idx, pool_stats = prepare_daily_features(daily_panel, idx_daily)
    date_groups = {d: grp for d, grp in df.groupby("date", sort=False)}

    configs = [
        ("1A", "1A_理想封板_满仓单吊", True, False, 1),
        ("1B", "1B_真实打板_含炸板_满仓单吊", False, False, 1),
        ("1C", "1C_真实打板_含炸板_大盘滤网_满仓单吊", False, True, 1),
        ("1D", "1D_真实打板_含炸板_分仓2只_大盘滤网", False, True, 2),
    ]

    metrics_list: List[Dict] = []
    nav_dict: Dict[str, pd.DataFrame] = {}
    trades_dict: Dict[str, List[Dict]] = {}

    for mode, name, ideal_only, use_filter, max_pos in configs:
        m, nav_df, tr = _run_single_variant(
            df=df,
            idx=idx,
            date_groups=date_groups,
            mode=mode,
            name=name,
            ideal_only_sealed=ideal_only,
            use_market_filter=use_filter,
            max_positions=max_pos,
        )
        metrics_list.append(m)
        nav_dict[name] = nav_df
        trades_dict[name] = tr

    return {
        "pool_stats": pool_stats,
        "metrics": metrics_list,
        "nav_curves": nav_dict,
        "trades": trades_dict,
        "idx_sub": idx[idx["date"].isin(nav_dict[configs[0][1]]["date"])].copy(),
    }
