"""每日实盘辅助选股脚本（3秒直连实时报价版）：支持 --mode live 与 --mode cached。"""

from __future__ import annotations

import argparse

import pandas as pd

from data_fetcher import DATA_DIR
from live_server import LiveMarketEngine
from strategies_all import _compute_latest_signals, _prepare_daily_all_features, _prepare_m60_all_features


def _print_signals(sig: dict, is_live: bool) -> None:
    print("\n" + "=" * 74)
    if is_live:
        print(
            f"【📡 实时 A 股盘中选股信号 | 行情时间: {sig['quote_time']} | 扫描耗时: {sig['elapsed_sec']}s】"
        )
        print(
            f"上证指数实时: {sig['idx_close']} ({sig['idx_ret_pct']:+.2f}%) | "
            f"MA10: {sig['idx_ma10']} | MA20: {sig['idx_ma20']} | 活跃股上涨占比: {sig['up_ratio_pct']}%"
        )
        print(f"盘口状态: {sig['session_note']}")
    else:
        print(f"【演示模式 (本地最新历史日: {sig['daily_date']})】")
        print(f"上证指数收盘: {sig['idx_close']} | MA10: {sig['idx_ma10']} | MA20: {sig['idx_ma20']}")
    print("=" * 74)

    labels = [
        ("P1_sharpe_ma10_trail8", "1. 稳健多头夏普动量·MA10逃顶版（4年+468.8%，14:50操作）"),
        ("P2_volmom_ma20", "2. 量价共振多头·MA20逃顶版（每年≥+18%，14:50操作）"),
        ("P3_tail14_p2_tp5", "3. 14:00尾盘精选·2只+5%止盈（4年+161.7%，14:00操作）"),
        ("P4_tail14_p3_tp5_sl45", "4. 14:00尾盘攻守兼备·3只+5%/-4.5%（回撤仅-11.3%，14:00操作）"),
        ("P5_tail14_p3_tp4_sl45", "5. 14:00尾盘极稳王·3只+4%/-4.5%（回撤仅-9.0%，14:00操作）"),
    ]
    for sid, title in labels:
        info = sig.get(sid, {"regime": "暂无", "picks": []})
        print(f"\n▶ {title}")
        print(f"  行情开关: {info['regime']}")
        if not info.get("picks"):
            print("  今日建议: 空仓观望 / 无达标买入个股")
        else:
            for i, p in enumerate(info["picks"], 1):
                print(
                    f"    {i}. {p['name']} ({p['symbol']}) | 现价 {p['price']} | "
                    f"当日 {p['ret_day']:+.2f}% | {p['metric']}"
                )
    print("\n" + "=" * 74)


def run_signal(mode: str = "live") -> None:
    if mode == "live":
        print("[模式: live] 正在启动 3 秒实时行情扫描引擎...")
        engine = LiveMarketEngine()
        sig = engine.compute_live_signals()
        if "error" in sig:
            raise RuntimeError(sig["error"])
        _print_signals(sig, is_live=True)
    else:
        print("[模式: cached] 正在读取本地 4 年最新缓存数据演示...")
        daily_panel = pd.read_parquet(DATA_DIR / "daily_panel_4y.parquet")
        idx_daily = pd.read_parquet(DATA_DIR / "sh000001_daily_4y.parquet")
        m60_panel = pd.read_parquet(DATA_DIR / "m60_panel_4y.parquet")
        idx_m60 = pd.read_parquet(DATA_DIR / "sh000001_m60_4y.parquet")
        df_daily, idx_d = _prepare_daily_all_features(daily_panel, idx_daily)
        _, idx_m, feat_m60, _ = _prepare_m60_all_features(m60_panel, idx_m60)
        idx_1400 = idx_m[idx_m["time"] == "14:00:00"].copy()
        idx_1400["idx_ret_1400"] = idx_1400["close"] / idx_1400["prev_day_close"] - 1.0
        idx_1400_map = idx_1400.set_index("date")["idx_ret_1400"].dropna().to_dict()
        sig = _compute_latest_signals(df_daily, idx_d, feat_m60, idx_1400_map)
        _print_signals(sig, is_live=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="5套4年全盈利王牌策略实时选股助手")
    parser.add_argument("--mode", choices=["live", "cached"], default="live")
    args = parser.parse_args()
    run_signal(args.mode)
