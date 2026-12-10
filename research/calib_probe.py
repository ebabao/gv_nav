# -*- coding: utf-8 -*-
"""探索各因子翻转次数随参数的变化, 找最接近研报锚点的口径。
信号次数锚点: 价格186 成交额158 超大单86 融资147 净利33 股息32 PPI6 固投99 M1M2 17
"""
import sys, os
sys.path.insert(0, '/workspace/gv_rotation/gv_nav/engine')
os.chdir('/workspace/gv_rotation/gv_nav/engine')
import numpy as np, pandas as pd
from strategy import load, build_price_panel, _rolling_pct_rank

panel = build_price_panel()

def sw(s):
    v = s.replace(0, np.nan).ffill().fillna(0)
    v = v[v != 0]
    return int((v.diff().fillna(0) != 0).sum()) if len(v) else 0

# ---- 价格动量: sign(N日超额) / 超额均线 / 超额分位 ----
ex1 = panel['g_close'].pct_change() - panel['v_close'].pct_change()  # 日超额
cum = (1 + ex1.fillna(0)).cumprod()
print("=== 价格动量 (锚点186) ===")
for N in [5,10,20,30,40,60,80,120,160,200,250]:
    exN = panel['g_close']/panel['g_close'].shift(N) - panel['v_close']/panel['v_close'].shift(N)
    print(f"  sign({N:3d}日超额): {sw(np.sign(exN)):4d}")
for N in [20,40,60,120]:
    ma = ex1.fillna(0).rolling(N).mean()
    print(f"  sign(超额{N:3d}日均线): {sw(np.sign(ma)):4d}")

# ---- 成交额动量: sign(占比 - N日前占比) ----
share = panel['g_amt']/(panel['g_amt']+panel['v_amt'])
print("=== 成交额动量 (锚点158) ===")
for N in [5,10,20,40,60,120,250,500]:
    print(f"  sign(占比-{N:3d}日): {sw(np.sign(share-share.shift(N))):4d}")
for N in [20,60,120]:
    ma = share.rolling(N).mean()
    print(f"  sign(占比>{N:3d}日均线): {sw(np.sign(share-ma)):4d}")

# ---- 股息比: 相对历史分位 ----
df = load('dividend_panel'); df['date']=pd.to_datetime(df['date']); df=df.set_index('date').sort_index()
ratio = df['div_yield_ratio'].dropna()
print("=== 股息比 (锚点32) ===")
for lb in [12,24,36,60]:
    rank = _rolling_pct_rank(ratio, lb).dropna()
    for th in [0.3,0.5,0.7]:
        # 分位高->价值(-1), 低->成长(+1), 用滞回中位
        sig = pd.Series(np.where(rank>0.5+th-0.5,-1,np.where(rank<0.5-th+0.5,1,0)),index=rank.index)
        s2 = sig.replace(0,np.nan).ffill().fillna(0)
        daily = s2.reindex(panel.index,method='ffill')
        print(f"  分位{lb}月 th={th}: {sw(daily):4d}")
    # 简单: sign(分位-0.5)
    s2 = np.sign(rank-0.5).replace(0,np.nan).ffill().fillna(0)
    daily = s2.reindex(panel.index,method='ffill')
    print(f"  sign(分位{lb}-0.5): {sw(daily):4d}")

# ---- 固投: 累计同比变动 ----
fai = load('fai_total'); fai['ym']=pd.to_datetime(fai['ym'],format='%Y-%m'); s=fai.set_index('ym')['fai_ytd_yoy'].sort_index()
print("=== 固投 (锚点99) ===")
for k in [1,2,3,6]:
    sig = -np.sign(s.diff(k))
    daily = sig.reindex(panel.index,method='ffill').shift(1)
    print(f"  -sign(同比.diff({k})): {sw(daily):4d}")

# ---- M1M2分位: 滞回enter ----
m = load('macro_clean').dropna(subset=['m1_yoy','m2_yoy']).copy(); m['ym']=pd.to_datetime(m['ym'],format='%Y-%m'); m=m.set_index('ym').sort_index()
spread = (_rolling_pct_rank(m['m1_yoy'],60)-_rolling_pct_rank(m['m2_yoy'],60)).dropna()
from strategy_v2 import _hysteresis_state
print("=== M1M2 (锚点17) ===")
for ent in [0.05,0.10,0.15,0.20,0.30,0.40]:
    st=_hysteresis_state(spread,ent)
    daily=st.reindex(panel.index,method='ffill').shift(1)
    print(f"  滞回enter={ent}: {sw(daily):4d}")

# ---- 净利润: 增速差变动 ----
g=load('index_dividend_growth'); v=load('index_dividend_value')
gs=g.dropna(subset=['归母净利润_元']).set_index('年度')['归母净利润_元'].sort_index()
vs=v.dropna(subset=['归母净利润_元']).set_index('年度')['归母净利润_元'].sort_index()
growth_diff = gs.pct_change() - vs.pct_change()
print("=== 净利润 (锚点33) ===")
print(f"  年度净利润增速差: {len(growth_diff)}期, {growth_diff.index[0]}~{growth_diff.index[-1]}")
for mode in ['sign(diff)','sign(level)']:
    sig = np.sign(growth_diff.diff()) if mode=='sign(diff)' else np.sign(growth_diff)
    daily=pd.Series(index=panel.index,dtype=float)
    for yr,val in sig.items():
        if pd.isna(val): continue
        daily.loc[daily.index>=pd.Timestamp(year=int(yr)+1,month=5,day=1)]=val
    print(f"  {mode}: {sw(daily):4d}")
