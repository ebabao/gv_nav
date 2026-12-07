# -*- coding: utf-8 -*-
"""
严格无前视框架 —— 统一的 T+1 执行基座
================================================
信号在信号日收盘后算出, 下一个交易日才生效吃收益。
- regime_blend/_weekly_state 内部已 shift(1): regime[t] = 截至 t-1 的状态 -> 吃 t 收益 = T+1 (干净)
- 闸门仓位 PP 是周频(周五算), ffill 后需再 shift(1): 周五信号下周一生效 (干净)
- 断路器基于自身净值高水位, 触发后 next-day 执行

本框架作为所有无前视优化的统一基座, 避免审计脚本的重复滞后问题。
"""
import numpy as np, pandas as pd
from strategy import build_price_panel
from strategy_v2 import compute_signals_v2
from backtest import calc_etf_returns, COMM, SLIP
from precision_strategy import build_precision_position
import aggressive_v3 as v3

PANEL = build_price_panel()
FAC = compute_signals_v2(PANEL)
RET0 = calc_etf_returns(PANEL)
DA = PANEL.index
PP = build_precision_position(PANEL, FAC, RET0)

# 收益腿
GR = RET0['growth_leg'].fillna(0)
CASH = pd.Series(0.035/244, index=DA)
VR = RET0['div'].fillna(CASH)   # 现金避险修复(合法,非前视)

# ---- 干净的仓位信号(各滞后1个交易日, 不重复shift) ----
GP_RAW = PP.reindex(DA, method='ffill').fillna(0)   # 闸门仓位ffill到日频
GP_CLEAN = GP_RAW.shift(1).fillna(0)                # 周五信号 -> 下周一生效

def metrics(nav):
    rr = nav.pct_change().dropna(); y = len(rr)/244
    tot = nav.iloc[-1]-1
    ann = (1+tot)**(1/y)-1
    mdd = (nav/nav.cummax()-1).min()
    vol = rr.std()*np.sqrt(244)
    shp = (rr.mean()*244)/vol if vol>0 else 0
    return tot, ann, mdd, shp

def run(reg_s, gp_s, cb_dd=-0.12, cb_days=10,
        start='2011-01-01', end='2026-12-04',
        use_cash_escape=True, verbose=False):
    """严格T+1回测: reg_s/gp_s 均为截至当日收盘可得, 吃当日收益需已滞后1日"""
    btd = DA[(DA>=pd.Timestamp(start))&(DA<=pd.Timestamp(end))]
    regd = reg_s.reindex(DA).fillna(0)
    gpd = gp_s.reindex(DA).fillna(0)
    vr = VR if use_cash_escape else RET0['div'].fillna(0)
    nav=1.0; peak=1.0; cb_end=-1; navs=[]; prev=0.0; bull_n=0; sw=0
    for j,dt in enumerate(btd):
        if j<=cb_end:
            w=0.0
        else:
            isbull = regd.loc[dt]==1
            base = 1.0 if isbull else float(gpd.loc[dt])
            w = base
            if isbull: bull_n+=1
        ar = w*GR.loc[dt] + (1-w)*vr.loc[dt]
        tr = abs(w-prev)
        nav *= (1+ar - tr*(COMM+SLIP))
        if tr>0.3: sw+=1
        prev=w
        if nav>peak: peak=nav
        if nav/peak-1<=cb_dd and j>cb_end:
            cb_end=j+cb_days; peak=nav
        navs.append(nav)
    nv=pd.Series(navs,index=btd)
    tot,ann,mdd,shp=metrics(nv)
    if verbose:
        print(f'累计{tot*100:.0f}% 年化{ann*100:.2f}% 回撤{mdd*100:.1f}% 夏普{shp:.2f} 牛天{bull_n} 切换{sw}')
    return dict(total=tot,ann=ann,mdd=mdd,sharpe=shp,nav=nv,bull_n=bull_n,sw=sw)


if __name__=='__main__':
    print('='*90)
    print('严格 T+1 基线诊断 (regime已shift1, gp额外shift1, 无重复滞后)')
    print('='*90)
    reg = v3.REGIME   # 内部已shift1, 干净
    print('regime判据额外滞后检验(配合干净gp):')
    for lag in [0,1,2]:
        r = run(reg.shift(lag).fillna(0) if lag>0 else reg, GP_CLEAN, verbose=False)
        print(f'  reg滞后{lag}日: 年化{r["ann"]*100:.2f}% 回撤{r["mdd"]*100:.1f}% 夏普{r["sharpe"]:.2f}')
    print()
    print('执行时点对照:')
    r0 = run(reg, GP_RAW, verbose=False)   # gp当日(前视)
    print(f'  gp当日(前视):      年化{r0["ann"]*100:.2f}% 回撤{r0["mdd"]*100:.1f}%')
    r1 = run(reg, GP_CLEAN, verbose=False) # gp T+1
    print(f'  gp T+1(干净):      年化{r1["ann"]*100:.2f}% 回撤{r1["mdd"]*100:.1f}%')
    print()
    print('现金避险修复贡献:')
    r2 = run(reg, GP_CLEAN, use_cash_escape=False, verbose=False)
    print(f'  无现金修复:        年化{r2["ann"]*100:.2f}%')
    print(f'  有现金修复:        年化{r1["ann"]*100:.2f}%')
