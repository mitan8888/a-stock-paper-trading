"""策略2：每天14:00（收盘前1小时）根据行情强弱动态买入 + 次日有收益就卖策略回测模块。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

INITIAL_CASH = 100_000.0
BUY_COST_RATE = 0.00025 + 0.001
SELL_COST_RATE = 0.00025 + 0.0005 + 0.001


@dataclass
class M60Position:
    symbol: str
    shares: float
    buy_price: float
    buy_cost_total: float
    buy_date: str
    hold_days: int = 0
    min_unrealized_ret: float = 0.0


def prepare_m60_features(
    m60_panel: pd.DataFrame,
    idx_m60: pd.DataFrame,
) -> Tuple[pd.DataFrame, pd.DataFrame, List[str]]:
    """预处理60分钟K线：对齐日期，计算前收、11:30价格、截至14:00累计成交量与5日量比。"""
    # 指数特征
    idx = idx_m60.sort_values(["date", "time"]).reset_index(drop=True).copy()
    idx_close_day = idx[idx["time"] == "15:00:00"].set_index("date")["close"].sort_index()
    idx_prev_close_map = idx_close_day.shift(1).to_dict()
    idx["prev_day_close"] = idx["date"].map(idx_prev_close_map)

    # 个股日内特征
    df = m60_panel.sort_values(["symbol", "date", "time"]).reset_index(drop=True).copy()
    df = df[(df["close"] > 0) & (df["open"] > 0) & (df["high"] > 0) & (df["low"] > 0)].copy()

    # 提取每日日收盘价（取每日最后一根柱的close，通常为15:00:00）
    day_last = (
        df.groupby(["symbol", "date"], sort=False)
        .tail(1)[["symbol", "date", "close"]]
        .rename(columns={"close": "day_close"})
    )
    day_last = day_last.sort_values(["symbol", "date"]).reset_index(drop=True)
    day_last["prev_day_close"] = day_last.groupby("symbol", sort=False)["day_close"].shift(1)

    # 计算当日11:30收盘价及截至14:00累计成交量
    morning_end = (
        df[df["time"] == "11:30:00"][["symbol", "date", "close"]]
        .rename(columns={"close": "close_1130"})
    )
    vol_till_1400 = (
        df[df["time"].isin(["10:30:00", "11:30:00", "14:00:00"])]
        .groupby(["symbol", "date"], sort=False)["volume"]
        .sum()
        .reset_index()
        .rename(columns={"volume": "vol_1400"})
    )
    bar_1400 = (
        df[df["time"] == "14:00:00"][["symbol", "date", "close"]]
        .rename(columns={"close": "close_1400"})
    )

    daily_feat = day_last.merge(morning_end, on=["symbol", "date"], how="left")
    daily_feat = daily_feat.merge(vol_till_1400, on=["symbol", "date"], how="left")
    daily_feat = daily_feat.merge(bar_1400, on=["symbol", "date"], how="left")
    daily_feat = daily_feat.sort_values(["symbol", "date"]).reset_index(drop=True)
    daily_feat["vol_1400_ma5"] = (
        daily_feat.groupby("symbol", sort=False)["vol_1400"]
        .transform(lambda s: s.shift(1).rolling(5, min_periods=3).mean())
    )
    daily_feat["ret_1400"] = daily_feat["close_1400"] / daily_feat["prev_day_close"] - 1.0
    daily_feat["vol_ratio_1400"] = daily_feat["vol_1400"] / daily_feat["vol_1400_ma5"]

    all_dates = sorted(set(idx["date"].unique()) & set(daily_feat["date"].unique()))
    return df, idx, daily_feat, all_dates


def _calc_m60_metrics(
    nav_df: pd.DataFrame,
    trades: List[Dict],
    idx_m60: pd.DataFrame,
    name: str,
) -> Dict:
    """计算策略2回测指标。"""
    eq = nav_df["equity"].values
    dates = nav_df["date"].values
    total_ret = eq[-1] / INITIAL_CASH - 1.0
    n_days = len(eq)
    ann_ret = (1.0 + total_ret) ** (252.0 / max(n_days, 1)) - 1.0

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
        max_hold_days = int(holds.max())
        avg_hold_days = float(holds.mean())
        max_single_loss = float(rets.min())
    else:
        win_rate = 0.0
        pl_ratio = 0.0
        max_hold_days = 0
        avg_hold_days = 0.0
        max_single_loss = 0.0

    idx_day_close = idx_m60[idx_m60["time"] == "15:00:00"].set_index("date")["close"]
    idx_sub = idx_day_close.reindex(dates).dropna()
    idx_ret = float(idx_sub.iloc[-1] / idx_sub.iloc[0] - 1.0) if len(idx_sub) > 1 else 0.0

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
        "profit_loss_ratio": round(float(pl_ratio), 2),
        "avg_hold_days": round(float(avg_hold_days), 2),
        "max_hold_days": int(max_hold_days),
        "max_single_loss": round(float(max_single_loss), 4),
        "benchmark_return": round(float(idx_ret), 4),
    }


def _check_bar_exit(
    pos: M60Position,
    bar: Dict,
    mode: str,
    is_last_bar_of_day: bool,
    is_final_sim_day: bool,
) -> Optional[Tuple[float, str]]:
    """检查单根60分钟K线是否触发卖出，返回 (成交价, 卖出原因) 或 None。"""
    o = float(bar["open"])
    h = float(bar["high"])
    l = float(bar["low"])
    c = float(bar["close"])

    if mode == "2A":
        tp = pos.buy_price * 1.015
        if o >= tp:
            return o, "开盘止盈(+1.5%)"
        if h >= tp:
            return tp, "盘中止盈(+1.5%)"
        if is_last_bar_of_day:
            return c, "次日收盘强制离场"
        return None

    if mode == "2B":
        tp = pos.buy_price * 1.015
        if o >= tp:
            return o, "死扛等回本止盈(+1.5%)"
        if h >= tp:
            return tp, "死扛等回本止盈(+1.5%)"
        # 若死扛满20个交易日仍未回本，或到达回测结束最后一日收盘，强制平仓
        if is_last_bar_of_day and (pos.hold_days >= 20 or is_final_sim_day):
            return c, "套牢超20日/期末强制平仓"
        return None

    if mode == "2C":
        tp = pos.buy_price * 1.020
        sl = pos.buy_price * 0.975
        if o <= sl:
            return o, "跳空止损(-2.5%)"
        if o >= tp:
            return o, "跳空止盈(+2.0%)"
        # 同一根K线同时触及止损和止盈，保守按先止损处理
        if l <= sl and h >= tp:
            return sl, "同K先触发止损(-2.5%)"
        if l <= sl:
            return sl, "盘中止损(-2.5%)"
        if h >= tp:
            return tp, "盘中止盈(+2.0%)"
        if is_last_bar_of_day:
            return c, "次日收盘未触及强走"
        return None

    return None


def _run_m60_variant(
    bars_by_dt: Dict[Tuple[str, str], Dict[str, Dict]],
    idx_1400_map: Dict[str, float],
    idx_m60: pd.DataFrame,
    feat_by_date: Dict[str, pd.DataFrame],
    sim_dates: List[str],
    mode: str,
    name: str,
) -> Tuple[Dict, pd.DataFrame, List[Dict]]:
    """逐日逐根60分钟K线运行尾盘14:00策略回测（严格遵守T+1制度）。"""
    cash = INITIAL_CASH
    positions: List[M60Position] = []
    nav_rows: List[Dict] = []
    trades: List[Dict] = []

    max_slots = 3
    time_slots = ["10:30:00", "11:30:00", "14:00:00", "15:00:00"]

    for day_idx, d in enumerate(sim_dates):
        is_final_day = day_idx == len(sim_dates) - 1
        # 新交易日开始，旧持仓持有天数 +1
        for pos in positions:
            pos.hold_days += 1

        newly_bought_today: List[M60Position] = []

        for t_str in time_slots:
            bar_map = bars_by_dt.get((d, t_str), {})
            is_last_bar = t_str == "15:00:00"

            # 1. 处理昨日及更早买入的旧持仓卖出（T+1才可卖，newly_bought_today 不可在今日卖出）
            still_held: List[M60Position] = []
            for pos in positions:
                bar = bar_map.get(pos.symbol)
                if bar is None:
                    still_held.append(pos)
                    continue
                cur_ret = float(bar["low"]) / pos.buy_price - 1.0
                pos.min_unrealized_ret = min(pos.min_unrealized_ret, cur_ret)

                exit_res = _check_bar_exit(
                    pos=pos,
                    bar=bar,
                    mode=mode,
                    is_last_bar_of_day=is_last_bar,
                    is_final_sim_day=is_final_day,
                )
                if exit_res is not None:
                    sell_price, reason = exit_res
                    net_proceeds = pos.shares * sell_price * (1.0 - SELL_COST_RATE)
                    cash += net_proceeds
                    net_ret = net_proceeds / pos.buy_cost_total - 1.0
                    trades.append(
                        {
                            "strategy": mode,
                            "symbol": pos.symbol,
                            "buy_date": pos.buy_date,
                            "sell_date": d,
                            "sell_time": t_str,
                            "hold_days": pos.hold_days,
                            "buy_price": pos.buy_price,
                            "sell_price": sell_price,
                            "net_return": net_ret,
                            "min_unrealized_ret": pos.min_unrealized_ret,
                            "reason": reason,
                        }
                    )
                else:
                    still_held.append(pos)
            positions = still_held

            # 2. 每天 14:00 时刻根据行情强弱决定买入几只
            if t_str == "14:00:00" and not is_final_day:
                day_feat = feat_by_date.get(d)
                idx_ret = idx_1400_map.get(d)
                if day_feat is not None and idx_ret is not None and len(day_feat) > 0:
                    valid_ret = day_feat["ret_1400"].dropna()
                    up_ratio = float((valid_ret > 0).mean()) if len(valid_ret) > 0 else 0.0

                    # 行情判定：强行情买3只，震荡行情买1只，弱势行情空仓(0只)
                    if idx_ret >= 0.003 and up_ratio >= 0.55:
                        target_buy = 3
                    elif idx_ret >= -0.005 and up_ratio >= 0.40:
                        target_buy = 1
                    else:
                        target_buy = 0

                    held_syms = {p.symbol for p in positions} | {p.symbol for p in newly_bought_today}
                    free_slots = max_slots - len(held_syms)
                    n_to_buy = min(target_buy, free_slots)

                    if n_to_buy > 0 and cash > 1000.0:
                        cands = day_feat[
                            (day_feat["ret_1400"] >= 0.015)
                            & (day_feat["ret_1400"] <= 0.065)
                            & (day_feat["close_1400"] > day_feat["close_1130"])
                            & (day_feat["vol_ratio_1400"] > 1.1)
                            & (~day_feat["symbol"].isin(held_syms))
                        ].copy()
                        if len(cands) > 0:
                            cands["score"] = (
                                cands["ret_1400"] * 0.6
                                + (cands["vol_ratio_1400"] - 1.0).clip(0.0, 3.0) * 0.01 * 0.4
                            )
                            cands = cands.sort_values("score", ascending=False).head(n_to_buy)
                            # 按总可用槽位数等分资金，确保震荡行情买1只时约占1/3仓位，强行情买3只时近满仓
                            per_slot_budget = cash / max(free_slots, 1)
                            for _, crow in cands.iterrows():
                                buy_price = float(crow["close_1400"])
                                eff_price = buy_price * (1.0 + BUY_COST_RATE)
                                shares = per_slot_budget / eff_price
                                if shares <= 0:
                                    continue
                                cash -= per_slot_budget
                                newly_bought_today.append(
                                    M60Position(
                                        symbol=str(crow["symbol"]),
                                        shares=shares,
                                        buy_price=buy_price,
                                        buy_cost_total=per_slot_budget,
                                        buy_date=d,
                                        hold_days=0,
                                        min_unrealized_ret=0.0,
                                    )
                                )

        # 收盘合并当日新买持仓并计算当日总权益
        positions = positions + newly_bought_today
        close_map = bars_by_dt.get((d, "15:00:00"), {})
        pos_val = 0.0
        for pos in positions:
            b = close_map.get(pos.symbol)
            mark_price = float(b["close"]) if b is not None else pos.buy_price
            pos_val += pos.shares * mark_price
        nav_rows.append({"date": d, "equity": cash + pos_val, "cash": cash, "pos_count": len(positions)})

    nav_df = pd.DataFrame(nav_rows)
    running_max = nav_df["equity"].cummax()
    nav_df["drawdown"] = nav_df["equity"] / running_max - 1.0
    nav_df["nav"] = nav_df["equity"] / INITIAL_CASH
    metrics = _calc_m60_metrics(nav_df, trades, idx_m60, name)
    return metrics, nav_df, trades


def run_tail_1400_backtest(
    m60_panel: pd.DataFrame,
    idx_m60: pd.DataFrame,
) -> Dict:
    """运行策略2的3个卖出对比版本。"""
    df, idx, daily_feat, all_dates = prepare_m60_features(m60_panel, idx_m60)

    # 跳过前7天保证5日均量充分
    sim_dates = all_dates[7:]

    # 索引 14:00 指数涨跌幅
    idx_1400 = idx[idx["time"] == "14:00:00"].copy()
    idx_1400["idx_ret_1400"] = idx_1400["close"] / idx_1400["prev_day_close"] - 1.0
    idx_1400_map = idx_1400.set_index("date")["idx_ret_1400"].dropna().to_dict()

    # 构建高速查询字典
    bars_by_dt: Dict[Tuple[str, str], Dict[str, Dict]] = {}
    for (d, t), grp in df.groupby(["date", "time"], sort=False):
        bars_by_dt[(d, t)] = grp.set_index("symbol")[["open", "high", "low", "close"]].to_dict("index")

    feat_by_date: Dict[str, pd.DataFrame] = {d: grp for d, grp in daily_feat.groupby("date", sort=False)}

    configs = [
        ("2A", "2A_有赚就卖_没赚次日收盘强走"),
        ("2B", "2B_有赚就卖_亏了死扛等回本"),
        ("2C", "2C_止盈+止损风控版"),
    ]

    metrics_list: List[Dict] = []
    nav_dict: Dict[str, pd.DataFrame] = {}
    trades_dict: Dict[str, List[Dict]] = {}

    for mode, name in configs:
        m, nav_df, tr = _run_m60_variant(
            bars_by_dt=bars_by_dt,
            idx_1400_map=idx_1400_map,
            idx_m60=idx_m60,
            feat_by_date=feat_by_date,
            sim_dates=sim_dates,
            mode=mode,
            name=name,
        )
        metrics_list.append(m)
        nav_dict[name] = nav_df
        trades_dict[name] = tr

    idx_day_close = idx[idx["time"] == "15:00:00"][["date", "close"]].copy()
    idx_sub = idx_day_close[idx_day_close["date"].isin(sim_dates)].sort_values("date").copy()

    return {
        "metrics": metrics_list,
        "nav_curves": nav_dict,
        "trades": trades_dict,
        "idx_sub": idx_sub,
    }
