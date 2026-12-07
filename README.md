# 成长价值轮动 · 开源金工版（GV Rotation）策略工程

三套策略研究成果（主引擎·精准版 / 副引擎V4·积极版 / 组合版V4·过热熔断）的工程化实现，
含统一模型接口、每日自动同步、静态看板与 GitHub Pages 自动部署。

> 参考 `ebabao/sr-nav` 的部署方案：GitHub Actions 每日同步 → 同源 JSON 接口 → Pages 静态看板 → 看门狗巡检自愈。
> 全部绩效为**严格无前视 T+1** 口径（信号截至 t-1 收盘、t 日执行）。

## 一、三策略绩效（全区间 2011-01-04 ~ 2026-12-04）

| 引擎 | 累计 | 年化 | 最大回撤 | 夏普 | 期末净值 |
|------|------|------|------|------|------|
| 主引擎·精准版 | 755% | 14.51% | -31.5% | 0.71 | 8.6× |
| 副引擎V4·积极版 | 1730% | 20.14% | -22.5% | 1.06 | 18.3× |
| 组合版V4·过热熔断 | 1892% | **20.78%** | **-17.9%** | **1.10** | 19.9× |

组合版V4 收益回撤双超副引擎V4（年化+0.64pct、回撤浅4.6pct）。

## 二、目录结构

```
gv_nav/
├── engine/                  # 策略引擎(复用现有脚本, 未改策略逻辑)
│   ├── api.py               # ★统一模型接口层(get_nav/summarize/monthly/yearly/signal)
│   ├── precision_strategy.py / aggressive_v4.py / blend_v4.py / ...
│   └── data/                # 行情/因子原始CSV
├── scripts/
│   ├── feed.py              # ★同源接口构建器: 回测输出 -> data/*.json + bundle.js
│   ├── sync_daily.py        # ★每日同步编排(6步+指纹幂等+失败回退)
│   ├── check_freshness.py   # 停更巡检(一行中文汇报)
│   └── check_deploy.py      # 部署一致性校验
├── data/                    # ★看板同源接口(meta/nav/overview/monthly/yearly/signal/drawdown/audit/bundle.js)
├── tests/
│   ├── test_strategies.py   # 三策略基线对齐 + 无前视 + 双超校验(8项)
│   └── test_interface.py    # 数据接口契约(5项)
├── index.html               # ★看板页面(纯前端, 红涨绿跌, #monthly月度热力图)
├── .github/workflows/
│   ├── daily_sync.yml       # 每日06:00同步 + 回归测试 + 提交 + 触发部署
│   ├── deploy_pages.yml     # 发布 index.html + data/ 到 Pages
│   └── watchdog.yml         # 每4小时巡检, 超26h自动重启同步链
└── DESIGN.md                # 工程开发文档
```

## 三、本地运行

```bash
cd gv_nav
pip install -r requirements.txt

# 1) 重建全部数据接口(零网络)
python3.11 scripts/sync_daily.py --mode snapshot --force

# 2) 回归测试(13项)
python3.11 -m unittest discover -s tests -p 'test_*.py' -v

# 3) 本地预览看板
python3.11 -m http.server 8765
# 浏览器打开 http://localhost:8765/index.html
# (也可直接双击 index.html, bundle.js 已内联数据)
```

## 四、部署到 GitHub Pages（自动）

1. 将本目录作为仓库推送到 GitHub（或并入现有仓库的 `gv_nav/` 子目录并相应调整 workflow 路径）。
2. 仓库 Settings → Pages → Source 选 **GitHub Actions**。
3. 三个 workflow 自动生效：
   - **daily_sync.yml**：每日 UTC 22:00（北京06:00）抓数→回放→生成接口→回归测试→提交→触发部署。数据指纹未变则幂等 skipped。
   - **deploy_pages.yml**：只发布 `index.html` + `data/`，不含策略源码与行情快照。
   - **watchdog.yml**：每4小时巡检，距上次同步超26小时判定停摆，自动下发重启指令。
4. 看板地址：`https://<用户名>.github.io/<仓库名>/`。

## 五、更新数据的方式

- **自动**：每日定时同步（默认）。
- **手动**：GitHub Actions 页面 → `每日同步` workflow → Run workflow，可选 mode=live/snapshot、force。
- **本地**：`python3.11 scripts/sync_daily.py --mode live --force`。

同步失败时自动回退：保留上一版接口，审计日志记录 `status=fallback`，如实披露，不编造数据。

## 六、数据接口契约

看板只 `fetch data/*.json`（或读 `bundle.js`），不含任何硬编码数据：

| 接口 | 内容 |
|------|------|
| `meta.json` | schema/版本/区间/as_of/数据指纹/params/同步状态 |
| `nav.json` | 三策略日频净值 + dates |
| `overview.json` | 三策略核心指标(年化/回撤/夏普/卡玛/累计) |
| `monthly.json` | 月度收益矩阵(真实净值计算, 热力图用) |
| `yearly.json` | 分年收益/回撤/波动/夏普/卡玛 |
| `signal.json` | 最新 regime/目标仓位/过热熔断状态 |
| `drawdown.json` | 组合版回撤水面序列 |
| `audit.json` | 最近60条同步审计 |

## 七、免责声明

历史回测不代表未来收益，不构成投资建议。2019 年前价值腿用 3.5% 无风险收益代理，是对 ETF(512890) 上市前数据缺失的合理修复，属模拟假设。
