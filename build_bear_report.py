"""生成暗黑科技感《剔除牛市·纯熊市与震荡市专题对比看板》网页并输出至 results/ 与 docs/。"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from data_fetcher import BASE_DIR, RESULTS_DIR

DOCS_DIR = BASE_DIR / "docs"

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="dark">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>QUANT // 剔除牛市 · 纯熊市与震荡市策略压力测试</title>
<link rel="icon" type="image/svg+xml" href="./favicon.svg" />
<script src="./echarts.min.js" onerror="var s=document.createElement('script');s.src='https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js';document.head.appendChild(s);"></script>
<style>
  :root, [data-theme="dark"] {
    --bg: #060B17;
    --bg-grid: rgba(56, 189, 248, 0.035);
    --glow-1: rgba(245, 158, 11, 0.14);
    --glow-2: rgba(16, 185, 129, 0.12);
    --card: rgba(13, 21, 38, 0.86);
    --card-2: rgba(19, 30, 52, 0.74);
    --border: rgba(148, 163, 184, 0.15);
    --border-hi: rgba(56, 189, 248, 0.36);
    --text: #F1F5F9;
    --text-2: #CBD5E1;
    --muted: #8494AB;
    --accent: #38BDF8;
    --up: #FF4D4F;
    --up-bg: rgba(255, 77, 79, 0.14);
    --down: #10B981;
    --down-bg: rgba(16, 185, 129, 0.14);
    --gold: #F59E0B;
    --gold-bg: rgba(245, 158, 11, 0.15);
    --pill-bg: rgba(15, 23, 42, 0.9);
    --row-hover: rgba(56, 189, 248, 0.06);
    --chart-split: rgba(148, 163, 184, 0.11);
    --chart-axis: #7E8FA8;
    --shadow: 0 8px 30px rgba(0, 0, 0, 0.38);
  }
  [data-theme="light"] {
    --bg: #F3F6FB;
    --bg-grid: rgba(37, 99, 235, 0.03);
    --glow-1: rgba(245, 158, 11, 0.08);
    --glow-2: rgba(16, 185, 129, 0.06);
    --card: rgba(255, 255, 255, 0.96);
    --card-2: #F8FAFC;
    --border: #E2E8F0;
    --border-hi: rgba(21, 112, 239, 0.35);
    --text: #0F172A;
    --text-2: #334155;
    --muted: #64748B;
    --accent: #1570EF;
    --up: #D92D20;
    --up-bg: rgba(217, 45, 32, 0.10);
    --down: #079455;
    --down-bg: rgba(7, 148, 85, 0.10);
    --gold: #D97706;
    --gold-bg: rgba(217, 119, 6, 0.10);
    --pill-bg: #F1F5F9;
    --row-hover: rgba(21, 112, 239, 0.04);
    --chart-split: #E2E8F0;
    --chart-axis: #64748B;
    --shadow: 0 4px 16px rgba(15, 23, 42, 0.06);
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: "Inter", -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
    background-color: var(--bg);
    background-image:
      radial-gradient(900px 360px at 10% -5%, var(--glow-1), transparent 70%),
      radial-gradient(760px 340px at 90% -8%, var(--glow-2), transparent 70%),
      linear-gradient(to right, var(--bg-grid) 1px, transparent 1px),
      linear-gradient(to bottom, var(--bg-grid) 1px, transparent 1px);
    background-size: auto, auto, 34px 34px, 34px 34px;
    color: var(--text);
    font-size: 13px;
    line-height: 1.5;
  }
  .num { font-variant-numeric: tabular-nums; font-feature-settings: "tnum"; }
  .up { color: var(--up) !important; }
  .dn { color: var(--down) !important; }
  .shell { max-width: 1460px; margin: 0 auto; padding: 14px 18px 34px; }

  .topbar {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px;
    background: var(--card); border: 1px solid var(--border); border-radius: 12px;
    padding: 10px 14px; margin-bottom: 12px; box-shadow: var(--shadow); backdrop-filter: blur(12px);
  }
  .brand { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .brand-title { font-size: 16px; font-weight: 800; display: flex; align-items: center; gap: 8px; }
  .brand-code {
    background: linear-gradient(135deg, #F59E0B, #10B981);
    -webkit-background-clip: text; background-clip: text; color: transparent;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }
  .badge {
    display: inline-flex; align-items: center; gap: 5px; padding: 3px 9px; border-radius: 999px;
    font-size: 11.5px; font-weight: 600; background: var(--gold-bg); color: var(--gold);
    border: 1px solid rgba(245, 158, 11, 0.35);
  }
  .controls { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
  .btn {
    display: inline-flex; align-items: center; gap: 5px; padding: 6px 11px; border-radius: 8px;
    font-size: 12px; font-weight: 600; border: 1px solid var(--border);
    background: var(--card-2); color: var(--text-2); text-decoration: none; cursor: pointer;
    transition: all 0.15s ease;
  }
  .btn:hover { border-color: var(--border-hi); color: var(--text); transform: translateY(-1px); }

  /* 考场切换带 */
  .exam-bar {
    display: flex; flex-wrap: wrap; gap: 7px; align-items: center;
    background: var(--card); border: 1px solid var(--border); border-radius: 12px;
    padding: 10px 14px; margin-bottom: 12px; box-shadow: var(--shadow);
  }
  .exam-btn {
    padding: 6px 12px; border-radius: 8px; font-size: 12px; font-weight: 600;
    border: 1px solid var(--border); background: var(--card-2); color: var(--muted);
    cursor: pointer; transition: all 0.15s ease;
  }
  .exam-btn:hover { color: var(--text); border-color: var(--border-hi); }
  .exam-btn.active { background: var(--accent); color: #04111F; border-color: var(--accent); font-weight: 700; }
  [data-theme="light"] .exam-btn.active { color: #FFF; }

  /* KPI */
  .kpi-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 12px; }
  .kpi {
    background: var(--card); border: 1px solid var(--border); border-radius: 12px;
    padding: 12px 14px; box-shadow: var(--shadow); position: relative; overflow: hidden;
  }
  .kpi::after {
    content: ""; position: absolute; left: 0; top: 0; right: 0; height: 2px;
    background: linear-gradient(90deg, var(--gold), transparent 80%); opacity: 0.7;
  }
  .kpi-lbl { font-size: 11.5px; color: var(--muted); font-weight: 600; }
  .kpi-val { font-size: 22px; font-weight: 800; margin: 4px 0 3px; }
  .kpi-sub { font-size: 11.5px; color: var(--muted); }

  .panel {
    background: var(--card); border: 1px solid var(--border); border-radius: 12px;
    padding: 14px 16px; box-shadow: var(--shadow); margin-bottom: 12px;
  }
  .panel-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 10px; flex-wrap: wrap; }
  .panel-title { font-size: 14.5px; font-weight: 700; }
  .panel-sub { font-size: 11.5px; color: var(--muted); }

  table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
  th, td { padding: 8px 10px; text-align: right; border-bottom: 1px solid var(--border); white-space: nowrap; }
  th { background: var(--card-2); color: var(--muted); font-size: 11.5px; }
  th:first-child, td:first-child { text-align: left; }
  tbody tr:hover { background: var(--row-hover); }
  .tag-new { background: var(--gold-bg); color: var(--gold); border: 1px solid rgba(245,158,11,0.35); padding: 1px 7px; border-radius: 999px; font-size: 11px; font-weight: 700; }
  .tag-old { background: var(--pill-bg); color: var(--accent); border: 1px solid var(--border); padding: 1px 7px; border-radius: 999px; font-size: 11px; font-weight: 600; }
  .tag-anti { background: rgba(239, 68, 68, 0.16); color: #F87171; border: 1px solid rgba(239, 68, 68, 0.35); padding: 1px 7px; border-radius: 999px; font-size: 11px; font-weight: 700; }
  .tag-bench { background: var(--pill-bg); color: var(--muted); border: 1px solid var(--border); padding: 1px 7px; border-radius: 999px; font-size: 11px; }

  .cards-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
  .s-card {
    background: var(--card-2); border: 1px solid var(--border); border-radius: 10px;
    padding: 13px 14px; border-left: 3px solid var(--gold);
  }
  .s-card.anti { border-left-color: #EF4444; }
  .s-card h3 { margin: 0 0 6px; font-size: 14px; display: flex; justify-content: space-between; align-items: center; gap: 6px; flex-wrap: wrap; }
  .s-card p { margin: 4px 0; font-size: 12.5px; color: var(--text-2); }
  .s-card .lbl { color: var(--muted); font-weight: 700; }

  @media (max-width: 1000px) {
    .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .cards-grid { grid-template-columns: 1fr; }
  }
  @media (max-width: 600px) {
    .kpi-grid { grid-template-columns: 1fr; }
  }
</style>
</head>
<body>
<div class="shell">
  <header class="topbar">
    <div class="brand">
      <div class="brand-title">
        <span class="brand-code">STRESS TEST //</span>
        <span>剔除牛市 · 纯熊市与震荡市专项体检</span>
      </div>
      <span class="badge">排除 24.924(至11.08) 与 25.06~26.06 两波完整牛市 · 严测 674 天纯非牛市</span>
    </div>
    <div class="controls">
      <button class="btn" id="btnTheme">☀️ 亮白模式</button>
      <a class="btn" href="./index.html">🤖 返回模拟盘终端</a>
      <a class="btn" href="./backtest_report.html">📊 4年回测总看板</a>
      <a class="btn" href="./verify_5min_report.html">🎯 5分钟复验</a>
    </div>
  </header>

  <section class="exam-bar">
    <span style="font-weight:700;color:var(--muted);font-size:12px;">选择压力考场：</span>
    <div id="examBtns" style="display:flex;flex-wrap:wrap;gap:6px;"></div>
  </section>

  <section class="kpi-grid" id="kpiRow"></section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <div class="panel-title" id="chartTitle">📈 纯非牛市净值走势对比</div>
        <div class="panel-sub" id="chartSub">点击下方排行榜复选框可自由叠加对比曲线；当前曲线已彻底剔除两波主升浪暴涨日子</div>
      </div>
    </div>
    <div id="cmpChart" style="width:100%;height:350px;"></div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div>
        <div class="panel-title" id="tblTitle">🏆 全策略压力测试成绩矩阵</div>
        <div class="panel-sub">所有交易已严格扣除真实佣金、印花税与滑点；勾选最左侧可控制上方曲线显示</div>
      </div>
    </div>
    <div style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th style="width:36px;">曲线</th>
            <th>策略名称</th>
            <th>类型</th>
            <th>当前考场收益</th>
            <th>当前考场回撤</th>
            <th>跑赢上证</th>
            <th>4段非牛市全胜数</th>
            <th>①23暴跌</th>
            <th>②24磨底</th>
            <th>③924后震荡</th>
            <th>④26真大跌</th>
            <th>全4年收益</th>
            <th>4年回撤</th>
          </tr>
        </thead>
        <tbody id="rankTbody"></tbody>
      </table>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head">
      <div class="panel-title">🛡️ 新研发抗熊/震荡策略实操手册（附纯个股抄底反例警钟）</div>
      <div class="panel-sub">全是普通人 A 股股票账户直接可买的场内 ETF 或组合，免印花税、不踩个股暴雷</div>
    </div>
    <div class="cards-grid" id="manualGrid"></div>
  </section>
</div>

<script>
const DATA = __BEAR_JSON_PLACEHOLDER__;
let curWin = "ex_bull";
let cmpChart = null;
const selectedIds = new Set(["BENCH", "B4_all_weather_combo", "B3_defensive_triangle", "P3_tail14_p2_tp5", "P1_sharpe_ma10_trail8", "D_anti_dip_stock"]);

const EXISTING_META = {
  P1_sharpe_ma10_trail8: { name: "原1. 夏普动量MA10逃顶", color: "#FB7185", group: "old", tag: "顺势+破线清仓" },
  P2_volmom_ma20: { name: "原2. 量价共振MA20波段", color: "#60A5FA", group: "old", tag: "稳健波段" },
  P3_tail14_p2_tp5: { name: "原3. 14点尾盘2只+5%", color: "#34D399", group: "old", tag: "尾盘脉冲" },
  P4_tail14_p3_tp5_sl45: { name: "原4. 14点3只+5%/-4.5%", color: "#A78BFA", group: "old", tag: "尾盘攻守" },
  P5_tail14_p3_tp4_sl45: { name: "原5. 14点极稳+4%/-4.5%", color: "#2DD4BF", group: "old", tag: "尾盘极稳" }
};

function getAllRows() {
  const rows = [{
    id: "BENCH", name: "上证指数基准", color: "#94A3B8", group: "bench", tag: "大盘参照", data: DATA.benchmark
  }];
  DATA.new_strategies.forEach(s => {
    rows.push({ id: s.id, name: s.name, short_name: s.short_name, color: s.color, group: s.group, tag: s.tag, manual: s.manual, data: s.data });
  });
  Object.keys(EXISTING_META).forEach(sid => {
    const m = EXISTING_META[sid];
    rows.push({ id: sid, name: m.name, color: m.color, group: m.group, tag: m.tag, data: DATA.existing[sid] });
  });
  return rows;
}

const fmtR = v => (v > 0 ? "+" : "") + v.toFixed(2) + "%";
const clsR = v => v > 0 ? "up" : (v < 0 ? "dn" : "");

function applyTheme(t) {
  document.documentElement.setAttribute("data-theme", t);
  localStorage.setItem("quant_bear_theme", t);
  document.getElementById("btnTheme").textContent = t === "dark" ? "☀️ 亮白模式" : "🌙 暗黑模式";
  renderChart();
}
document.getElementById("btnTheme").addEventListener("click", () => {
  const cur = document.documentElement.getAttribute("data-theme") || "dark";
  applyTheme(cur === "dark" ? "light" : "dark");
});

function buildSliceSeries(navs, winKey) {
  const dates = DATA.dates;
  const win = DATA.test_windows.find(w => w.key === winKey);
  if (winKey === "ex_bull") {
    const outD = [dates[0]];
    const outPct = [0];
    let cur = 1.0;
    for (let i = 1; i < dates.length; i++) {
      const d = dates[i];
      const inBull = DATA.bull_ranges.some(([a, b]) => d >= a && d <= b);
      if (!inBull) {
        cur *= navs[i] / navs[i - 1];
        outD.push(d);
        outPct.push(+((cur - 1) * 100).toFixed(2));
      }
    }
    return { dates: outD, pcts: outPct };
  }
  const sd = win.start, ed = win.end;
  const outD = [];
  const raw = [];
  for (let i = 0; i < dates.length; i++) {
    if (dates[i] >= sd && dates[i] <= ed) {
      outD.push(dates[i]);
      raw.push(navs[i]);
    }
  }
  const base = raw[0] || 1.0;
  return { dates: outD, pcts: raw.map(v => +((v / base - 1) * 100).toFixed(2)) };
}

function renderExamBtns() {
  document.getElementById("examBtns").innerHTML = DATA.test_windows.map(w =>
    `<button class="exam-btn ${w.key === curWin ? "active" : ""}" data-win="${w.key}">${w.label}</button>`
  ).join("");
  document.querySelectorAll("#examBtns .exam-btn").forEach(b => {
    b.addEventListener("click", () => {
      curWin = b.dataset.win;
      renderAll();
    });
  });
}

function renderKpis(rows) {
  const winObj = DATA.test_windows.find(w => w.key === curWin);
  const benchW = DATA.benchmark.windows[curWin];
  const nonBench = rows.filter(r => r.id !== "BENCH");
  const sorted = [...nonBench].sort((a, b) => b.data.windows[curWin].ret_pct - a.data.windows[curWin].ret_pct);
  const best = sorted[0];
  const safest = [...nonBench].sort((a, b) => b.data.windows[curWin].mdd_pct - a.data.windows[curWin].mdd_pct)[0];
  const b4 = rows.find(r => r.id === "B4_all_weather_combo");

  document.getElementById("kpiRow").innerHTML = `
    <div class="kpi">
      <div class="kpi-lbl">当前考场：${winObj.label}</div>
      <div class="kpi-val num ${clsR(benchW.ret_pct)}">上证 ${fmtR(benchW.ret_pct)}</div>
      <div class="kpi-sub num">同期大盘最大回撤 ${benchW.mdd_pct.toFixed(2)}%</div>
    </div>
    <div class="kpi">
      <div class="kpi-lbl">该考场收益率第一</div>
      <div class="kpi-val num up">${fmtR(best.data.windows[curWin].ret_pct)}</div>
      <div class="kpi-sub">${best.short_name || best.name}（回撤 ${best.data.windows[curWin].mdd_pct.toFixed(2)}%）</div>
    </div>
    <div class="kpi">
      <div class="kpi-lbl">全天候双引擎 (4关全胜王)</div>
      <div class="kpi-val num up">${fmtR(b4.data.windows[curWin].ret_pct)}</div>
      <div class="kpi-sub num">回撤 ${b4.data.windows[curWin].mdd_pct.toFixed(2)}% · 4段非牛市全正</div>
    </div>
    <div class="kpi">
      <div class="kpi-lbl">该考场最小回撤（最稳）</div>
      <div class="kpi-val num ${clsR(safest.data.windows[curWin].ret_pct)}">回撤 ${safest.data.windows[curWin].mdd_pct.toFixed(2)}%</div>
      <div class="kpi-sub">${safest.short_name || safest.name}（收益 ${fmtR(safest.data.windows[curWin].ret_pct)}）</div>
    </div>
  `;
}

function renderChart() {
  if (!window.echarts) return;
  if (!cmpChart) cmpChart = echarts.init(document.getElementById("cmpChart"));
  const rows = getAllRows().filter(r => selectedIds.has(r.id));
  const winObj = DATA.test_windows.find(w => w.key === curWin);
  document.getElementById("chartTitle").textContent = `📈 ${winObj.label} · 累计收益率对比曲线`;
  document.getElementById("chartSub").textContent = curWin === "ex_bull"
    ? "已完全剔除 2024.09.19~11.08 与 2025.06.23~26.06.30 两波完整牛市主升浪，仅用其余 674 天纯震荡与大跌日做复利拼接"
    : (curWin === "full_4y" ? "完整 955 天走势（阴影区为已剔除的两波完整牛市主升浪）" : `真实区间 ${winObj.start} ~ ${winObj.end} 逐日复利走势`);

  let axisDates = [];
  const bullLabels = ["牛市① 924主升", "牛市② 25~26主升"];
  const series = rows.map(r => {
    const sl = buildSliceSeries(r.data.navs, curWin);
    if (!axisDates.length) axisDates = sl.dates;
    const isBench = r.id === "BENCH";
    const s = {
      name: r.short_name || r.name,
      type: "line",
      showSymbol: false,
      lineStyle: { width: isBench ? 1.8 : 2.3, type: isBench ? "dashed" : "solid", color: r.color },
      itemStyle: { color: r.color },
      data: sl.pcts
    };
    if (curWin === "full_4y" && isBench) {
      s.markArea = {
        silent: true,
        itemStyle: { color: "rgba(245, 158, 11, 0.11)" },
        label: { show: true, position: "insideTop", distance: 6, color: "#F59E0B", fontSize: 11, fontWeight: 700 },
        data: DATA.bull_ranges.map(([a, b], idx) => [{ name: bullLabels[idx] || "大涨区间", xAxis: a }, { xAxis: b }])
      };
    }
    return s;
  });

  const axisCol = getComputedStyle(document.documentElement).getPropertyValue("--chart-axis").trim();
  const splitCol = getComputedStyle(document.documentElement).getPropertyValue("--chart-split").trim();
  const textCol = getComputedStyle(document.documentElement).getPropertyValue("--text").trim();
  const borderCol = getComputedStyle(document.documentElement).getPropertyValue("--border").trim();
  const bgTip = document.documentElement.getAttribute("data-theme") === "dark" ? "rgba(10,16,30,0.94)" : "rgba(255,255,255,0.96)";

  cmpChart.setOption({
    backgroundColor: "transparent",
    tooltip: { trigger: "axis", backgroundColor: bgTip, borderColor: borderCol, textStyle: { color: textCol, fontSize: 12 } },
    legend: { top: 2, textStyle: { color: axisCol, fontSize: 11.5 } },
    grid: { left: 54, right: 18, top: 52, bottom: 28 },
    xAxis: { type: "category", data: axisDates, boundaryGap: false, axisLabel: { color: axisCol, fontSize: 11 } },
    yAxis: { type: "value", axisLabel: { color: axisCol, formatter: "{value}%" }, splitLine: { lineStyle: { type: "dashed", color: splitCol } } },
    series
  }, true);
}

function renderTable(rows) {
  const winObj = DATA.test_windows.find(w => w.key === curWin);
  document.getElementById("tblTitle").textContent = `🏆 全策略压力测试矩阵（按「${winObj.label}」收益排序）`;
  const benchRet = DATA.benchmark.windows[curWin].ret_pct;
  const sorted = [...rows].sort((a, b) => {
    if (a.id === "BENCH") return -1;
    if (b.id === "BENCH") return 1;
    return b.data.windows[curWin].ret_pct - a.data.windows[curWin].ret_pct;
  });

  document.getElementById("rankTbody").innerHTML = sorted.map(r => {
    const w = r.data.windows;
    const curW = w[curWin];
    const ex = curW.ret_pct - benchRet;
    const tagCls = r.group === "new" ? "tag-new" : (r.group === "old" ? "tag-old" : (r.group === "anti" ? "tag-anti" : "tag-bench"));
    const tagTxt = r.group === "new" ? "抗熊新策略" : (r.group === "old" ? "原4年策略" : (r.group === "anti" ? "避坑反例" : "大盘基准"));
    return `<tr>
      <td><input type="checkbox" class="row-chk" data-id="${r.id}" ${selectedIds.has(r.id) ? "checked" : ""} /></td>
      <td><span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:${r.color};margin-right:6px;"></span><strong>${r.short_name || r.name}</strong></td>
      <td><span class="${tagCls}">${tagTxt}</span></td>
      <td class="num ${clsR(curW.ret_pct)}"><strong>${fmtR(curW.ret_pct)}</strong></td>
      <td class="num dn">${curW.mdd_pct.toFixed(2)}%</td>
      <td class="num ${clsR(ex)}">${r.id === "BENCH" ? "--" : fmtR(ex)}</td>
      <td class="num"><strong>${r.data.bear_pos_cnt} / 4</strong></td>
      <td class="num ${clsR(w.w1_bear23.ret_pct)}">${fmtR(w.w1_bear23.ret_pct)}</td>
      <td class="num ${clsR(w.w2_grind24.ret_pct)}">${fmtR(w.w2_grind24.ret_pct)}</td>
      <td class="num ${clsR(w.w3_range25.ret_pct)}">${fmtR(w.w3_range25.ret_pct)}</td>
      <td class="num ${clsR(w.w4_bear26.ret_pct)}">${fmtR(w.w4_bear26.ret_pct)}</td>
      <td class="num ${clsR(w.full_4y.ret_pct)}"><strong>${fmtR(w.full_4y.ret_pct)}</strong></td>
      <td class="num dn">${w.full_4y.mdd_pct.toFixed(2)}%</td>
    </tr>`;
  }).join("");

  document.querySelectorAll(".row-chk").forEach(ch => {
    ch.addEventListener("change", () => {
      if (ch.checked) selectedIds.add(ch.dataset.id);
      else selectedIds.delete(ch.dataset.id);
      renderChart();
    });
  });
}

function renderManuals() {
  document.getElementById("manualGrid").innerHTML = DATA.new_strategies.map(s => {
    const w = s.data.windows;
    const isAnti = s.group === "anti";
    return `<div class="s-card ${isAnti ? "anti" : ""}">
      <h3>
        <span>${s.name}</span>
        <span class="${isAnti ? "tag-anti" : "tag-new"}">${s.tag} · 纯非牛674天 ${fmtR(w.ex_bull.ret_pct)} / 回撤 ${w.ex_bull.mdd_pct.toFixed(2)}%</span>
      </h3>
      <p><span class="lbl">核心思路：</span>${s.manual.summary}</p>
      <p><span class="lbl">操作频率：</span>${s.manual.when}</p>
      <p><span class="lbl">买什么：</span>${s.manual.pick_rule}</p>
      <p><span class="lbl">怎么卖：</span>${s.manual.sell_rule}</p>
    </div>`;
  }).join("");
}

function renderAll() {
  const rows = getAllRows();
  renderExamBtns();
  renderKpis(rows);
  renderTable(rows);
  renderChart();
}

applyTheme(localStorage.getItem("quant_bear_theme") || "dark");
renderManuals();
renderAll();
window.addEventListener("resize", () => { if (cmpChart) cmpChart.resize(); });
</script>
</body>
</html>
"""


def build() -> None:
    src = RESULTS_DIR / "bear_range_summary.json"
    data = json.loads(src.read_text(encoding="utf-8"))
    json_str = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = HTML_TEMPLATE.replace("__BEAR_JSON_PLACEHOLDER__", json_str)

    out_res = RESULTS_DIR / "bear_market_report.html"
    out_doc = DOCS_DIR / "bear_market_report.html"
    out_res.write_text(html, encoding="utf-8")
    shutil.copyfile(out_res, out_doc)
    print(f"[完成] 熊市/震荡专题对比网页已生成: {out_doc} ({out_doc.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    build()
