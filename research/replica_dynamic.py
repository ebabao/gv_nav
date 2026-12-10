# -*- coding: utf-8 -*-
"""研报动态赋权复刻(校准因子版): min|| |Rt| - sum wi*Si*Rt ||^2, 6%<=wi<=16%, sum=1
滚动120周, 权重只用截至上周数据(无前视)。对比等权版能否压回撤提年化。
"""
import sys, os
ART='/root/.codebuddy/artifact/2f8a7d30-9c21-4f0b-1d8d-17d06d4ad000'
sys.path.insert(0,ART); sys.path.insert(0,'/workspace/gv_rotation/gv_nav/engine')
os.chdir('/workspace/gv_rotation/gv_nav/engine')
import numpy as np, pandas as pd
from scipy.optimize import minimize
from replica_factors import build_replica_factors
from strategy import build_price_panel
from backtest import calc_etf_returns

panel=build_price_panel(); ret=calc_etf_returns(panel)
fac=build_replica_factors(panel)

# 周频采样(研报周频信号)
wk=panel.index.to_series().groupby([panel.index.isocalendar().year,panel.index.isocalendar().week]).tail(1).index
wf=fac.reindex(wk)
ex_i=panel['g_close'].pct_change()-panel['v_close'].pct_change()
ex_e=ret['growth_leg']-ret['value_leg']
grp=[panel.index.isocalendar().year,panel.index.isocalendar().week]
wex_i=ex_i.groupby(grp).sum(); wex_i.index=wf.index
wex_e=ex_e.groupby(grp).sum(); wex_e.index=wf.index
F=np.nan_to_num(wf.values.astype(float))  # 因子打分矩阵(T,9)
T=len(wf); n=F.shape[1]

def fit_weights(wex, window=120, wmin=0.06, wmax=0.16, min_hist=60, lag=1):
    """滚动约束最小二乘拟合权重。lag=1: 用第k周信号拟合第k+1周超额(研报后验视角)。"""
    R=wex.values.astype(float)
    W=np.full((T,n),np.nan); last=np.full(n,1.0/n)
    bnds=[(wmin,wmax)]*n; cons=[{'type':'eq','fun':lambda w:w.sum()-1}]
    for t in range(T):
        kend=t-1; kstart=max(0,kend-window+1)
        if kend>=min_hist:
            # 对齐: 因子S[k]对应超额R[k+lag]
            S=F[kstart:kend+1]; 
            ridx=np.arange(kstart+lag,kend+1+lag)
            ok=ridx<T
            Rk=R[ridx[ok]]
            Sk=S[:len(Rk)]
            if len(Rk)<20: 
                W[t]=last; continue
            y=np.abs(Rk); X=Sk*Rk[:,None]
            res=minimize(lambda w:np.sum((y-X@w)**2),last,
                         jac=lambda w:-2*X.T@(y-X@w),bounds=bnds,constraints=cons,method='SLSQP')
            if res.success and np.isfinite(res.x).all(): last=res.x
        W[t]=last
    return pd.DataFrame(W,index=wf.index,columns=wf.columns)

COMM,SLIP=0.0002,0.0005
def perf(sig_w,rg,rv,start,end):
    pos_d=pd.Series(index=panel.index,dtype=float); last=0
    for dt in panel.index:
        past=sig_w[sig_w.index<dt].dropna()
        if len(past)>0 and past.iloc[-1]!=0: last=int(past.iloc[-1])
        pos_d.loc[dt]=last
    pos=pos_d.shift(1).fillna(0)
    ar=pd.Series(np.where(pos==1,rg,rv),index=panel.index).fillna(0)
    turn=pos.diff().abs().fillna(0); sr=ar-turn*(COMM+SLIP)
    mask=(panel.index>=pd.Timestamp(start))&(panel.index<=pd.Timestamp(end))
    s=sr[mask]; nav=(1+s).cumprod(); yrs=len(s)/244
    ann=nav.iloc[-1]**(1/yrs)-1; mdd=(nav/nav.cummax()-1).min()
    br=((rg+rv)/2)[mask].fillna(0); bnav=(1+br).cumprod(); bann=bnav.iloc[-1]**(1/yrs)-1
    ex=s-br; info=ex.mean()*244/(ex.std()*np.sqrt(244)) if ex.std()>0 else 0
    sw=int((turn[mask]>0).sum())
    return dict(ann=ann,mdd=mdd,info=info,excess=ann-bann,sw=sw)

rgi=panel['g_close'].pct_change(); rvi=panel['v_close'].pct_change()
rge=ret['growth_leg']; rve=ret['value_leg']

# 等权基线
eq_score=wf.mean(axis=1); eq_sig=np.sign(eq_score).replace(0,np.nan).ffill().fillna(0)
base=perf(eq_sig,rgi,rvi,'2010-01-08','2026-07-31')
print(f"等权基线(校准因子): 国证年化{base['ann']*100:.2f}% IR{base['info']:.2f} 回撤{base['mdd']*100:.2f}% 信号{base['sw']}次")

print("\n"+"="*78)
print(f"{'配置':<30}{'国证年化':>9}{'IR':>6}{'回撤':>9}{'信号':>6}{'ETF21+':>9}{'最新':>6}")
print("="*78)
for lag in [0,1]:
    for win in [60,120,250]:
        W=fit_weights(wex_i,window=win,lag=lag)
        score=pd.Series(np.nansum(W.values*F,axis=1),index=wf.index)
        sig=np.sign(score).replace(0,np.nan).ffill().fillna(0)
        pi=perf(sig,rgi,rvi,'2010-01-08','2026-07-31')
        pe=perf(sig,rge,rve,'2021-01-08','2026-07-31')
        latest='成长' if sig.iloc[-1]>0 else ('价值' if sig.iloc[-1]<0 else '延续')
        print(f"lag{lag} win{win:<3}        {pi['ann']*100:>8.2f}%{pi['info']:>6.2f}{pi['mdd']*100:>8.2f}%{pi['sw']:>6}{pe['ann']*100:>8.2f}%{latest:>6}")
print(f"{'研报目标(动态)':<30}{'13.38%':>9}{'1.56':>6}{'-10%':>9}{'115':>6}{'45.4%':>9}")
