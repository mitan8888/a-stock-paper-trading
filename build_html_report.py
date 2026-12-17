"""生成支持时间筛选营收、整体走势查看、策略手册与交易明细的交互式 HTML 总成看板。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import requests

from data_fetcher import RESULTS_DIR
from data_fetcher_4y import load_or_fetch_4y_data
from strategies_all import run_all_strategies

ECHARTS_URLS = [
    "https://cdn.staticfile.org/echarts/5.5.0/echarts.min.js",
    "https://lib.baomitu.com/echarts/5.5.0/echarts.min.js",
    "https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js",
    "https://cdnjs.cloudflare.com/ajax/libs/echarts/5.5.0/echarts.min.js",
]


def ensure_echarts_local() -> bool:
    """确保 results/echarts.min.js 存在以便离线秒开。"""
    target = RESULTS_DIR / "echarts.min.js"
    if target.exists() and target.stat().st_size > 500_000:
        return True
    for u in ECHARTS_URLS:
        try:
            r = requests.get(u, timeout=12)
            if r.status_code == 200 and len(r.content) > 500_000:
                target.write_bytes(r.content)
                return True
        except Exception:
            continue
    return False


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>A股真实策略回测总成看板 — 策略推荐与时间段营收分析</title>
<link rel="icon" type="image/svg+xml" href="./favicon.svg" />
<script src="./echarts.min.js" onerror="var s=document.createElement('script');s.src='https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js';document.head.appendChild(s);"></script>
<style>
  :root {
    --bg: #F4F6FA;
    --card: #FFFFFF;
    --border: #E4E7EC;
    --text: #101828;
    --muted: #667085;
    --primary: #1570EF;
    --primary-bg: #EFF8FF;
    --up: #D92D20;     /* A股红涨 */
    --up-bg: #FEF3F2;
    --down: #079455;   /* A股绿跌 */
    --down-bg: #ECFDF3;
    --warn: #DC6803;
    --warn-bg: #FFFAEB;
    --radius: 12px;
    --shadow: 0 1px 3px rgba(16, 24, 40, 0.06), 0 1px 2px rgba(16, 24, 40, 0.04);
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Microsoft YaHei", "PingFang SC", "Segoe UI", sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.55;
  }
  .container {
    max-width: 1380px;
    margin: 0 auto;
    padding: 20px 20px 48px;
  }
  .header {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: flex-end;
    gap: 12px;
    margin-bottom: 18px;
  }
  .header h1 {
    margin: 0;
    font-size: 24px;
    font-weight: 700;
    letter-spacing: -0.02em;
  }
  .header .subtitle {
    margin-top: 4px;
    color: var(--muted);
    font-size: 13.5px;
  }
  .badge-truth {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: var(--down-bg);
    color: var(--down);
    border: 1px solid #ABEFC6;
    padding: 6px 12px;
    border-radius: 999px;
    font-size: 12.5px;
    font-weight: 600;
  }

  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    box-shadow: var(--shadow);
    padding: 18px 20px;
    margin-bottom: 18px;
  }

  /* 顶部筛选控制栏 */
  .filter-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 14px;
    position: sticky;
    top: 8px;
    z-index: 20;
    background: rgba(255, 255, 255, 0.96);
    backdrop-filter: blur(8px);
  }
  .filter-group {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .filter-label {
    font-size: 13px;
    font-weight: 600;
    color: var(--muted);
  }
  .btn-group {
    display: inline-flex;
    background: #F2F4F7;
    padding: 3px;
    border-radius: 8px;
    gap: 2px;
  }
  .btn {
    border: none;
    background: transparent;
    padding: 6px 12px;
    border-radius: 6px;
    font-size: 13px;
    font-weight: 600;
    color: #475467;
    cursor: pointer;
    transition: all 0.15s;
  }
  .btn:hover { color: var(--text); background: rgba(255,255,255,0.6); }
  .btn.active { background: #FFFFFF; color: var(--primary); box-shadow: 0 1px 2px rgba(0,0,0,0.08); }
  .btn-chip {
    border: 1px solid var(--border);
    background: #FFF;
    padding: 5px 10px;
    border-radius: 6px;
    font-size: 12.5px;
    color: #344054;
    cursor: pointer;
  }
  .btn-chip:hover { border-color: var(--primary); color: var(--primary); }
  .btn-chip.active { background: var(--primary-bg); border-color: var(--primary); color: var(--primary); font-weight: 600; }
  input[type="date"], input[type="number"], input[type="text"], select {
    border: 1px solid #D0D5DD;
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 13px;
    color: var(--text);
    background: #FFF;
    outline: none;
  }
  input:focus, select:focus { border-color: var(--primary); box-shadow: 0 0 0 3px rgba(21,112,239,0.12); }

  /* 推荐横幅与 KPI */
  .hero-banner {
    background: linear-gradient(135deg, #EFF8FF 0%, #FFFFFF 60%, #FEF3F2 100%);
    border: 1px solid #B2DDFF;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 14px;
  }
  .hero-title { font-size: 17px; font-weight: 700; color: #1849A9; margin-bottom: 4px; }
  .hero-desc { font-size: 13.5px; color: #344054; }

  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(200px, 1fr));
    gap: 14px;
    margin-bottom: 18px;
  }
  @media (max-width: 960px) { .kpi-grid { grid-template-columns: repeat(2, 1fr); } }
  @media (max-width: 560px) { .kpi-grid { grid-template-columns: 1fr; } }
  .kpi-card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 16px 18px;
    box-shadow: var(--shadow);
  }
  .kpi-label { font-size: 12.5px; color: var(--muted); font-weight: 600; }
  .kpi-value { font-size: 26px; font-weight: 800; margin: 6px 0 4px; letter-spacing: -0.02em; }
  .kpi-sub { font-size: 12.5px; color: var(--muted); }
  .text-up { color: var(--up); }
  .text-down { color: var(--down); }

  /* 排名表 */
  .section-head {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    margin-bottom: 12px;
  }
  .section-title { font-size: 16.5px; font-weight: 700; margin: 0; }
  .section-sub { font-size: 12.5px; color: var(--muted); }

  .table-wrap { overflow-x: auto; }
  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13.5px;
  }
  th, td {
    padding: 10px 12px;
    text-align: right;
    border-bottom: 1px solid #EAECF0;
    white-space: nowrap;
  }
  th {
    background: #F9FAFB;
    color: #475467;
    font-weight: 600;
    font-size: 12.5px;
    cursor: pointer;
    user-select: none;
  }
  th:first-child, td:first-child { text-align: left; }
  tr:hover td { background: #F9FAFB; }
  .tag {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11.5px;
    font-weight: 600;
    margin-left: 6px;
  }
  .tag-rec { background: var(--up-bg); color: var(--up); border: 1px solid #FECDCA; }
  .tag-avoid { background: var(--warn-bg); color: var(--warn); border: 1px solid #FEDF89; }
  .color-dot {
    display: inline-block;
    width: 10px;
    height: 10px;
    border-radius: 50%;
    margin-right: 6px;
  }

  /* 图表区 */
  .chart-box { width: 100%; height: 460px; }
  .chart-box-sm { width: 100%; height: 320px; }

  /* 策略手册 Tab */
  .tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 16px;
    border-bottom: 1px solid var(--border);
    padding-bottom: 12px;
  }
  .tab-btn {
    border: 1px solid var(--border);
    background: #F9FAFB;
    padding: 7px 14px;
    border-radius: 8px;
    font-size: 13px;
    font-weight: 600;
    color: #344054;
    cursor: pointer;
  }
  .tab-btn.active {
    background: var(--primary);
    color: #FFF;
    border-color: var(--primary);
  }
  .manual-grid {
    display: grid;
    grid-template-columns: 1.4fr 1fr;
    gap: 18px;
  }
  @media (max-width: 900px) { .manual-grid { grid-template-columns: 1fr; } }
  .manual-item {
    background: #F9FAFB;
    border: 1px solid #EAECF0;
    border-radius: 10px;
    padding: 12px 14px;
    margin-bottom: 10px;
  }
  .manual-item h4 {
    margin: 0 0 4px;
    font-size: 13.5px;
    color: #1D2939;
  }
  .manual-item p {
    margin: 0;
    font-size: 13px;
    color: #475467;
  }
  .signal-box {
    background: #F8FAFC;
    border: 1px solid #CBD5E1;
    border-radius: 10px;
    padding: 14px 16px;
  }
  .signal-pick {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 8px 10px;
    background: #FFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    margin-top: 8px;
    font-size: 13px;
  }
  .pager {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-top: 12px;
    font-size: 13px;
    color: var(--muted);
  }
  .radar-card {
    border: 1px solid #B2DDFF;
    background: linear-gradient(180deg, #F8FBFF 0%, #FFFFFF 100%);
  }
  .radar-status-bar {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    align-items: center;
    background: #EFF8FF;
    border: 1px solid #D1E9FF;
    border-radius: 10px;
    padding: 10px 14px;
    margin-bottom: 14px;
    font-size: 13px;
  }
  .radar-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
    gap: 12px;
  }
  .radar-item {
    background: #FFFFFF;
    border: 1px solid #E4E7EC;
    border-radius: 10px;
    padding: 12px 14px;
  }
  .radar-item-head {
    font-weight: 700;
    font-size: 13.5px;
    margin-bottom: 4px;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .radar-regime {
    font-size: 12px;
    color: #475467;
    margin-bottom: 8px;
  }
  .radar-pick-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 6px 8px;
    background: #F9FAFB;
    border-radius: 6px;
    margin-top: 6px;
    font-size: 12.5px;
  }

  /* 每策略独立走势卡片网格 */
  .strat-cards-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(320px, 1fr));
    gap: 16px;
  }
  @media (max-width: 960px) { .strat-cards-grid { grid-template-columns: 1fr; } }
  .strat-card {
    background: #FFFFFF;
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 14px 16px;
    box-shadow: var(--shadow);
    transition: transform 0.15s, box-shadow 0.15s, border-color 0.15s;
  }
  .strat-card:hover {
    border-color: #84CAFF;
    box-shadow: 0 6px 18px rgba(16, 24, 40, 0.08);
  }
  .strat-card-head {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 8px;
    cursor: pointer;
    padding-bottom: 10px;
    border-bottom: 1px solid #F2F4F7;
  }
  .strat-card-kpis {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 8px;
    margin: 10px 0 6px;
    font-size: 12px;
  }
  .strat-card-kpis > div {
    background: #F9FAFB;
    border-radius: 8px;
    padding: 6px 8px;
  }
  .strat-card-kpis .k-lbl { color: var(--muted); font-size: 11px; }
  .strat-card-kpis .k-val { font-weight: 700; font-size: 13.5px; margin-top: 2px; }
  .strat-card-chart { width: 100%; height: 265px; }

  /* 策略详情弹窗 Modal */
  .modal-backdrop {
    position: fixed;
    inset: 0;
    background: rgba(16, 24, 40, 0.58);
    backdrop-filter: blur(3px);
    z-index: 1000;
    display: none;
    align-items: center;
    justify-content: center;
    padding: 20px;
  }
  .modal-backdrop.open { display: flex; }
  .modal-box {
    background: #FFFFFF;
    border-radius: 14px;
    width: 100%;
    max-width: 1240px;
    max-height: 92vh;
    display: flex;
    flex-direction: column;
    box-shadow: 0 24px 48px rgba(16, 24, 40, 0.22);
    overflow: hidden;
  }
  .modal-head {
    padding: 14px 20px;
    border-bottom: 1px solid var(--border);
    display: flex;
    justify-content: space-between;
    align-items: center;
    background: #F8FAFC;
  }
  .modal-body {
    padding: 18px 22px 28px;
    overflow-y: auto;
  }
  .modal-close {
    border: 1px solid var(--border);
    background: #FFF;
    border-radius: 8px;
    padding: 6px 12px;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
  }
  .modal-close:hover { background: #FEF3F2; color: var(--up); border-color: #FECDCA; }
  .year-pills {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 14px;
  }
  .year-pill {
    background: #F9FAFB;
    border: 1px solid #EAECF0;
    border-radius: 8px;
    padding: 6px 12px;
    font-size: 12.5px;
  }
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <div>
      <h1>A 股真实策略回测总成看板</h1>
      <div class="subtitle" id="dataOverviewText">加载中...</div>
    </div>
    <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
      <a href="./paper_trading.html" style="background:#FEF3F2;color:#D92D20;border:1px solid #FECDCA;padding:6px 12px;border-radius:999px;font-size:12.5px;font-weight:700;text-decoration:none;">🤖 10万真实模拟盘实况</a>
      <a href="./verify_5min_report.html" style="background:#EFF8FF;color:#1570EF;border:1px solid #B2DDFF;padding:6px 12px;border-radius:999px;font-size:12.5px;font-weight:600;text-decoration:none;">🔬 查看 5 分钟(300秒)高精度复验</a>
      <div class="badge-truth">100% 真实历史数据 · 含真实炸板/T+1/佣金印花税滑点 · 零未来函数</div>
    </div>
  </div>

  <!-- 顶部控制面板 -->
  <div class="card filter-bar">
    <div class="filter-group">
      <span class="filter-label">回测周期:</span>
      <div class="btn-group" id="periodSwitch">
        <button class="btn active" data-period="period_4y">2023-2026 全4年大比武 (6策略同台)</button>
        <button class="btn" data-period="period_1y">近1年独立检验 (6策略同台)</button>
      </div>
    </div>

    <div class="filter-group">
      <span class="filter-label">时间筛选:</span>
      <input type="date" id="startDate" />
      <span>至</span>
      <input type="date" id="endDate" />
      <button class="btn-chip" data-range="2023">2023年</button>
      <button class="btn-chip" data-range="2024">2024年</button>
      <button class="btn-chip" data-range="2025">2025年</button>
      <button class="btn-chip" data-range="2026">2026年</button>
      <button class="btn-chip" data-range="1y">近1年</button>
      <button class="btn-chip active" data-range="all">全部区间</button>
    </div>

    <div class="filter-group">
      <span class="filter-label">模拟本金(元):</span>
      <input type="number" id="capitalInput" value="100000" min="10000" step="10000" style="width:110px;" />
    </div>
  </div>

  <!-- 实时盘中选股雷达 -->
  <div class="card radar-card" id="liveRadarCard">
    <div class="section-head">
      <div>
        <h2 class="section-title">📡 实时盘中选股雷达（3秒直连 A 股实时行情）</h2>
        <div class="section-sub">点击立即扫描，实时拉取上证指数 + 492 只沪深股票盘口报价，按 5 套 4 年全盈利王牌策略直接给出买卖标的与止盈止损价</div>
      </div>
      <div class="filter-group">
        <label style="display:inline-flex;align-items:center;gap:6px;font-size:13px;cursor:pointer;">
          <input type="checkbox" id="autoRefreshCheck" /> ⏱️ 每60秒自动刷新
        </label>
        <button class="btn-chip active" id="btnScanLive" style="padding:7px 14px;">🔄 立即扫描实时行情</button>
      </div>
    </div>
    <div class="radar-status-bar" id="radarStatusBar">加载中...</div>
    <div class="radar-grid" id="radarGrid"></div>
  </div>

  <!-- 最靠谱推荐横幅 -->
  <div class="card hero-banner">
    <div>
      <div class="hero-title" id="heroTitle">正在计算所选区间最佳策略...</div>
      <div class="hero-desc" id="heroDesc">请稍候...</div>
    </div>
    <button class="btn-chip active" id="btnJumpBest" style="padding:8px 14px;">查看该策略实盘操作手册 ↓</button>
  </div>

  <!-- 4张 KPI 卡片 -->
  <div class="kpi-grid">
    <div class="kpi-card">
      <div class="kpi-label">区间最强推荐策略收益</div>
      <div class="kpi-value" id="kpiBestRet">--</div>
      <div class="kpi-sub" id="kpiBestName">--</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">区间净营收 (按模拟本金)</div>
      <div class="kpi-value" id="kpiBestPnl">--</div>
      <div class="kpi-sub" id="kpiBestEquity">--</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">同期上证指数表现</div>
      <div class="kpi-value" id="kpiBenchRet">--</div>
      <div class="kpi-sub" id="kpiExcessRet">--</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">最佳策略风控指标</div>
      <div class="kpi-value" id="kpiBestMdd">--</div>
      <div class="kpi-sub" id="kpiBestWin">--</div>
    </div>
  </div>

  <!-- 多策略对比排名表 -->
  <div class="card">
    <div class="section-head">
      <div>
        <h2 class="section-title">多策略真实成绩对比表（随上方时间段实时重算）</h2>
        <div class="section-sub">点击任意列头可排序；点击策略名称可直接跳到下方操作手册，照着规则就能用</div>
      </div>
    </div>
    <div class="table-wrap">
      <table id="rankTable">
        <thead>
          <tr>
            <th data-sort="name">策略名称</th>
            <th data-sort="total_return">区间收益率 ↓</th>
            <th data-sort="net_pnl">区间净营收(元)</th>
            <th data-sort="excess_return">跑赢大盘</th>
            <th data-sort="max_drawdown">区间最大回撤</th>
            <th data-sort="win_rate">胜率</th>
            <th data-sort="profit_loss_ratio">盈亏比</th>
            <th data-sort="trade_count">平仓次数</th>
            <th data-sort="avg_hold_days">平均持股天数</th>
          </tr>
        </thead>
        <tbody id="rankTbody"></tbody>
      </table>
    </div>
  </div>

  <!-- 2023-2026 分年度收益对比矩阵 -->
  <div class="card" id="yearlyMatrixCard">
    <div class="section-head">
      <div>
        <h2 class="section-title">2023–2026 分年度收益对比矩阵（每年赚亏与最大回撤全透明）</h2>
        <div class="section-sub">点击上方快捷年份按钮（2023年 / 2024年 / 2025年 / 2026年）可直接查看该年详细月度走势与每一笔交易</div>
      </div>
    </div>
    <div class="table-wrap">
      <table id="yearlyMatrixTable">
        <thead>
          <tr>
            <th>策略 / 基准</th>
            <th>2023年</th>
            <th>2024年</th>
            <th>2025年</th>
            <th>2026年(至今)</th>
            <th>全周期总收益</th>
            <th>期末资产(按模拟本金)</th>
          </tr>
        </thead>
        <tbody id="yearlyMatrixTbody"></tbody>
      </table>
    </div>
  </div>

  <!-- 每策略独立走势图卡片墙 -->
  <div class="card">
    <div class="section-head">
      <div>
        <h2 class="section-title">📈 各策略独立走势图（悬停看当日持股与交易 · 点击卡片看全部详情）</h2>
        <div class="section-sub">鼠标放到曲线上任一天，即可看到当天的<strong>持有股票、买入股票、卖出股票与赚亏金额</strong>；点击卡片可打开大图及专属成交明细</div>
      </div>
      <div class="btn-group" id="yModeSwitch">
        <button class="btn active" data-ymode="pct">显示收益率 (%)</button>
        <button class="btn" data-ymode="money">显示账户金额 (元)</button>
      </div>
    </div>
    <div class="strat-cards-grid" id="stratCardsGrid"></div>
  </div>

  <!-- 整体走势对比图（同台叠加） -->
  <div class="card">
    <div class="section-head">
      <div>
        <h2 class="section-title">全策略叠加对比总图与动态回撤</h2>
        <div class="section-sub">把 6 套策略放同一张图对比相对强弱；点击图例可单独隐藏/显示某条曲线，底部滑块可缩放</div>
      </div>
    </div>
    <div id="mainChart" class="chart-box"></div>
  </div>

  <!-- 月度营收柱状图 -->
  <div class="card">
    <div class="section-head">
      <div>
        <h2 class="section-title">按月营收统计（所选时间段每月赚亏一目了然）</h2>
        <div class="section-sub" id="monthlyStatsSummary">--</div>
      </div>
      <div class="filter-group">
        <span class="filter-label">切换查看策略:</span>
        <select id="monthlyStrategySelect"></select>
      </div>
    </div>
    <div id="monthlyChart" class="chart-box-sm"></div>
  </div>

  <!-- 策略本身实盘操作手册 + 最新交易日选股示范 -->
  <div class="card" id="manualSection">
    <div class="section-head">
      <div>
        <h2 class="section-title">策略本身实盘操作手册（照着规则后期自己买）</h2>
        <div class="section-sub">不藏私、不写黑话：每天几点看盘、大盘怎么定仓位、选股硬条件、什么时候卖全写清楚</div>
      </div>
    </div>
    <div class="tabs" id="manualTabs"></div>
    <div class="manual-grid" id="manualContent"></div>
  </div>

  <!-- 逐笔真实交易明细表 -->
  <div class="card">
    <div class="section-head">
      <div>
        <h2 class="section-title">逐笔真实成交明细（按所选时间段过滤）</h2>
        <div class="section-sub">每笔盈亏均已扣除真实佣金、印花税和滑点；按卖出平仓日期落入当前筛选区间展示</div>
      </div>
      <div class="filter-group">
        <select id="tradeStratFilter"><option value="ALL">全部策略</option></select>
        <select id="tradeResultFilter">
          <option value="ALL">全部盈亏</option>
          <option value="WIN">只看盈利</option>
          <option value="LOSS">只看亏损</option>
        </select>
        <input type="text" id="tradeSearch" placeholder="搜股票名称或代码..." style="width:160px;" />
      </div>
    </div>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>策略</th>
            <th>股票</th>
            <th>买入日期</th>
            <th>买价(元)</th>
            <th>卖出日期</th>
            <th>卖价(元)</th>
            <th>持股天数</th>
            <th>净收益率</th>
            <th>盈亏(按本金折算)</th>
            <th>卖出原因</th>
          </tr>
        </thead>
        <tbody id="tradesTbody"></tbody>
      </table>
    </div>
    <div class="pager">
      <div id="tradeCountInfo">共 0 笔</div>
      <div class="filter-group">
        <button class="btn-chip" id="prevPage">上一页</button>
        <span id="pageInfo">1 / 1</span>
        <button class="btn-chip" id="nextPage">下一页</button>
      </div>
    </div>
  </div>
</div>

<!-- 策略详情全屏弹窗 -->
<div class="modal-backdrop" id="detailModal">
  <div class="modal-box" onclick="event.stopPropagation()">
    <div class="modal-head">
      <div>
        <span id="modalTitle" style="font-size:18px;font-weight:700;">策略详情</span>
        <span id="modalBadge" class="tag tag-rec"></span>
      </div>
      <div class="filter-group">
        <div class="btn-group" id="modalYModeSwitch">
          <button class="btn active" data-ymode="pct">收益率 (%)</button>
          <button class="btn" data-ymode="money">金额 (元)</button>
        </div>
        <button class="modal-close" id="btnCloseModal">✕ 关闭 (ESC)</button>
      </div>
    </div>
    <div class="modal-body">
      <div class="kpi-grid" id="modalKpis"></div>
      <div class="year-pills" id="modalYearPills"></div>

      <div class="card" style="padding:14px 16px;">
        <div class="section-head" style="margin-bottom:6px;">
          <div class="section-title" style="font-size:15px;">互动走势与回撤大图（鼠标悬停看当日持股、买入与卖出盈亏）</div>
          <div class="section-sub">底部滑块可放大查看任意时间段</div>
        </div>
        <div id="modalMainChart" style="width:100%;height:390px;"></div>
      </div>

      <div class="card" style="padding:14px 16px;">
        <div class="section-head" style="margin-bottom:6px;">
          <div class="section-title" style="font-size:15px;">该策略按月净营收（红赚绿亏）</div>
          <div class="section-sub" id="modalMonthlySummary">--</div>
        </div>
        <div id="modalMonthlyChart" style="width:100%;height:240px;"></div>
      </div>

      <div class="card" style="padding:14px 16px;">
        <div class="section-title" style="font-size:15px;margin-bottom:10px;">策略实盘操作手册</div>
        <div class="manual-grid" id="modalManualContent"></div>
      </div>

      <div class="card" style="padding:14px 16px;margin-bottom:0;">
        <div class="section-head">
          <div>
            <div class="section-title" style="font-size:15px;">该策略专属逐笔成交明细（当前筛选时间段）</div>
            <div class="section-sub" id="modalTradeCount">共 0 笔</div>
          </div>
          <div class="filter-group">
            <select id="modalTradeResFilter">
              <option value="ALL">全部盈亏</option>
              <option value="WIN">只看盈利</option>
              <option value="LOSS">只看亏损</option>
            </select>
            <input type="text" id="modalTradeSearch" placeholder="搜股票名称或代码..." style="width:160px;" />
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>股票</th>
                <th>买入日期</th>
                <th>买价(元)</th>
                <th>卖出日期</th>
                <th>卖价(元)</th>
                <th>持股天数</th>
                <th>净收益率</th>
                <th>盈亏(按本金折算)</th>
                <th>卖出原因</th>
              </tr>
            </thead>
            <tbody id="modalTradesTbody"></tbody>
          </table>
        </div>
        <div class="pager">
          <div id="modalTradePageInfo">1 / 1</div>
          <div class="filter-group">
            <button class="btn-chip" id="modalPrevPage">上一页</button>
            <button class="btn-chip" id="modalNextPage">下一页</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</div>

<script>
const REPORT_DATA = __REPORT_JSON_PLACEHOLDER__;

const state = {
  periodKey: "period_4y",
  startDate: "",
  endDate: "",
  capital: 100000,
  yMode: "pct",
  sortCol: "total_return",
  sortAsc: false,
  monthlyStratId: "P1_sharpe_ma10_trail8",
  activeManualId: "P1_sharpe_ma10_trail8",
  tradePage: 1,
  pageSize: 20,
};

const metaMap = {};
REPORT_DATA.meta.forEach(m => { metaMap[m.id] = m; });

let mainChart = null;
let monthlyChart = null;
const cardCharts = {};
let modalMainChart = null;
let modalMonthlyChart = null;
let currentModalSid = null;
let modalTradePage = 1;

function fmtPct(v, withSign = true) {
  const s = (v * 100).toFixed(2) + "%";
  return withSign && v > 0 ? "+" + s : s;
}
function fmtMoney(v, withSign = false) {
  const absStr = Math.abs(v).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  if (v < 0) return "-" + absStr;
  return withSign && v > 0 ? "+" + absStr : absStr;
}
function clsByVal(v) { return v > 0 ? "text-up" : (v < 0 ? "text-down" : ""); }

function getPeriodData() {
  return REPORT_DATA[state.periodKey];
}

function initPeriodDates() {
  const p = getPeriodData();
  const minD = p.dates[0];
  const maxD = p.dates[p.dates.length - 1];
  const sd = document.getElementById("startDate");
  const ed = document.getElementById("endDate");
  sd.min = minD; sd.max = maxD;
  ed.min = minD; ed.max = maxD;
  state.startDate = minD;
  state.endDate = maxD;
  sd.value = minD;
  ed.value = maxD;
  document.querySelectorAll("[data-range]").forEach(b => b.classList.toggle("active", b.dataset.range === "all"));

  // 重置下拉选择中的可用策略
  const sids = Object.keys(p.strategies);
  if (!sids.includes(state.monthlyStratId)) state.monthlyStratId = sids[0];
  if (!sids.includes(state.activeManualId)) state.activeManualId = sids[0];
  renderSelectors();
}

function applyQuickRange(rangeType) {
  const p = getPeriodData();
  const maxD = p.dates[p.dates.length - 1];
  const minD = p.dates[0];
  let start = minD;
  let end = maxD;
  if (["2023", "2024", "2025", "2026"].includes(rangeType)) {
    const candStart = rangeType + "-01-01";
    const candEnd = rangeType + "-12-31";
    start = candStart < minD ? minD : candStart;
    end = candEnd > maxD ? maxD : candEnd;
    if (start > maxD) start = minD;
  } else if (rangeType === "1y") {
    const dt = new Date(maxD + "T00:00:00");
    dt.setFullYear(dt.getFullYear() - 1);
    const iso = dt.toISOString().slice(0, 10);
    start = iso < minD ? minD : iso;
  }
  state.startDate = start;
  state.endDate = end;
  document.getElementById("startDate").value = start;
  document.getElementById("endDate").value = end;
  document.querySelectorAll("[data-range]").forEach(b => b.classList.toggle("active", b.dataset.range === rangeType));
  state.tradePage = 1;
  renderAll();
}

function computeSliceStats() {
  const p = getPeriodData();
  const dates = p.dates;
  let i0 = dates.findIndex(d => d >= state.startDate);
  if (i0 < 0) i0 = 0;
  let i1 = -1;
  for (let i = dates.length - 1; i >= 0; i--) {
    if (dates[i] <= state.endDate) { i1 = i; break; }
  }
  if (i1 <= i0) i1 = Math.min(i0 + 1, dates.length - 1);

  const subDates = dates.slice(i0, i1 + 1);
  const benchSlice = p.benchmark.slice(i0, i1 + 1);
  const bBase = benchSlice[0].nav;
  let bPeak = 1.0;
  const benchRel = benchSlice.map(pt => {
    const rn = pt.nav / bBase;
    if (rn > bPeak) bPeak = rn;
    return { date: pt.date, nav: rn, dd: rn / bPeak - 1.0 };
  });
  const benchTotalRet = benchRel[benchRel.length - 1].nav - 1.0;

  const cap = state.capital;
  const rows = [];
  const seriesMap = {};

  Object.keys(p.strategies).forEach(sid => {
    const sObj = p.strategies[sid];
    const meta = metaMap[sid];
    const navSlice = sObj.nav_series.slice(i0, i1 + 1);
    const sBase = navSlice[0].nav;
    let peak = 1.0;
    let maxDd = 0.0;
    const relSeries = navSlice.map(pt => {
      const rn = pt.nav / sBase;
      if (rn > peak) peak = rn;
      const dd = rn / peak - 1.0;
      if (dd < maxDd) maxDd = dd;
      return {
        date: pt.date,
        nav: rn,
        dd: dd,
        h: pt.h || null,
        b: pt.b || null,
        s: pt.s || null,
      };
    });
    const totRet = relSeries[relSeries.length - 1].nav - 1.0;
    const netPnl = cap * totRet;

    // 过滤落在区间内的平仓交易
    const subTrades = sObj.trades.filter(t => t.sell_date >= subDates[0] && t.sell_date <= subDates[subDates.length - 1]);
    const nTr = subTrades.length;
    let winRate = 0, plRatio = 0, avgHold = 0;
    if (nTr > 0) {
      const wins = subTrades.filter(t => t.net_return > 0);
      const losses = subTrades.filter(t => t.net_return <= 0);
      winRate = wins.length / nTr;
      const avgW = wins.length ? wins.reduce((a, b) => a + b.net_return, 0) / wins.length : 0;
      const avgL = losses.length ? losses.reduce((a, b) => a + b.net_return, 0) / losses.length : 0;
      plRatio = avgL < 0 ? Math.abs(avgW / avgL) : 999;
      avgHold = subTrades.reduce((a, b) => a + b.hold_days, 0) / nTr;
    }

    seriesMap[sid] = relSeries;
    rows.push({
      id: sid,
      name: meta.name,
      short_name: meta.short_name,
      tag: meta.tag,
      recommended: meta.recommended,
      color: meta.color,
      total_return: totRet,
      net_pnl: netPnl,
      final_equity: cap + netPnl,
      excess_return: totRet - benchTotalRet,
      max_drawdown: maxDd,
      win_rate: winRate,
      profit_loss_ratio: plRatio,
      trade_count: nTr,
      avg_hold_days: avgHold,
    });
  });

  return { subDates, benchRel, benchTotalRet, rows, seriesMap };
}

function renderSelectors() {
  const p = getPeriodData();
  const sids = Object.keys(p.strategies);

  const mSel = document.getElementById("monthlyStrategySelect");
  mSel.innerHTML = sids.map(id => `<option value="${id}">${metaMap[id].name}</option>`).join("");
  mSel.value = state.monthlyStratId;

  const tSel = document.getElementById("tradeStratFilter");
  tSel.innerHTML = `<option value="ALL">全部策略</option>` + sids.map(id => `<option value="${id}">${metaMap[id].short_name}</option>`).join("");
}

function renderAll() {
  const ov = REPORT_DATA.data_overview;
  document.getElementById("dataOverviewText").textContent =
    `真实样本：${ov.daily_stock_count} 只沪深主板股日线(${ov.daily_start} ~ ${ov.daily_end}) + ${ov.m60_stock_count} 只高流动性活跃股60分钟线(${ov.m60_start} ~ ${ov.m60_end})`;

  const stats = computeSliceStats();
  const recRows = stats.rows.filter(r => r.recommended).sort((a, b) => b.total_return - a.total_return);
  const best = recRows[0] || stats.rows[0];

  // 推荐横幅与 KPI
  document.getElementById("heroTitle").textContent =
    `当前区间 (${stats.subDates[0]} ~ ${stats.subDates[stats.subDates.length - 1]}) 最赚钱推荐：${best.name}`;
  document.getElementById("heroDesc").textContent =
    `按投入 ${fmtMoney(state.capital)} 元计算，该区间期末变成 ${fmtMoney(best.final_equity)} 元（净赚 ${fmtMoney(best.net_pnl, true)} 元，收益率 ${fmtPct(best.total_return)}），同期上证指数 ${fmtPct(stats.benchTotalRet)}，跑赢大盘 ${fmtPct(best.excess_return)}。`;
  document.getElementById("btnJumpBest").onclick = () => {
    state.activeManualId = best.id;
    renderManual();
    document.getElementById("manualSection").scrollIntoView({ behavior: "smooth" });
  };

  const kRet = document.getElementById("kpiBestRet");
  kRet.textContent = fmtPct(best.total_return);
  kRet.className = "kpi-value " + clsByVal(best.total_return);
  document.getElementById("kpiBestName").textContent = best.short_name;

  const kPnl = document.getElementById("kpiBestPnl");
  kPnl.textContent = fmtMoney(best.net_pnl, true) + " 元";
  kPnl.className = "kpi-value " + clsByVal(best.net_pnl);
  document.getElementById("kpiBestEquity").textContent = `期末总资产: ${fmtMoney(best.final_equity)} 元`;

  const kBench = document.getElementById("kpiBenchRet");
  kBench.textContent = fmtPct(stats.benchTotalRet);
  kBench.className = "kpi-value " + clsByVal(stats.benchTotalRet);
  document.getElementById("kpiExcessRet").textContent = `最佳策略超额收益: ${fmtPct(best.excess_return)}`;

  document.getElementById("kpiBestMdd").textContent = fmtPct(best.max_drawdown, false);
  document.getElementById("kpiBestMdd").className = "kpi-value text-down";
  document.getElementById("kpiBestWin").textContent =
    `胜率 ${(best.win_rate * 100).toFixed(1)}% · 盈亏比 ${best.profit_loss_ratio.toFixed(2)} · 平仓 ${best.trade_count} 笔`;

  renderRankTable(stats.rows);
  renderYearlyMatrix();
  renderStrategyCards(stats);
  renderMainChart(stats);
  renderMonthlyChart(stats);
  renderManual();
  renderTrades(stats);
  if (currentModalSid) renderModalAll(stats);
}

function renderYearlyMatrix() {
  const p4 = REPORT_DATA.period_4y;
  const yt = p4.yearly_table;
  const years = ["2023", "2024", "2025", "2026"];
  const cap = state.capital;
  const tbody = document.getElementById("yearlyMatrixTbody");

  const orderIds = [...Object.keys(p4.strategies), "benchmark"];
  tbody.innerHTML = orderIds.map(id => {
    const list = yt[id] || [];
    const byY = {};
    list.forEach(item => { byY[item.year] = item; });

    let labelHtml = "";
    let totalRet = 0;
    if (id === "benchmark") {
      labelHtml = `<span class="color-dot" style="background:#98A2B3"></span><strong>上证指数 (大盘基准)</strong>`;
      totalRet = p4.benchmark[p4.benchmark.length - 1].nav - 1.0;
    } else {
      const m = metaMap[id];
      const tagCls = m.recommended ? "tag-rec" : "tag-avoid";
      labelHtml = `<span class="color-dot" style="background:${m.color}"></span><strong>${m.name}</strong><span class="tag ${tagCls}">${m.tag}</span>`;
      totalRet = p4.strategies[id].metrics.total_return;
    }

    const cells = years.map(y => {
      const info = byY[y];
      if (!info) return `<td>--</td>`;
      return `<td><div class="${clsByVal(info.return)}"><strong>${fmtPct(info.return)}</strong></div><div style="font-size:11.5px;color:#667085;">回撤 ${(info.max_drawdown * 100).toFixed(1)}%</div></td>`;
    }).join("");

    const finalEq = cap * (1.0 + totalRet);
    const clickAttr = id === "benchmark" ? "" : `style="cursor:pointer" onclick="openStrategyModal('${id}')"`;
    return `<tr ${clickAttr}>
      <td>${labelHtml}</td>
      ${cells}
      <td class="${clsByVal(totalRet)}"><strong>${fmtPct(totalRet)}</strong></td>
      <td><strong>${fmtMoney(finalEq)} 元</strong></td>
    </tr>`;
  }).join("");
}

function renderRankTable(rows) {
  const sorted = [...rows].sort((a, b) => {
    const va = a[state.sortCol], vb = b[state.sortCol];
    if (typeof va === "string") return state.sortAsc ? va.localeCompare(vb) : vb.localeCompare(va);
    return state.sortAsc ? va - vb : vb - va;
  });
  const tbody = document.getElementById("rankTbody");
  tbody.innerHTML = sorted.map(r => {
    const tagCls = r.recommended ? "tag-rec" : "tag-avoid";
    return `<tr style="cursor:pointer" onclick="openStrategyModal('${r.id}')">
      <td><span class="color-dot" style="background:${r.color}"></span><strong>${r.name}</strong><span class="tag ${tagCls}">${r.tag}</span></td>
      <td class="${clsByVal(r.total_return)}"><strong>${fmtPct(r.total_return)}</strong></td>
      <td class="${clsByVal(r.net_pnl)}"><strong>${fmtMoney(r.net_pnl, true)}</strong></td>
      <td class="${clsByVal(r.excess_return)}">${fmtPct(r.excess_return)}</td>
      <td class="text-down">${fmtPct(r.max_drawdown, false)}</td>
      <td>${(r.win_rate * 100).toFixed(1)}%</td>
      <td>${r.profit_loss_ratio.toFixed(2)}</td>
      <td>${r.trade_count}</td>
      <td>${r.avg_hold_days.toFixed(2)} 天</td>
    </tr>`;
  }).join("");
}

function buildRichTooltip(sid, idx, stats, isMoney, cap) {
  const pts = stats.seriesMap[sid];
  const pt = pts[idx];
  const bPt = stats.benchRel[idx];
  const m = metaMap[sid];
  if (!pt || !bPt || !m) return "";
  const capScale = cap / 100000.0;

  const sVal = isMoney ? fmtMoney(cap * pt.nav) + " 元" : fmtPct(pt.nav - 1.0);
  const bVal = isMoney ? fmtMoney(cap * bPt.nav) + " 元" : fmtPct(bPt.nav - 1.0);
  const sCls = pt.nav >= 1 ? "#D92D20" : "#079455";

  let html = `<div style="min-width:270px;max-width:390px;white-space:normal;font-size:12px;line-height:1.45;">`;
  html += `<div style="font-weight:700;font-size:13px;border-bottom:1px solid #EAECF0;padding-bottom:4px;margin-bottom:6px;display:flex;justify-content:space-between;gap:12px;">
    <span>${pt.date}</span>
    <span style="color:${m.color}">${m.short_name}</span>
  </div>`;
  html += `<div style="display:flex;justify-content:space-between;margin-bottom:2px;">
    <span>策略表现:</span><strong style="color:${sCls}">${sVal} (回撤 ${(pt.dd*100).toFixed(2)}%)</strong>
  </div>`;
  html += `<div style="display:flex;justify-content:space-between;margin-bottom:6px;color:#667085;">
    <span>上证指数基准:</span><span>${bVal}</span>
  </div>`;

  if (pt.b && pt.b.length) {
    html += `<div style="background:#ECFDF3;border-left:3px solid #079455;padding:4px 6px;border-radius:4px;margin-bottom:5px;">
      <div style="font-weight:700;color:#067647;">🟢 当日买入 (${pt.b.length}只)</div>`;
    pt.b.forEach(x => {
      html += `<div>${x[0]} <span style="color:#667085">${x[1]}</span> @ <strong>${x[2].toFixed(2)}</strong></div>`;
    });
    html += `</div>`;
  }

  if (pt.s && pt.s.length) {
    html += `<div style="background:#FEF3F2;border-left:3px solid #D92D20;padding:4px 6px;border-radius:4px;margin-bottom:5px;">
      <div style="font-weight:700;color:#B42318;">🔴 当日卖出与收益 (${pt.s.length}只)</div>`;
    pt.s.forEach(x => {
      const rPct = x[3];
      const pnlS = x[4] * capScale;
      const rc = rPct >= 0 ? "#D92D20" : "#079455";
      html += `<div>${x[0]} <span style="color:#667085">${x[1]}</span> @ ${x[2].toFixed(2)} → <strong style="color:${rc}">${rPct>0?"+":""}${rPct.toFixed(2)}% (${fmtMoney(pnlS, true)}元)</strong> <span style="color:#667085">[${x[5]}]</span></div>`;
    });
    html += `</div>`;
  }

  if (pt.h && pt.h.length) {
    html += `<div style="background:#EFF8FF;border-left:3px solid #1570EF;padding:4px 6px;border-radius:4px;">
      <div style="font-weight:700;color:#175CD3;">📦 收盘当前持股 (${pt.h.length}只)</div>`;
    pt.h.forEach(x => {
      const flPct = x[4];
      const fc = flPct >= 0 ? "#D92D20" : "#079455";
      html += `<div style="display:flex;justify-content:space-between;gap:8px;">
        <span>${x[0]} <span style="color:#667085">${x[1]}</span></span>
        <span>${x[2].toFixed(2)}→${x[3].toFixed(2)} <strong style="color:${fc}">${flPct>0?"+":""}${flPct.toFixed(2)}%</strong></span>
      </div>`;
    });
    html += `</div>`;
  } else {
    html += `<div style="color:#667085;font-size:11.5px;background:#F9FAFB;padding:4px 6px;border-radius:4px;">📦 当日收盘：空仓观望中（0只持股）</div>`;
  }

  html += `</div>`;
  return html;
}

function renderStrategyCards(stats) {
  const grid = document.getElementById("stratCardsGrid");
  const sortedRows = [...stats.rows].sort((a, b) => {
    if (a.recommended !== b.recommended) return a.recommended ? -1 : 1;
    return b.total_return - a.total_return;
  });

  // 先清理旧图表实例防止内存泄漏
  Object.keys(cardCharts).forEach(k => {
    try { cardCharts[k].dispose(); } catch (e) {}
    delete cardCharts[k];
  });

  grid.innerHTML = sortedRows.map(r => {
    const tagCls = r.recommended ? "tag-rec" : "tag-avoid";
    return `<div class="strat-card" style="border-top: 3px solid ${r.color};">
      <div class="strat-card-head" onclick="openStrategyModal('${r.id}')">
        <div>
          <div style="font-weight:700;font-size:14.5px;color:#101828;">${r.name}</div>
          <div style="margin-top:4px;"><span class="tag ${tagCls}" style="margin-left:0;">${r.tag}</span> <span style="font-size:12px;color:#667085;margin-left:6px;">${metaMap[r.id].timeframe} · 平仓 ${r.trade_count} 笔</span></div>
        </div>
        <button class="btn-chip active" style="white-space:nowrap;">查看详情 →</button>
      </div>
      <div class="strat-card-kpis">
        <div><div class="k-lbl">区间收益率</div><div class="k-val ${clsByVal(r.total_return)}">${fmtPct(r.total_return)}</div></div>
        <div><div class="k-lbl">净赚金额</div><div class="k-val ${clsByVal(r.net_pnl)}">${fmtMoney(r.net_pnl, true)}</div></div>
        <div><div class="k-lbl">最大回撤</div><div class="k-val text-down">${fmtPct(r.max_drawdown, false)}</div></div>
        <div><div class="k-lbl">胜率 / 盈亏比</div><div class="k-val">${(r.win_rate*100).toFixed(1)}% / ${r.profit_loss_ratio.toFixed(1)}</div></div>
      </div>
      <div id="cardChart_${r.id}" class="strat-card-chart"></div>
    </div>`;
  }).join("");

  if (!window.echarts) return;
  const dates = stats.subDates;
  const cap = state.capital;
  const isMoney = state.yMode === "money";

  sortedRows.forEach(r => {
    const dom = document.getElementById("cardChart_" + r.id);
    if (!dom) return;
    const ch = echarts.init(dom);
    cardCharts[r.id] = ch;
    const pts = stats.seriesMap[r.id];
    ch.setOption({
      tooltip: {
        trigger: "axis",
        confine: true,
        backgroundColor: "rgba(255,255,255,0.97)",
        borderColor: "#D0D5DD",
        borderWidth: 1,
        textStyle: { color: "#101828" },
        formatter: function(params) {
          if (!params || !params.length) return "";
          return buildRichTooltip(r.id, params[0].dataIndex, stats, isMoney, cap);
        }
      },
      legend: { top: 0, right: 8, textStyle: { fontSize: 11 }, data: [r.short_name, "上证基准"] },
      grid: { left: 54, right: 16, top: 28, bottom: 26 },
      xAxis: { type: "category", data: dates, boundaryGap: false, axisLabel: { fontSize: 10.5 } },
      yAxis: {
        type: "value",
        scale: isMoney,
        axisLabel: { fontSize: 10.5, formatter: v => isMoney ? (v/10000).toFixed(1)+"万" : v+"%" },
        splitLine: { lineStyle: { type: "dashed", color: "#EAECF0" } }
      },
      series: [
        {
          name: r.short_name,
          type: "line",
          showSymbol: false,
          lineStyle: { width: 2.2, color: r.color },
          itemStyle: { color: r.color },
          areaStyle: { color: r.color, opacity: 0.08 },
          data: pts.map(p => isMoney ? +(cap * p.nav).toFixed(2) : +((p.nav - 1) * 100).toFixed(2)),
        },
        {
          name: "上证基准",
          type: "line",
          showSymbol: false,
          lineStyle: { width: 1.4, type: "dashed", color: "#98A2B3" },
          itemStyle: { color: "#98A2B3" },
          data: stats.benchRel.map(p => isMoney ? +(cap * p.nav).toFixed(2) : +((p.nav - 1) * 100).toFixed(2)),
        }
      ]
    });
  });
}

window.openStrategyModal = function(sid) {
  currentModalSid = sid;
  modalTradePage = 1;
  document.getElementById("modalTradeResFilter").value = "ALL";
  document.getElementById("modalTradeSearch").value = "";
  document.getElementById("detailModal").classList.add("open");
  document.body.style.overflow = "hidden";
  renderModalAll(computeSliceStats());
  setTimeout(() => {
    if (modalMainChart) modalMainChart.resize();
    if (modalMonthlyChart) modalMonthlyChart.resize();
  }, 40);
};

window.closeStrategyModal = function() {
  currentModalSid = null;
  document.getElementById("detailModal").classList.remove("open");
  document.body.style.overflow = "";
};

function renderModalAll(stats) {
  const sid = currentModalSid;
  if (!sid) return;
  const m = metaMap[sid];
  const r = stats.rows.find(x => x.id === sid);
  if (!m || !r) return;

  document.getElementById("modalTitle").textContent = m.name;
  const badge = document.getElementById("modalBadge");
  badge.textContent = m.tag + " · " + m.timeframe;
  badge.className = "tag " + (m.recommended ? "tag-rec" : "tag-avoid");

  document.getElementById("modalKpis").innerHTML = `
    <div class="kpi-card"><div class="kpi-label">区间收益率 (${stats.subDates[0]}~${stats.subDates[stats.subDates.length-1]})</div><div class="kpi-value ${clsByVal(r.total_return)}">${fmtPct(r.total_return)}</div><div class="kpi-sub">跑赢大盘 ${fmtPct(r.excess_return)}</div></div>
    <div class="kpi-card"><div class="kpi-label">区间净营收 (按模拟本金)</div><div class="kpi-value ${clsByVal(r.net_pnl)}">${fmtMoney(r.net_pnl, true)} 元</div><div class="kpi-sub">期末资产 ${fmtMoney(r.final_equity)} 元</div></div>
    <div class="kpi-card"><div class="kpi-label">区间最大回撤</div><div class="kpi-value text-down">${fmtPct(r.max_drawdown, false)}</div><div class="kpi-sub">同期上证 ${fmtPct(stats.benchTotalRet)}</div></div>
    <div class="kpi-card"><div class="kpi-label">胜率 / 盈亏比</div><div class="kpi-value">${(r.win_rate*100).toFixed(1)}% / ${r.profit_loss_ratio.toFixed(2)}</div><div class="kpi-sub">平仓 ${r.trade_count} 笔 · 均持 ${r.avg_hold_days.toFixed(1)} 天</div></div>
  `;

  // 分年度小条
  const yList = (REPORT_DATA.period_4y.yearly_table && REPORT_DATA.period_4y.yearly_table[sid]) || [];
  document.getElementById("modalYearPills").innerHTML = yList.map(y =>
    `<div class="year-pill"><strong>${y.year}年:</strong> <span class="${clsByVal(y.return)}"><strong>${fmtPct(y.return)}</strong></span> <span style="color:#667085;">(回撤 ${(y.max_drawdown*100).toFixed(1)}%, ${y.trade_count}笔)</span></div>`
  ).join("");

  // 弹窗双联互动大图
  if (window.echarts) {
    if (!modalMainChart) modalMainChart = echarts.init(document.getElementById("modalMainChart"));
    const isMoney = state.yMode === "money";
    const cap = state.capital;
    const dates = stats.subDates;
    const pts = stats.seriesMap[sid];
    modalMainChart.setOption({
      tooltip: {
        trigger: "axis",
        confine: true,
        axisPointer: { type: "cross" },
        backgroundColor: "rgba(255,255,255,0.97)",
        borderColor: "#D0D5DD",
        borderWidth: 1,
        textStyle: { color: "#101828" },
        formatter: function(params) {
          if (!params || !params.length) return "";
          return buildRichTooltip(sid, params[0].dataIndex, stats, isMoney, cap);
        }
      },
      legend: { top: 0, data: [m.short_name, "上证指数(基准)"] },
      axisPointer: { link: [{ xAxisIndex: "all" }] },
      grid: [
        { left: 62, right: 20, top: 36, height: "50%" },
        { left: 62, right: 20, top: "68%", height: "19%" }
      ],
      xAxis: [
        { type: "category", data: dates, boundaryGap: false, axisLabel: { show: false } },
        { type: "category", gridIndex: 1, data: dates, boundaryGap: false }
      ],
      yAxis: [
        { type: "value", scale: isMoney, name: isMoney ? "账户资金(元)" : "收益率(%)", splitLine: { lineStyle: { type: "dashed", color: "#EAECF0" } } },
        { type: "value", gridIndex: 1, name: "回撤(%)", splitLine: { lineStyle: { type: "dashed", color: "#EAECF0" } } }
      ],
      dataZoom: [
        { type: "inside", xAxisIndex: [0, 1] },
        { type: "slider", xAxisIndex: [0, 1], bottom: 4, height: 18 }
      ],
      series: [
        {
          name: m.short_name, type: "line", xAxisIndex: 0, yAxisIndex: 0, showSymbol: false,
          lineStyle: { width: 2.4, color: m.color }, itemStyle: { color: m.color },
          areaStyle: { color: m.color, opacity: 0.08 },
          data: pts.map(p => isMoney ? +(cap * p.nav).toFixed(2) : +((p.nav - 1) * 100).toFixed(2))
        },
        {
          name: "上证指数(基准)", type: "line", xAxisIndex: 0, yAxisIndex: 0, showSymbol: false,
          lineStyle: { width: 1.6, type: "dashed", color: "#98A2B3" }, itemStyle: { color: "#98A2B3" },
          data: stats.benchRel.map(p => isMoney ? +(cap * p.nav).toFixed(2) : +((p.nav - 1) * 100).toFixed(2))
        },
        {
          name: m.short_name + "回撤", type: "line", xAxisIndex: 1, yAxisIndex: 1, showSymbol: false,
          lineStyle: { width: 1.4, color: m.color }, itemStyle: { color: m.color },
          areaStyle: { color: m.color, opacity: 0.14 },
          data: pts.map(p => +(p.dd * 100).toFixed(2))
        }
      ]
    }, true);

    // 专属月度营收柱状图
    if (!modalMonthlyChart) modalMonthlyChart = echarts.init(document.getElementById("modalMonthlyChart"));
    const months = [], mb = {};
    pts.forEach((pt, idx) => {
      const ym = pt.date.slice(0, 7);
      if (!mb[ym]) { months.push(ym); mb[ym] = { prevNav: idx === 0 ? 1.0 : pts[idx-1].nav, endNav: pt.nav }; }
      else mb[ym].endNav = pt.nav;
    });
    const pnls = [], rets = [];
    let wM = 0, lM = 0;
    months.forEach(ym => {
      const b = mb[ym];
      const mPnl = +(cap * (b.endNav - b.prevNav)).toFixed(2);
      pnls.push(mPnl);
      rets.push(+((b.endNav / b.prevNav - 1) * 100).toFixed(2));
      if (mPnl > 0) wM++; else if (mPnl < 0) lM++;
    });
    document.getElementById("modalMonthlySummary").textContent = `共 ${months.length} 个月：盈利 ${wM} 个月 / 亏损 ${lM} 个月`;
    modalMonthlyChart.setOption({
      tooltip: {
        trigger: "axis",
        formatter: p => {
          const i = p[0].dataIndex;
          return `<strong>${months[i]}</strong><br/>净盈亏: <strong>${fmtMoney(pnls[i], true)} 元</strong><br/>月收益: <strong>${rets[i]>0?"+":""}${rets[i]}%</strong>`;
        }
      },
      grid: { left: 68, right: 20, top: 24, bottom: 30 },
      xAxis: { type: "category", data: months },
      yAxis: { type: "value", name: "月盈亏(元)", splitLine: { lineStyle: { type: "dashed", color: "#EAECF0" } } },
      series: [{
        type: "bar", barMaxWidth: 32,
        data: pnls.map(v => ({ value: v, itemStyle: { color: v >= 0 ? "#D92D20" : "#079455", borderRadius: v >= 0 ? [3,3,0,0] : [0,0,3,3] } }))
      }]
    }, true);
  }

  // 操作手册
  const man = m.manual;
  document.getElementById("modalManualContent").innerHTML = `
    <div>
      <div class="manual-item"><h4>一句话定位</h4><p>${man.summary}</p></div>
      <div class="manual-item"><h4>1. 几点操作</h4><p>${man.when}</p></div>
      <div class="manual-item"><h4>2. 大盘看行情定仓位</h4><p>${man.market_rule}</p></div>
    </div>
    <div>
      <div class="manual-item"><h4>3. 具体怎么选股</h4><p>${man.pick_rule}</p></div>
      <div class="manual-item"><h4>4. 什么时候卖出（止盈/止损铁律）</h4><p>${man.sell_rule}</p></div>
      <div class="manual-item"><h4>5. 优缺点与注意事项</h4><p>${man.pros_cons}</p></div>
    </div>
  `;

  renderModalTrades(stats);
}

function renderModalTrades(stats) {
  if (!currentModalSid) return;
  const p = getPeriodData();
  const sDate = stats.subDates[0], eDate = stats.subDates[stats.subDates.length - 1];
  const fRes = document.getElementById("modalTradeResFilter").value;
  const q = document.getElementById("modalTradeSearch").value.trim().toLowerCase();
  const capScale = state.capital / 100000.0;

  let list = p.strategies[currentModalSid].trades.filter(t => t.sell_date >= sDate && t.sell_date <= eDate);
  if (fRes === "WIN") list = list.filter(t => t.net_return > 0);
  if (fRes === "LOSS") list = list.filter(t => t.net_return <= 0);
  if (q) list = list.filter(t => t.symbol.toLowerCase().includes(q) || (t.name && t.name.toLowerCase().includes(q)));
  list = [...list].sort((a, b) => b.sell_date.localeCompare(a.sell_date));

  const pageSize = 15;
  const totalPages = Math.max(1, Math.ceil(list.length / pageSize));
  if (modalTradePage > totalPages) modalTradePage = totalPages;
  const slice = list.slice((modalTradePage - 1) * pageSize, modalTradePage * pageSize);

  document.getElementById("modalTradeCount").textContent = `当前筛选区间共 ${list.length} 笔平仓交易`;
  document.getElementById("modalTradePageInfo").textContent = `${modalTradePage} / ${totalPages}`;
  document.getElementById("modalTradesTbody").innerHTML = slice.map(t => {
    const spnl = t.pnl * capScale;
    return `<tr>
      <td><strong>${t.name || t.symbol}</strong> <span style="color:#667085">${t.symbol}</span></td>
      <td>${t.buy_date}</td>
      <td>${t.buy_price.toFixed(2)}</td>
      <td>${t.sell_date}</td>
      <td>${t.sell_price.toFixed(2)}</td>
      <td>${t.hold_days} 天</td>
      <td class="${clsByVal(t.net_return)}"><strong>${fmtPct(t.net_return)}</strong></td>
      <td class="${clsByVal(spnl)}">${fmtMoney(spnl, true)}</td>
      <td>${t.reason}</td>
    </tr>`;
  }).join("") || `<tr><td colspan="9" style="text-align:center;color:#667085;padding:18px;">该筛选条件下暂无平仓记录</td></tr>`;
}

window.jumpManual = function(sid) {
  openStrategyModal(sid);
};

function renderMainChart(stats) {
  if (!window.echarts) return;
  if (!mainChart) mainChart = echarts.init(document.getElementById("mainChart"));
  const dates = stats.subDates;
  const cap = state.capital;
  const isMoney = state.yMode === "money";

  const series = [];
  const legendNames = [];

  stats.rows.forEach(r => {
    legendNames.push(r.short_name);
    const pts = stats.seriesMap[r.id];
    series.push({
      name: r.short_name,
      type: "line",
      xAxisIndex: 0,
      yAxisIndex: 0,
      showSymbol: false,
      lineStyle: { width: r.recommended ? 2.4 : 1.7, color: r.color },
      itemStyle: { color: r.color },
      data: pts.map(p => isMoney ? +(cap * p.nav).toFixed(2) : +((p.nav - 1) * 100).toFixed(2)),
    });
    series.push({
      name: r.short_name,
      type: "line",
      xAxisIndex: 1,
      yAxisIndex: 1,
      showSymbol: false,
      lineStyle: { width: 1.4, color: r.color },
      itemStyle: { color: r.color },
      data: pts.map(p => +(p.dd * 100).toFixed(2)),
    });
  });

  legendNames.push("上证指数(基准)");
  series.push({
    name: "上证指数(基准)",
    type: "line",
    xAxisIndex: 0,
    yAxisIndex: 0,
    showSymbol: false,
    lineStyle: { width: 1.8, type: "dashed", color: "#98A2B3" },
    itemStyle: { color: "#98A2B3" },
    data: stats.benchRel.map(p => isMoney ? +(cap * p.nav).toFixed(2) : +((p.nav - 1) * 100).toFixed(2)),
  });
  series.push({
    name: "上证指数(基准)",
    type: "line",
    xAxisIndex: 1,
    yAxisIndex: 1,
    showSymbol: false,
    lineStyle: { width: 1.3, type: "dashed", color: "#98A2B3" },
    itemStyle: { color: "#98A2B3" },
    data: stats.benchRel.map(p => +(p.dd * 100).toFixed(2)),
  });

  mainChart.setOption({
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "cross" },
      formatter: function(params) {
        if (!params || !params.length) return "";
        const dt = params[0].axisValue;
        const seen = new Set();
        let html = `<div style="font-weight:700;margin-bottom:4px;">${dt}</div>`;
        params.forEach(p => {
          if (p.seriesIndex % 2 === 0 && !seen.has(p.seriesName)) {
            seen.add(p.seriesName);
            const valStr = isMoney ? fmtMoney(p.value) + " 元" : (p.value > 0 ? "+" : "") + p.value.toFixed(2) + "%";
            html += `<div style="display:flex;justify-content:space-between;gap:16px;"><span>${p.marker}${p.seriesName}</span><strong>${valStr}</strong></div>`;
          }
        });
        return html;
      }
    },
    legend: { top: 0, data: legendNames, type: "scroll" },
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    grid: [
      { left: 65, right: 24, top: 44, height: "50%" },
      { left: 65, right: 24, top: "67%", height: "20%" }
    ],
    xAxis: [
      { type: "category", data: dates, boundaryGap: false, axisLabel: { show: false } },
      { type: "category", gridIndex: 1, data: dates, boundaryGap: false }
    ],
    yAxis: [
      { type: "value", scale: isMoney, name: isMoney ? "账户资金(元)" : "收益率(%)", splitLine: { lineStyle: { type: "dashed", color: "#EAECF0" } } },
      { type: "value", gridIndex: 1, name: "回撤(%)", splitLine: { lineStyle: { type: "dashed", color: "#EAECF0" } } }
    ],
    dataZoom: [
      { type: "inside", xAxisIndex: [0, 1] },
      { type: "slider", xAxisIndex: [0, 1], bottom: 4, height: 18 }
    ],
    series: series
  }, true);
}

function renderMonthlyChart(stats) {
  if (!window.echarts) return;
  if (!monthlyChart) monthlyChart = echarts.init(document.getElementById("monthlyChart"));

  const sid = state.monthlyStratId;
  const pts = stats.seriesMap[sid] || [];
  const cap = state.capital;
  const months = [];
  const monthBuckets = {};

  pts.forEach((pt, idx) => {
    const ym = pt.date.slice(0, 7);
    if (!monthBuckets[ym]) {
      months.push(ym);
      const prevNav = idx === 0 ? 1.0 : pts[idx - 1].nav;
      monthBuckets[ym] = { prevNav: prevNav, endNav: pt.nav };
    } else {
      monthBuckets[ym].endNav = pt.nav;
    }
  });

  const pnls = [];
  const rets = [];
  let winM = 0, lossM = 0;
  let bestM = { m: "--", v: -Infinity }, worstM = { m: "--", v: Infinity };

  months.forEach(ym => {
    const b = monthBuckets[ym];
    const mRet = (b.endNav / b.prevNav - 1.0) * 100.0;
    const mPnl = +(cap * (b.endNav - b.prevNav)).toFixed(2);
    pnls.push(mPnl);
    rets.push(+mRet.toFixed(2));
    if (mPnl > 0) winM++; else if (mPnl < 0) lossM++;
    if (mPnl > bestM.v) bestM = { m: ym, v: mPnl };
    if (mPnl < worstM.v) worstM = { m: ym, v: mPnl };
  });

  document.getElementById("monthlyStatsSummary").textContent =
    `共 ${months.length} 个月：盈利 ${winM} 个月 / 亏损 ${lossM} 个月 | 最赚月 ${bestM.m} (${fmtMoney(bestM.v, true)}元) | 最亏月 ${worstM.m} (${fmtMoney(worstM.v, true)}元)`;

  monthlyChart.setOption({
    tooltip: {
      trigger: "axis",
      formatter: function(params) {
        const p = params[0];
        const idx = p.dataIndex;
        return `<strong>${months[idx]}</strong><br/>净盈亏: <strong>${fmtMoney(pnls[idx], true)} 元</strong><br/>月收益率: <strong>${rets[idx] > 0 ? "+" : ""}${rets[idx]}%</strong>`;
      }
    },
    grid: { left: 72, right: 24, top: 28, bottom: 36 },
    xAxis: { type: "category", data: months },
    yAxis: { type: "value", name: "月度净盈亏(元)", splitLine: { lineStyle: { type: "dashed", color: "#EAECF0" } } },
    series: [{
      type: "bar",
      barMaxWidth: 38,
      data: pnls.map(v => ({
        value: v,
        itemStyle: { color: v >= 0 ? "#D92D20" : "#079455", borderRadius: v >= 0 ? [4,4,0,0] : [0,0,4,4] }
      })),
      label: {
        show: months.length <= 16,
        position: "top",
        fontSize: 11,
        formatter: p => (p.value >= 0 ? "+" : "") + Math.round(p.value)
      }
    }]
  }, true);
}

function renderManual() {
  const p = getPeriodData();
  const sids = Object.keys(p.strategies);
  const tabsEl = document.getElementById("manualTabs");
  tabsEl.innerHTML = sids.map(id => {
    const m = metaMap[id];
    const active = id === state.activeManualId ? "active" : "";
    return `<button class="tab-btn ${active}" onclick="selectManualTab('${id}')">${m.short_name} (${m.tag})</button>`;
  }).join("");

  const m = metaMap[state.activeManualId];
  const man = m.manual;
  const sig = REPORT_DATA.latest_signals;

  let sigHtml = "";
  if (sig[m.id]) {
    const sInfo = sig[m.id];
    const dtLabel = m.timeframe === "60分钟线" ? sig.m60_date : sig.daily_date;
    const picksHtml = (sInfo.picks && sInfo.picks.length)
      ? sInfo.picks.map((pk, idx) => `
          <div class="signal-pick">
            <div><strong>${idx+1}. ${pk.name}</strong> <span style="color:#667085">(${pk.symbol})</span></div>
            <div>现价 <strong>${pk.price}</strong> · <span class="${clsByVal(pk.ret_day)}">${pk.ret_day > 0 ? "+" : ""}${pk.ret_day}%</span> · ${pk.metric}</div>
          </div>`).join("")
      : `<div style="margin-top:8px;color:#667085;font-size:13px;">最新交易日信号为空仓观望或无满足条件的个股。</div>`;

    let backupHtml = "";
    if ((!sInfo.picks || !sInfo.picks.length) && sInfo.backup_pool && sInfo.backup_pool.length) {
      backupHtml = `<div style="margin-top:12px;font-size:12.5px;color:#475467;">
        <strong>备选池参考（因大盘弱势被风控拦截未买）：</strong>
        ${sInfo.backup_pool.map(pk => `<div class="signal-pick" style="opacity:0.78"><div>${pk.name} (${pk.symbol})</div><div>${pk.price} (${pk.ret_day > 0 ? "+" : ""}${pk.ret_day}%) · ${pk.metric}</div></div>`).join("")}
      </div>`;
    }

    sigHtml = `<div class="signal-box">
      <div style="font-weight:700;font-size:14px;margin-bottom:6px;">最新数据日 (${dtLabel}) 实盘选股示范</div>
      <div style="font-size:13px;color:#1D2939;margin-bottom:6px;"><strong>大盘/行情状态：</strong>${sInfo.regime}</div>
      ${picksHtml}
      ${backupHtml}
      <div style="margin-top:12px;font-size:12px;color:#667085;">提示：可随时运行根目录脚本 <code>python daily_signal.py --mode live</code> 获取当天最新选股清单。</div>
    </div>`;
  } else {
    sigHtml = `<div class="signal-box">
      <div style="font-weight:700;font-size:14px;margin-bottom:6px;">避坑对照组说明</div>
      <p style="font-size:13px;color:#475467;margin:0;">该策略在真实历史回测中呈明显亏损或极高回撤特征，仅作为反面教材供验证对照，不建议实盘使用，因此不推荐每日选股信号。</p>
    </div>`;
  }

  document.getElementById("manualContent").innerHTML = `
    <div>
      <div class="manual-item"><h4>一句话定位</h4><p>${man.summary}</p></div>
      <div class="manual-item"><h4>1. 几点操作</h4><p>${man.when}</p></div>
      <div class="manual-item"><h4>2. 大盘看行情定仓位</h4><p>${man.market_rule}</p></div>
      <div class="manual-item"><h4>3. 具体怎么选股</h4><p>${man.pick_rule}</p></div>
      <div class="manual-item"><h4>4. 什么时候卖出（止盈/止损铁律）</h4><p>${man.sell_rule}</p></div>
      <div class="manual-item"><h4>5. 优缺点与注意事项</h4><p>${man.pros_cons}</p></div>
    </div>
    <div>${sigHtml}</div>
  `;
}

window.selectManualTab = function(id) {
  state.activeManualId = id;
  renderManual();
};

function renderTrades(stats) {
  const p = getPeriodData();
  const sDate = stats.subDates[0];
  const eDate = stats.subDates[stats.subDates.length - 1];
  const fStrat = document.getElementById("tradeStratFilter").value;
  const fRes = document.getElementById("tradeResultFilter").value;
  const q = document.getElementById("tradeSearch").value.trim().toLowerCase();
  const capScale = state.capital / 100000.0;

  let allTrades = [];
  Object.keys(p.strategies).forEach(sid => {
    if (fStrat !== "ALL" && sid !== fStrat) return;
    p.strategies[sid].trades.forEach(t => {
      if (t.sell_date >= sDate && t.sell_date <= eDate) {
        allTrades.push(t);
      }
    });
  });

  if (fRes === "WIN") allTrades = allTrades.filter(t => t.net_return > 0);
  if (fRes === "LOSS") allTrades = allTrades.filter(t => t.net_return <= 0);
  if (q) {
    allTrades = allTrades.filter(t =>
      t.symbol.toLowerCase().includes(q) || (t.name && t.name.toLowerCase().includes(q))
    );
  }
  allTrades.sort((a, b) => b.sell_date.localeCompare(a.sell_date));

  const totalPages = Math.max(1, Math.ceil(allTrades.length / state.pageSize));
  if (state.tradePage > totalPages) state.tradePage = totalPages;
  const startIdx = (state.tradePage - 1) * state.pageSize;
  const slice = allTrades.slice(startIdx, startIdx + state.pageSize);

  document.getElementById("tradeCountInfo").textContent = `当前筛选区间共 ${allTrades.length} 笔交易`;
  document.getElementById("pageInfo").textContent = `${state.tradePage} / ${totalPages}`;

  document.getElementById("tradesTbody").innerHTML = slice.map(t => {
    const m = metaMap[t.strategy_id];
    const scaledPnl = t.pnl * capScale;
    return `<tr>
      <td><span class="color-dot" style="background:${m.color}"></span>${m.short_name}</td>
      <td><strong>${t.name || t.symbol}</strong> <span style="color:#667085">${t.symbol}</span></td>
      <td>${t.buy_date}</td>
      <td>${t.buy_price.toFixed(2)}</td>
      <td>${t.sell_date}</td>
      <td>${t.sell_price.toFixed(2)}</td>
      <td>${t.hold_days} 天</td>
      <td class="${clsByVal(t.net_return)}"><strong>${fmtPct(t.net_return)}</strong></td>
      <td class="${clsByVal(scaledPnl)}">${fmtMoney(scaledPnl, true)}</td>
      <td>${t.reason}</td>
    </tr>`;
  }).join("") || `<tr><td colspan="10" style="text-align:center;color:#667085;padding:24px;">该筛选条件下暂无平仓交易记录</td></tr>`;
}

// 事件绑定
document.querySelectorAll("#periodSwitch .btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#periodSwitch .btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    state.periodKey = btn.dataset.period;
    state.tradePage = 1;
    initPeriodDates();
    renderAll();
  });
});

document.querySelectorAll("[data-range]").forEach(btn => {
  btn.addEventListener("click", () => applyQuickRange(btn.dataset.range));
});

document.getElementById("startDate").addEventListener("change", e => {
  state.startDate = e.target.value;
  document.querySelectorAll("[data-range]").forEach(b => b.classList.remove("active"));
  state.tradePage = 1;
  renderAll();
});
document.getElementById("endDate").addEventListener("change", e => {
  state.endDate = e.target.value;
  document.querySelectorAll("[data-range]").forEach(b => b.classList.remove("active"));
  state.tradePage = 1;
  renderAll();
});
document.getElementById("capitalInput").addEventListener("input", e => {
  const v = parseFloat(e.target.value);
  if (!isNaN(v) && v > 0) {
    state.capital = v;
    renderAll();
  }
});

document.querySelectorAll("#yModeSwitch .btn, #modalYModeSwitch .btn").forEach(btn => {
  btn.addEventListener("click", () => {
    state.yMode = btn.dataset.ymode;
    document.querySelectorAll("#yModeSwitch .btn, #modalYModeSwitch .btn").forEach(b => {
      b.classList.toggle("active", b.dataset.ymode === state.yMode);
    });
    const st = computeSliceStats();
    renderStrategyCards(st);
    renderMainChart(st);
    if (currentModalSid) renderModalAll(st);
  });
});

document.getElementById("btnCloseModal").addEventListener("click", closeStrategyModal);
document.getElementById("detailModal").addEventListener("click", closeStrategyModal);
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && currentModalSid) closeStrategyModal();
});
["modalTradeResFilter", "modalTradeSearch"].forEach(id => {
  document.getElementById(id).addEventListener("input", () => {
    modalTradePage = 1;
    renderModalTrades(computeSliceStats());
  });
});
document.getElementById("modalPrevPage").addEventListener("click", () => {
  if (modalTradePage > 1) { modalTradePage--; renderModalTrades(computeSliceStats()); }
});
document.getElementById("modalNextPage").addEventListener("click", () => {
  modalTradePage++; renderModalTrades(computeSliceStats());
});

document.getElementById("monthlyStrategySelect").addEventListener("change", e => {
  state.monthlyStratId = e.target.value;
  renderMonthlyChart(computeSliceStats());
});

document.querySelectorAll("#rankTable th[data-sort]").forEach(th => {
  th.addEventListener("click", () => {
    const col = th.dataset.sort;
    if (state.sortCol === col) state.sortAsc = !state.sortAsc;
    else { state.sortCol = col; state.sortAsc = false; }
    renderRankTable(computeSliceStats().rows);
  });
});

["tradeStratFilter", "tradeResultFilter", "tradeSearch"].forEach(id => {
  document.getElementById(id).addEventListener("input", () => {
    state.tradePage = 1;
    renderTrades(computeSliceStats());
  });
});

document.getElementById("prevPage").addEventListener("click", () => {
  if (state.tradePage > 1) { state.tradePage--; renderTrades(computeSliceStats()); }
});
document.getElementById("nextPage").addEventListener("click", () => {
  state.tradePage++; renderTrades(computeSliceStats());
});

window.addEventListener("resize", () => {
  if (mainChart) mainChart.resize();
  if (monthlyChart) monthlyChart.resize();
  if (modalMainChart) modalMainChart.resize();
  if (modalMonthlyChart) modalMonthlyChart.resize();
  Object.values(cardCharts).forEach(ch => { try { ch.resize(); } catch (e) {} });
});

// 实时盘中选股雷达渲染与请求
let autoTimer = null;
function renderRadar(sigObj, isLive, modeLabel) {
  const sids = ["P1_sharpe_ma10_trail8", "P2_volmom_ma20", "P3_tail14_p2_tp5", "P4_tail14_p3_tp5_sl45", "P5_tail14_p3_tp4_sl45"];
  const bar = document.getElementById("radarStatusBar");
  if (isLive) {
    const badgeTxt = modeLabel || "⚡ 实时盘口";
    const idxPct = sigObj.idx_ret_pct >= 0 ? "+" + sigObj.idx_ret_pct.toFixed(2) + "%" : sigObj.idx_ret_pct.toFixed(2) + "%";
    bar.innerHTML = `
      <span class="tag tag-rec" style="margin:0;">${badgeTxt}</span>
      <span><strong>行情时间:</strong> ${sigObj.quote_time}（耗时 ${sigObj.elapsed_sec || 0}s）</span>
      <span><strong>上证指数:</strong> ${sigObj.idx_close} (<span class="${clsByVal(sigObj.idx_ret_pct)}">${idxPct}</span>) | MA10: ${sigObj.idx_ma10} | MA20: ${sigObj.idx_ma20}</span>
      <span><strong>活跃股上涨占比:</strong> ${sigObj.up_ratio_pct}%</span>
      <span style="color:#475467;">${sigObj.session_note || ""}</span>
    `;
  } else {
    bar.innerHTML = `
      <span class="tag" style="margin:0;background:#F2F4F7;color:#344054;">历史最新日示范 (${sigObj.daily_date})</span>
      <span>上证收盘: <strong>${sigObj.idx_close}</strong> | MA10: ${sigObj.idx_ma10} | MA20: ${sigObj.idx_ma20}</span>
      <span style="color:#1570EF;">👉 点击右侧“🔄 立即扫描实时行情”即可直连当前 A 股实时报价或拉取云端最新信号</span>
    `;
  }

  document.getElementById("radarGrid").innerHTML = sids.map(sid => {
    const m = metaMap[sid];
    const info = sigObj[sid] || { regime: "暂无信号", picks: [] };
    const picksHtml = (info.picks && info.picks.length)
      ? info.picks.map((p, idx) => `
          <div class="radar-pick-row">
            <div><strong>${idx+1}. ${p.name}</strong> <span style="color:#667085">${p.symbol}</span></div>
            <div style="text-align:right;">
              <strong>${p.price}</strong> <span class="${clsByVal(p.ret_day)}">${p.ret_day > 0 ? "+" : ""}${p.ret_day}%</span>
              <div style="font-size:11px;color:#667085;">${p.metric}</div>
            </div>
          </div>`).join("")
      : `<div style="font-size:12.5px;color:#667085;padding:8px 0;">当前无买入信号（空仓避险或无达标个股）</div>`;
    return `<div class="radar-item" style="border-top: 3px solid ${m.color};">
      <div class="radar-item-head">
        <span>${m.short_name}</span>
        <span class="tag tag-rec" style="margin:0;">${m.timeframe}</span>
      </div>
      <div class="radar-regime">${info.regime}</div>
      ${picksHtml}
    </div>`;
  }).join("");
}

async function fetchLiveSignal() {
  const btn = document.getElementById("btnScanLive");
  btn.textContent = "⏳ 正在扫描 492 只实时报价...";
  btn.disabled = true;
  const isLocal = ["127.0.0.1", "localhost"].includes(location.hostname);
  try {
    if (isLocal) {
      const resp = await fetch("/api/live_signal?t=" + Date.now());
      if (resp.ok) {
        const data = await resp.json();
        if (!data.error) {
          renderRadar(data, true, "⚡ 实时盘口");
          return;
        }
      }
    }
    const resp2 = await fetch("./live_signal.json?t=" + Date.now());
    if (!resp2.ok) throw new Error("HTTP " + resp2.status);
    const data2 = await resp2.json();
    renderRadar(data2, true, "☁️ 云端每日定时扫描");
  } catch (err) {
    renderRadar(REPORT_DATA.latest_signals, false);
    const bar = document.getElementById("radarStatusBar");
    bar.innerHTML += ` <span style="color:#667085;font-size:12px;">（当前为静态回测快照，云端信号将在每个交易日 14:00 / 14:52 / 15:05 自动刷新）</span>`;
  } finally {
    btn.textContent = "🔄 立即扫描实时行情";
    btn.disabled = false;
  }
}

document.getElementById("btnScanLive").addEventListener("click", fetchLiveSignal);
document.getElementById("autoRefreshCheck").addEventListener("change", e => {
  if (autoTimer) { clearInterval(autoTimer); autoTimer = null; }
  if (e.target.checked) {
    fetchLiveSignal();
    autoTimer = setInterval(fetchLiveSignal, 60000);
  }
});

initPeriodDates();
renderAll();
renderRadar(REPORT_DATA.latest_signals, false);
if (!["127.0.0.1", "localhost"].includes(location.hostname)) {
  fetch("./live_signal.json?t=" + Date.now())
    .then(r => r.ok ? r.json() : null)
    .then(d => { if (d && d.quote_time) renderRadar(d, true, "☁️ 云端每日定时扫描"); })
    .catch(() => {});
}
</script>
</body>
</html>
"""


def build_report() -> Dict:
    """运行4年期全策略回测并生成总成 HTML 与汇总 JSON。"""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ok_js = ensure_echarts_local()
    print(f"[ECharts] 本地 JS 就绪: {ok_js}")

    data = load_or_fetch_4y_data()
    report_data = run_all_strategies(
        daily_panel=data["daily_panel"],
        idx_daily=data["idx_daily"],
        m60_panel=data["m60_panel"],
        idx_m60=data["idx_m60"],
    )

    summary_out = {
        "data_overview": report_data["data_overview"],
        "period_4y_metrics": [v["metrics"] for v in report_data["period_4y"]["strategies"].values()],
        "period_4y_yearly": report_data["period_4y"]["yearly_table"],
        "period_1y_metrics": [v["metrics"] for v in report_data["period_1y"]["strategies"].values()],
        "latest_signals": report_data["latest_signals"],
    }
    summary_path = RESULTS_DIR / "all_strategies_4y_summary.json"
    summary_path.write_text(json.dumps(summary_out, ensure_ascii=False, indent=2), encoding="utf-8")

    # 注意转义 </script> 防止破坏 HTML
    json_str = json.dumps(report_data, ensure_ascii=False).replace("</", "<\\/")
    html_str = HTML_TEMPLATE.replace("__REPORT_JSON_PLACEHOLDER__", json_str)
    html_path = RESULTS_DIR / "backtest_report.html"
    html_path.write_text(html_str, encoding="utf-8")

    print(f"[完成] 交互式总成报表已生成: {html_path} ({html_path.stat().st_size / 1024:.1f} KB)")
    print(f"[完成] 汇总 JSON 已保存: {summary_path}")
    return summary_out


if __name__ == "__main__":
    s = build_report()
    print("\n=== 2023-2026 全4年大比武成绩 ===")
    for m in s["period_4y_metrics"]:
        print(
            f"  {m['id']:16s} | 期末 {m['final_equity']:10.2f} | 收益 {m['total_return']*100:+7.2f}% | "
            f"回撤 {m['max_drawdown']*100:6.2f}% | 胜率 {m['win_rate']*100:5.1f}% | 盈亏比 {m['profit_loss_ratio']:.2f} | {m['trade_count']}笔"
        )
    print("\n=== 分年度收益率明细 (2023 / 2024 / 2025 / 2026) ===")
    for sid, ylist in s["period_4y_yearly"].items():
        parts = [f"{y['year']}: {y['return']*100:+6.2f}% (MDD {y['max_drawdown']*100:5.1f}%)" for y in ylist]
        print(f"  {sid:16s} | " + " | ".join(parts))
