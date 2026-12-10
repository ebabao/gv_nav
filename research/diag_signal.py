# -*- coding: utf-8 -*-
"""逐因子诊断: 还原日频信号, 统计翻转次数, 对比研报锚点。
研报锚点(全区间2010-2026):
  价格动量186 成交额158 超大单86 融资147 净利润33 股息32 PPI6 固投99 M1M2 17
  等权综合114(次均35天) 动态赋权115(次均35天)
"""
import sys, os
sys.path.insert(0, '/workspace/gv_rotation/gv_nav/engine')
os.chdir('/workspace/gv_rotation/gv_nav/engine')
import numpy as np, pandas as pd
import research_aligned as ra
from strategy import build_price_panel, factor_turnover_momentum, factor_margin, \
    factor_fixed_investment, factor_net_profit, factor_main_force
from strategy_v2 import factor_ppi_cpi_v2, factor_m1_m2_v2
from backtest import calc_etf_returns

panel = build_price_panel()
fac = ra.build_factors(panel)

# 研报锚点
anchor = {
    'f_price_mom': 186, 'f_turnover_mom': 158, 'f_main_force': 86,
    'f_margin': 147, 'f_net_profit': 33, 'f_dividend_yield': 32,
    'f_ppi_cpi': 6, 'f_fixed_investment': 99, 'f_m1_m2': 17,
}

def switches(raw):
    """信号翻转次数: 0视为延续, 只统计 +-1 之间的方向切换"""
    s = raw.replace(0, np.nan).ffill().fillna(0)
    s = s[s != 0]
    if len(s) == 0:
        return 0
    return int((s.diff().fillna(0) != 0).sum())

def weekly_switches(raw, panel):
    """周频降采样后翻转次数(模拟现有weekly_frame)"""
    wk = panel.index.to_series().groupby(
        [panel.index.isocalendar().year, panel.index.isocalendar().week]).tail(1).index
    w = raw.reindex(wk).replace(0, np.nan).ffill().fillna(0)
    w = w[w != 0]
    if len(w) == 0:
        return 0
    return int((w.diff().fillna(0) != 0).sum())

print("="*78)
print(f"{'因子':<22}{'研报次数':>8}{'日频翻转':>8}{'周频翻转':>8}{'首个有效':>12}{'覆盖率':>8}")
print("="*78)
for c, a in anchor.items():
    s = fac[c]
    daily_sw = switches(s)
    week_sw = weekly_switches(s, panel)
    sv = s.dropna()
    first = str(sv.index[0].date()) if len(sv) else 'NA'
    cov = len(sv)/len(s)*100
    print(f"{c:<22}{a:>8}{daily_sw:>8}{week_sw:>8}{first:>12}{cov:>7.1f}%")

print()
print("===等权合成信号次数(日频) ===")
# 研报: 每日9子策略等权聚合, >0成长 <0价值 =0延续
score = fac.mean(axis=1)  # 每日, NaN不参与
raw = np.sign(score)
print("日频等权翻转次数:", switches(raw))
print("周频等权翻转次数:", weekly_switches(raw, panel))
print()
print("===各因子日频取值分布===")
for c in anchor:
    print(f"  {c:<20}", fac[c].value_counts().to_dict())
