# -*- coding: utf-8 -*-
"""用校准因子按研报合成逻辑回测, 对标研报年化。
研报基准: 等权国证11.54%/IR1.28/回撤-11.86%/信号114次; 动态13.38%/IR1.56/-10%/115次
          ETF组合(2021起)45.4%
"""
import sys, os
sys.path.insert(0, '/workspace/gv_rotation/gv_nav/engine')
os.chdir('/workspace/gv_rotation/gv_nav/engine')
import numpy as np, pandas as pd
from replica_factors import build_replica_factors
from strategy import build_price_panel
from backtest import calc_etf_returns

panel = build_price_panel()
ret = calc_etf_returns(panel)
fac = build_replica_factors(panel)
score = fac.mean(axis=1)  # 日频等权

# 标准回测函数
COMM, SLIP = 0.0002, 0.0005
def perf(sig_daily, rg, rv, start, end):
    """sig_daily: 日频目标仓位1成长/0价值(信号日); T+1执行"""
    pos = sig_daily.shift(1).fillna(0)  # T+1
    ar = pd.Series(np.where(pos==1, rg, rv), index=panel.index).fillna(0)
    turn = pos.diff().abs().fillna(0)
    sr = ar - turn*(COMM+SLIP)
    mask=(panel.index>=pd.Timestamp(start))&(panel.index<=pd.Timestamp(end))
    s=sr[mask]; nav=(1+s).cumprod(); yrs=len(s)/244
    ann=nav.iloc[-1]**(1/yrs)-1; mdd=(nav/nav.cummax()-1).min()
    vol=s.std()*np.sqrt(244); sharpe=s.mean()*244/vol if vol>0 else 0
    br=((rg+rv)/2)[mask].fillna(0); bnav=(1+br).cumprod(); bann=bnav.iloc[-1]**(1/yrs)-1
    ex=s-br; info=ex.mean()*244/(ex.std()*np.sqrt(244)) if ex.std()>0 else 0
    sw=int((turn[mask]>0).sum())
    return dict(ann=ann,mdd=mdd,sharpe=sharpe,bann=bann,excess=ann-bann,info=info,sw=sw,nav=nav)

# 日频信号: sign(score)>0 成长, <0 价值, =0 延续
raw = np.sign(score)
sig = raw.replace(0,np.nan).ffill().fillna(0).map({1:1,-1:0,0:0})

rg_i = panel['g_close'].pct_change(); rv_i = panel['v_close'].pct_change()
rg_e = ret['growth_leg']; rv_e = ret['value_leg']

print("="*80)
print("【等权综合策略 · 校准因子回测】")
print("="*80)
r = perf(sig, rg_i, rv_i, '2010-01-08', '2026-07-31')
print(f"国证口径(对标研报11.54%): 年化{r['ann']*100:.2f}% 超额{r['excess']*100:.2f}% IR{r['info']:.2f} 回撤{r['mdd']*100:.2f}% 信号{r['sw']}次")
print(f"                          研报: 年化11.54% 超额8.44% IR1.28 回撤-11.86% 信号114次")
r2 = perf(sig, rg_e, rv_e, '2021-01-08', '2026-07-31')
print(f"ETF口径(对标研报45.4%): 年化{r2['ann']*100:.2f}% 回撤{r2['mdd']*100:.2f}% 信号{r2['sw']}次")
print(f"                        研报: 年化45.4%")

# 分年
print("\n=== 国证口径分年收益(对标研报表13) ===")
pos = sig.shift(1).fillna(0)
ar = pd.Series(np.where(pos==1,rg_i,rv_i),index=panel.index).fillna(0) - pos.diff().abs().fillna(0)*(COMM+SLIP)
for yr in range(2011,2027):
    m=(panel.index.year==yr)
    if m.sum()==0: continue
    x=ar[m]; nav=(1+x).prod()-1
    print(f"  {yr}: {nav*100:7.2f}%")
