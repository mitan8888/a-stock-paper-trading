# 10万元 A 股真实模拟盘与 4 年策略回测看板

这是一个**零服务器成本、电脑关机也能自动运行**的 A 股量化策略实盘模拟与展示系统：

- **模拟盘实时页面（`docs/index.html` / `docs/paper_trading.html`）**：展示 10 万元实盘模拟账户（子仓 A 波段 5 万 + 子仓 B 尾盘 5 万）的总资产、净值曲线、实时持仓浮盈、历史交割流水与操盘日志；打开页面时自动直连最新实时盘口刷新浮动盈亏。
- **4 年策略回测总看板（`docs/backtest_report.html`）**：包含 2023–2026 四年真实数据对比、按年/区间收益筛选、每套策略独立曲线与买卖明细，以及云端定时选股雷达。
- **5 分钟高精度复验报告（`docs/verify_5min_report.html`）**：300 秒级别 K 线复验尾盘策略成交误差。

---

## 3 步免费发布到公网（GitHub Pages + GitHub Actions）

1. **免费新建一个 GitHub 公开仓库**：登录 [github.com](https://github.com) 点击右上角 `+` -> `New repository`，取个名字（比如 `a-stock-paper-trading`），保持 `Public` 公开，不要勾选初始化 README，点创建。
2. **把本地代码推送上去**：复制新建仓库的网址（例如 `https://github.com/你的用户名/a-stock-paper-trading.git`），在本目录执行：
   ```bash
   git remote add origin https://github.com/你的用户名/a-stock-paper-trading.git
   git push -u origin main
   ```
3. **打开 GitHub Pages 免费网址**：进入仓库页面的 `Settings` -> 左侧 `Pages` -> `Build and deployment` 下方 `Source` 选 `Deploy from a branch`，分支选 `main`，目录选 `/docs`，点击 `Save`。等待约 1 分钟刷新，顶部就会出现永久免费公网网址（格式为 `https://你的用户名.github.io/仓库名/`），直接发给朋友手机、电脑随时打开查看！

> 推送完成后，仓库自带的 **GitHub Actions** 会在每个交易日北京时间 `14:00`、`14:52`、`15:05` 自动在云端拉取 A 股最新行情执行操盘与收盘记账，并自动更新网站，即使本地电脑关机也完全不受影响。
