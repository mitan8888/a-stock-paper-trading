"""带 3 秒实时 A 股选股 API (/api/live_signal) 与自动增量日线同步的本地看板服务器。"""

from __future__ import annotations

import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

import numpy as np
import pandas as pd
import requests

from data_fetcher import DATA_DIR, RESULTS_DIR, fetch_qq_daily, fetch_stock_pool, select_universe

CN_TZ = timezone(timedelta(hours=8))
LIVE_BASE_PATH = DATA_DIR / "live_base_recent.parquet"

QT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://gu.qq.com/",
}


def export_live_base_recent(tail_days: int = 100) -> Path:
    """从本地完整4年缓存导出约493只合集标的近 tail_days 个交易日超轻量日线基底(<1MB)，供云端托管使用。"""
    dp_path = DATA_DIR / "daily_panel_4y.parquet"
    ref_path = DATA_DIR / "m60_qfq_ref_4y.parquet"
    m60_path = DATA_DIR / "m60_panel_4y.parquet"
    vol_cache_path = DATA_DIR / "m60_daily_vol_cache.parquet"

    if not dp_path.exists() or not ref_path.exists() or not m60_path.exists():
        raise FileNotFoundError("缺少本地完整缓存文件，无法生成 live_base_recent.parquet")

    pool_df = fetch_stock_pool()
    daily_syms, m60_syms = select_universe(pool_df)
    daily_set = set(daily_syms)
    m60_set = set(m60_syms)
    name_map = dict(zip(pool_df["symbol"], pool_df["name"]))

    dp = pd.read_parquet(dp_path)
    dp_sub = dp[dp["symbol"].isin(daily_set)].copy()
    dp_sub["name"] = dp_sub["name"].fillna(dp_sub["symbol"].map(name_map)).fillna(dp_sub["symbol"])
    dp_sub = (
        dp_sub[["symbol", "date", "close", "volume", "amount", "name"]]
        .sort_values(["symbol", "date"])
        .groupby("symbol", sort=False)
        .tail(tail_days)
    )

    ref = pd.read_parquet(ref_path)
    m60 = pd.read_parquet(m60_path)
    m60_day_vol = m60.groupby(["symbol", "date"], sort=False)["volume"].sum().reset_index()
    m60_day_vol["vol_hands"] = m60_day_vol["volume"] / 100.0
    ref2 = ref[ref["symbol"].isin(m60_set) & (~ref["symbol"].isin(daily_set))].merge(
        m60_day_vol[["symbol", "date", "vol_hands"]], on=["symbol", "date"], how="left"
    )
    if vol_cache_path.exists():
        vc = pd.read_parquet(vol_cache_path)
        vc_map = {(str(r["symbol"]), str(r["date"])): float(r["vol_hands"]) for _, r in vc.iterrows()}
        ref2["vol_hands"] = [
            vc_map.get((str(r["symbol"]), str(r["date"])), r["vol_hands"])
            for _, r in ref2.iterrows()
        ]
    ref2["vol_hands"] = ref2["vol_hands"].fillna(0.0)
    ref_sub = pd.DataFrame(
        {
            "symbol": ref2["symbol"].astype(str),
            "date": ref2["date"].astype(str),
            "close": ref2["qfq_close"].astype(float),
            "volume": ref2["vol_hands"].astype(float),
            "amount": 0.0,
            "name": ref2["symbol"].astype(str).map(name_map).fillna(ref2["symbol"].astype(str)),
        }
    )
    ref_sub = (
        ref_sub.sort_values(["symbol", "date"])
        .groupby("symbol", sort=False)
        .tail(tail_days)
    )

    merged = (
        pd.concat([dp_sub, ref_sub], ignore_index=True)
        .drop_duplicates(subset=["symbol", "date"], keep="last")
        .sort_values(["symbol", "date"])
        .reset_index(drop=True)
    )
    merged.to_parquet(LIVE_BASE_PATH, index=False)
    return LIVE_BASE_PATH


def sync_recent_daily_cache(force: bool = False) -> bool:
    """检查市场最新交易日与本地缓存的差距，若落后则并发拉取近65天数据做增量补齐（同时兼容完整模式与云端轻量模式）。"""
    idx_path = DATA_DIR / "sh000001_daily_4y.parquet"
    dp_path = DATA_DIR / "daily_panel_4y.parquet"
    ref_path = DATA_DIR / "m60_qfq_ref_4y.parquet"
    vol_cache_path = DATA_DIR / "m60_daily_vol_cache.parquet"

    full_mode = idx_path.exists() and dp_path.exists() and ref_path.exists()
    lite_mode = idx_path.exists() and LIVE_BASE_PATH.exists() and (not full_mode)
    if not full_mode and not lite_mode:
        return False

    idx_old = pd.read_parquet(idx_path)
    cached_last_date = str(idx_old["date"].max())
    recent_start = (datetime.now(CN_TZ) - timedelta(days=65)).strftime("%Y-%m-%d")

    # 先快速查上证指数最新日线日期
    idx_recent = fetch_qq_daily("sh000001", start_date=recent_start, end_date="2099-12-31")
    if idx_recent is None or len(idx_recent) == 0:
        return False
    latest_mkt_date = str(idx_recent["date"].max())

    if full_mode and not force and latest_mkt_date <= cached_last_date and vol_cache_path.exists() and LIVE_BASE_PATH.exists():
        return False
    if lite_mode and not force and latest_mkt_date <= cached_last_date:
        return False

    print(f"[增量同步] 检测到新交易日 ({cached_last_date} -> {latest_mkt_date})，正在补齐最新日线基底...")
    t0 = time.time()
    pool_df = fetch_stock_pool()
    daily_syms, m60_syms = select_universe(pool_df)
    daily_set = set(daily_syms)
    m60_set = set(m60_syms)
    union_syms = list(dict.fromkeys(daily_syms + m60_syms))
    name_map = dict(zip(pool_df["symbol"], pool_df["name"]))

    # 更新指数缓存
    idx_merged = (
        pd.concat([idx_old, idx_recent], ignore_index=True)
        .drop_duplicates(subset=["symbol", "date"], keep="last")
        .sort_values("date")
        .reset_index(drop=True)
    )
    idx_merged.to_parquet(idx_path, index=False)

    # 并发拉取近几周个股日线
    workers = 16 if full_mode else 12
    dfs: List[pd.DataFrame] = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {
            ex.submit(fetch_qq_daily, sym, recent_start, "2099-12-31"): sym
            for sym in union_syms
        }
        for fut in as_completed(futs):
            res = fut.result()
            if res is not None and len(res) > 0:
                dfs.append(res)

    if not dfs:
        return False

    recent_all = pd.concat(dfs, ignore_index=True)
    recent_all["name"] = recent_all["symbol"].map(name_map).fillna(recent_all["symbol"])

    if full_mode:
        # 1. 增量更新 450 只主板日线
        dp_old = pd.read_parquet(dp_path)
        dp_new = recent_all[recent_all["symbol"].isin(daily_set)]
        dp_merged = (
            pd.concat([dp_old, dp_new], ignore_index=True)
            .drop_duplicates(subset=["symbol", "date"], keep="last")
            .sort_values(["symbol", "date"])
            .reset_index(drop=True)
        )
        dp_merged.to_parquet(dp_path, index=False)

        # 2. 增量更新 160 只活跃股前复权收盘价参考
        ref_old = pd.read_parquet(ref_path)
        ref_new = recent_all[recent_all["symbol"].isin(m60_set)][
            ["symbol", "date", "close", "has_div"]
        ].rename(columns={"close": "qfq_close"})
        ref_merged = (
            pd.concat([ref_old, ref_new], ignore_index=True)
            .drop_duplicates(subset=["symbol", "date"], keep="last")
            .sort_values(["symbol", "date"])
            .reset_index(drop=True)
        )
        ref_merged.to_parquet(ref_path, index=False)

        # 3. 保存 60m 池近 35 日的日线成交量(手)缓存，保证创业板量比基准最新
        vol_new = recent_all[recent_all["symbol"].isin(m60_set)][
            ["symbol", "date", "close", "volume", "amount"]
        ].rename(columns={"volume": "vol_hands"})
        if vol_cache_path.exists():
            vol_old = pd.read_parquet(vol_cache_path)
            vol_merged = (
                pd.concat([vol_old, vol_new], ignore_index=True)
                .drop_duplicates(subset=["symbol", "date"], keep="last")
                .sort_values(["symbol", "date"])
                .reset_index(drop=True)
            )
        else:
            vol_merged = vol_new.sort_values(["symbol", "date"]).reset_index(drop=True)
        vol_merged.to_parquet(vol_cache_path, index=False)

        # 4. 顺手同步生成轻量级云端日线基底
        export_live_base_recent(tail_days=100)
    else:
        # 云端轻量模式：直接增量合并到 live_base_recent.parquet 并保持每只股最近 100 天
        base_old = pd.read_parquet(LIVE_BASE_PATH)
        base_new = recent_all[["symbol", "date", "close", "volume", "amount", "name"]].copy()
        # 仅非主板股（额外创业板）保持 amount=0.0 与全量导出口径一致
        is_extra = ~base_new["symbol"].isin(daily_set)
        base_new.loc[is_extra, "amount"] = 0.0
        base_merged = (
            pd.concat([base_old, base_new], ignore_index=True)
            .drop_duplicates(subset=["symbol", "date"], keep="last")
            .sort_values(["symbol", "date"])
            .groupby("symbol", sort=False)
            .tail(100)
            .reset_index(drop=True)
        )
        base_merged.to_parquet(LIVE_BASE_PATH, index=False)

    print(f"[增量同步] 补齐完成！最新日线日期已更新至 {latest_mkt_date}，耗时 {time.time() - t0:.1f}s")
    return True


class LiveMarketEngine:
    """启动时自动增量同步历史基底，收到请求后 3 秒内并发拉取实时报价并输出 5 套王牌策略信号。"""

    def __init__(self, auto_sync: bool = True, force_lite: bool = False) -> None:
        self.daily_hist: Dict[str, List[Tuple[str, float, float, float]]] = {}
        self.idx_hist: List[Tuple[str, float]] = []
        self.name_map: Dict[str, str] = {}
        self.daily_syms: List[str] = []
        self.m60_syms: List[str] = []
        self.all_syms: List[str] = []
        self.last_hist_date: str = ""
        self.force_lite: bool = force_lite
        self.mode: str = "lite"
        self._sync_lock = threading.Lock()
        if auto_sync:
            try:
                sync_recent_daily_cache()
            except Exception as e:
                print(f"[增量同步] 警告: {e}")
        self._load_base()

    def _load_base(self) -> None:
        self.daily_hist.clear()
        pool_df = fetch_stock_pool()
        self.daily_syms, self.m60_syms = select_universe(pool_df)
        self.name_map = dict(zip(pool_df["symbol"], pool_df["name"]))

        idx_d = pd.read_parquet(DATA_DIR / "sh000001_daily_4y.parquet").sort_values("date")
        self.idx_hist = [(str(r["date"]), float(r["close"])) for _, r in idx_d.tail(30).iterrows()]
        self.last_hist_date = self.idx_hist[-1][0] if self.idx_hist else ""

        dp_path = DATA_DIR / "daily_panel_4y.parquet"
        ref_path = DATA_DIR / "m60_qfq_ref_4y.parquet"
        m60_path = DATA_DIR / "m60_panel_4y.parquet"
        vol_cache_path = DATA_DIR / "m60_daily_vol_cache.parquet"

        has_full = dp_path.exists() and ref_path.exists() and m60_path.exists()
        if not self.force_lite and has_full:
            self.mode = "full"
            dp = pd.read_parquet(dp_path)
            ref = pd.read_parquet(ref_path)
            m60 = pd.read_parquet(m60_path)

            # 从 m60 算出历史日成交量(手)
            m60_day_vol = m60.groupby(["symbol", "date"], sort=False)["volume"].sum().reset_index()
            m60_day_vol["vol_hands"] = m60_day_vol["volume"] / 100.0
            ref2 = ref.merge(m60_day_vol[["symbol", "date", "vol_hands"]], on=["symbol", "date"], how="left")

            # 用最新增量同步的日线成交量(手)覆盖补齐最新日期
            if vol_cache_path.exists():
                vc = pd.read_parquet(vol_cache_path)
                vc_map = {(str(r["symbol"]), str(r["date"])): float(r["vol_hands"]) for _, r in vc.iterrows()}
                ref2["vol_hands"] = [
                    vc_map.get((str(r["symbol"]), str(r["date"])), r["vol_hands"])
                    for _, r in ref2.iterrows()
                ]
            ref2["vol_hands"] = ref2["vol_hands"].fillna(0.0)

            dp_tail = dp.sort_values(["symbol", "date"]).groupby("symbol", sort=False).tail(75)
            for sym, grp in dp_tail.groupby("symbol", sort=False):
                self.daily_hist[str(sym)] = [
                    (str(r["date"]), float(r["close"]), float(r["volume"]), float(r["amount"]))
                    for _, r in grp.iterrows()
                ]
                if str(sym) not in self.name_map and "name" in grp.columns:
                    self.name_map[str(sym)] = str(grp["name"].iloc[-1])

            ref_only = (
                ref2[~ref2["symbol"].isin(self.daily_hist.keys())]
                .sort_values(["symbol", "date"])
                .groupby("symbol", sort=False)
                .tail(75)
            )
            for sym, grp in ref_only.groupby("symbol", sort=False):
                self.daily_hist[str(sym)] = [
                    (str(r["date"]), float(r["qfq_close"]), float(r["vol_hands"]), 0.0)
                    for _, r in grp.iterrows()
                ]

            if not LIVE_BASE_PATH.exists():
                try:
                    export_live_base_recent(tail_days=100)
                except Exception as e:
                    print(f"[轻量基底导出] 警告: {e}")
        elif LIVE_BASE_PATH.exists():
            self.mode = "lite"
            base_df = pd.read_parquet(LIVE_BASE_PATH)
            base_tail = base_df.sort_values(["symbol", "date"]).groupby("symbol", sort=False).tail(75)
            for sym, grp in base_tail.groupby("symbol", sort=False):
                s_sym = str(sym)
                self.daily_hist[s_sym] = [
                    (str(r["date"]), float(r["close"]), float(r["volume"]), float(r["amount"]))
                    for _, r in grp.iterrows()
                ]
                if s_sym not in self.name_map and "name" in grp.columns:
                    self.name_map[s_sym] = str(grp["name"].iloc[-1])
        else:
            raise FileNotFoundError("既无完整4年数据缓存，也无 live_base_recent.parquet 轻量基底")

        self.all_syms = list(dict.fromkeys(["sh000001"] + self.daily_syms + self.m60_syms))

    @staticmethod
    def _fetch_qt_batch(syms: List[str]) -> Dict[str, Dict]:
        url = "https://qt.gtimg.cn/q=" + ",".join(syms)
        resp = requests.get(url, headers=QT_HEADERS, timeout=6)
        resp.encoding = "gbk"
        out: Dict[str, Dict] = {}
        for line in resp.text.strip().splitlines():
            if "=" not in line:
                continue
            left, right = line.split("=", 1)
            sym = left.strip().replace("v_", "")
            parts = right.strip().strip('";').split("~")
            if len(parts) < 39:
                continue
            try:
                price = float(parts[3] or 0)
                prev_close = float(parts[4] or 0)
                open_p = float(parts[5] or 0)
                vol_hands = float(parts[6] or 0)
                amt_wan = float(parts[37] or 0)
                high_p = float(parts[33] or price)
                low_p = float(parts[34] or price)
                ts_raw = str(parts[30] or "")
                out[sym] = {
                    "symbol": sym,
                    "name": parts[1],
                    "price": price,
                    "prev_close": prev_close,
                    "open": open_p,
                    "high": high_p,
                    "low": low_p,
                    "vol_hands": vol_hands,
                    "amt_wan": amt_wan,
                    "ts_raw": ts_raw,
                }
            except Exception:
                continue
        return out

    @staticmethod
    def _intraday_progress(ts_raw: str) -> Tuple[str, str, float]:
        """解析腾讯时间戳 YYYYMMDDHHMMSS 并计算当天盘中交易进度 (0.08 ~ 1.0)。"""
        if len(ts_raw) >= 14:
            q_date = f"{ts_raw[:4]}-{ts_raw[4:6]}-{ts_raw[6:8]}"
            hh, mm = int(ts_raw[8:10]), int(ts_raw[10:12])
            q_time = f"{q_date} {hh:02d}:{mm:02d}:{ts_raw[12:14]}"
            mins = hh * 60 + mm
            if mins < 9 * 60 + 30:
                prog = 1.0
            elif mins <= 11 * 60 + 30:
                prog = max(0.08, (mins - (9 * 60 + 30)) / 240.0)
            elif mins < 13 * 60:
                prog = 0.5
            elif mins <= 15 * 60:
                prog = max(0.5, (120 + (mins - 13 * 60)) / 240.0)
            else:
                prog = 1.0
            return q_date, q_time, prog
        return "", "", 1.0

    def _ensure_fresh_history_for_date(self, q_date: str) -> None:
        """若服务器长期运行跨了多个交易日，自动检查并同步昨日之前的历史基底。"""
        if not q_date or q_date <= self.last_hist_date:
            return
        with self._sync_lock:
            # 查一下腾讯指数前2天是否已有未同步的交易日
            try:
                recent_start = (datetime.now(CN_TZ) - timedelta(days=45)).strftime("%Y-%m-%d")
                idx_r = fetch_qq_daily("sh000001", start_date=recent_start, end_date="2099-12-31")
                if idx_r is not None and len(idx_r) > 0:
                    prev_mkt_dates = [str(d) for d in idx_r["date"].tolist() if str(d) < q_date]
                    if prev_mkt_dates and max(prev_mkt_dates) > self.last_hist_date:
                        if sync_recent_daily_cache():
                            self._load_base()
            except Exception:
                pass

    def compute_live_signals(self) -> Dict:
        t0 = time.time()
        batches = [self.all_syms[i : i + 75] for i in range(0, len(self.all_syms), 75)]
        quotes: Dict[str, Dict] = {}
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = [ex.submit(self._fetch_qt_batch, b) for b in batches]
            for fut in as_completed(futs):
                try:
                    quotes.update(fut.result())
                except Exception:
                    continue

        idx_q = quotes.get("sh000001")
        if not idx_q or idx_q["price"] <= 0:
            return {"error": "未能获取上证指数实时报价"}

        q_date, q_time, prog = self._intraday_progress(idx_q["ts_raw"])
        self._ensure_fresh_history_for_date(q_date)

        idx_price = idx_q["price"]
        idx_prev = idx_q["prev_close"]
        idx_ret = idx_price / idx_prev - 1.0 if idx_prev > 0 else 0.0

        idx_closes = [c for d, c in self.idx_hist if d < q_date] + [idx_price]
        idx_ma10 = float(np.mean(idx_closes[-10:])) if len(idx_closes) >= 10 else idx_price
        idx_ma20 = float(np.mean(idx_closes[-20:])) if len(idx_closes) >= 20 else idx_price
        above_ma10 = idx_price > idx_ma10
        above_ma20 = idx_price > idx_ma20

        p1_cands = []
        p2_cands = []
        for sym in self.daily_syms:
            q = quotes.get(sym)
            hist = self.daily_hist.get(sym)
            if not q or not hist or q["price"] <= 0 or q["prev_close"] <= 0 or q["vol_hands"] <= 0:
                continue
            price = q["price"]
            prev_c = q["prev_close"]
            ret1 = price / prev_c - 1.0
            if ret1 >= 0.096 or "ST" in q["name"].upper():
                continue

            sub_h = [row for row in hist if row[0] < q_date]
            if len(sub_h) < 60:
                continue
            closes = np.array([r[1] for r in sub_h[-60:]] + [price], dtype=float)
            est_vol = q["vol_hands"] / prog
            est_amt = q["amt_wan"] / prog
            vols = np.array([r[2] for r in sub_h[-20:]] + [est_vol], dtype=float)
            amts = np.array([r[3] for r in sub_h[-20:]] + [est_amt], dtype=float)

            ma5 = float(closes[-5:].mean())
            ma10 = float(closes[-10:].mean())
            ma20 = float(closes[-20:].mean())
            ma60 = float(closes[-60:].mean())
            ret20 = float(closes[-1] / closes[-21] - 1.0)
            ret60 = float(closes[-1] / closes[-61] - 1.0)
            rets20 = np.diff(closes[-21:]) / closes[-21:-1]
            std20 = float(np.std(rets20, ddof=1)) if len(rets20) > 2 else 0.02
            vol_ratio = float(vols[-5:].mean() / max(vols[-20:].mean(), 1.0))
            amt20 = float(amts[-20:].mean())

            nm = self.name_map.get(sym, q["name"])
            if price > ma5 > ma10 > ma20 > ma60 and 0.03 < ret20 < 0.32:
                sc1 = ret60 / (std20 + 0.01)
                p1_cands.append((sc1, sym, nm, price, ret1, ret60))

            if price > ma10 > ma20 > ma60 and vol_ratio > 1.15 and 0.05 < ret20 < 0.30 and amt20 > 2e5:
                sc2 = ret20 / (std20 + 0.01)
                p2_cands.append((sc2, sym, nm, price, ret1, vol_ratio))

        p1_cands.sort(reverse=True)
        p2_cands.sort(reverse=True)

        p1_picks = [
            {
                "symbol": sym,
                "name": nm,
                "price": round(px, 2),
                "ret_day": round(r1 * 100, 2),
                "metric": f"60日涨幅 {r60*100:.1f}% | 止损 {px*0.92:.2f}",
            }
            for _, sym, nm, px, r1, r60 in p1_cands[:4]
        ]
        p2_all = [
            {
                "symbol": sym,
                "name": nm,
                "price": round(px, 2),
                "ret_day": round(r1 * 100, 2),
                "metric": f"量比 {vr:.2f} | 止损 {px*0.94:.2f}",
            }
            for _, sym, nm, px, r1, vr in p2_cands[:12]
        ]
        p2_picks = p2_all[:3]

        m_rets = []
        m_pool = []
        for sym in self.m60_syms:
            q = quotes.get(sym)
            hist = self.daily_hist.get(sym)
            if not q or not hist or q["price"] <= 0 or q["prev_close"] <= 0 or q["vol_hands"] <= 0:
                continue
            price = q["price"]
            r_day = price / q["prev_close"] - 1.0
            m_rets.append(r_day)

            vwap = (q["amt_wan"] * 100.0) / q["vol_hands"] if q["amt_wan"] > 0 else q["open"]
            is_strong_intraday = (price >= vwap * 0.999) and (price >= q["open"])

            sub_h = [row for row in hist if row[0] < q_date]
            if len(sub_h) < 5:
                continue
            avg_v5 = float(np.mean([r[2] for r in sub_h[-5:]]))
            est_vol = q["vol_hands"] / prog
            vr = est_vol / max(avg_v5, 1.0)
            nm = self.name_map.get(sym, q["name"])
            if is_strong_intraday and vr > 1.0:
                sc = r_day * 0.6 + min(max(vr - 1.0, 0.0), 3.0) * 0.004
                m_pool.append((sc, sym, nm, price, r_day, vr))

        up_ratio = float(np.mean([r > 0 for r in m_rets])) if m_rets else 0.0
        m_pool.sort(reverse=True)

        def _build_tail_signal(ret_lo: float, ret_hi: float, max_n: int, tp_pct: float, sl_pct: Optional[float]) -> Dict:
            if idx_ret >= 0.003 and up_ratio >= 0.58:
                reg = f"强行情（建议买 {max_n} 只，满仓）"
                n_t = max_n
            elif idx_ret >= -0.002 and up_ratio >= 0.45:
                reg = f"温和行情（建议买 1 只，{round(100/max_n)}% 仓）"
                n_t = 1
            else:
                reg = "弱势行情（建议空仓，买 0 只）"
                n_t = 0

            matched = [it for it in m_pool if ret_lo <= it[4] <= ret_hi]
            cands_list = []
            for _, sym, nm, px, r_day, vr in matched[:12]:
                sl_str = f" / 止损 {px*(1+sl_pct):.2f}" if sl_pct else ""
                cands_list.append(
                    {
                        "symbol": sym,
                        "name": nm,
                        "price": round(px, 2),
                        "ret_day": round(r_day * 100, 2),
                        "metric": f"止盈 {px*(1+tp_pct):.2f}{sl_str} (量比{vr:.2f})",
                    }
                )
            return {
                "regime": f"{reg}（上证 {idx_ret*100:+.2f}%，上涨占比 {up_ratio*100:.1f}%）",
                "target_count": n_t,
                "picks": cands_list[: (n_t if n_t > 0 else 0)],
                "candidates": cands_list,
            }

        note = (
            f"当前为收盘/休市后最新报价（均线基底已同步至 {self.last_hist_date}）"
            if prog >= 0.999
            else f"盘中实时折算（日内进度 {prog*100:.0f}%，基底同步至 {self.last_hist_date}）"
        )

        return {
            "quote_date": q_date,
            "quote_time": q_time,
            "elapsed_sec": round(time.time() - t0, 2),
            "last_hist_date": self.last_hist_date,
            "idx_close": round(idx_price, 2),
            "idx_ret_pct": round(idx_ret * 100, 2),
            "idx_ma10": round(idx_ma10, 2),
            "idx_ma20": round(idx_ma20, 2),
            "up_ratio_pct": round(up_ratio * 100, 1),
            "session_note": note,
            "P1_sharpe_ma10_trail8": {
                "regime": f"允许开仓（上证 > MA10 {idx_ma10:.1f}）" if above_ma10 else f"逃顶空仓（上证跌破 MA10 {idx_ma10:.1f}）",
                "picks": p1_picks if above_ma10 else [],
            },
            "P2_volmom_ma20": {
                "regime": f"允许开仓（上证 > MA20 {idx_ma20:.1f}）" if above_ma20 else f"逃顶空仓（上证跌破 MA20 {idx_ma20:.1f}）",
                "picks": p2_picks if above_ma20 else [],
                "candidates": p2_all if above_ma20 else [],
            },
            "P3_tail14_p2_tp5": _build_tail_signal(0.010, 0.055, 2, 0.05, None),
            "P4_tail14_p3_tp5_sl45": _build_tail_signal(0.015, 0.065, 3, 0.05, -0.045),
            "P5_tail14_p3_tp4_sl45": _build_tail_signal(0.015, 0.065, 3, 0.04, -0.045),
        }


class ReportRequestHandler(SimpleHTTPRequestHandler):
    """处理静态 HTML/JS 文件请求、/api/live_signal 及 /api/sync_history 请求。"""

    engine: LiveMarketEngine = None  # type: ignore

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/live_signal":
            try:
                payload = self.engine.compute_live_signals()
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception as e:
                err_body = json.dumps({"error": str(e)}, ensure_ascii=False).encode("utf-8")
                self.send_response(500)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(err_body)))
                self.end_headers()
                self.wfile.write(err_body)
            return
        if parsed.path == "/api/paper_account":
            try:
                import paper_trader
                payload = paper_trader.get_live_paper_snapshot(self.engine)
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception as e:
                err_body = json.dumps({"error": str(e)}, ensure_ascii=False).encode("utf-8")
                self.send_response(500)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(err_body)))
                self.end_headers()
                self.wfile.write(err_body)
            return
        if parsed.path == "/api/sync_history":
            try:
                with self.engine._sync_lock:
                    updated = sync_recent_daily_cache(force=True)
                    self.engine._load_base()
                body = json.dumps({"updated": updated, "last_hist_date": self.engine.last_hist_date}, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception as e:
                err_body = json.dumps({"error": str(e)}, ensure_ascii=False).encode("utf-8")
                self.send_response(500)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(err_body)))
                self.end_headers()
                self.wfile.write(err_body)
            return
        super().do_GET()

    def log_message(self, format: str, *args) -> None:
        return


def _paper_scheduler_loop() -> None:
    """后台守护线程：每个工作日 14:00 / 14:52 / 15:05 自动执行模拟盘撮合与结算。"""
    import paper_trader
    while True:
        try:
            now = datetime.now(CN_TZ)
            if now.weekday() < 5:
                hm = now.strftime("%H:%M")
                if hm in ("14:00", "14:01"):
                    paper_trader.run_step("1400")
                elif hm in ("14:52", "14:53"):
                    paper_trader.run_step("1452")
                elif hm in ("15:05", "15:06"):
                    paper_trader.run_step("1505")
        except Exception as e:
            print(f"[PaperScheduler] 定时执行异常: {e}")
        time.sleep(20)


def main() -> None:
    parser = argparse.ArgumentParser(description="启动带3秒实时选股雷达的回测看板服务器")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    print("[LiveServer] 正在同步最新日线基底并预加载...")
    engine = LiveMarketEngine(auto_sync=True)
    ReportRequestHandler.engine = engine

    sched_thread = threading.Thread(target=_paper_scheduler_loop, daemon=True)
    sched_thread.start()

    handler = partial(ReportRequestHandler, directory=str(RESULTS_DIR))
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"[LiveServer] 服务已启动: http://{args.host}:{args.port}/backtest_report.html")
    print(f"[LiveServer] 10万模拟盘看板: http://{args.host}:{args.port}/paper_trading.html")
    print(f"[LiveServer] 实时选股接口: http://{args.host}:{args.port}/api/live_signal")
    server.serve_forever()


if __name__ == "__main__":
    main()
