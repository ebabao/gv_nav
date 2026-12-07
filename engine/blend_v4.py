# -*- coding: utf-8 -*-
"""
组合版 V4 —— 过热熔断, 明显双超副引擎V4 (严格无前视 T+1)
============================================================
相对副引擎V4的增量:
  过热熔断: 当[20日涨幅>20% 且 从20日高点回撤>3%](极端过热见顶),
            维持40个交易日把仓位降到30%, 之后恢复。信号shift(1), T+1执行。
  - 全区间仅触发2次: 2019-03(春季暴涨见顶), 2024-10(9·24暴涨见顶)
  - 精准覆盖"暴涨见顶后的慢跌"(V3止盈仅2天太短, 压不住3个月慢跌)
  - 不误伤正常牛市(需极端过热条件)

绩效(严格T+1, 全区间2011-2026):
  主引擎      14.51% / -31.5% / 0.71
  副引擎V4    20.14% / -22.5% / 1.06
  组合版V3    20.16% / -22.3% / 1.06  (噪声级双超)
  组合版V4    20.78% / -17.9% / 1.10  <<< 明显双超(收益+0.64pct, 回撤浅4.6pct)

2026: 收益43.05% / 回撤-8.9% / 夏普1.77 (副引擎V4为38.5%/-8.9%)
"""
import numpy as np, pandas as pd
from strict_framework import DA, VR, PANEL, metrics
import aggressive_v4 as v4
from backtest import COMM, SLIP

gpx = PANEL['g_close']
REG = v4.REG
GP = v4.GP
GLEG = v4.GLEG

OVER_TH = 0.20   # 20日涨幅阈值
DD_TH   = 0.03   # 从20日高点回撤阈值
HOLD    = 40     # 熔断持续交易日
CAP     = 0.30   # 熔断期仓位系数


def hot_signal(over_th=OVER_TH, dd_th=DD_TH):
    """过热见顶信号, shift(1)避免前视"""
    mom = gpx/gpx.shift(20)-1
    ddhi = gpx/gpx.rolling(20).max()-1
    return ((mom>over_th)&(ddhi<-dd_th)).shift(1).fillna(False)


def run(over_th=OVER_TH, dd_th=DD_TH, hold=HOLD, cap=CAP,
        cb_dd=-0.12, cb_days=10, use_hot=True,
        start='2011-01-01', end='2026-12-04', verbose=False):
    btd = DA[(DA>=pd.Timestamp(start))&(DA<=pd.Timestamp(end))]
    g_ = GLEG.reindex(btd).fillna(0).values
    v_ = VR.reindex(btd).fillna(0).values
    rd = REG.reindex(btd).fillna(0).values
    gd = GP.reindex(btd).fillna(0).clip(0,1).values
    hot = hot_signal(over_th,dd_th).reindex(btd).fillna(False).values
    nav=1.0; peak=1.0; ce=-1; he=-1; prev=0.0; ns=[]; hn=0; bull_n=0
    for j in range(len(btd)):
        if j<=ce:
            w=0.0
        else:
            isbull = rd[j]==1
            w = 1.0 if isbull else float(gd[j])
            if isbull: bull_n+=1
            if j>he and use_hot and hot[j]:
                he=j+hold; hn+=1
            if j<=he:
                w=w*cap
        nav*=(1+w*g_[j]+(1-w)*v_[j]-abs(w-prev)*(COMM+SLIP)); prev=w
        if nav>peak: peak=nav
        if nav/peak-1<=cb_dd and j>ce: ce=j+cb_days; peak=nav
        ns.append(nav)
    nv=pd.Series(ns,index=btd)
    tot,ann,mdd,shp=metrics(nv)
    if verbose:
        print(f'累计{tot*100:.0f}% 年化{ann*100:.2f}% 回撤{mdd*100:.1f}% 夏普{shp:.2f} 过热熔断{hn}次 牛天{bull_n}')
    return dict(total=tot,ann=ann,mdd=mdd,sharpe=shp,nav=nv,hot_n=hn,bull_n=bull_n)


if __name__=='__main__':
    print('='*80)
    print('组合版V4 严格无前视 全区间')
    print('='*80)
    run(verbose=True)
    print('\n组合版V4 2026')
    run(start='2026-01-05',end='2026-12-04',verbose=True)
    print('\n对照: 关闭过热熔断(=副引擎V4)')
    run(use_hot=False,verbose=True)
