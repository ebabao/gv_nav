# 工程开发文档 · 成长价值轮动策略模型接口与看板

## 0. 文档目的与范围

本文档描述三套策略研究成果的工程化落地：从研究脚本 → 统一模型接口 → 数据接口 → 看板 → 自动部署的完整链路。
覆盖：架构设计、接口契约、数据流、风控机制、部署方案、回归测试、运维巡检。
策略逻辑本身复用已交付脚本（`engine/` 下），**未改动任何策略代码**。

## 1. 需求与约束

| 项 | 约束 |
|----|------|
| 策略来源 | 主引擎精准版 / 副引擎V4积极版 / 组合版V4过热熔断（三套研究成果） |
| 口径 | 严格无前视 T+1：所有信号截至 t-1 收盘，t 日执行 |
| 不改策略 | 封装复用，不重写策略逻辑 |
| 看板参考 | `ebabao/sr-nav`，含 `#monthly` 月度收益热力图 |
| 数据同步 | 模型接口与看板数据每天自动同步 |
| 部署 | 参考 sr-nav：GitHub Actions + Pages 自动部署 |

## 2. 系统架构

```
[行情/因子CSV]  engine/data/
       │
       ▼
[统一模型接口]  engine/api.py ── get_nav / summarize / monthly_returns / yearly_stats / latest_signal
       │  (三策略严格T+1净值)
       ▼
[同步编排]  scripts/sync_daily.py ── 6步: 依赖检查→指纹→回放→生成→幂等→审计
       │
       ▼
[同源接口]  scripts/feed.py ──> data/{meta,nav,overview,monthly,yearly,signal,drawdown,audit}.json + bundle.js
       │
       ▼
[看板]  index.html ── fetch data/*.json (或 bundle.js) ── 7板块 + #monthly热力图
       │
       ▼
[部署]  daily_sync.yml → deploy_pages.yml → GitHub Pages
       │
       ▼
[运维]  watchdog.yml (每4h巡检, 停摆自动重启)
```

## 3. 三策略模型接口（engine/api.py）

### 3.1 接口清单

| 函数 | 输入 | 输出 | 说明 |
|------|------|------|------|
| `get_nav(strategy, start, end)` | 策略名 | 净值 Series | 单策略日频净值 |
| `get_all_nav(start, end)` | 区间 | dict[str→Series] | 三策略统一时间轴净值 |
| `summarize(nav)` | 净值 | dict | 年化/回撤/夏普/波动/卡玛/累计/期末 |
| `monthly_returns(nav, years)` | 净值 | dict[年→{月:收益}] | 月度热力图数据 |
| `yearly_stats(nav)` | 净值 | list[dict] | 分年统计 |
| `drawdown_series(nav)` | 净值 | list | 回撤水面 |
| `latest_signal()` | — | dict | 最新 regime/仓位/熔断状态 |

### 3.2 策略标识

- `main`：主引擎·精准版（闸门0/1，复刻研报买卖点）
- `aggressive`：副引擎V4·积极版（牛市满仓+连续动量仓位+集中持仓+断路器）
- `blend`：组合版V4·过热熔断（副引擎V4+过热熔断）

### 3.3 口径统一

三策略统一到严格 T+1：`get_all_nav` 对三策略 reindex 到同一时间轴（2011-01-04 ~ 2026-12-04，3867 个交易日）。
主引擎原接口不支持区间参数，在 api 层切片后重归一化到 1.0，与副/组合版区间回测口径一致。

## 4. 风控机制（副引擎V4 / 组合版V4）

| 机制 | 判据 | 作用 |
|------|------|------|
| 现金避险修复 | 2019前价值腿用3.5%无风险代理 | 补 512890 上市前零收益缺陷 |
| 牛市满仓 | regime=单边牛 → 100%成长 | 不被闸门减仓踏空 |
| 连续动量仓位 | 震荡期 GV/GV.shift(5)-1 clip(0,1) | 替代0/1闸门, 提升信号质量 |
| 集中持仓 | 创业板/科创50 谁60日动量强持谁 | 成长腿增强 |
| 断路器 | 净值回撤≤-12% → 空仓10日 | 打断死亡螺旋 |
| **过热熔断**（组合版独有） | 20日涨幅>20% 且 从20日高点回撤>3% → 降仓30%维持40日 | 精准覆盖暴涨见顶后慢跌 |

过热熔断全区间仅触发2次（2019-03 春季暴涨见顶、2024-10 9·24暴涨见顶），参数邻域平坦（hold 30-50、cap 0.25-0.35 结果稳定），样本外不衰减。

## 5. 数据流与接口契约

见 README §6 接口表。关键设计：
- **唯一转换器**：`feed.py` 是回测输出到看板接口的唯一转换路径，看板零硬编码数据。
- **bundle.js**：数据内联为 JS 变量，使 `file://` 直接打开也能显示（不受 CORS 限制）。
- **指纹幂等**：同步指纹由核心数据文件 size+mtime 聚合，未变化则 skipped，避免无谓提交。
- **失败回退**：依赖缺失/回放失败时保留上一版接口，审计记 `status=fallback`，如实披露。

## 6. 看板设计（index.html）

参考 sr-nav 的 9 板块锚点结构，本看板实现 7 板块：

| 锚点 | 板块 | 内容 |
|------|------|------|
| `#overview` | 绩效概览 | 三策略 KPI 卡片（年化/回撤/夏普/累计/期末） |
| `#equity` | 净值走势 | 三策略净值曲线（Canvas），区间切换 1/3/5年/全部 |
| `#pit` | 爬坑体验 | 组合版回撤水面（Canvas），-20%目标线 |
| `#monthly` | 月度收益 | 月度热力图，红涨绿跌，色深按幅度和映射 |
| `#yearly` | 年度表现 | 分年收益/回撤/波动/夏普/卡玛 |
| `#holdings` | 目标仓位 | 最新 regime/仓位/过热熔断状态 |
| `#about` | 策略说明 | 因子体系与风控机制说明 |

- 纯前端，无第三方 CDN 依赖（Canvas 原生绘制）。
- 红涨绿跌遵循 A 股习惯。
- 数据来自 `data/*.json` 或 `bundle.js`。

## 7. 自动部署方案（复用 sr-nav）

### 7.1 daily_sync.yml（每日同步）
- 触发：cron `0 22 * * *`（北京06:00）+ 手动 dispatch（mode/force）
- 步骤：checkout → Python3.11 → pip → sync_daily.py → **回归测试** → 停更巡检 → 提交 data/ → 触发部署
- 幂等：指纹未变跳过提交

### 7.2 deploy_pages.yml（Pages 部署）
- 触发：push（index.html/data/ 变更）或 dispatch
- 只发布 `index.html` + `data/`，不发布策略源码与行情快照

### 7.3 watchdog.yml（看门狗）
- 触发：cron `30 */4 * * *`（每4小时）
- 逻辑：距上次同步超26小时 → 判定停摆 → `gh workflow run daily_sync.yml` 自动重启
- 一行中文汇报写入 Actions 摘要

## 8. 回归测试

| 测试文件 | 用例 | 覆盖 |
|----------|------|------|
| test_strategies.py | 8 | 三策略基线对齐（防误改）+ 组合版双超 + 无前视长度一致 + 净值恒正无NaN + 月度/年度/信号接口 + 非法策略 |
| test_interface.py | 5 | 接口文件齐全且JSON合法 + meta schema + nav对齐 + overview一致性 + signal熔断次数 |

基线冻结值（严格T+1）：main 14.51%/-31.5%/0.71、aggressive 20.14%/-22.5%/1.06、blend 20.78%/-17.9%/1.10。

## 9. 运维要点

- 数据新鲜度：看板 footer 显示 as_of 与 bars；巡检脚本一行中文汇报（最新条目距今时长+动作）。
- 停摆判定阈值：26 小时（可 dispatch 调整）。
- 手动恢复：Actions → 每日同步 → Run workflow（force=true 强制重写）。
- 审计追溯：`data/audit.json` 保留最近60条同步记录（status/data_fp/as_of/steps/reason）。

## 10. 已知限制与免责声明

- 2019 前价值腿用 3.5% 无风险收益代理，属模拟假设（512890 上市前数据缺失的合理修复）。
- 过热熔断样本中仅触发2次，统计显著性有限，参数有经济逻辑但需持续样本外跟踪。
- 组合版 2026 收益高于研报是靠牛市满仓，非复刻研报买卖点。
- 历史回测不代表未来收益，不构成投资建议。
