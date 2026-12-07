# -*- coding: utf-8 -*-
"""
成长价值轮动 · 统一模型接口层 (Model API)
============================================================
把三套策略研究成果封装为统一接口，供数据接口构建器(feed)与回归测试复用。
设计原则：
  - 复用现有策略引擎，不重写策略逻辑；
  - 三策略统一到「严格无前视 T+1」口径；
  - 每个接口返回纯数据结构(Series/dict)，不依赖前端。

三策略：
  main    主引擎·精准版 (复刻研报买卖点，闸门0/1)
  aggressive 副引擎V4 (过热…无，牛市满仓+连续动量仓位+集中持仓)
  blend   组合版V4 (副引擎V4 + 过热熔断，收益回撤明显双超)
"""
import os, sys

# 数据为 engine/ 下的相对路径 data/，任何调用方先切到本目录再 import 策略模块
ENGINE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(ENGINE_DIR)
if ENGINE_DIR not in sys.path:
    sys.path.insert(0, ENGINE_DIR)

import numpy as np
import pandas as pd
import aggressive_v4 as v4
import blend_v4 as b4
from unified_baseline import sim as sim_main
from strict_framework import GR, GP_CLEAN, DA, metrics as calc_metrics

SCHEMA = 'growth-value-rotation-nav/v1'
START_DEFAULT = '2011-01-01'
END_DEFAULT = '2026-12-04'

STRATEGY_META = {
    'main':       {'name': '主引擎·精准版', 'short': '主引擎',
                   'desc': '复刻研报买卖点，闸门0/1，严格T+1'},
    'aggressive': {'name': '副引擎V4·积极版', 'short': '副引擎V4',
                   'desc': '牛市满仓+连续动量仓位+集中持仓，严格T+1'},
    'blend':      {'name': '组合版V4·过热熔断', 'short': '组合版V4',
                   'desc': '副引擎V4+过热熔断，收益回撤双超，严格T+1'},
}


def _nav_main(start=START_DEFAULT, end=END_DEFAULT):
    r = sim_main(GR, GP_CLEAN)
    nav = r['nav']
    m = (nav.index >= pd.Timestamp(start)) & (nav.index <= pd.Timestamp(end))
    nav = nav[m]
    # 区间重归一化到 1.0, 与副/组合版区间回测口径一致
    return nav / nav.iloc[0]


def _nav_aggressive(start=START_DEFAULT, end=END_DEFAULT):
    return v4.run(start=start, end=end, verbose=False)['nav']


def _nav_blend(start=START_DEFAULT, end=END_DEFAULT):
    return b4.run(start=start, end=end, verbose=False)['nav']


NAV_BUILDERS = {
    'main': _nav_main,
    'aggressive': _nav_aggressive,
    'blend': _nav_blend,
}


def get_nav(strategy, start=START_DEFAULT, end=END_DEFAULT):
    """返回指定策略的日频净值 Series（严格T+1口径）。"""
    if strategy not in NAV_BUILDERS:
        raise KeyError(f'未知策略: {strategy}，可选 {list(NAV_BUILDERS)}')
    return NAV_BUILDERS[strategy](start, end).copy()


def get_all_nav(start=START_DEFAULT, end=END_DEFAULT):
    """返回三策略净值 dict[strategy -> Series]，统一时间轴。"""
    out = {k: f(start, end) for k, f in NAV_BUILDERS.items()}
    idx = out['blend'].index
    for k in out:
        out[k] = out[k].reindex(idx).ffill()
    return out


def summarize(nav):
    """净值 -> 核心指标 dict。"""
    rr = nav.pct_change().dropna()
    tot, ann, mdd, shp = calc_metrics(nav)
    vol = rr.std()*np.sqrt(244)
    calmar = ann/abs(mdd) if mdd < 0 else None
    return {
        'total': round(float(tot), 6),
        'cagr': round(float(ann), 6),
        'mdd': round(float(mdd), 6),
        'sharpe': round(float(shp), 4),
        'vol': round(float(vol), 6),
        'calmar': round(float(calmar), 4) if calmar is not None else None,
        'final': round(float(nav.iloc[-1]), 4),
        'bars': int(len(nav)),
        'start': str(nav.index[0].date()),
        'end': str(nav.index[-1].date()),
    }


def monthly_returns(nav, years=None):
    """净值 -> 月度收益矩阵 dict[year] -> {month: ret}（前端热力图用真实净值现场算亦可）。"""
    me = nav.resample('ME').last().pct_change().dropna()
    out = {}
    for dt, v in me.items():
        y, m = int(dt.year), int(dt.month)
        if years and y not in years:
            continue
        out.setdefault(str(y), {})[str(m)] = round(float(v), 6)
    return out


def yearly_stats(nav, bench=None):
    """分年统计：收益/回撤/波动/夏普/卡玛（口径与 sr-nav 年度表一致）。"""
    rows = []
    for y in sorted(set(nav.index.year)):
        s = nav[nav.index.year == y]
        if len(s) < 15:      # 不足整年跳过(如首年边界)
            continue
        rr = s.pct_change().dropna()
        if len(rr) < 10:
            continue
        ret = float(s.iloc[-1]/s.iloc[0]-1)
        mdd = float((s/s.cummax()-1).min())
        vol = float(rr.std()*np.sqrt(244))
        shp = float(rr.mean()*244/vol) if vol > 0 else 0.0
        rows.append({
            'year': int(y), 'ret': round(ret, 6), 'mdd': round(mdd, 6),
            'vol': round(vol, 6), 'sharpe': round(shp, 4),
            'calmar': round(ret/abs(mdd), 4) if mdd < 0 else None,
        })
    return rows


def drawdown_series(nav):
    dd = nav/nav.cummax()-1
    return [{'d': str(d.date()), 'v': round(float(v), 6)} for d, v in dd.items()]


def latest_signal():
    """最新调仓信号与持仓状态（来自组合版V4真实信号）。"""
    gpx = b4.gpx
    hot = b4.hot_signal()
    # regime / 仓位取最后交易日
    rd = v4.REG.reindex(DA).iloc[-1]
    gp = v4.GP.reindex(DA).iloc[-1]
    is_bull = bool(rd == 1)
    target = '成长(创业板50%+科创50 50%)' if is_bull else ('价值(红利低波512890)' if not is_bull else '')
    # 震荡期连续仓位 -> 描述
    if not is_bull:
        target = f'价值为主 + 成长连续仓位{gp:.0%}' if gp and gp > 0.05 else '价值(红利低波512890)'
    # 触发次数按引擎真实逻辑: 熔断期内(he)不重复触发, 与 blend_v4.run 一致
    hv = hot.reindex(DA).fillna(False).values
    dates = DA
    fuse_dates = []
    he = -1
    for j in range(len(dates)):
        if j > he and hv[j]:
            fuse_dates.append(str(dates[j].date()))
            he = j + b4.HOLD
    return {
        'as_of': str(DA[-1].date()),
        'regime': '单边牛' if is_bull else '震荡/熊',
        'target': target,
        'growth_weight': round(float(1.0 if is_bull else (gp or 0)), 4),
        'hot_fuse_count': len(fuse_dates),
        'hot_fuse_dates': fuse_dates[-5:],
        'engine': '组合版V4' if not is_bull else '组合版V4(牛市关阀)',
    }


if __name__ == '__main__':
    import json
    navs = get_all_nav()
    for k, v in navs.items():
        print(k, json.dumps(summarize(v), ensure_ascii=False))
    print('latest_signal:', json.dumps(latest_signal(), ensure_ascii=False))
