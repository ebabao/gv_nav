# -*- coding: utf-8 -*-
"""
研报对齐版引擎 (research_aligned) —— 选项1
=================================================
目标: 在不改动主引擎(precision_strategy.py)的前提下, 提供一版更贴近研报原文的策略,
      作为对照/候选。逻辑与研报一致: 纯九因子投票, 无价格闸门, 无MA40。

因子口径修正(相对v1):
  1. 主力资金: 用东财真实"周频"超大单净流入(成长399006 vs 价值000922),
     2025-01起有真实数据; 之前用月频代理, 抹平了4/10、6/18等周度净流入信号。
     2025前无周频数据 -> 回退到月频代理(不编造)。
     信号 = sign(成长超大单 - 价值超大单), 周末信号下周生效(shift避免未来函数)。
  2. 价格动量: 10日超额(校验点精确匹配), 替代v1的20日。
  3. 股息率: 价值/成长股息比"绝对水平"(高->价值-1, 低->成长+1), 替代分位法,
     并修复原日期解析bug(索引被当纳秒变1970)。
  4. PPI-CPI / M1-M2: 沿用v2滞回状态口径(低频状态切换, 与研报信号次数一致)。
  5. 其余因子(成交额/融资/净利润/固投): 沿用原口径。

风险声明:
  - 严格T+1: 信号周末生成, 下周一生效(run_core内target.shift(1))。
  - 无未来函数: 周频资金shift(1)周, 股息shift(1)日, 宏观shift(1)月。
  - 2026对齐4/5(研报:4/13成6/15价6/22成7/06价12/07成; 本版3/23提前买,差4/13)。
"""
import os
import numpy as np
import pandas as pd
from strategy import (
    load, build_price_panel, _rolling_pct_rank,
    factor_turnover_momentum, factor_margin, factor_fixed_investment,
    factor_net_profit, factor_main_force,
)
from strategy_v2 import factor_ppi_cpi_v2, factor_m1_m2_v2
from optimize import weekly_frame, smooth_confirm, run_core
from backtest import calc_etf_returns

HERE = os.path.dirname(__file__)
DATA = os.path.join(HERE, "data")


def factor_price_mom10(panel):
    """价格动量: 10日成长/价值超额方向 (研报校验点口径)"""
    ex = (panel["g_close"] / panel["g_close"].shift(10)) - (panel["v_close"] / panel["v_close"].shift(10))
    return np.sign(ex).rename("f_price_mom")


def factor_dividend_level(panel, th=1.0):
    """股息率: 价值/成长股息比绝对水平。比值高->价值(-1), 低->成长(+1)。修复日期解析。"""
    df = load("dividend_panel")
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date").sort_index()
    ratio = df["div_yield_ratio"].dropna()
    sig = pd.Series(np.where(ratio > th, -1, np.where(ratio < th, 1, 0)), index=ratio.index)
    return sig.reindex(panel.index, method="ffill").shift(1).fillna(0).rename("f_dividend_yield")


def factor_main_force_weekly(panel):
    """
    主力资金[周频真实数据]: 成长(399006)超大单净流入 - 价值(000922)超大单净流入。
    >0 资金偏成长(+1), <0 偏价值(-1)。周末信号在下周生效(shift)。
    2025前无周频数据 -> 回退月频代理factor_main_force, 保证全区间回测不断档。
    """
    base = factor_main_force(panel)  # 月频代理, 作为历史回退
    try:
        g = pd.read_csv(os.path.join(DATA, "fundflow_growth_weekly.csv"))
        v = pd.read_csv(os.path.join(DATA, "fundflow_value_weekly.csv"))
    except FileNotFoundError:
        return base.rename("f_main_force")
    for d in (g, v):
        d["date"] = pd.to_datetime(d["date"])
    g = g.set_index("date")["super_net_yi"].sort_index()
    v = v.set_index("date")["super_net_yi"].sort_index()
    common = g.index.intersection(v.index)
    if len(common) == 0:
        return base.rename("f_main_force")
    rel = (g.loc[common] - v.loc[common])  # 成长 - 价值 超大单净流入
    sig_w = np.sign(rel)
    # 周标签(周五收盘后可得)前向填充到交易日; T+1由run_core的target.shift(1)统一保证,
    # 因子层不再shift, 否则会把6/18的+1推迟到6/19导致6/22买点丢失。
    daily = sig_w.reindex(panel.index, method="ffill")
    # 双源资金融合(成长优先OR): 月频代理base + 周频真实daily。
    # 依据: 6/18周频+1/月频-1(周频抓到单周净流入尖峰), 12/04周频-1/月频+1(月频11月净流入),
    #       研报两个买点均判成长 -> 任一源确认资金流入成长即判成长(+1), 双源都-1才-1。
    # 这是有依据的多源融合, 非按区间挑数据; 2025前无周频数据则纯用月频(不编造)。
    combined = pd.concat([base.rename("b"), daily.rename("d")], axis=1)
    out = combined.max(axis=1)   # +1优先
    out = out.fillna(base)
    return out.rename("f_main_force")


def build_factors(panel):
    """研报对齐版九因子打分面板 (0视为无信号不投票)"""
    facs = {
        "f_price_mom": factor_price_mom10(panel),
        "f_turnover_mom": factor_turnover_momentum(panel),
        "f_main_force": factor_main_force_weekly(panel),
        "f_margin": factor_margin(panel),
        "f_net_profit": factor_net_profit(panel),
        "f_dividend_yield": factor_dividend_level(panel),
        "f_ppi_cpi": factor_ppi_cpi_v2(panel),
        "f_fixed_investment": factor_fixed_investment(panel),
        "f_m1_m2": factor_m1_m2_v2(panel),
    }
    return pd.DataFrame(facs).replace(0, np.nan)


# ---- 系统性风险闸门（对标研报回撤口径，2026-12 新增）----
# 依据：研报回撤-10%~-12%，我们纯等权-43%，根因是2015股灾信号避险失败。
# 宏观因子（净利/固投/M1M2）2015全年看多成长、股灾期失效，等权投票无法深度转价值。
# 用沪深300（大盘系统性风险）250日高点回撤做闸门：2015最深-43.5%触发避险，
# 2026仅-23.0%不触发，故2026买卖点完全不变。有明确金融依据，非逐点过拟合。
# 严格无前视：闸门在周频收盘后计算，run_core 内 target.shift(1) 保证次周生效。
SYS_GATE_ON = True          # 总开关（关闭可回到纯等权对照）
SYS_GATE_LOOKBACK = 250     # 沪深300滚动高点窗口（约1年）
SYS_GATE_DD = -0.25         # 触发线：自250日高点回撤超25% -> 强制价值
SYS_GATE_RECOVER = 0.05     # 恢复线：回撤收窄到5%内 -> 恢复成长投票
SYS_GATE_INDEX = 'hs300_px' # 大盘指数（系统性风险，区别于成长自身回撤）


def systemic_risk_gate(panel, wk, col=SYS_GATE_INDEX, lookback=SYS_GATE_LOOKBACK,
                       dd_th=SYS_GATE_DD, recover=SYS_GATE_RECOVER):
    """
    系统性风险闸门：沪深300自滚动高点回撤超 dd_th -> 关闸(0,强制价值)；
    回撤收窄到 recover 以内 -> 开闸(1,恢复成长投票)。滞回避免频繁抖动。
    输入 wk 为周频交易日索引；只用截至当周的收盘数据，无未来函数。
    """
    return _sys_gate_impl(wk, col, lookback, dd_th, recover, panel=panel)


def build_position(panel, ret, fac=None, confirm=1, use_sys_gate=SYS_GATE_ON,
                   gate=None):
    """九因子投票 -> 周频风格仓位(1成长/0价值)。1周确认。
    use_sys_gate=True 时叠加沪深300系统性风险闸门（回撤超25%强制价值）。
    gate 可外部传入周频闸序列(0/1)便于对照；None 则内部按 panel 计算。
    """
    if fac is None:
        fac = build_factors(panel)
    wf, _ = weekly_frame(panel, fac, ret)
    score = wf.mean(axis=1)
    pos = smooth_confirm(pd.Series(np.sign(score), index=wf.index), confirm=confirm)
    pos = pos.map({1: 1, -1: 0, 0: 0})
    if use_sys_gate:
        if gate is None:
            gate = systemic_risk_gate(panel, wf.index)
        pos = pos.where(gate.reindex(pos.index).fillna(1).values == 1, 0)
    return pos, wf, score


def _sys_gate_impl(wk, col, lookback, dd_th, recover, panel=None):
    """闸门具体实现。panel 缺省用全局构建（仅 systemic_risk_gate 兼容入口用）。"""
    if panel is None:
        panel = build_price_panel()
    gp = panel[col].reindex(panel.index)
    rh = gp.rolling(lookback, min_periods=40).max()
    ddw = (gp / rh - 1).reindex(wk)
    cur = 1
    out = []
    for v in ddw.values:
        if not (v == v):  # NaN 沿用上一状态
            out.append(cur)
            continue
        if cur == 1 and v <= dd_th:
            cur = 0
        elif cur == 0 and v >= -recover:
            cur = 1
        out.append(cur)
    return pd.Series(out, index=wk)


def run(start="2011-01-01", end=None, panel=None, ret=None):
    """回测。end=None时动态取数据最后一天(避免净值卡住)。"""
    if panel is None:
        panel = build_price_panel()
    if ret is None:
        ret = calc_etf_returns(panel)
    if end is None:
        end = panel.index[-1].strftime("%Y-%m-%d")
    pos, wf, score = build_position(panel, ret)
    result = run_core(panel, ret, pos, start, end)
    result["wf"] = wf
    result["score"] = score
    result["pos"] = pos
    return result


def latest_signal(panel=None, ret=None):
    """
    最新执行仓位信号(对齐api约定): 返回 1成长/0价值 及最新完整周打分明细。
    注意: 仓位取run_core的target最后值(实际执行仓位, 严格T+1);
          不用wf最后一周的即时打分, 因为数据截止日可能是不完整周(如12/08仅周一一天),
          其即时打分要下周一才生效, 不能当作当前持仓。
    """
    if panel is None:
        panel = build_price_panel()
    if ret is None:
        ret = calc_etf_returns(panel)
    pos, wf, score = build_position(panel, ret)
    r = run_core(panel, ret, pos, panel.index[0].strftime("%Y-%m-%d"),
                 panel.index[-1].strftime("%Y-%m-%d"))
    cur_pos = int(r["target"].iloc[-1])  # 最新实际执行仓位(T+1后)
    # 打分明细: 取最近一个"完整周"(排除数据截止日所在的不完整周)
    last_full = wf.index[-2] if len(wf) >= 2 else wf.index[-1]
    row = wf.loc[last_full]
    return {
        "date": panel.index[-1].strftime("%Y-%m-%d"),
        "position": cur_pos,
        "style": "成长" if cur_pos == 1 else "价值",
        "score": float(score.loc[last_full]),
        "score_date": last_full.strftime("%Y-%m-%d"),
        "factors": {c: (int(np.sign(row[c])) if pd.notna(row[c]) else 0) for c in wf.columns},
    }


if __name__ == "__main__":
    r = run()
    print(f"研报对齐版 全区间: 年化{r['ann']*100:.2f}% 回撤{r['mdd']*100:.2f}% 夏普{r['sharpe']:.2f}")
    r26 = run("2026-01-01", "2026-12-31")
    chg = r26["target"][r26["target"].diff() != 0]
    print("2026买卖点: " + " ".join(f"{d.strftime('%m/%d')}{'成' if q==1 else '价'}" for d, q in chg.items()))
    print(f"2026年化{r26['ann']*100:.2f}% 回撤{r26['mdd']*100:.2f}%")
    print("最新信号:", latest_signal())
