"""4年完整A股日线与前复权60分钟K线数据抓取与对齐模块（2022-09 ~ 2026-12）。"""

from __future__ import annotations

import json
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from data_fetcher import (
    DATA_DIR,
    _request_with_retry,
    ensure_dirs,
    fetch_stock_pool,
    select_universe,
)


def fetch_qq_daily_4y(
    symbol: str,
    start_date: str = "2022-09-01",
    end_date: str = "2026-12-11",
    count: int = 640,
) -> Optional[pd.DataFrame]:
    """从腾讯财经分段拉取单只股票或指数 4年+ 前复权日线数据（绕过单次640根上限并保持前复权一致）。"""
    segments = [(start_date, "2024-06-30"), ("2024-05-01", end_date)]
    parsed = []
    for s_dt, e_dt in segments:
        url = (
            "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
            f"?param={symbol},day,{s_dt},{e_dt},{count},qfq"
        )
        resp = _request_with_retry(url, timeout=12.0, retries=3, sleep_base=0.3)
        if resp is None:
            continue
        try:
            payload = resp.json().get("data", {}).get(symbol, {})
            klines = payload.get("qfqday") or payload.get("day")
            if not klines:
                continue
            for row in klines:
                if len(row) < 6:
                    continue
                date_str = str(row[0])
                o, c, h, l, vol = (
                    float(row[1]),
                    float(row[2]),
                    float(row[3]),
                    float(row[4]),
                    float(row[5]),
                )
                div_info = row[6] if len(row) > 6 else None
                has_div = bool(isinstance(div_info, dict) and len(div_info) > 0)
                turnover = float(row[7]) if len(row) > 7 and row[7] not in ("", None) else 0.0
                amount = float(row[8]) if len(row) > 8 and row[8] not in ("", None) else 0.0
                parsed.append(
                    {
                        "symbol": symbol,
                        "date": date_str,
                        "open": o,
                        "close": c,
                        "high": h,
                        "low": l,
                        "volume": vol,
                        "has_div": has_div,
                        "turnover": turnover,
                        "amount": amount,
                    }
                )
        except Exception:
            continue
    if not parsed:
        return None
    df_out = pd.DataFrame(parsed).drop_duplicates(subset=["symbol", "date"], keep="last")
    return df_out.sort_values("date").reset_index(drop=True)


def fetch_sina_m60_4y(symbol: str, datalen: int = 4000) -> Optional[pd.DataFrame]:
    """从新浪财经拉取单只标的 4000 根 60 分钟 K 线（覆盖 2022-10-31 ~ 2026-12-11）。"""
    time.sleep(random.uniform(0.08, 0.15))
    url = (
        "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
        f"CN_MarketData.getKLineData?symbol={symbol}&scale=60&ma=no&datalen={datalen}"
    )
    resp = _request_with_retry(url, timeout=14.0, retries=3, sleep_base=0.7)
    if resp is None:
        return None
    try:
        data = json.loads(resp.text)
        if not isinstance(data, list) or not data:
            return None
        parsed = []
        for row in data:
            dt_str = str(row.get("day", ""))
            if len(dt_str) < 16:
                continue
            parsed.append(
                {
                    "symbol": symbol,
                    "datetime": dt_str,
                    "date": dt_str[:10],
                    "time": dt_str[11:],
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row["volume"]),
                }
            )
        return pd.DataFrame(parsed) if parsed else None
    except Exception:
        return None


def align_m60_qfq(m60_raw: pd.DataFrame, qfq_ref: pd.DataFrame) -> pd.DataFrame:
    """利用腾讯前复权日收盘价对新浪不复权 60 分钟 K 线做精确前复权对齐，消除除权跳空假暴跌。"""
    df = m60_raw.sort_values(["symbol", "date", "time"]).reset_index(drop=True).copy()
    day_last = (
        df.groupby(["symbol", "date"], sort=False)
        .tail(1)[["symbol", "date", "close"]]
        .rename(columns={"close": "raw_day_close"})
    )
    ref = qfq_ref[["symbol", "date", "qfq_close"]].drop_duplicates(subset=["symbol", "date"])
    merged = day_last.merge(ref, on=["symbol", "date"], how="left")
    merged = merged.sort_values(["symbol", "date"]).reset_index(drop=True)
    merged["adj_factor"] = np.where(
        (merged["raw_day_close"] > 0) & (merged["qfq_close"] > 0),
        merged["qfq_close"] / merged["raw_day_close"],
        np.nan,
    )
    # 若极少数停牌/缺失日期因子为空，用同股票前后有效因子填充，其余填 1.0
    merged["adj_factor"] = (
        merged.groupby("symbol", sort=False)["adj_factor"]
        .transform(lambda s: s.ffill().bfill())
        .fillna(1.0)
    )
    # 防止异常数据产生离谱因子
    merged["adj_factor"] = merged["adj_factor"].clip(lower=0.01, upper=100.0)

    df = df.merge(merged[["symbol", "date", "adj_factor"]], on=["symbol", "date"], how="left")
    df["adj_factor"] = df["adj_factor"].fillna(1.0)
    for col in ("open", "high", "low", "close"):
        df[col] = (df[col] * df["adj_factor"]).round(4)
    df = df.drop(columns=["adj_factor"])
    return df


def load_or_fetch_4y_data(force_refresh: bool = False) -> Dict[str, pd.DataFrame]:
    """加载或拉取 2022-09 ~ 2026-12 完整 4年+ 日线与前复权 60 分钟 K 线。"""
    ensure_dirs()
    idx_daily_path = DATA_DIR / "sh000001_daily_4y.parquet"
    daily_panel_path = DATA_DIR / "daily_panel_4y.parquet"
    m60_qfq_ref_path = DATA_DIR / "m60_qfq_ref_4y.parquet"
    idx_m60_path = DATA_DIR / "sh000001_m60_4y.parquet"
    m60_panel_path = DATA_DIR / "m60_panel_4y.parquet"

    if (
        not force_refresh
        and idx_daily_path.exists()
        and daily_panel_path.exists()
        and m60_qfq_ref_path.exists()
        and idx_m60_path.exists()
        and m60_panel_path.exists()
    ):
        print("[4年数据] 检测到本地 4 年完整缓存，直接加载...")
        return {
            "idx_daily": pd.read_parquet(idx_daily_path),
            "daily_panel": pd.read_parquet(daily_panel_path),
            "idx_m60": pd.read_parquet(idx_m60_path),
            "m60_panel": pd.read_parquet(m60_panel_path),
        }

    pool_df = fetch_stock_pool()
    daily_symbols, m60_symbols = select_universe(pool_df)
    daily_set = set(daily_symbols)
    m60_set = set(m60_symbols)
    union_symbols = list(dict.fromkeys(daily_symbols + m60_symbols))
    name_map = dict(zip(pool_df["symbol"], pool_df["name"]))
    print(f"[4年数据] 股票池：主板日线 {len(daily_symbols)} 只，60m池 {len(m60_symbols)} 只，合集 {len(union_symbols)} 只")

    # 1. 上证指数 4 年日线
    if force_refresh or not idx_daily_path.exists():
        idx_daily = fetch_qq_daily_4y("sh000001")
        if idx_daily is None or len(idx_daily) == 0:
            raise RuntimeError("上证指数 4 年日线拉取失败")
        idx_daily.to_parquet(idx_daily_path, index=False)
    else:
        idx_daily = pd.read_parquet(idx_daily_path)

    # 2. 个股合集 4 年前复权日线
    if force_refresh or not daily_panel_path.exists() or not m60_qfq_ref_path.exists():
        print(f"[4年数据] 开始拉取 {len(union_symbols)} 只股票 4年+ 前复权日线 (2022-09 ~ 2026-12)...")
        t0 = time.time()
        dfs: List[pd.DataFrame] = []
        with ThreadPoolExecutor(max_workers=10) as ex:
            futs = {ex.submit(fetch_qq_daily_4y, sym): sym for sym in union_symbols}
            done = 0
            for fut in as_completed(futs):
                done += 1
                res = fut.result()
                if res is not None and len(res) > 20:
                    dfs.append(res)
                if done % 100 == 0 or done == len(union_symbols):
                    print(f"  4年日线进度: {done}/{len(union_symbols)}，有效 {len(dfs)} 只")
        union_df = pd.concat(dfs, ignore_index=True)
        union_df["name"] = union_df["symbol"].map(name_map).fillna(union_df["symbol"])

        daily_panel = union_df[union_df["symbol"].isin(daily_set)].reset_index(drop=True)
        daily_panel.to_parquet(daily_panel_path, index=False)

        qfq_ref = union_df[union_df["symbol"].isin(m60_set)][
            ["symbol", "date", "close", "has_div"]
        ].rename(columns={"close": "qfq_close"}).reset_index(drop=True)
        qfq_ref.to_parquet(m60_qfq_ref_path, index=False)
        print(f"[4年数据] 日线完成：主板 {daily_panel['symbol'].nunique()} 只 / {len(daily_panel)} 行，耗时 {time.time() - t0:.1f}s")
    else:
        daily_panel = pd.read_parquet(daily_panel_path)
        qfq_ref = pd.read_parquet(m60_qfq_ref_path)

    # 3. 上证指数 4 年 60 分钟线
    if force_refresh or not idx_m60_path.exists():
        idx_m60 = fetch_sina_m60_4y("sh000001", datalen=4000)
        if idx_m60 is None or len(idx_m60) == 0:
            raise RuntimeError("上证指数 4 年 60 分钟线拉取失败")
        idx_m60.to_parquet(idx_m60_path, index=False)
    else:
        idx_m60 = pd.read_parquet(idx_m60_path)

    # 4. 个股 4 年 60 分钟线 + 精确前复权对齐
    m60_raw_path = DATA_DIR / "m60_raw_4y.parquet"
    if force_refresh or not m60_panel_path.exists():
        if not force_refresh and m60_raw_path.exists():
            print("[4年数据] 检测到原始 60 分钟缓存，直接执行全区间前复权对齐...")
            m60_raw = pd.read_parquet(m60_raw_path)
        else:
            print(f"[4年数据] 开始拉取 {len(m60_symbols)} 只活跃股 4000 根 60 分钟 K 线并执行前复权对齐...")
            t1 = time.time()
            m60_dfs: List[pd.DataFrame] = []
            with ThreadPoolExecutor(max_workers=5) as ex:
                futs = {ex.submit(fetch_sina_m60_4y, sym, 4000): sym for sym in m60_symbols}
                done = 0
                for fut in as_completed(futs):
                    done += 1
                    res = fut.result()
                    if res is not None and len(res) > 60:
                        m60_dfs.append(res)
                    if done % 40 == 0 or done == len(m60_symbols):
                        print(f"  4年60分钟线进度: {done}/{len(m60_symbols)}，有效 {len(m60_dfs)} 只")
            m60_raw = pd.concat(m60_dfs, ignore_index=True)
            m60_raw.to_parquet(m60_raw_path, index=False)
            print(f"[4年数据] 原始 60 分钟线拉取完成，耗时 {time.time() - t1:.1f}s")
        m60_panel = align_m60_qfq(m60_raw, qfq_ref)
        m60_panel["name"] = m60_panel["symbol"].map(name_map).fillna(m60_panel["symbol"])
        m60_panel.to_parquet(m60_panel_path, index=False)
        print(f"[4年数据] 60分钟线前复权对齐完成：{m60_panel['symbol'].nunique()} 只 / {len(m60_panel)} 行")
    else:
        m60_panel = pd.read_parquet(m60_panel_path)

    return {
        "idx_daily": idx_daily,
        "daily_panel": daily_panel,
        "idx_m60": idx_m60,
        "m60_panel": m60_panel,
    }


if __name__ == "__main__":
    d = load_or_fetch_4y_data()
    print("指数4年日线:", len(d["idx_daily"]), d["idx_daily"]["date"].min(), "->", d["idx_daily"]["date"].max())
    print("个股4年日线:", d["daily_panel"]["symbol"].nunique(), "只,", len(d["daily_panel"]), "行")
    print("指数4年60m:", len(d["idx_m60"]), d["idx_m60"]["datetime"].min(), "->", d["idx_m60"]["datetime"].max())
    print("个股4年60m:", d["m60_panel"]["symbol"].nunique(), "只,", len(d["m60_panel"]), "行")

    # 校验前复权是否成功消除 sz300308 除权日假暴跌
    m308 = d["m60_panel"][(d["m60_panel"]["symbol"] == "sz300308") & (d["m60_panel"]["time"] == "15:00:00")].copy()
    if len(m308) > 0:
        m308["ret"] = m308["close"].pct_change()
        ext = m308[m308["ret"] < -0.15]
        print("校验 sz300308 前复权后跌幅 < -15% 天数(创业板正常跌停不超过-20%):", len(ext))
        if len(ext) > 0:
            print(ext[["date", "close", "ret"]].to_string(index=False))
