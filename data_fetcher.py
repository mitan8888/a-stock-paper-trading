"""A股日线与60分钟K线数据抓取及本地缓存模块。"""

from __future__ import annotations

import json
import os
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
import requests

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
RESULTS_DIR = BASE_DIR / "results"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://finance.sina.com.cn/",
}


def ensure_dirs() -> None:
    """确保数据与结果目录存在。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)


def _request_with_retry(
    url: str,
    timeout: float = 10.0,
    retries: int = 3,
    sleep_base: float = 0.4,
) -> Optional[requests.Response]:
    """带重试与退避的 HTTP GET 请求。"""
    for attempt in range(retries):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=timeout)
            if resp.status_code == 200 and resp.text:
                return resp
        except Exception:
            pass
        time.sleep(sleep_base * (attempt + 1) + random.uniform(0.05, 0.2))
    return None


def fetch_stock_pool(max_pages: int = 25) -> pd.DataFrame:
    """从新浪财经接口分页拉取沪深A股按成交额降序的股票列表，并过滤ST、退市、北交所与科创板。"""
    cache_path = DATA_DIR / "stock_pool.parquet"
    if cache_path.exists():
        df = pd.read_parquet(cache_path)
        if len(df) >= 1500:
            return df

    rows: List[Dict] = []
    for page in range(1, max_pages + 1):
        url = (
            "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
            f"Market_Center.getHQNodeData?page={page}&num=80&sort=amount&asc=0&node=hs_a"
        )
        resp = _request_with_retry(url, timeout=10.0, retries=3)
        if resp is None:
            continue
        try:
            data = json.loads(resp.text)
        except Exception:
            continue
        if not data:
            break
        for item in data:
            sym = str(item.get("symbol", "")).lower()
            code = str(item.get("code", ""))
            name = str(item.get("name", ""))
            amount = float(item.get("amount", 0) or 0)
            trade = float(item.get("trade", 0) or 0)
            if not sym or not code:
                continue
            # 过滤 ST / *ST / 退市股
            upper_name = name.upper()
            if "ST" in upper_name or "退" in upper_name:
                continue
            # 过滤北交所（bj 或 4/8/9 开头）与科创板（sh688）
            if sym.startswith("bj") or code.startswith(("4", "8", "9", "688")):
                continue
            # 过滤停牌或无成交个股
            if amount <= 0 or trade <= 0:
                continue
            rows.append(
                {
                    "symbol": sym,
                    "code": code,
                    "name": name,
                    "amount": amount,
                    "trade": trade,
                    "is_main_board": sym.startswith(("sh60", "sz00")),
                }
            )
        time.sleep(0.08)

    df = pd.DataFrame(rows).drop_duplicates(subset=["symbol"]).reset_index(drop=True)
    df = df.sort_values("amount", ascending=False).reset_index(drop=True)
    if len(df) > 0:
        df.to_parquet(cache_path, index=False)
    return df


def select_universe(pool_df: pd.DataFrame) -> Tuple[List[str], List[str]]:
    """根据策略需求切分股票池：
    - 策略1日线池：沪深主板(sh60/sz00)成交额前300 + 第301~1500名中均匀抽样150只（共约450只）
    - 策略2分钟线池：高流动性非ST沪深A股（含主板与创业板）成交额前160只
    """
    main_df = pool_df[pool_df["is_main_board"]].reset_index(drop=True)
    top_300 = main_df.iloc[:300]["symbol"].tolist()
    mid_slice = main_df.iloc[300:1500]
    if len(mid_slice) > 150:
        step = len(mid_slice) / 150.0
        indices = [int(i * step) for i in range(150)]
        sampled_150 = mid_slice.iloc[indices]["symbol"].tolist()
    else:
        sampled_150 = mid_slice["symbol"].tolist()

    daily_symbols = list(dict.fromkeys(top_300 + sampled_150))
    m60_symbols = pool_df.iloc[:160]["symbol"].tolist()
    return daily_symbols, m60_symbols


def fetch_qq_daily(
    symbol: str,
    start_date: str = "2024-01-01",
    end_date: str = "2026-12-11",
) -> Optional[pd.DataFrame]:
    """从腾讯财经拉取单只股票或指数的前复权日线数据。"""
    url = (
        "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
        f"?param={symbol},day,{start_date},{end_date},800,qfq"
    )
    resp = _request_with_retry(url, timeout=10.0, retries=3, sleep_base=0.3)
    if resp is None:
        return None
    try:
        payload = resp.json().get("data", {}).get(symbol, {})
        klines = payload.get("qfqday") or payload.get("day")
        if not klines:
            return None
        parsed = []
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
        if not parsed:
            return None
        return pd.DataFrame(parsed)
    except Exception:
        return None


def fetch_sina_m60(symbol: str, datalen: int = 1023) -> Optional[pd.DataFrame]:
    """从新浪财经拉取单只标的 60 分钟 K 线。"""
    time.sleep(random.uniform(0.08, 0.15))
    url = (
        "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
        f"CN_MarketData.getKLineData?symbol={symbol}&scale=60&ma=no&datalen={datalen}"
    )
    resp = _request_with_retry(url, timeout=10.0, retries=3, sleep_base=0.6)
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
        if not parsed:
            return None
        return pd.DataFrame(parsed)
    except Exception:
        return None


def fetch_qq_m60(symbol: str, count: int = 320) -> Optional[pd.DataFrame]:
    """腾讯 60 分钟 K 线降级接口。"""
    url = f"https://ifzq.gtimg.cn/appstock/app/kline/mkline?param={symbol},m60,,{count}"
    resp = _request_with_retry(url, timeout=10.0, retries=3, sleep_base=0.4)
    if resp is None:
        return None
    try:
        klines = resp.json().get("data", {}).get(symbol, {}).get("m60", [])
        if not klines:
            return None
        parsed = []
        for row in klines:
            if len(row) < 6:
                continue
            raw_dt = str(row[0])  # YYYYMMDDHHMM
            if len(raw_dt) != 12:
                continue
            dt_str = f"{raw_dt[:4]}-{raw_dt[4:6]}-{raw_dt[6:8]} {raw_dt[8:10]}:{raw_dt[10:12]}:00"
            parsed.append(
                {
                    "symbol": symbol,
                    "datetime": dt_str,
                    "date": dt_str[:10],
                    "time": dt_str[11:],
                    "open": float(row[1]),
                    "close": float(row[2]),
                    "high": float(row[3]),
                    "low": float(row[4]),
                    "volume": float(row[5]),
                }
            )
        if not parsed:
            return None
        return pd.DataFrame(parsed)
    except Exception:
        return None


def load_or_fetch_all_data(force_refresh: bool = False) -> Dict[str, pd.DataFrame]:
    """加载本地缓存或联网抓取回测所需的全部 A 股日线与 60 分钟 K 线数据。"""
    ensure_dirs()

    idx_daily_path = DATA_DIR / "sh000001_daily.parquet"
    daily_panel_path = DATA_DIR / "daily_panel.parquet"
    idx_m60_path = DATA_DIR / "sh000001_m60.parquet"
    m60_panel_path = DATA_DIR / "m60_panel.parquet"

    if (
        not force_refresh
        and idx_daily_path.exists()
        and daily_panel_path.exists()
        and idx_m60_path.exists()
        and m60_panel_path.exists()
    ):
        print("[数据] 检测到本地缓存，直接加载 Parquet 文件...")
        return {
            "idx_daily": pd.read_parquet(idx_daily_path),
            "daily_panel": pd.read_parquet(daily_panel_path),
            "idx_m60": pd.read_parquet(idx_m60_path),
            "m60_panel": pd.read_parquet(m60_panel_path),
        }

    print("[数据] 正在拉取沪深 A 股股票池...")
    pool_df = fetch_stock_pool()
    daily_symbols, m60_symbols = select_universe(pool_df)
    print(f"[数据] 过滤后股票池 {len(pool_df)} 只 -> 日线池 {len(daily_symbols)} 只，60分钟池 {len(m60_symbols)} 只")

    # 1. 上证指数日线
    if force_refresh or not idx_daily_path.exists():
        idx_daily = fetch_qq_daily("sh000001", start_date="2024-01-01", end_date="2026-12-11")
        if idx_daily is None or len(idx_daily) == 0:
            raise RuntimeError("上证指数日线拉取失败")
        idx_daily.to_parquet(idx_daily_path, index=False)
    else:
        idx_daily = pd.read_parquet(idx_daily_path)

    # 2. 个股日线并发拉取
    if force_refresh or not daily_panel_path.exists():
        print(f"[数据] 开始拉取 {len(daily_symbols)} 只主板股日线数据 (2024-01-01 ~ 2026-12-11)...")
        t0 = time.time()
        dfs: List[pd.DataFrame] = []
        with ThreadPoolExecutor(max_workers=8) as ex:
            futs = {ex.submit(fetch_qq_daily, sym): sym for sym in daily_symbols}
            done_cnt = 0
            for fut in as_completed(futs):
                done_cnt += 1
                res = fut.result()
                if res is not None and len(res) > 20:
                    dfs.append(res)
                if done_cnt % 100 == 0 or done_cnt == len(daily_symbols):
                    print(f"  日线进度: {done_cnt}/{len(daily_symbols)}，有效 {len(dfs)} 只")
        daily_panel = pd.concat(dfs, ignore_index=True)
        # 附加股票名称
        name_map = dict(zip(pool_df["symbol"], pool_df["name"]))
        daily_panel["name"] = daily_panel["symbol"].map(name_map).fillna("")
        daily_panel.to_parquet(daily_panel_path, index=False)
        print(f"[数据] 日线拉取完成，共 {len(dfs)} 只股票 / {len(daily_panel)} 行，耗时 {time.time() - t0:.1f}s")
    else:
        daily_panel = pd.read_parquet(daily_panel_path)

    # 3. 上证指数 60 分钟线
    if force_refresh or not idx_m60_path.exists():
        idx_m60 = fetch_sina_m60("sh000001", datalen=1023)
        if idx_m60 is None or len(idx_m60) == 0:
            idx_m60 = fetch_qq_m60("sh000001", count=320)
        if idx_m60 is None or len(idx_m60) == 0:
            raise RuntimeError("上证指数 60 分钟 K 线拉取失败")
        idx_m60.to_parquet(idx_m60_path, index=False)
    else:
        idx_m60 = pd.read_parquet(idx_m60_path)

    # 4. 个股 60 分钟 K 线拉取
    if force_refresh or not m60_panel_path.exists():
        print(f"[数据] 开始拉取 {len(m60_symbols)} 只高流动性个股 60 分钟 K 线...")
        t1 = time.time()
        m60_dfs: List[pd.DataFrame] = []
        failed_syms: List[str] = []
        with ThreadPoolExecutor(max_workers=5) as ex:
            futs = {ex.submit(fetch_sina_m60, sym, 1023): sym for sym in m60_symbols}
            done_cnt = 0
            for fut in as_completed(futs):
                done_cnt += 1
                sym = futs[fut]
                res = fut.result()
                if res is not None and len(res) > 40:
                    m60_dfs.append(res)
                else:
                    failed_syms.append(sym)
                if done_cnt % 40 == 0 or done_cnt == len(m60_symbols):
                    print(f"  60分钟线进度: {done_cnt}/{len(m60_symbols)}，有效 {len(m60_dfs)} 只")

        # 若新浪部分失败或大面积限流，用腾讯 m60 补齐
        if len(m60_dfs) < 100 and failed_syms:
            print(f"[数据] 新浪部分受限，使用腾讯 m60 接口补齐 {len(failed_syms)} 只...")
            with ThreadPoolExecutor(max_workers=6) as ex:
                futs2 = {ex.submit(fetch_qq_m60, sym, 320): sym for sym in failed_syms}
                for fut in as_completed(futs2):
                    res = fut.result()
                    if res is not None and len(res) > 40:
                        m60_dfs.append(res)

        m60_panel = pd.concat(m60_dfs, ignore_index=True)
        name_map = dict(zip(pool_df["symbol"], pool_df["name"]))
        m60_panel["name"] = m60_panel["symbol"].map(name_map).fillna("")
        m60_panel.to_parquet(m60_panel_path, index=False)
        print(f"[数据] 60分钟线拉取完成，共 {len(m60_dfs)} 只股票 / {len(m60_panel)} 行，耗时 {time.time() - t1:.1f}s")
    else:
        m60_panel = pd.read_parquet(m60_panel_path)

    return {
        "idx_daily": idx_daily,
        "daily_panel": daily_panel,
        "idx_m60": idx_m60,
        "m60_panel": m60_panel,
    }


if __name__ == "__main__":
    data = load_or_fetch_all_data()
    print("指数日线:", len(data["idx_daily"]), data["idx_daily"]["date"].min(), "->", data["idx_daily"]["date"].max())
    print("个股日线:", data["daily_panel"]["symbol"].nunique(), "只,", len(data["daily_panel"]), "行")
    print("指数60m:", len(data["idx_m60"]), data["idx_m60"]["datetime"].min(), "->", data["idx_m60"]["datetime"].max())
    print("个股60m:", data["m60_panel"]["symbol"].nunique(), "只,", len(data["m60_panel"]), "行")
