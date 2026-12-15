"""10万元持久化真实模拟盘(Paper Trading)引擎：子仓A(策略2波段) + 子仓B(策略3尾盘)。"""

from __future__ import annotations

import argparse
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from data_fetcher import BASE_DIR, DATA_DIR, RESULTS_DIR
from data_fetcher_5m import fetch_sina_m5
from live_server import LiveMarketEngine

CN_TZ = timezone(timedelta(hours=8))
DOCS_DIR = BASE_DIR / "docs"
ACCOUNT_PATH = DATA_DIR / "paper_account.json"
_FILE_LOCK = threading.Lock()

SLIPPAGE = 0.001
COMM_RATE = 0.00025
MIN_COMM = 5.0
STAMP_TAX = 0.0005


def _load_account() -> Dict:
    if not ACCOUNT_PATH.exists():
        raise FileNotFoundError(f"未找到模拟盘账本 {ACCOUNT_PATH}，请先执行 --init 初始化")
    return json.loads(ACCOUNT_PATH.read_text(encoding="utf-8"))


def _save_account(acc: Dict) -> None:
    ACCOUNT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = ACCOUNT_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(acc, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, ACCOUNT_PATH)


def _atomic_write_json(path: Path, data: Dict) -> None:
    """原子写入 JSON 文件，避免读写并发损坏。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _buy_cost(price: float, shares: int) -> Tuple[float, float, float]:
    """返回 (总扣款, 含滑点成交价, 佣金)。"""
    exec_px = price * (1.0 + SLIPPAGE)
    gross = shares * exec_px
    comm = max(MIN_COMM, gross * COMM_RATE)
    return gross + comm, exec_px, comm


def _sell_proceeds(price: float, shares: int) -> Tuple[float, float, float]:
    """返回 (净到账, 含滑点成交价, 佣金+印花税)。"""
    exec_px = price * (1.0 - SLIPPAGE)
    gross = shares * exec_px
    comm = max(MIN_COMM, gross * COMM_RATE)
    tax = gross * STAMP_TAX
    return gross - comm - tax, exec_px, comm + tax


def _calc_affordable_shares(budget: float, price: float) -> int:
    """按100股整手向下取整计算可买股数（确保加上滑点和最低5元佣金不超支）。"""
    if price <= 0 or budget < price * 100:
        return 0
    raw_lots = int((budget - MIN_COMM) // (price * (1.0 + SLIPPAGE) * 100.0))
    while raw_lots > 0:
        sh = raw_lots * 100
        tot, _, _ = _buy_cost(price, sh)
        if tot <= budget:
            return sh
        raw_lots -= 1
    return 0


def _check_intraday_tp_m5(
    symbol: str,
    today_str: str,
    tp_price: float,
    cutoff_hhmmss: str,
    quote: Optional[Dict] = None,
) -> Optional[Tuple[float, str]]:
    """检查今日开盘到 cutoff_hhmmss 的5分钟K线是否触及止盈价；若海外接口受限则用腾讯日内高开低现价兜底。"""
    try:
        df_m5 = fetch_sina_m5(symbol, datalen=60)
        if df_m5 is not None and len(df_m5) > 0:
            sub = df_m5[(df_m5["date"] == today_str) & (df_m5["time"] <= cutoff_hhmmss)].sort_values("time")
            for _, row in sub.iterrows():
                o = float(row["open"])
                h = float(row["high"])
                t_str = str(row["time"])[:5]
                if o >= tp_price:
                    return o, t_str
                if h >= tp_price:
                    return tp_price, t_str
    except Exception:
        pass

    # 海外环境新浪5m接口受限/失败时的腾讯实时报价兜底（先判断开盘跳空高开，再判断盘中最高/现价触及）
    if quote:
        q_open = float(quote.get("open", 0) or 0)
        q_high = float(quote.get("high", 0) or 0)
        q_price = float(quote.get("price", 0) or 0)
        if q_open >= tp_price:
            return q_open, "09:30"
        if q_high >= tp_price or q_price >= tp_price:
            return tp_price, "盘中"
    return None


def _get_realtime_quotes(engine: LiveMarketEngine, syms: List[str]) -> Dict[str, Dict]:
    uniq = list(dict.fromkeys(["sh000001"] + syms))
    batches = [uniq[i : i + 75] for i in range(0, len(uniq), 75)]
    out: Dict[str, Dict] = {}
    for b in batches:
        out.update(engine._fetch_qt_batch(b))
    return out


def init_paper_account(force: bool = False) -> Dict:
    """初始化 100,000 元模拟盘账本（5万策略2波段 + 5万策略3尾盘）。"""
    engine: Optional[LiveMarketEngine] = None
    with _FILE_LOCK:
        if ACCOUNT_PATH.exists() and not force:
            return _load_account()

        engine = LiveMarketEngine(auto_sync=False)
        quotes = _get_realtime_quotes(engine, [])
        idx_q = quotes.get("sh000001")
        if idx_q and idx_q["price"] > 0:
            q_date, _, _ = engine._intraday_progress(idx_q["ts_raw"])
            idx_close = float(idx_q["price"])
        else:
            q_date = engine.last_hist_date or datetime.now(CN_TZ).strftime("%Y-%m-%d")
            idx_close = float(engine.idx_hist[-1][1]) if engine.idx_hist else 3627.56

        account = {
            "initial_capital": 100_000.0,
            "init_date": q_date,
            "base_idx_close": round(idx_close, 2),
            "sub_wave": {
                "id": "P2_volmom_ma20",
                "name": "子仓A · 策略2 (量价共振MA20波段)",
                "initial_cash": 50_000.0,
                "cash": 50_000.0,
                "max_slots": 3,
                "positions": [],
            },
            "sub_tail": {
                "id": "P3_tail14_p2_tp5",
                "name": "子仓B · 策略3 (14:00尾盘精选+5%止盈)",
                "initial_cash": 50_000.0,
                "cash": 50_000.0,
                "max_slots": 2,
                "positions": [],
            },
            "trades": [],
            "action_logs": [
                {
                    "date": q_date,
                    "time": "17:45",
                    "step": "INIT",
                    "idx_info": f"上证基准 {idx_close:.2f}",
                    "summary": "10万元真实模拟盘正式建账启动（子仓A波段5万 + 子仓B尾盘5万，全部现金待命，下一交易日起严格按实时行情撮合）。",
                    "actions": [],
                }
            ],
            "equity_history": [
                {
                    "date": q_date,
                    "total_equity": 100_000.0,
                    "wave_equity": 50_000.0,
                    "tail_equity": 50_000.0,
                    "idx_close": round(idx_close, 2),
                    "idx_nav": 1.0,
                    "total_nav": 1.0,
                    "day_pnl": 0.0,
                    "day_ret": 0.0,
                    "cum_pnl": 0.0,
                    "cum_ret": 0.0,
                    "pos_ratio": 0.0,
                }
            ],
            "last_steps": {"1400": q_date, "1452": q_date, "1505": q_date},
        }
        _save_account(account)

    export_static_site_data(engine=engine, include_signals=True)
    return account


def _get_live_ma20(engine: LiveMarketEngine, sym: str, live_price: float, q_date: str) -> float:
    hist = engine.daily_hist.get(sym, [])
    sub = [r[1] for r in hist if r[0] < q_date]
    arr = sub[-19:] + [live_price]
    return float(np.mean(arr)) if arr else live_price


def run_step(step: str) -> Dict:
    """执行指定交易时段步骤：'1400' | '1452' | '1505'。"""
    engine: Optional[LiveMarketEngine] = None
    sig: Optional[Dict] = None
    out_res: Dict = {}
    should_export = False

    with _FILE_LOCK:
        acc = _load_account()
        today_local = datetime.now(CN_TZ).strftime("%Y-%m-%d")
        if acc.get("last_steps", {}).get(step) == today_local:
            return {"skipped": True, "reason": f"今日 {today_local} 的 {step} 步骤已执行过（幂等跳过）", "account": acc}

        engine = LiveMarketEngine(auto_sync=(step == "1400"))
        sig = engine.compute_live_signals()
        if "error" in sig:
            return {"error": sig["error"]}

        q_date = sig["quote_date"]
        if q_date != today_local:
            # 休市日/周末不进行任何交易
            acc.setdefault("last_steps", {})[step] = today_local
            if step == "1505":
                acc["action_logs"].insert(
                    0,
                    {
                        "date": today_local,
                        "time": "15:05",
                        "step": "1505",
                        "idx_info": f"休市日（最新市场日 {q_date}）",
                        "summary": "今日为A股非交易日，模拟盘无买卖操作，账户净值保持不变。",
                        "actions": [],
                    },
                )
            _save_account(acc)
            out_res = {"holiday": True, "quote_date": q_date, "today": today_local, "account": acc}
            should_export = True
        else:
            held_syms = [p["symbol"] for p in acc["sub_wave"]["positions"]] + [
                p["symbol"] for p in acc["sub_tail"]["positions"]
            ]
            quotes = _get_realtime_quotes(engine, held_syms)
            idx_price = float(sig["idx_close"])
            idx_ma20 = float(sig["idx_ma20"])
            actions: List[str] = []

            # ----------------- 步骤 14:00：子仓B止盈检查 + 尾盘买入 -----------------
            if step == "1400":
                tail = acc["sub_tail"]
                # 1) 检查昨日持仓截至14:00是否已触及 +5% 止盈
                rem_tail = []
                for p in tail["positions"]:
                    if p["buy_date"] >= q_date:
                        rem_tail.append(p)
                        continue
                    tp_px = float(p["tp_price"])
                    q = quotes.get(p["symbol"])
                    hit = _check_intraday_tp_m5(p["symbol"], q_date, tp_px, "14:00:00", quote=q)
                    if hit is not None:
                        sell_px, hit_t = hit
                        net_proc, exec_px, fee = _sell_proceeds(sell_px, p["shares"])
                        tail["cash"] = round(tail["cash"] + net_proc, 2)
                        pnl = net_proc - p["cost_total"]
                        nret = pnl / p["cost_total"]
                        acc["trades"].append(
                            {
                                "sub": "sub_tail",
                                "sub_name": "子仓B·尾盘",
                                "symbol": p["symbol"],
                                "name": p["name"],
                                "buy_date": p["buy_date"],
                                "buy_time": p.get("buy_time", "14:00"),
                                "buy_price": round(p["exec_buy_price"], 2),
                                "shares": p["shares"],
                                "sell_date": q_date,
                                "sell_time": hit_t,
                                "sell_price": round(exec_px, 2),
                                "net_pnl": round(pnl, 2),
                                "net_return": round(nret, 4),
                                "fee": round(fee, 2),
                                "reason": "盘中+5.0%止盈",
                            }
                        )
                        actions.append(
                            f"【子仓B止盈】{hit_t} 卖出 {p['name']}({p['symbol']}) {p['shares']}股 @ {exec_px:.2f}，净赚 {pnl:+.2f}元 ({nret*100:+.2f}%)"
                        )
                    else:
                        rem_tail.append(p)
                tail["positions"] = rem_tail

                # 2) 按策略3今日14:00信号买入
                s3 = sig["P3_tail14_p2_tp5"]
                target_n = int(s3.get("target_count", 0))
                free_slots = tail["max_slots"] - len(tail["positions"])
                n_buy = min(target_n, free_slots)
                cands = s3.get("candidates", s3.get("picks", []))
                held_set = {p["symbol"] for p in tail["positions"]}

                if n_buy == 0:
                    actions.append(f"【子仓B观望】{s3['regime']}，今日不买入")
                else:
                    per_bud = tail["cash"] / max(free_slots, 1)
                    bought_cnt = 0
                    for cand in cands:
                        if bought_cnt >= n_buy:
                            break
                        sym = cand["symbol"]
                        if sym in held_set:
                            continue
                        px = float(cand["price"])
                        shares = _calc_affordable_shares(per_bud, px)
                        if shares < 100:
                            actions.append(f"【子仓B顺延】{cand['name']}({sym}) 现价{px:.2f} 1手需超预算，顺延下一只")
                            continue
                        cost_tot, exec_px, comm = _buy_cost(px, shares)
                        tail["cash"] = round(tail["cash"] - cost_tot, 2)
                        tp_ref = round(px * 1.05, 2)
                        tail["positions"].append(
                            {
                                "symbol": sym,
                                "name": cand["name"],
                                "buy_date": q_date,
                                "buy_time": "14:00",
                                "raw_buy_price": px,
                                "exec_buy_price": round(exec_px, 4),
                                "shares": shares,
                                "cost_total": round(cost_tot, 2),
                                "buy_fee": round(comm, 2),
                                "tp_price": tp_ref,
                                "sl_price": None,
                            }
                        )
                        held_set.add(sym)
                        bought_cnt += 1
                        actions.append(
                            f"【子仓B买入】14:00 买入 {cand['name']}({sym}) {shares}股 @ {exec_px:.2f}（耗资{cost_tot:.0f}元，预设次日止盈 {tp_ref:.2f}）"
                        )
                    if bought_cnt == 0:
                        actions.append(f"【子仓B空过】行情允许买{n_buy}只，但候选池无满足1手预算的达标标的")

                acc["action_logs"].insert(
                    0,
                    {
                        "date": q_date,
                        "time": "14:00",
                        "step": "1400",
                        "idx_info": f"上证 {idx_price:.2f} ({sig['idx_ret_pct']:+.2f}%) | 活跃股上涨 {sig['up_ratio_pct']}%",
                        "summary": "；".join(actions),
                        "actions": actions,
                    },
                )

            # ----------------- 步骤 14:52：子仓B收盘前清仓 + 子仓A(波段)逃顶/止损/开仓 -----------------
            elif step == "1452":
                # 1) 子仓B昨日剩余未止盈持仓收盘前无条件清仓
                tail = acc["sub_tail"]
                rem_tail = []
                for p in tail["positions"]:
                    if p["buy_date"] >= q_date:
                        rem_tail.append(p)
                        continue
                    tp_px = float(p["tp_price"])
                    q = quotes.get(p["symbol"])
                    hit = _check_intraday_tp_m5(p["symbol"], q_date, tp_px, "14:55:00", quote=q)
                    cur_px = float(q["price"]) if q and q["price"] > 0 else float(p["raw_buy_price"])
                    if hit is not None:
                        sell_px, hit_t = hit
                        reason = "盘中+5.0%止盈"
                    else:
                        sell_px, hit_t = cur_px, "14:52"
                        reason = "次日尾盘强走"

                    net_proc, exec_px, fee = _sell_proceeds(sell_px, p["shares"])
                    tail["cash"] = round(tail["cash"] + net_proc, 2)
                    pnl = net_proc - p["cost_total"]
                    nret = pnl / p["cost_total"]
                    acc["trades"].append(
                        {
                            "sub": "sub_tail",
                            "sub_name": "子仓B·尾盘",
                            "symbol": p["symbol"],
                            "name": p["name"],
                            "buy_date": p["buy_date"],
                            "buy_time": p.get("buy_time", "14:00"),
                            "buy_price": round(p["exec_buy_price"], 2),
                            "shares": p["shares"],
                            "sell_date": q_date,
                            "sell_time": hit_t,
                            "sell_price": round(exec_px, 2),
                            "net_pnl": round(pnl, 2),
                            "net_return": round(nret, 4),
                            "fee": round(fee, 2),
                            "reason": reason,
                        }
                    )
                    actions.append(
                        f"【子仓B平仓】{hit_t} 卖出 {p['name']}({p['symbol']}) {p['shares']}股 @ {exec_px:.2f}，净盈亏 {pnl:+.2f}元 ({nret*100:+.2f}%) [{reason}]"
                    )
                tail["positions"] = rem_tail

                # 2) 子仓A（策略2波段）旧持仓检查（T+1，跌破MA20 / -6%止损 / 大盘破MA20逃顶）
                wave = acc["sub_wave"]
                idx_above_ma20 = idx_price > idx_ma20
                rem_wave = []
                for p in wave["positions"]:
                    if p["buy_date"] >= q_date:
                        rem_wave.append(p)
                        continue
                    q = quotes.get(p["symbol"])
                    if not q or q["price"] <= 0:
                        rem_wave.append(p)
                        continue
                    cur_px = float(q["price"])
                    # 一字跌停卖不出则顺延
                    if q["prev_close"] > 0 and (cur_px / q["prev_close"] - 1.0 <= -0.098) and (q["high"] <= q["low"] * 1.001):
                        rem_wave.append(p)
                        actions.append(f"【子仓A顺延】{p['name']}({p['symbol']}) 疑似跌停卖不出，顺延")
                        continue

                    ma20_sym = _get_live_ma20(engine, p["symbol"], cur_px, q_date)
                    cur_ret = cur_px / p["raw_buy_price"] - 1.0
                    reason = ""
                    if cur_ret <= -0.06:
                        reason = "触发硬止损(-6%)"
                    elif cur_px < ma20_sym:
                        reason = "跌破个股MA20"
                    elif not idx_above_ma20:
                        reason = "大盘跌破MA20逃顶"

                    if reason:
                        net_proc, exec_px, fee = _sell_proceeds(cur_px, p["shares"])
                        wave["cash"] = round(wave["cash"] + net_proc, 2)
                        pnl = net_proc - p["cost_total"]
                        nret = pnl / p["cost_total"]
                        acc["trades"].append(
                            {
                                "sub": "sub_wave",
                                "sub_name": "子仓A·波段",
                                "symbol": p["symbol"],
                                "name": p["name"],
                                "buy_date": p["buy_date"],
                                "buy_time": p.get("buy_time", "14:52"),
                                "buy_price": round(p["exec_buy_price"], 2),
                                "shares": p["shares"],
                                "sell_date": q_date,
                                "sell_time": "14:52",
                                "sell_price": round(exec_px, 2),
                                "net_pnl": round(pnl, 2),
                                "net_return": round(nret, 4),
                                "fee": round(fee, 2),
                                "reason": reason,
                            }
                        )
                        actions.append(
                            f"【子仓A卖出】14:52 卖出 {p['name']}({p['symbol']}) {p['shares']}股 @ {exec_px:.2f}，净盈亏 {pnl:+.2f}元 ({nret*100:+.2f}%) [{reason}]"
                        )
                    else:
                        rem_wave.append(p)
                wave["positions"] = rem_wave

                # 3) 若大盘 > MA20 且有空槽，按策略2候选顺延整手买入
                free_wave = wave["max_slots"] - len(wave["positions"])
                s2 = sig["P2_volmom_ma20"]
                if not idx_above_ma20:
                    actions.append(f"【子仓A逃顶空仓】上证 {idx_price:.2f} < MA20 {idx_ma20:.2f}，今日不开新仓")
                elif free_wave > 0 and wave["cash"] > 2000:
                    cands2 = s2.get("candidates", s2.get("picks", []))
                    held_w = {p["symbol"] for p in wave["positions"]}
                    per_bud = wave["cash"] / max(free_wave, 1)
                    bought_w = 0
                    for cand in cands2:
                        if bought_w >= free_wave:
                            break
                        sym = cand["symbol"]
                        if sym in held_w:
                            continue
                        px = float(cand["price"])
                        shares = _calc_affordable_shares(per_bud, px)
                        if shares < 100:
                            actions.append(f"【子仓A顺延】{cand['name']}({sym}) 现价{px:.2f} 超出单槽预算，顺延下一只")
                            continue
                        cost_tot, exec_px, comm = _buy_cost(px, shares)
                        wave["cash"] = round(wave["cash"] - cost_tot, 2)
                        sl_ref = round(px * 0.94, 2)
                        wave["positions"].append(
                            {
                                "symbol": sym,
                                "name": cand["name"],
                                "buy_date": q_date,
                                "buy_time": "14:52",
                                "raw_buy_price": px,
                                "exec_buy_price": round(exec_px, 4),
                                "shares": shares,
                                "cost_total": round(cost_tot, 2),
                                "buy_fee": round(comm, 2),
                                "tp_price": None,
                                "sl_price": sl_ref,
                            }
                        )
                        held_w.add(sym)
                        bought_w += 1
                        actions.append(
                            f"【子仓A买入】14:52 买入 {cand['name']}({sym}) {shares}股 @ {exec_px:.2f}（耗资{cost_tot:.0f}元，硬止损 {sl_ref:.2f} / 追踪MA20）"
                        )
                    if bought_w == 0:
                        actions.append("【子仓A观望】大盘 > MA20 但今日无满足量价共振+预算条件的新股")

                acc["action_logs"].insert(
                    0,
                    {
                        "date": q_date,
                        "time": "14:52",
                        "step": "1452",
                        "idx_info": f"上证 {idx_price:.2f} | MA20 {idx_ma20:.2f}",
                        "summary": "；".join(actions) if actions else "无操作",
                        "actions": actions,
                    },
                )

            # ----------------- 步骤 15:05：收盘结算与当日净值记账 -----------------
            elif step == "1505":
                wave_val = 0.0
                for p in acc["sub_wave"]["positions"]:
                    q = quotes.get(p["symbol"])
                    px = float(q["price"]) if q and q["price"] > 0 else float(p["raw_buy_price"])
                    wave_val += p["shares"] * px

                tail_val = 0.0
                for p in acc["sub_tail"]["positions"]:
                    q = quotes.get(p["symbol"])
                    px = float(q["price"]) if q and q["price"] > 0 else float(p["raw_buy_price"])
                    tail_val += p["shares"] * px

                wave_eq = round(acc["sub_wave"]["cash"] + wave_val, 2)
                tail_eq = round(acc["sub_tail"]["cash"] + tail_val, 2)
                tot_eq = round(wave_eq + tail_eq, 2)

                hist = acc["equity_history"]
                prev_eq = float(hist[-1]["total_equity"]) if hist and hist[-1]["date"] != q_date else (
                    float(hist[-2]["total_equity"]) if len(hist) >= 2 else acc["initial_capital"]
                )
                day_pnl = round(tot_eq - prev_eq, 2)
                day_ret = round(day_pnl / prev_eq, 4) if prev_eq > 0 else 0.0
                cum_pnl = round(tot_eq - acc["initial_capital"], 2)
                cum_ret = round(cum_pnl / acc["initial_capital"], 4)
                pos_ratio = round((wave_val + tail_val) / tot_eq, 4) if tot_eq > 0 else 0.0
                idx_nav = round(idx_price / acc["base_idx_close"], 5) if acc["base_idx_close"] > 0 else 1.0

                rec = {
                    "date": q_date,
                    "total_equity": tot_eq,
                    "wave_equity": wave_eq,
                    "tail_equity": tail_eq,
                    "idx_close": round(idx_price, 2),
                    "idx_nav": idx_nav,
                    "total_nav": round(tot_eq / acc["initial_capital"], 5),
                    "day_pnl": day_pnl,
                    "day_ret": day_ret,
                    "cum_pnl": cum_pnl,
                    "cum_ret": cum_ret,
                    "pos_ratio": pos_ratio,
                }
                if hist and hist[-1]["date"] == q_date:
                    hist[-1] = rec
                else:
                    hist.append(rec)

                actions.append(
                    f"收盘总资产 {tot_eq:,.2f}元 | 今日 {day_pnl:+,.2f}元 ({day_ret*100:+.2f}%) | 累计 {cum_pnl:+,.2f}元 ({cum_ret*100:+.2f}%) | 仓位 {pos_ratio*100:.1f}%"
                )
                acc["action_logs"].insert(
                    0,
                    {
                        "date": q_date,
                        "time": "15:05",
                        "step": "1505",
                        "idx_info": f"上证收盘 {idx_price:.2f} ({sig['idx_ret_pct']:+.2f}%)",
                        "summary": actions[0],
                        "actions": actions,
                    },
                )

            # 控制日志保留最近 200 条避免膨胀
            acc["action_logs"] = acc["action_logs"][:200]
            acc.setdefault("last_steps", {})[step] = today_local
            _save_account(acc)
            out_res = {"skipped": False, "quote_date": q_date, "actions": actions, "account": acc}
            should_export = True

    if should_export:
        export_static_site_data(engine=engine, sig=sig, include_signals=True)
    return out_res


def get_live_paper_snapshot(engine: Optional[LiveMarketEngine] = None) -> Dict:
    """读取账本并叠加当下实时报价，供网页每秒动态展示真实浮盈与总资产。"""
    if not ACCOUNT_PATH.exists():
        acc = init_paper_account()
    else:
        acc = _load_account()

    if engine is None:
        engine = LiveMarketEngine(auto_sync=False)

    held_syms = [p["symbol"] for p in acc["sub_wave"]["positions"]] + [
        p["symbol"] for p in acc["sub_tail"]["positions"]
    ]
    quotes = _get_realtime_quotes(engine, held_syms)
    idx_q = quotes.get("sh000001")
    idx_px = float(idx_q["price"]) if idx_q and idx_q["price"] > 0 else float(acc["base_idx_close"])
    idx_prev = float(idx_q["prev_close"]) if idx_q and idx_q["prev_close"] > 0 else idx_px
    _, q_time, _ = engine._intraday_progress(idx_q["ts_raw"]) if idx_q else ("", "", 1.0)
    idx_ret = (idx_px / idx_prev - 1.0) if idx_prev > 0 else 0.0

    def _enrich_positions(sub_key: str, label: str) -> Tuple[List[Dict], float]:
        rows = []
        mv_sum = 0.0
        for p in acc[sub_key]["positions"]:
            q = quotes.get(p["symbol"])
            cur_px = float(q["price"]) if q and q["price"] > 0 else float(p["raw_buy_price"])
            mv = cur_px * p["shares"]
            mv_sum += mv
            est_net, _, _ = _sell_proceeds(cur_px, p["shares"])
            fl_pnl = est_net - p["cost_total"]
            fl_ret = fl_pnl / p["cost_total"] if p["cost_total"] > 0 else 0.0
            rows.append(
                {
                    "sub": sub_key,
                    "sub_name": label,
                    "symbol": p["symbol"],
                    "name": p["name"],
                    "buy_date": p["buy_date"],
                    "buy_time": p.get("buy_time", ""),
                    "shares": p["shares"],
                    "buy_price": round(p["exec_buy_price"], 2),
                    "cost_total": round(p["cost_total"], 2),
                    "cur_price": round(cur_px, 2),
                    "market_value": round(mv, 2),
                    "float_pnl": round(fl_pnl, 2),
                    "float_ret": round(fl_ret, 4),
                    "tp_price": p.get("tp_price"),
                    "sl_price": p.get("sl_price"),
                }
            )
        return rows, mv_sum

    w_pos, w_mv = _enrich_positions("sub_wave", "子仓A·波段")
    t_pos, t_mv = _enrich_positions("sub_tail", "子仓B·尾盘")
    w_eq = round(acc["sub_wave"]["cash"] + w_mv, 2)
    t_eq = round(acc["sub_tail"]["cash"] + t_mv, 2)
    tot_eq = round(w_eq + t_eq, 2)

    hist = acc["equity_history"]
    q_date = q_time[:10] if q_time else acc["init_date"]
    prev_eq = acc["initial_capital"]
    for h in reversed(hist):
        if h["date"] < q_date:
            prev_eq = float(h["total_equity"])
            break

    day_pnl = round(tot_eq - prev_eq, 2)
    day_ret = round(day_pnl / prev_eq, 4) if prev_eq > 0 else 0.0
    cum_pnl = round(tot_eq - acc["initial_capital"], 2)
    cum_ret = round(cum_pnl / acc["initial_capital"], 4)
    pos_ratio = round((w_mv + t_mv) / tot_eq, 4) if tot_eq > 0 else 0.0

    return {
        "quote_time": q_time or acc["init_date"],
        "base_idx_close": acc["base_idx_close"],
        "idx_close": round(idx_px, 2),
        "idx_ret_pct": round(idx_ret * 100, 2),
        "idx_nav_now": round(idx_px / acc["base_idx_close"], 5) if acc["base_idx_close"] > 0 else 1.0,
        "initial_capital": acc["initial_capital"],
        "init_date": acc["init_date"],
        "total_equity": tot_eq,
        "total_cash": round(acc["sub_wave"]["cash"] + acc["sub_tail"]["cash"], 2),
        "total_mv": round(w_mv + t_mv, 2),
        "pos_ratio": pos_ratio,
        "day_pnl": day_pnl,
        "day_ret": day_ret,
        "cum_pnl": cum_pnl,
        "cum_ret": cum_ret,
        "sub_wave": {
            "name": acc["sub_wave"]["name"],
            "initial_cash": acc["sub_wave"]["initial_cash"],
            "cash": acc["sub_wave"]["cash"],
            "equity": w_eq,
            "ret": round(w_eq / acc["sub_wave"]["initial_cash"] - 1.0, 4),
            "pos_count": len(w_pos),
        },
        "sub_tail": {
            "name": acc["sub_tail"]["name"],
            "initial_cash": acc["sub_tail"]["initial_cash"],
            "cash": acc["sub_tail"]["cash"],
            "equity": t_eq,
            "ret": round(t_eq / acc["sub_tail"]["initial_cash"] - 1.0, 4),
            "pos_count": len(t_pos),
        },
        "positions": w_pos + t_pos,
        "trades": list(reversed(acc["trades"])),
        "action_logs": acc["action_logs"],
        "equity_history": hist,
    }


def format_daily_report(snap: Dict) -> str:
    """格式化输出清晰易读的中文每日模拟盘操盘汇报。"""
    lines = [
        "================================================================",
        f"🤖 【10万元真实模拟盘每日战报 | {snap['quote_time']}】",
        f"上证指数：{snap['idx_close']} ({snap['idx_ret_pct']:+.2f}%) | 建账起点：{snap['init_date']}",
        "----------------------------------------------------------------",
        f"💰 总资产：{snap['total_equity']:,.2f} 元 | 累计净盈亏：{snap['cum_pnl']:+,.2f} 元 ({snap['cum_ret']*100:+.2f}%)",
        f"📅 今日盈亏：{snap['day_pnl']:+,.2f} 元 ({snap['day_ret']*100:+.2f}%) | 当前仓位：{snap['pos_ratio']*100:.1f}%",
        f"  ├─ 子仓A(策略2波段·5万): {snap['sub_wave']['equity']:,.2f} 元 ({snap['sub_wave']['ret']*100:+.2f}%)，持股 {snap['sub_wave']['pos_count']} 只",
        f"  └─ 子仓B(策略3尾盘·5万): {snap['sub_tail']['equity']:,.2f} 元 ({snap['sub_tail']['ret']*100:+.2f}%)，持股 {snap['sub_tail']['pos_count']} 只",
        "----------------------------------------------------------------",
        "📦 当前持仓清单：",
    ]
    if not snap["positions"]:
        lines.append("  （当前全部空仓持有现金）")
    else:
        for p in snap["positions"]:
            lines.append(
                f"  - [{p['sub_name']}] {p['name']}({p['symbol']}) {p['shares']}股 | 成本 {p['buy_price']} -> 现价 {p['cur_price']} | 浮盈 {p['float_pnl']:+.2f}元 ({p['float_ret']*100:+.2f}%)"
            )
    lines.append("----------------------------------------------------------------")
    lines.append("📝 最新操盘记录：")
    for lg in snap["action_logs"][:5]:
        lines.append(f"  [{lg['date']} {lg['time']}] {lg['summary']}")
    lines.append("================================================================")
    return "\n".join(lines)


def export_static_site_data(
    engine: Optional[LiveMarketEngine] = None,
    sig: Optional[Dict] = None,
    include_signals: bool = True,
) -> Dict:
    """导出公网静态托管所需 JSON 快照（docs/paper_data.json 与 docs/live_signal.json）。"""
    if engine is None:
        engine = LiveMarketEngine(auto_sync=False)

    snap = get_live_paper_snapshot(engine=engine)
    snap["exported_at"] = datetime.now(CN_TZ).strftime("%Y-%m-%d %H:%M:%S")
    snap["hosting_mode"] = "static"
    _atomic_write_json(DOCS_DIR / "paper_data.json", snap)
    _atomic_write_json(RESULTS_DIR / "paper_data.json", snap)

    sig_out = None
    if sig is None and include_signals:
        sig = engine.compute_live_signals()

    if sig and "error" not in sig:
        sids = [
            "P1_sharpe_ma10_trail8",
            "P2_volmom_ma20",
            "P3_tail14_p2_tp5",
            "P4_tail14_p3_tp5_sl45",
            "P5_tail14_p3_tp4_sl45",
        ]
        sig_out = {
            "quote_date": sig.get("quote_date", ""),
            "quote_time": sig.get("quote_time", ""),
            "idx_close": sig.get("idx_close", 0),
            "idx_ret_pct": sig.get("idx_ret_pct", 0),
            "idx_ma10": sig.get("idx_ma10", 0),
            "idx_ma20": sig.get("idx_ma20", 0),
            "up_ratio_pct": sig.get("up_ratio_pct", 0),
            "elapsed_sec": sig.get("elapsed_sec", 0),
            "session_note": sig.get("session_note", ""),
            "exported_at": snap["exported_at"],
        }
        for sid in sids:
            if sid in sig:
                sig_out[sid] = {
                    "regime": sig[sid].get("regime", ""),
                    "picks": sig[sid].get("picks", []),
                }
        _atomic_write_json(DOCS_DIR / "live_signal.json", sig_out)
        _atomic_write_json(RESULTS_DIR / "live_signal.json", sig_out)

    return {"paper_data": snap, "live_signal": sig_out}


def _wait_until_cn(hhmm: str) -> None:
    """若当前北京时间早于目标时刻 HH:MM:05（最多提前15分钟），等待至精准触发时刻再执行。"""
    try:
        parts = hhmm.strip().split(":")
        target_h, target_m = int(parts[0]), int(parts[1])
    except Exception:
        return
    now_cn = datetime.now(CN_TZ)
    target_dt = now_cn.replace(hour=target_h, minute=target_m, second=5, microsecond=0)
    delta = (target_dt - now_cn).total_seconds()
    if 0 < delta <= 900:
        print(f"[卡点等待] 当前北京时间 {now_cn.strftime('%H:%M:%S')}，等待 {delta:.1f} 秒至 {target_dt.strftime('%H:%M:%S')} 执行...")
        time.sleep(delta)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="10万元真实模拟盘交易与汇报脚本")
    parser.add_argument("--init", action="store_true", help="初始化10万元模拟盘账户")
    parser.add_argument("--force", action="store_true", help="强制重新初始化")
    parser.add_argument("--step", choices=["1400", "1452", "1505"], help="执行当日模拟盘交易/结算步骤")
    parser.add_argument("--export-static", action="store_true", help="仅拉最新行情并导出静态网站 JSON，不改动账本")
    parser.add_argument("--wait-until", type=str, default="", help="北京时间 HH:MM，若提前启动(<=15分钟)则等到指定时刻后执行")
    parser.add_argument("--status", action="store_true", help="打印当前模拟盘实时状态与日报")
    args = parser.parse_args()

    if args.wait_until:
        _wait_until_cn(args.wait_until)

    if args.init:
        init_paper_account(force=args.force)
        print(format_daily_report(get_live_paper_snapshot()))
    elif args.export_static:
        eng = LiveMarketEngine(auto_sync=True)
        res = export_static_site_data(engine=eng, include_signals=True)
        print(f"[静态导出完成] 行情时间: {res['paper_data']['quote_time']} | 总资产: {res['paper_data']['total_equity']:,.2f} 元")
    elif args.step:
        res = run_step(args.step)
        if res.get("error"):
            print("执行异常:", res["error"])
        else:
            if res.get("skipped"):
                print("[提示]", res["reason"])
            elif res.get("holiday"):
                print(f"[提示] 今日({res['today']})非交易日，市场最新日为 {res['quote_date']}")
            print(format_daily_report(get_live_paper_snapshot()))
    else:
        print(format_daily_report(get_live_paper_snapshot()))
