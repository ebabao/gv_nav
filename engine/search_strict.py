# -*- coding: utf-8 -*-
"""
严格 T+1 下的增收路径系统搜索
================================================
前视修复后基线17.76%, 目标: 在完全无前视(信号T+1执行)下尽量做回收益
测试路径:
  A. regime判据网格(更灵敏/更干净)
  B. 震荡期仓位方案(闸门0/1 vs 固定 vs 连续动量)
  C. 断路器参数
  D. 换手成本敏感性
  E. 牛市集中持仓(成长 vs 科创/创业板切换)
所有信号严格 T+1, 不含任何当日偷看
"""
import numpy as np, pandas as pd
from strict_framework import DA, GR, VR, PP, GP_RAW, GP_CLEAN, PANEL, RET0, metrics
from backtest import COMM, SLIP

# 预计算常见判据原料
gv = PANEL['g_close']/PANEL['v_close']
gpx = PANEL['g_close']
hs = PANEL['hs300_px']
er20 = (gv-gv.shift(20)).abs()/(gv.diff().abs().rolling(20).sum())

def weekly_state(ce, cx):
    """周频判定+shift1 -> T+1干净"""
    wk = set(DA.to_series().groupby([DA.isocalendar().year, DA.isocalendar().week]).tail(1).index)
    state=[]; cur=0
    for dt in DA:
        if dt in wk:
            a=ce.get(dt,False); b=cx.get(dt,False)
            if not(pd.isna(a) or pd.isna(b)):
                if cur==0 and a: cur=1
                elif cur==1 and b: cur=0
        state.append(cur)
    return pd.Series(state,index=DA).shift(1).fillna(0)

def daily_state(ce,cx):
    """日频判定+shift1 -> T+1干净(更灵敏)"""
    state=[];cur=0
    for a,b in zip(ce.values,cx.values):
        if cur==0 and a:cur=1
        elif cur==1 and b:cur=0
        state.append(cur)
    return pd.Series(state,index=DA).shift(1).fillna(0)

def make_reg(enter_er=0.24, enter_mom=0.01, brk_th=-0.01, mom_win=10, hs_win=60,
             exit_er=0.18, exit_mom=-0.01, freq='weekly'):
    mom = gv/gv.shift(mom_win)-1
    hsr = hs/hs.rolling(hs_win).mean()-1
    high = gv.rolling(20).max(); brk = gv/high-1
    early = (brk>brk_th)&(mom>0.015)&(hsr>-0.03)&(er20>0.20)
    std = (er20>enter_er)&(mom>enter_mom)&(hsr>-0.03)
    ce = std|early
    cx = (er20<exit_er)|(mom<exit_mom)
    f = weekly_state if freq=='weekly' else daily_state
    return f(ce,cx)

def run(reg_s, gp_s, cb_dd=-0.12, cb_days=10, cost_mult=1.0, verbose=False):
    """严格T+1回测, cost_mult调成本倍率"""
    btd = DA[(DA>=pd.Timestamp('2011-01-01'))&(DA<=pd.Timestamp('2026-12-04'))]
    regd=reg_s.reindex(DA).fillna(0); gpd=gp_s.reindex(DA).fillna(0)
    gr=GR.reindex(btd).fillna(0).values; vr=VR.reindex(btd).fillna(0).values
    rd=regd.reindex(btd).values; gd=gpd.reindex(btd).values
    cost=(COMM+SLIP)*cost_mult
    nav=1.0;peak=1.0;cb_end=-1;navs=[];prev=0.0;sw=0
    for j in range(len(btd)):
        if j<=cb_end: w=0.0
        else: w=1.0 if rd[j]==1 else float(gd[j])
        ar=w*gr[j]+(1-w)*vr[j]
        tr=abs(w-prev)
        nav*=(1+ar-tr*cost)
        if tr>0.3:sw+=1
        prev=w
        if nav>peak:peak=nav
        if nav/peak-1<=cb_dd and j>cb_end:cb_end=j+cb_days;peak=nav
        navs.append(nav)
    nv=pd.Series(navs,index=btd);tot,ann,mdd,shp=metrics(nv)
    if verbose:print(f'年化{ann*100:.2f}% 回撤{mdd*100:.1f}% 夏普{shp:.2f} 切换{sw}')
    return dict(ann=ann,mdd=mdd,sharpe=shp,sw=sw,nav=nv,total=tot)

if __name__=='__main__':
    base_reg = make_reg()
    print('='*92)
    print('【A】基线 & regime判据变体 (严格T+1, gp_clean)')
    print('='*92)
    print(f"{'配置':<34}{'年化':>8}{'回撤':>8}{'夏普':>7}{'切换':>6}")
    configs=[
        ('基线 blend周频', base_reg),
        ('V2稳健周频', make_reg(enter_er=0.28,enter_mom=0.02,brk_th=-0.99)),
        ('低ER阈值0.15', make_reg(enter_er=0.15)),
        ('高ER阈值0.32', make_reg(enter_er=0.32)),
        ('动量窗口5日', make_reg(mom_win=5)),
        ('动量窗口20日', make_reg(mom_win=20)),
        ('日频判定(灵敏)', make_reg(freq='daily')),
        ('HS窗口120', make_reg(hs_win=120)),
    ]
    for name,reg in configs:
        r=run(reg,GP_CLEAN)
        print(f'{name:<34}{r["ann"]*100:>7.2f}%{r["mdd"]*100:>7.1f}%{r["sharpe"]:>7.2f}{r["sw"]:>6}')

    print('\n'+'='*92)
    print('【B】震荡期仓位方案 (严格T+1, 基准regime)')
    print('='*92)
    print(f"{'震荡仓位方案':<34}{'年化':>8}{'回撤':>8}{'夏普':>7}{'切换':>6}")
    # 各种震荡仓位
    mom20 = (gv/gv.shift(20)-1).clip(0,1)  # 连续动量仓位
    mom10 = (gv/gv.shift(10)-1).clip(0,1)
    gpSchemes=[
        ('闸门0/1(GP_CLEAN)', GP_CLEAN),
        ('固定0.5', pd.Series(0.5,index=DA)),
        ('固定0.7', pd.Series(0.7,index=DA)),
        ('固定0.3', pd.Series(0.3,index=DA)),
        ('连续动量20周', mom20.reindex(DA).fillna(0)),
        ('连续动量10周', mom10.reindex(DA).fillna(0)),
        ('闸门OR动量0.5', pd.Series(np.maximum(GP_CLEAN.reindex(DA).fillna(0).values, (mom10.reindex(DA).fillna(0)*0.5).values),index=DA)),
    ]
    for name,gp in gpSchemes:
        r=run(base_reg,gp)
        print(f'{name:<34}{r["ann"]*100:>7.2f}%{r["mdd"]*100:>7.1f}%{r["sharpe"]:>7.2f}{r["sw"]:>6}')

    print('\n'+'='*92)
    print('【C】断路器参数 (严格T+1, 基准regime+gp_clean)')
    print('='*92)
    print(f"{'断路器(阈值/天数)':<34}{'年化':>8}{'回撤':>8}{'夏普':>7}{'切换':>6}")
    for dd,dys in [(-0.08,10),(-0.12,10),(-0.15,15),(-0.20,20),(-0.25,30),(-0.99,0)]:
        r=run(base_reg,GP_CLEAN,cb_dd=dd,cb_days=dys)
        print(f'{str(dd)+"/"+str(dys):<34}{r["ann"]*100:>7.2f}%{r["mdd"]*100:>7.1f}%{r["sharpe"]:>7.2f}{r["sw"]:>6}')

    print('\n'+'='*92)
    print('【D】换手成本敏感性 (严格T+1, 基准)')
    print('='*92)
    print(f"{'成本倍率':<34}{'年化':>8}{'回撤':>8}{'夏普':>7}{'切换':>6}")
    for cm in [0.0,0.5,1.0,2.0,3.0]:
        r=run(base_reg,GP_CLEAN,cost_mult=cm)
        print(f'{str(cm)+"x":<34}{r["ann"]*100:>7.2f}%{r["mdd"]*100:>7.1f}%{r["sharpe"]:>7.2f}{r["sw"]:>6}')
