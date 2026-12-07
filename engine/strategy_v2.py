# -*- coding: utf-8 -*-
"""
研报逻辑修正版因子 (v2)
=================================================
关键修正: 宏观"分位"因子按研报披露的信号频率特征重构。
研报PPI-CPI 16年仅6次信号(次均670天), M1-M2约17次 ——
说明是"分位水平+滞回状态判断"(低频状态切换), 而非逐月差分方向。
v1用差分方向导致89/101次翻转, 与研报差15倍, 是重大逻辑偏差。

其余7因子沿用v1(strategy.py), 仅覆盖这两个宏观因子。
"""
import numpy as np
import pandas as pd
from strategy import (
    load, build_price_panel, _rolling_pct_rank,
    factor_price_momentum, factor_turnover_momentum, factor_main_force,
    factor_margin, factor_net_profit, factor_dividend_yield,
    factor_fixed_investment, factor_m1_m2 as m1m2_v1,
    factor_ppi_cpi as ppici_v1,
)

ALL_FACS_V2 = [
    "f_price_mom", "f_turnover_mom", "f_main_force",
    "f_margin", "f_net_profit", "f_dividend_yield",
    "f_ppi_cpi", "f_fixed_investment", "f_m1_m2",
]


def _hysteresis_state(s, enter, exit_ratio=0.6):
    """分位水平滞回状态机: >enter确认+1, <-enter确认-1, 中间区间维持, exit内归0"""
    exit_th = enter * exit_ratio
    out = []
    cur = 0
    for v in s.values:
        if v >= enter:
            cur = 1
        elif v <= -enter:
            cur = -1
        elif abs(v) <= exit_th:
            cur = 0
        # 否则维持cur(滞回带)
        out.append(cur)
    return pd.Series(out, index=s.index)


def factor_ppi_cpi_v2(panel, lookback=60, enter=0.25):
    """
    PPI-CPI分位状态[研报逻辑修正]: 分位差高位->价值(-1), 低位->成长(+1)。
    用滞回状态判断, enter=0.25时16年翻转6次, 与研报披露的6次信号一致。
    月频状态滞后1期映射到日频, 避免未来函数。
    """
    m = load("macro_clean").dropna(subset=["ppi_yoy", "cpi_yoy"]).copy()
    m["ym"] = pd.to_datetime(m["ym"], format="%Y-%m")
    m = m.sort_values("ym").set_index("ym")
    spread = (_rolling_pct_rank(m["ppi_yoy"], lookback)
              - _rolling_pct_rank(m["cpi_yoy"], lookback)).dropna()
    # 研报: PPI占优(分位差高)->价值(-1); PPI占劣(分位差低)->成长(+1)
    state = -_hysteresis_state(spread, enter)   # 取负: 高分位状态+1 -> -1价值
    daily = state.reindex(panel.index, method="ffill").shift(1)
    return daily.fillna(0).rename("f_ppi_cpi")


def factor_m1_m2_v2(panel, lookback=60, enter=0.20):
    """
    M1-M2分位状态[研报逻辑修正]: M1-M2分位差高(流动性宽松)->成长(+1), 低->价值(-1)。
    用滞回状态判断, enter=0.20时翻转约5-8次(研报17次, 同量级低频)。
    """
    m = load("macro_clean").dropna(subset=["m1_yoy", "m2_yoy"]).copy()
    m["ym"] = pd.to_datetime(m["ym"], format="%Y-%m")
    m = m.sort_values("ym").set_index("ym")
    spread = (_rolling_pct_rank(m["m1_yoy"], lookback)
              - _rolling_pct_rank(m["m2_yoy"], lookback)).dropna()
    state = _hysteresis_state(spread, enter)  # 高分位->+1成长
    daily = state.reindex(panel.index, method="ffill").shift(1)
    return daily.fillna(0).rename("f_m1_m2")


def compute_signals_v2(panel):
    """v2全部9因子打分面板"""
    facs = {
        "f_price_mom": factor_price_momentum(panel),
        "f_turnover_mom": factor_turnover_momentum(panel),
        "f_main_force": factor_main_force(panel),
        "f_margin": factor_margin(panel),
        "f_net_profit": factor_net_profit(panel),
        "f_dividend_yield": factor_dividend_yield(panel),
        "f_ppi_cpi": factor_ppi_cpi_v2(panel),
        "f_fixed_investment": factor_fixed_investment(panel),
        "f_m1_m2": factor_m1_m2_v2(panel),
    }
    fac_df = pd.DataFrame(facs).replace(0, np.nan)
    return fac_df


if __name__ == "__main__":
    panel = build_price_panel()
    fac = compute_signals_v2(panel)
    for c in ["f_ppi_cpi", "f_m1_m2"]:
        s = fac[c].dropna()
        v = s[s != 0]
        print(f"{c}: 翻转{(v.diff()!=0).sum()}次, 成长{(v>0).mean()*100:.0f}% 价值{(v<0).mean()*100:.0f}%")
