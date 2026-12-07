# -*- coding: utf-8 -*-
"""统一严格T+1口径: 确认主引擎/副引擎基准, 作为组合版超越目标"""
import numpy as np, pandas as pd
from strict_framework import DA, GR, VR, PP, GP_CLEAN, PANEL, metrics
import aggressive_v4 as v4
from backtest import COMM, SLIP

BTD = DA[(DA>=pd.Timestamp('2011-01-01'))&(DA<=pd.Timestamp('2026-12-04'))]

def sim(gr, gp, cb_dd=None, cb_days=10, verbose=False):
    """统一T+1回测: gp已是可直接吃当日收益的干净仓位(截至t-1决定)"""
    g_=gr.reindex(BTD).fillna(0).values
    v_=VR.reindex(BTD).fillna(0).values
    w_=gp.reindex(BTD).fillna(0).clip(0,1).values
    nav=1.0;peak=1.0;cb_end=-1;navs=[];prev=0.0;sw=0
    for j in range(len(BTD)):
        w=0.0 if (cb_dd is not None and j<=cb_end) else float(w_[j])
        nav*=(1+w*g_[j]+(1-w)*v_[j]-abs(w-prev)*(COMM+SLIP));prev=w
        if abs(w-prev)>0.3:sw+=1
        if nav>peak:peak=nav
        if cb_dd is not None and nav/peak-1<=cb_dd and j>cb_end:cb_end=j+cb_days;peak=nav
        navs.append(nav)
    nv=pd.Series(navs,index=BTD);tot,ann,mdd,shp=metrics(nv)
    return dict(ann=ann,mdd=mdd,sharpe=shp,total=tot,sw=sw,nav=nv)

if __name__=='__main__':
    print('='*88)
    print('统一严格T+1口径 · 三方基准')
    print('='*88)
    print(f"{'引擎':<28}{'累计':>10}{'年化':>9}{'回撤':>9}{'夏普':>7}")
    # 主引擎: 闸门0/1仓位, 成长腿用GR(不集中)
    m=sim(GR,GP_CLEAN)
    print(f'{"主引擎(精准版·严格T+1)":<28}{m["total"]*100:>9.0f}%{m["ann"]*100:>8.2f}%{m["mdd"]*100:>8.1f}%{m["sharpe"]:>7.2f}')
    # 副引擎V4
    r4=v4.run(verbose=False)
    print(f'{"副引擎V4(无前视最优)":<28}{r4["total"]*100:>9.0f}%{r4["ann"]*100:>8.2f}%{r4["mdd"]*100:>8.1f}%{r4["sharpe"]:>7.2f}')
    print()
    print('组合版需同时超越: 年化 > %.2f%% 且 回撤浅于 %.1f%%'%(r4['ann']*100,r4['mdd']*100))
