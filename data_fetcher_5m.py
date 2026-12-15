"""拉取近4个月(约4000根)真实5分钟(300秒)A股K线并执行精确前复权对齐。"""

from __future__ import annotations

import json
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Optional

import pandas as pd

from data_fetcher import DATA_DIR, _request_with_retry, ensure_dirs, fetch_stock_pool, select_universe
from data_fetcher_4y import align_m60_qfq


def fetch_sina_m5(symbol: str, datalen: int = 4000) -> Optional[pd.DataFrame]:
    """从新浪财经拉取单只标的 4000 根 5 分钟 K 线（覆盖近 4 个月）。"""
    time.sleep(random.uniform(0.08, 0.15))
    url = (
        "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
        f"CN_MarketData.getKLineData?symbol={symbol}&scale=5&ma=no&datalen={datalen}"
    )
    resp = _request_with_retry(url, timeout=15.0, retries=3, sleep_base=0.7)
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


def load_or_fetch_5m_data(force_refresh: bool = False) -> Dict[str, pd.DataFrame]:
    """加载或拉取近4个月真实 5 分钟 K 线并对齐前复权价格。"""
    ensure_dirs()
    idx_m5_path = DATA_DIR / "sh000001_m5_4m.parquet"
    m5_raw_path = DATA_DIR / "m5_raw_4m.parquet"
    m5_panel_path = DATA_DIR / "m5_panel_4m.parquet"
    qfq_ref_path = DATA_DIR / "m60_qfq_ref_4y.parquet"

    if not force_refresh and idx_m5_path.exists() and m5_panel_path.exists():
        print("[5m数据] 检测到本地 5 分钟缓存，直接加载...")
        return {
            "idx_m5": pd.read_parquet(idx_m5_path),
            "m5_panel": pd.read_parquet(m5_panel_path),
        }

    pool_df = fetch_stock_pool()
    _, m60_symbols = select_universe(pool_df)
    name_map = dict(zip(pool_df["symbol"], pool_df["name"]))

    if not qfq_ref_path.exists():
        raise RuntimeError("未找到前复权日线参考 m60_qfq_ref_4y.parquet，请先运行 data_fetcher_4y.py")
    qfq_ref = pd.read_parquet(qfq_ref_path)

    if force_refresh or not idx_m5_path.exists():
        idx_m5 = fetch_sina_m5("sh000001", datalen=4000)
        if idx_m5 is None or len(idx_m5) == 0:
            raise RuntimeError("上证指数 5 分钟 K 线拉取失败")
        idx_m5.to_parquet(idx_m5_path, index=False)
    else:
        idx_m5 = pd.read_parquet(idx_m5_path)

    if not force_refresh and m5_raw_path.exists():
        print("[5m数据] 检测到原始 5 分钟缓存，直接执行前复权对齐...")
        m5_raw = pd.read_parquet(m5_raw_path)
    else:
        print(f"[5m数据] 开始拉取 {len(m60_symbols)} 只活跃股 4000 根 5 分钟 K 线 (约覆盖近4个月)...")
        t0 = time.time()
        dfs: List[pd.DataFrame] = []
        with ThreadPoolExecutor(max_workers=5) as ex:
            futs = {ex.submit(fetch_sina_m5, sym, 4000): sym for sym in m60_symbols}
            done = 0
            for fut in as_completed(futs):
                done += 1
                res = fut.result()
                if res is not None and len(res) > 100:
                    dfs.append(res)
                if done % 40 == 0 or done == len(m60_symbols):
                    print(f"  5分钟线进度: {done}/{len(m60_symbols)}，有效 {len(dfs)} 只")
        m5_raw = pd.concat(dfs, ignore_index=True)
        m5_raw.to_parquet(m5_raw_path, index=False)
        print(f"[5m数据] 原始 5 分钟线拉取完成，耗时 {time.time() - t0:.1f}s")

    m5_panel = align_m60_qfq(m5_raw, qfq_ref)
    m5_panel["name"] = m5_panel["symbol"].map(name_map).fillna(m5_panel["symbol"])
    m5_panel.to_parquet(m5_panel_path, index=False)
    print(f"[5m数据] 5分钟线前复权对齐完成：{m5_panel['symbol'].nunique()} 只 / {len(m5_panel)} 行")
    return {"idx_m5": idx_m5, "m5_panel": m5_panel}


if __name__ == "__main__":
    d = load_or_fetch_5m_data()
    print("指数5m:", len(d["idx_m5"]), d["idx_m5"]["datetime"].min(), "->", d["idx_m5"]["datetime"].max())
    print("个股5m:", d["m5_panel"]["symbol"].nunique(), "只,", len(d["m5_panel"]), "行")
