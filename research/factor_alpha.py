# -*- coding: utf-8 -*-
"""逐子策略年化超额对比: 研报 vs 我们的校准因子。定位胜率差距来自哪个因子。"""
import sys, os
ART='/root/.codebuddy/artifact/2f8a7d30-9c21-4f0b-1d8d-17d06d4ad000'
sys.path.insert(0,ART); sys.path.insert(0,'/workspace/gv_rotation/gv_nav/engine')
os.chdir('/workspace/gv_rotation/gv_nav/engine')
import numpy as np, pandas as pd
from replica_factors import build_replica_factors, ANCHOR
from strategy import build_price_panel

panel=build_price_panel(); fac=build_replica_factors(panel)
rg=panel['g_close'].pct_change(); rv=panel['v_close'].pct_change()
bench=(rg+rv)/2
COMM,SLIP=0.0002,0.0005
mask=(panel.index>=pd.Timestamp('2010-01-08'))&(panel.index<=pd.Timestamp('2026-07-31'))

# 研报子策略年化超额(表10)
report_alpha={'f_price_mom':6.09,'f_turnover_mom':4.34,'f_main_force':6.18,'f_margin':4.59,
              'f_net_profit':4.49,'f_dividend_yield':4.66,'f_ppi_cpi':3.99,'f_fixed_investment':4.90,'f_m1_m2':4.69}

def alpha(sig):
    pos=sig.replace(0,np.nan).ffill().fillna(0).shift(1).fillna(0)
    ar=pd.Series(np.where(pos==1,rg,rv),index=panel.index).fillna(0)-pos.diff().abs().fillna(0)*(COMM+SLIP)
    ex=(ar-bench)[mask].fillna(0); nav=(1+ex).cumprod(); yrs=len(ex)/244
    return (nav.iloc[-1]**(1/yrs)-1)*100

print("="*70)
print(f"{'因子':<20}{'研报超额':>9}{'我们超额':>9}{'差距':>8}{'信号次数':>8}")
print("="*70)
for c,a in report_alpha.items():
    ours=alpha(fac[c]); sw=int((fac[c].replace(0,np.nan).ffill().fillna(0).diff().fillna(0)!=0).sum())
    print(f"{c:<20}{a:>8.2f}%{ours:>8.2f}%{ours-a:>7.2f}pp{sw:>8}")
