"""一键运行两个策略回测、汇总核心指标并绘制净值与回撤对比图。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import pandas as pd

from data_fetcher import RESULTS_DIR, load_or_fetch_all_data
from strategy_mantou import run_mantou_backtest
from strategy_tail_1400 import run_tail_1400_backtest

# 配置中文字体，防止绘图乱码
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def _plot_comparison(
    nav_curves: Dict[str, pd.DataFrame],
    idx_sub: pd.DataFrame,
    title: str,
    out_path: Path,
) -> None:
    """绘制净值曲线与最大回撤双子图对比图。"""
    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(13, 8.5), sharex=True, gridspec_kw={"height_ratios": [2.2, 1.0]}
    )

    colors = ["#E74C3C", "#2980B9", "#27AE60", "#8E44AD"]
    for i, (name, ndf) in enumerate(nav_curves.items()):
        dts = pd.to_datetime(ndf["date"])
        c = colors[i % len(colors)]
        lw = 2.2 if i in (0, 1) else 1.8
        ax1.plot(dts, ndf["nav"], label=name, color=c, linewidth=lw)
        ax2.plot(dts, ndf["drawdown"] * 100.0, label=name, color=c, linewidth=1.4, alpha=0.9)

    if len(idx_sub) > 0:
        idx_dts = pd.to_datetime(idx_sub["date"])
        idx_nav = idx_sub["close"] / idx_sub["close"].iloc[0]
        idx_dd = (idx_nav / idx_nav.cummax() - 1.0) * 100.0
        ax1.plot(idx_dts, idx_nav, label="上证指数(基准)", color="#7F8C8D", linestyle="--", linewidth=1.5)
        ax2.plot(idx_dts, idx_dd, label="上证指数(基准)", color="#7F8C8D", linestyle="--", linewidth=1.2)

    ax1.axhline(1.0, color="#BDC3C7", linestyle=":", linewidth=1.0)
    ax1.set_title(title, fontsize=14, fontweight="bold", pad=12)
    ax1.set_ylabel("账户净值（初始=1.0）", fontsize=11)
    ax1.grid(True, linestyle="--", alpha=0.35)
    ax1.legend(loc="upper left", fontsize=9.5, framealpha=0.9)

    ax2.set_ylabel("回撤 (%)", fontsize=11)
    ax2.set_xlabel("交易日期", fontsize=11)
    ax2.grid(True, linestyle="--", alpha=0.35)
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    fig.autofmt_xdate()

    plt.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def main() -> None:
    """主入口：拉取/加载数据 -> 运行策略1与策略2 -> 输出报告与图表。"""
    data = load_or_fetch_all_data()
    daily_panel = data["daily_panel"]
    idx_daily = data["idx_daily"]
    m60_panel = data["m60_panel"]
    idx_m60 = data["idx_m60"]

    print(
        f"\n[数据概况] 日线池: {daily_panel['symbol'].nunique()} 只主板股 "
        f"({idx_daily['date'].min()} ~ {idx_daily['date'].max()})"
    )
    print(
        f"[数据概况] 60分钟线池: {m60_panel['symbol'].nunique()} 只活跃股 "
        f"({idx_m60['date'].min()} ~ {idx_m60['date'].max()})"
    )

    print("\n================ 策略1：网传“两个小馒头”中位连板打板策略 ================")
    res1 = run_mantou_backtest(daily_panel, idx_daily)
    ps = res1["pool_stats"]
    print(
        f"候选池(1进2 / 2进3 非一字摸板)统计: 共触及涨停 {ps['candidate_touch_count']} 次, "
        f"最终封住 {ps['candidate_sealed_count']} 次 (封板率 {ps['seal_rate']*100:.1f}%), "
        f"盘中炸板 {ps['candidate_zha_ban_count']} 次 (炸板率 {ps['zha_ban_rate']*100:.1f}%)"
    )

    df_m1 = pd.DataFrame(res1["metrics"])
    print(df_m1.to_string(index=False))

    _plot_comparison(
        nav_curves=res1["nav_curves"],
        idx_sub=res1["idx_sub"],
        title="策略1：网传“两个小馒头”中位连板打板（理想封板 vs 真实含炸板对比）",
        out_path=RESULTS_DIR / "strategy1_mantou.png",
    )

    print("\n================ 策略2：每天14:00看行情买入 + 次日有收益就卖 ================")
    res2 = run_tail_1400_backtest(m60_panel, idx_m60)
    df_m2 = pd.DataFrame(res2["metrics"])
    print(df_m2.to_string(index=False))

    _plot_comparison(
        nav_curves=res2["nav_curves"],
        idx_sub=res2["idx_sub"],
        title="策略2：每天14:00尾盘选股 + 次日不同卖出规则对比（60分钟K线真实模拟）",
        out_path=RESULTS_DIR / "strategy2_tail1400.png",
    )

    # 汇总保存
    all_metrics = res1["metrics"] + res2["metrics"]
    summary_df = pd.DataFrame(all_metrics)
    summary_df.to_csv(RESULTS_DIR / "summary.csv", index=False, encoding="utf-8-sig")

    summary_json = {
        "data_overview": {
            "daily_stock_count": int(daily_panel["symbol"].nunique()),
            "daily_start": str(idx_daily["date"].min()),
            "daily_end": str(idx_daily["date"].max()),
            "m60_stock_count": int(m60_panel["symbol"].nunique()),
            "m60_start": str(idx_m60["date"].min()),
            "m60_end": str(idx_m60["date"].max()),
        },
        "strategy1_pool_stats": ps,
        "strategy1_metrics": res1["metrics"],
        "strategy2_metrics": res2["metrics"],
    }
    with open(RESULTS_DIR / "summary.json", "w", encoding="utf-8") as f:
        json.dump(summary_json, f, ensure_ascii=False, indent=2)

    # 额外输出部分交易明细统计
    for k, tr in res2["trades"].items():
        if tr:
            df_tr = pd.DataFrame(tr)
            print(f"\n[{k}] 卖出原因分布:")
            print(df_tr["reason"].value_counts().to_string())

    print(f"\n[完成] 汇总指标与图表已保存至 {RESULTS_DIR}")


if __name__ == "__main__":
    main()
