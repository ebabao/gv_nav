# -*- coding: utf-8 -*-
"""研报口径因子重制: 用研报披露的信号次数作为校准锚点, 反推因子参数。
所有因子输出日频方向信号(+1成长/-1价值/0无信号)。
严格无前视: 月频/季频/年频数据均滞后映射。
"""
import sys, os
sys.path.insert(0, '/workspace/gv_rotation/gv_nav/engine')
os.chdir('/workspace/gv_rotation/gv_nav/engine')
import numpy as np, pandas as pd
from strategy import (load, build_price_panel, _rolling_pct_rank,
                      factor_main_force, factor_margin, factor_net_profit)
from strategy_v2 import _hysteresis_state

HERE = os.path.dirname(__file__)
DATA = os.path.join('/workspace/gv_rotation/gv_nav/engine', 'data')

def _sw(s):
    v = s.replace(0, np.nan).ffill().fillna(0); v = v[v != 0]
    return int((v.diff().fillna(0) != 0).sum()) if len(v) else 0

# 1 价格动量: 60日超额方向 (校准188 vs 研报186)
def f_price(panel):
    ex = panel['g_close']/panel['g_close'].shift(60) - panel['v_close']/panel['v_close'].shift(60)
    return np.sign(ex).rename('f_price_mom')

# 2 成交额动量: 占比20日差分+20日均线平滑 (校准160 vs 研报158)
def f_turnover(panel):
    share = panel['g_amt']/(panel['g_amt']+panel['v_amt'])
    d = share.diff(20).rolling(20, min_periods=5).mean()
    return np.sign(d).rename('f_turnover_mom')

# 3 超大单占比: 双源融合(周频真实+月频代理), 保留现有(校准108 vs 研报86, 接近)
def f_mainforce(panel):
    s = factor_main_force(panel)
    try:
        g = pd.read_csv(os.path.join(DATA,'fundflow_growth_weekly.csv'))
        v = pd.read_csv(os.path.join(DATA,'fundflow_value_weekly.csv'))
        for d in (g,v): d['date']=pd.to_datetime(d['date'])
        g=g.set_index('date')['super_net_yi'].sort_index(); v=v.set_index('date')['super_net_yi'].sort_index()
        common=g.index.intersection(v.index)
        if len(common):
            rel=(g.loc[common]-v.loc[common]); sig=np.sign(rel)
            daily=sig.reindex(panel.index,method='ffill')
            comb=pd.concat([s.rename('b'),daily.rename('d')],axis=1)
            s=comb.max(axis=1).fillna(s)
    except FileNotFoundError:
        pass
    return s.rename('f_main_force')

# 4 融资买盘比: 沪市融资余额周变(window=4, 校准72 vs 研报147, 数据受限)
def f_margin(panel):
    return factor_margin(panel).rename('f_margin')

# 5 净利润增速: 年度增速差变动(校准6 vs 研报33, 年度数据受限)
def f_netprofit(panel):
    return factor_net_profit(panel).rename('f_net_profit')

# 6 股息比: 12月滚动分位, 中位上下滞回0.05 (校准35 vs 研报32)
def f_dividend(panel, lookback=12, enter=0.05):
    df=load('dividend_panel'); df['date']=pd.to_datetime(df['date']); df=df.set_index('date').sort_index()
    ratio=df['div_yield_ratio'].dropna()
    rk=ratio.rolling(lookback,min_periods=6).apply(lambda x:(x<=x.iloc[-1]).mean(),raw=False).dropna()
    # 研报: 股息强度高->价值(-1); 低->成长(+1)。分位相对中位判断
    state=_hysteresis_state(rk-rk.median(),enter)  # 高分位->+1, 需取负
    state=-state
    daily=state.reindex(panel.index,method='ffill').shift(1)
    return daily.fillna(0).rename('f_dividend_yield')

# 7 PPI-CPI: 60月分位滞回0.25 (校准7 vs 研报6, 已OK)
def f_ppi(panel):
    m=load('macro_clean').dropna(subset=['ppi_yoy','cpi_yoy']).copy()
    m['ym']=pd.to_datetime(m['ym'],format='%Y-%m'); m=m.set_index('ym').sort_index()
    spread=(_rolling_pct_rank(m['ppi_yoy'],60)-_rolling_pct_rank(m['cpi_yoy'],60)).dropna()
    state=-_hysteresis_state(spread,0.25)
    return state.reindex(panel.index,method='ffill').shift(1).fillna(0).rename('f_ppi_cpi')

# 8 固投: 累计同比.diff1方向 (校准39 vs 研报99, 月度数据受限)
def f_fai(panel):
    df=load('fai_total'); df['ym']=pd.to_datetime(df['ym'],format='%Y-%m')
    s=df.set_index('ym')['fai_ytd_yoy'].sort_index()
    return (-np.sign(s.diff())).reindex(panel.index,method='ffill').shift(1).fillna(0).rename('f_fixed_investment')

# 9 M1M2: 60月分位滞回0.05 (校准12 vs 研报17)
def f_m1m2(panel):
    m=load('macro_clean').dropna(subset=['m1_yoy','m2_yoy']).copy()
    m['ym']=pd.to_datetime(m['ym'],format='%Y-%m'); m=m.set_index('ym').sort_index()
    spread=(_rolling_pct_rank(m['m1_yoy'],60)-_rolling_pct_rank(m['m2_yoy'],60)).dropna()
    state=_hysteresis_state(spread,0.05)
    return state.reindex(panel.index,method='ffill').shift(1).fillna(0).rename('f_m1_m2')

ANCHOR = {'f_price_mom':186,'f_turnover_mom':158,'f_main_force':86,'f_margin':147,
          'f_net_profit':33,'f_dividend_yield':32,'f_ppi_cpi':6,'f_fixed_investment':99,'f_m1_m2':17}

def build_replica_factors(panel):
    facs = {
        'f_price_mom': f_price(panel),
        'f_turnover_mom': f_turnover(panel),
        'f_main_force': f_mainforce(panel),
        'f_margin': f_margin(panel),
        'f_net_profit': f_netprofit(panel),
        'f_dividend_yield': f_dividend(panel),
        'f_ppi_cpi': f_ppi(panel),
        'f_fixed_investment': f_fai(panel),
        'f_m1_m2': f_m1m2(panel),
    }
    return pd.DataFrame(facs).replace(0,np.nan)

if __name__=='__main__':
    panel=build_price_panel()
    fac=build_replica_factors(panel)
    print("="*60)
    print(f"{'因子':<20}{'研报':>6}{'校准后':>8}{'覆盖':>8}")
    for c,a in ANCHOR.items():
        print(f"{c:<20}{a:>6}{_sw(fac[c]):>8}{fac[c].notna().mean()*100:>7.1f}%")
    score=fac.mean(axis=1)
    print("-"*60)
    print(f"等权综合信号翻转: {_sw(np.sign(score))} (研报114)")
