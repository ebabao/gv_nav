# -*- coding: utf-8 -*-
"""上线前验证：第五组合·四引擎等权补回版（线上同源口径）
=====================================================================
用 api 现成的四引擎真实仓位（主/高配 hold + 副/组合复刻 w）等权平均,
统一套 calc_etf_returns 的成长/价值两腿算净值（与主引擎/高配版同源）。
对照研究 recover_final.py 的 S1 结论(2021-2026 ETF年化32.83%/回撤-16.02%/IR1.67)。
"""
import sys, os
BASE='/workspace/gv_rotation/gv_nav'
sys.path.insert(0,BASE+'/engine'); sys.path.insert(0,BASE+'/research'); os.chdir(BASE+'/engine')
import numpy as np, pandas as pd
import api, aggressive_v4 as v4, blend_v4 as b4
from strict_framework import DA, VR
from backtest import COMM, SLIP, calc_etf_returns
from strategy import build_price_panel

panel=build_price_panel(); IDX=panel.index
ret=calc_etf_returns(panel); rge=ret['growth_leg'].fillna(0); rve=ret['value_leg'].fillna(0)

S=pd.Timestamp(api.START_DEFAULT); E=pd.Timestamp(api.END_DEFAULT)
btd=DA[(DA>=S)&(DA<=E)]
def rebuild_w(kind):
    g_=v4.GLEG.reindex(btd).fillna(0).values
    v_=VR.reindex(btd).fillna(0).values
    rd=v4.REG.reindex(btd).fillna(0).values
    gd=v4.GP.reindex(btd).fillna(0).clip(0,1).values
    hot=b4.hot_signal().reindex(btd).fillna(False).values if kind=='blend' else None
    nav=1.0;peak=1.0;ce=-1;he=-1;prev=0.0;ws=[]
    for j in range(len(btd)):
        if j<=ce: w=0.0
        else:
            w=1.0 if rd[j]==1 else float(gd[j])
            if kind=='blend':
                if j>he and hot[j]: he=j+b4.HOLD
                if j<=he: w=w*b4.CAP
        ar=w*g_[j]+(1-w)*v_[j]; tr=abs(w-prev); nav*=(1+ar-tr*(COMM+SLIP))
        if nav>peak: peak=nav
        if nav/peak-1<=-0.12 and j>ce: ce=j+10; peak=nav
        ws.append(w); prev=w
    return pd.Series(ws,index=btd)

W=pd.DataFrame({
 'main':api._main_series()['hold'].reindex(IDX).fillna(0),
 'premium':api._premium_series()['hold'].reindex(IDX).fillna(0),
 'aggressive':rebuild_w('agg').reindex(IDX).fillna(0),
 'blend':rebuild_w('blend').reindex(IDX).fillna(0),
})
w_eq=W.mean(axis=1)
ar=(w_eq*rge+(1-w_eq)*rve).fillna(0)-w_eq.diff().abs().fillna(0)*(COMM+SLIP)
nav=(1+ar).cumprod()

def stat(mask):
    s=ar[mask]; nv=(1+s).cumprod(); yrs=len(s)/244
    ann=(nv.iloc[-1]**(1/yrs)-1)*100
    mdd=(nv/nv.cummax()-1).min()*100
    be=((rge+rve)/2)[mask].fillna(0)
    ex=s-be; ir=ex.mean()/ex.std()*np.sqrt(244) if ex.std()>0 else 0
    exann=((1+ex).prod()**(1/yrs)-1)*100
    return ann,exann,mdd,ir

M_ALL=(IDX>=S)&(IDX<=E)
M_ETF=(IDX>=pd.Timestamp('2021-01-08'))&(IDX<=pd.Timestamp('2026-07-31'))
print('区间起止:',IDX[0].date(),'~',IDX[-1].date(),' bars',len(IDX))
print('四引擎仓位均值: mean=%.3f min=%.3f max=%.3f'%(w_eq.mean(),w_eq.min(),w_eq.max()))
for lab,m in [('全区间(2011-2026)',M_ALL),('ETF口径2021.1-2026.7(表18)',M_ETF)]:
    a,e,dd,ir=stat(m)
    print(f'{lab:<28} 策略年化{a:6.2f}%  超额{e:6.2f}%  回撤{dd:7.2f}%  IR{ir:5.2f}')
print('研究S1对照(2021.1-2026.7): 策略年化32.83% 超额22.47% 回撤-16.02% IR1.67')
