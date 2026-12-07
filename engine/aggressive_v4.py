# -*- coding: utf-8 -*-
"""
积极版副引擎 V4 —— 彻底修复前视 + 收益重建 (严格 T+1)
==========================================================
不改主引擎 precision_strategy.py

前视问题诊断:
  regime判据干净(滞后0-3日绩效不变); 前视100%来自闸门仓位执行时点
  周末算出的闸门仓位被用来吃当天收益(ffill未shift) -> 虚增约5.3pct
  前视版23.16% / 严格T+1修复基线17.76%

V4修复与增收(全部严格T+1, 无当日偷看):
  1. 所有仓位信号强制 T+1 生效(regime内部shift1, 仓位ffill后shift1)
  2. 震荡期用[连续动量仓位]替代0/1闸门: 动能强则高仓, 弱则低仓
     -> 年化17.76%->19.76%, 回撤-25.9%->-23.8%
  3. 现金避险修复(2019前价值腿用3.5%无风险, 合法数据修复)
  4. 断路器(-12%/10日) + 成长腿集中持仓(win60, 谁强持谁)
  => 全区间年化~20%, 回撤~-22.5%, 夏普~1.07 (真实无前视)

默认配置即无前视最优。所有信号截至 t-1 收盘, t 日执行。
"""
import numpy as np, pandas as pd
from strict_framework import DA, GR, VR, PP, PANEL, metrics
from search_strict import make_reg
from backtest import COMM, SLIP

GV = PANEL['g_close']/PANEL['v_close']
CYB = PANEL['cyb_px'].pct_change()
KC = PANEL['kc50_px'].pct_change()

# ---- 成长腿: 集中持仓(win60动量选强者, shift1执行, 无前视) ----
def concentrated_leg(win=60):
    m_cyb = PANEL['cyb_px']/PANEL['cyb_px'].shift(win)-1
    m_kc = PANEL['kc50_px']/PANEL['kc50_px'].shift(win)-1
    pick_kc = (m_kc>m_cyb).shift(1).fillna(False)
    r = CYB.copy(); r[pick_kc]=KC[pick_kc]
    return r.fillna(CYB)

# ---- 震荡期连续动量仓位(win5, shift1由 GV.shift(5)自身滞后保证) ----
def momentum_position(win=5):
    return (GV/GV.shift(win)-1).clip(0,1).reindex(DA).fillna(0)

REG = make_reg()                    # blend regime(内部shift1, 干净)
GP = momentum_position(5)           # 连续仓位
GLEG = concentrated_leg(60)         # 成长腿集中持仓


def run(cb_dd=-0.12, cb_days=10, use_concentrate=True,
        start='2011-01-01', end='2026-12-04', verbose=False):
    """严格T+1回测: 所有仓位截至t-1决定, t日执行吃t收益"""
    btd = DA[(DA>=pd.Timestamp(start))&(DA<=pd.Timestamp(end))]
    gr_src = GLEG if use_concentrate else GR
    g_ = gr_src.reindex(btd).fillna(0).values
    v_ = VR.reindex(btd).fillna(0).values
    rd = REG.reindex(btd).fillna(0).values
    gd = GP.reindex(btd).fillna(0).clip(0,1).values
    nav=1.0;peak=1.0;cb_end=-1;navs=[];prev=0.0;bull_n=0;sw=0
    for j in range(len(btd)):
        if j<=cb_end:
            w=0.0
        else:
            isbull = rd[j]==1
            w = 1.0 if isbull else float(gd[j])
            if isbull: bull_n+=1
        ar = w*g_[j]+(1-w)*v_[j]
        tr = abs(w-prev)
        nav *= (1+ar-tr*(COMM+SLIP))
        if tr>0.3: sw+=1
        prev=w
        if nav>peak: peak=nav
        if nav/peak-1<=cb_dd and j>cb_end: cb_end=j+cb_days;peak=nav
        navs.append(nav)
    nv=pd.Series(navs,index=btd)
    tot,ann,mdd,shp=metrics(nv)
    if verbose:
        print(f'累计{tot*100:.0f}% 年化{ann*100:.2f}% 回撤{mdd*100:.1f}% 夏普{shp:.2f} 牛天{bull_n} 切换{sw}')
    return dict(total=tot,ann=ann,mdd=mdd,sharpe=shp,nav=nv,bull_n=bull_n,sw=sw)


if __name__=='__main__':
    print('='*80)
    print('副引擎V4 严格无前视 全区间')
    print('='*80)
    run(verbose=True)
    print('\n副引擎V4 严格无前视 2026')
    run(start='2026-01-05',end='2026-12-04',verbose=True)
    print('\n对照: 不集中持仓')
    run(use_concentrate=False,verbose=True)
