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


def _describe_position(w):
    """把日频成长仓位翻译成大白话调仓指令。"""
    w = float(w)
    if w >= 0.95:
        return '全仓成长（创业板+科创50）', '买入并持有成长'
    if w <= 0.05:
        return '全仓价值（红利低波512890）', '买入并持有价值'
    if w >= 0.6:
        return f'成长为主（成长{w:.0%} / 价值{1-w:.0%}）', '加仓成长'
    if w <= 0.4:
        return f'价值为主（价值{1-w:.0%} / 成长{w:.0%}）', '以价值为主、成长小仓'
    return f'均衡配置（成长{w:.0%} / 价值{1-w:.0%}）', '成长价值均衡'


def _engine_signal(pos, name, note):
    """给定某引擎的日频成长仓位序列，生成该引擎的最新调仓信号。"""
    last = DA[-1]
    w = float(pos.reindex(DA).iloc[-1])
    target, action = _describe_position(w)
    chg = pos.reindex(DA).diff().abs()
    chg_dates = DA[chg > 0.01]
    last_change = str(chg_dates[-1].date()) if len(chg_dates) else None
    hold_days = len(DA) - DA.get_loc(pd.Timestamp(last_change)) if last_change else None
    return {
        'name': name,
        'growth_weight': round(w, 4),
        'value_weight': round(1 - w, 4),
        'target': target,
        'action': action,
        'last_change': last_change,
        'hold_days': hold_days,
        'note': note,
    }


def _engine_positions():
    """三引擎日频成长仓位（严格无前视 T+1），供信号与调仓流水共用。

    复用现有策略引擎计算，不重写任何策略逻辑；唯一改动是把原先写在
    latest_signal 内的仓位构建抽成公共函数，保证信号与流水同源一致。
    """
    # 主引擎：精准版闸门仓位(0/1)，ffill 后再 shift(1) 与严格框架一致
    from precision_strategy import build_precision_position
    from strategy import build_price_panel
    from strategy_v2 import compute_signals_v2
    from backtest import calc_etf_returns
    _p = build_price_panel()
    _f = compute_signals_v2(_p)
    _r = calc_etf_returns(_p)
    _pp = build_precision_position(_p, _f, _r)
    pos_main = _pp.reindex(DA, method='ffill').fillna(0).shift(1).fillna(0)

    # 副引擎：牛市满仓成长，震荡期用连续动量仓位
    rd = v4.REG.reindex(DA).fillna(0)
    gp = v4.GP.reindex(DA).fillna(0).clip(0, 1)
    pos_agg = pd.Series(np.where(rd == 1, 1.0, gp), index=DA)

    # 组合版：副引擎之上叠加过热熔断(降仓至30%, 持续HOLD日, 熔断期内不重复触发)
    hot = b4.hot_signal().reindex(DA).fillna(False)
    hv = hot.values
    he = -1
    fuse_dates = []
    in_fuse = []
    for j in range(len(DA)):
        if j > he and hv[j]:
            fuse_dates.append(str(DA[j].date()))
            he = j + b4.HOLD
        in_fuse.append(j <= he)
    cap = np.where(in_fuse, b4.CAP, 1.0)
    pos_blend = pd.Series(pos_agg.values * cap, index=DA)

    return {
        'main': pos_main, 'aggressive': pos_agg, 'blend': pos_blend,
        'bull': bool(rd.iloc[-1] == 1),
        'in_fuse': in_fuse, 'fuse_dates': fuse_dates,
    }


def _rebalance_action(old, new):
    """仓位变动 -> 人类可读动作（体现方向与目标）。"""
    if new >= 0.95:
        return '切换→全仓成长' if old <= 0.05 else '加至全仓成长'
    if new <= 0.05:
        return '切换→全仓价值' if old >= 0.95 else '减至全仓价值'
    return (f'加仓成长 {old:.0%}→{new:.0%}' if new > old
            else f'减仓成长 {old:.0%}→{new:.0%}')


def rebalance_log(threshold=0.05):
    """调仓流水：三引擎每次有效成长仓位变动(绝对变化>=threshold)记一条，
    按日期倒序（最近在前）、同日按 主/副/组合 排列。

    threshold 默认 5%：过滤连续动量仓位的日内噪音，保留真实调仓动作。
    """
    pos = _engine_positions()
    rows = []
    order = ['main', 'aggressive', 'blend']
    for k in order:
        s = pos[k]
        prev = None
        for d, wv in s.items():
            w = float(wv)
            if prev is None:
                prev = w
                continue
            if abs(w - prev) >= threshold:
                target, _ = _describe_position(w)
                rows.append({
                    'date': str(d.date()),
                    'engine': k,
                    'engine_name': STRATEGY_META[k]['short'],
                    'action': _rebalance_action(prev, w),
                    'from_g': round(prev, 4),
                    'to_g': round(w, 4),
                    'target': target,
                })
                prev = w
    rows.sort(key=lambda r: (r['date'], order.index(r['engine'])), reverse=True)
    return rows


def latest_signal():
    """最新调仓信号 —— 主/副/组合三引擎各自的真实仓位与调仓指令。

    所有仓位严格无前视 T+1：信号截至最后交易日收盘，下一交易日执行。
    """
    pos = _engine_positions()
    pos_main, pos_agg, pos_blend = pos['main'], pos['aggressive'], pos['blend']
    is_bull = pos['bull']
    in_fuse = pos['in_fuse']
    fuse_dates = pos['fuse_dates']
    as_of = str(DA[-1].date())
    result = {
        'as_of': as_of,
        'market': '单边牛（成长占优）' if is_bull else '震荡/熊（价值防御）',
        'regime': '单边牛' if is_bull else '震荡/熊',  # 兼容旧字段
        'hot_fuse_active': bool(in_fuse[-1]),
        'hot_fuse_count': len(fuse_dates),
        'hot_fuse_dates': fuse_dates[-5:],
        'engines': {
            'main': _engine_signal(pos_main, STRATEGY_META['main']['name'],
                                   '复刻研报买卖点，闸门0/1；上次切换后保持不变'),
            'aggressive': _engine_signal(pos_agg, STRATEGY_META['aggressive']['name'],
                                         '牛市满仓成长，震荡期按动量连续调仓'),
            'blend': _engine_signal(pos_blend, STRATEGY_META['blend']['name'],
                                    '副引擎之上叠加过热熔断（极端过热降至30%仓位）'),
        },
    }
    # 兼容旧版字段：默认展示组合版
    b = result['engines']['blend']
    result.update({
        'target': b['target'],
        'growth_weight': b['growth_weight'],
        'engine': '组合版V4',
    })
    return result


if __name__ == '__main__':
    import json
    navs = get_all_nav()
    for k, v in navs.items():
        print(k, json.dumps(summarize(v), ensure_ascii=False))
    print('latest_signal:', json.dumps(latest_signal(), ensure_ascii=False))
