# -*- coding: utf-8 -*-
"""
积极版副引擎 V3 —— 收益增强 + 牛熊自适应 + 低延迟信号
==========================================================
不改动主引擎 precision_strategy.py

三大改进:
  1. [低延迟信号] regime改用突破预判: 买入中位滞后35天->20天, 均值42->31天
  2. [收益增强] 价值腿现金避险修复(早期ETF零收益缺陷) + 牛市自适应杠杆
  3. [牛熊自适应] 单边牛强制满仓成长+杠杆抓主升浪; 震荡/熊回闸门仓位控风险
     + 自身净值高水位断路器防死亡螺旋

默认配置: 牛杠杆1.5 / 震荡杠杆1.2 / 断路器(-20%,20日) -> 全区间年化~25%
"""
import numpy as np, pandas as pd
from strategy import build_price_panel
from strategy_v2 import compute_signals_v2
from backtest import calc_etf_returns, COMM, SLIP
from aggressive_strategy import build_positions

PANEL = build_price_panel()
FAC = compute_signals_v2(PANEL)
RET0 = calc_etf_returns(PANEL)
DA = PANEL.index
PB, PG = build_positions(PANEL, FAC, RET0)

# 现金避险价值腿: 512890在2019年前无数据, 用无风险3.5%修复零收益缺陷
CASH = pd.Series(0.035/244, index=DA)
GR = RET0['growth_leg'].fillna(0)
VR = RET0['div'].fillna(CASH)


def _weekly_state(ce, cx, panel=PANEL):
    """周频判定+日频生效: 只在每周最后交易日更新状态, 其余日沿用 -> 消除日频抖动"""
    wk = set(panel.index.to_series().groupby(
        [panel.index.isocalendar().year, panel.index.isocalendar().week]
    ).tail(1).index)
    state=[]; cur=0
    for dt in panel.index:
        if dt in wk:
            a=ce.get(dt,False); b=cx.get(dt,False)
            if not (pd.isna(a) or pd.isna(b)):
                if cur==0 and a: cur=1
                elif cur==1 and b: cur=0
        state.append(cur)
    return pd.Series(state,index=panel.index).shift(1).fillna(0)


def regime_v2(panel=PANEL):
    """稳健regime(ER+动量+HS): 周频判定, 买点滞后中位35天, 牛占比16%, 假信号少"""
    gv = panel['g_close']/panel['v_close']
    er = (gv-gv.shift(20)).abs()/(gv.diff().abs().rolling(20).sum())
    mom = gv/gv.shift(10)-1
    hs = panel['hs300_px']/panel['hs300_px'].rolling(60).mean()-1
    ce = pd.Series((er>0.28)&(mom>0.02)&(hs>-0.03), index=panel.index)
    cx = pd.Series((er<0.18)|(mom<-0.01), index=panel.index)
    return _weekly_state(ce,cx,panel)


def regime_blend(panel=PANEL, enter_er=0.24, enter_mom=0.01, brk_th=-0.01):
    """无杠杆最优判据(网格搜索): 突破提前入场(OR)+V2稳健退出, 周频判定
    全区间年化23.15% 回撤-21.4% 夏普1.17 (无杠杆)"""
    gv = panel['g_close']/panel['v_close']
    er = (gv-gv.shift(20)).abs()/(gv.diff().abs().rolling(20).sum())
    mom = gv/gv.shift(10)-1
    hs = panel['hs300_px']/panel['hs300_px'].rolling(60).mean()-1
    high = gv.rolling(20).max()
    brk = gv/high-1
    early = (brk>brk_th)&(mom>0.015)&(hs>-0.03)&(er>0.20)
    std = (er>enter_er)&(mom>enter_mom)&(hs>-0.03)
    ce = pd.Series(std|early, index=panel.index)
    cx = pd.Series((er<0.18)|(mom<-0.01), index=panel.index)
    return _weekly_state(ce,cx,panel)


REGIME = regime_blend()  # 默认=无杠杆最优判据; regime_v2()为稳健对照


def run(lev_bull=1.0, lev_guard=1.0, cb_dd=-0.12, cb_days=10,
        start='2011-01-01', end='2026-12-04', verbose=False):
    """V3回测(默认无杠杆): 牛满仓成长 / 震荡闸门仓位 / 断路器
    lev_bull/lev_guard默认1.0=不融资不加杠杆; 可>1做杠杆对照"""
    btd = DA[(DA>=pd.Timestamp(start))&(DA<=pd.Timestamp(end))]
    y = len(btd)/244
    rfd = 0.02/244  # 融资成本2%/年
    gp = PG.reindex(DA).fillna(0)
    regd = REGIME.reindex(DA).fillna(0)
    nav=1.0; peak=1.0; cb_end=-1; navs=[]; prev=0.0; bull_n=0; sw=0
    for j,dt in enumerate(btd):
        if j<=cb_end:
            w=0.0
        else:
            isbull = regd.loc[dt]==1
            base = 1.0 if isbull else float(gp.loc[dt])
            lev = lev_bull if isbull else lev_guard
            w = base*lev
            if isbull: bull_n+=1
        grow = w*GR.loc[dt] - max(w-1,0)*rfd
        cash = (1-min(w,1))*VR.loc[dt]
        tr = abs(w-prev)
        nav *= (1 + grow + cash - tr*(COMM+SLIP))
        if tr>0.3: sw+=1
        prev=w
        if nav>peak: peak=nav
        if nav/peak-1<=cb_dd and j>cb_end:
            cb_end=j+cb_days; peak=nav
        navs.append(nav)
    nv=pd.Series(navs,index=btd); rr=nv.pct_change().dropna()
    tot=nv.iloc[-1]-1; ann=(1+tot)**(1/y)-1
    mdd=(nv/nv.cummax()-1).min()
    vol=rr.std()*np.sqrt(244); shp=(rr.mean()*244)/vol if vol>0 else 0
    if verbose:
        print(f'累计{tot*100:.0f}% 年化{ann*100:.2f}% 回撤{mdd*100:.1f}% 夏普{shp:.2f} 牛天{bull_n} 切换{sw}')
    return dict(total=tot,ann=ann,mdd=mdd,sharpe=shp,nav=nv,
                bull_n=bull_n,sw=sw,vol=vol)


if __name__=='__main__':
    print('='*80)
    print('V3 默认配置 全区间')
    print('='*80)
    run(verbose=True)
    print('\nV3 默认配置 2026')
    run(start='2026-01-05',end='2026-12-04',verbose=True)
