# -*- coding: utf-8 -*-
"""
回测引擎: 周频信号 + ETF风格轮动
=================================================
规则(对齐研报/复盘文):
  - 周频调仓: 每周最后一个交易日收盘计算信号, 下一交易日执行
  - 信号>0: 成长风格 = 50%创业板ETF(159915) + 50%科创50ETF(588000)
  - 信号<0: 价值风格 = 100%红利低波ETF(512890)
  - 信号=0或无数据: 维持原仓位
  - 交易成本: 双边各0.02%佣金 + 0.05%滑点(保守)
"""
import os
import numpy as np
import pandas as pd
from strategy import (
    load, build_price_panel, compute_signal, factor_status,
    GROWTH_LEG, VALUE_LEG,
)

OUT = os.path.join(os.path.dirname(__file__), "output")
os.makedirs(OUT, exist_ok=True)

COMM = 0.0002   # 单边佣金
SLIP = 0.0005   # 单边滑点


def calc_etf_returns(panel):
    """ETF日收益率"""
    r = pd.DataFrame(index=panel.index)
    r["cyb"] = panel["cyb_px"].pct_change()
    r["kc50"] = panel["kc50_px"].pct_change()
    r["div"] = panel["div_px"].pct_change()
    r["hs300"] = panel["hs300_px"].pct_change()
    # 成长腿 = 50%创业板 + 50%科创50 (科创50数据从2020-11开始, 之前用创业板单腿)
    r["growth_leg"] = r[["cyb", "kc50"]].mean(axis=1)
    r["growth_leg"] = r["growth_leg"].fillna(r["cyb"])  # 早期无科创50时用创业板
    r["value_leg"] = r["div"]
    return r


def run_backtest(start="2011-01-01", end="2026-11-30", available_factors=None,
                 use_cost=True, verbose=True):
    panel = build_price_panel()
    score, fac_df = compute_signal(panel, available_factors)
    ret = calc_etf_returns(panel)

    # 周频信号: 每周最后一个交易日的score, 下周生效
    weekly_idx = panel.index.to_series().groupby(
        [panel.index.isocalendar().year, panel.index.isocalendar().week]
    ).tail(1).index
    weekly_score = score.reindex(weekly_idx).dropna()

    # 生成每日目标仓位: 用最近一次周度信号(shift确保下周才生效)
    target = pd.Series(index=panel.index, dtype=float)
    last_sig = 0
    for dt in panel.index:
        # 找到dt之前最近的一个周度信号日(严格早于dt, 避免同日未来函数)
        past = weekly_score[weekly_score.index < dt]
        if len(past) > 0:
            s = past.iloc[-1]
            last_sig = 1 if s > 0 else (0 if s < 0 else last_sig)
        target.loc[dt] = last_sig

    # 计算策略日收益: 昨日仓位决定今日收益
    pos = target.shift(1).fillna(0)
    asset_ret = np.where(pos == 1, ret["growth_leg"], ret["value_leg"])
    asset_ret = pd.Series(asset_ret, index=panel.index).fillna(0)

    # 调仓成本: 仓位变化日扣费
    turnover = pos.diff().abs().fillna(0)
    cost = turnover * (COMM + SLIP) if use_cost else 0
    strat_ret = asset_ret - cost

    # 限制回测区间
    mask = (panel.index >= pd.Timestamp(start)) & (panel.index <= pd.Timestamp(end))
    sr = strat_ret[mask]
    br = ret["hs300"][mask].fillna(0)

    # 净值
    nav = (1 + sr).cumprod()
    bnav = (1 + br).cumprod()

    # 绩效指标
    def metrics(r, nav):
        r = r.dropna()
        if len(r) == 0:
            return {}
        n = len(r)
        years = n / 244
        total = nav.iloc[-1] - 1
        ann = (1 + total) ** (1 / years) - 1 if years > 0 else 0
        vol = r.std() * np.sqrt(244)
        sharpe = (r.mean() * 244) / vol if vol > 0 else 0
        dd = (nav / nav.cummax() - 1)
        mdd = dd.min()
        downside = r[r < 0].std() * np.sqrt(244)
        sortino = (r.mean() * 244) / downside if downside > 0 else 0
        win = (r > 0).mean()
        return dict(total=total, ann=ann, vol=vol, sharpe=sharpe,
                    mdd=mdd, sortino=sortino, win=win, years=years)

    sm = metrics(sr, nav)
    bm = metrics(br, bnav)
    # 超额
    excess = sr - br
    info = (excess.mean() * 244) / (excess.std() * np.sqrt(244)) if excess.std() > 0 else 0

    # 换手次数(风格切换)
    switches = int((turnover[mask] > 0).sum())

    result = dict(
        strategy=sm, benchmark=bm, info_ratio=info,
        switches=switches, nav=nav, bnav=bnav,
        daily_ret=sr, bench_ret=br, target=target[mask],
        score=score[mask], fac_df=fac_df[mask], turnover=turnover[mask],
        start=str(panel.index[mask][0].date()), end=str(panel.index[mask][-1].date()),
    )
    if verbose:
        print(f"回测区间: {result['start']} ~ {result['end']} ({sm['years']:.1f}年)")
        print(f"策略: 累计{sm['total']*100:.2f}% 年化{sm['ann']*100:.2f}% "
              f"回撤{sm['mdd']*100:.2f}% 夏普{sm['sharpe']:.2f} 胜率{sm['win']*100:.1f}%")
        print(f"基准(沪深300): 累计{bm['total']*100:.2f}% 年化{bm['ann']*100:.2f}% 回撤{bm['mdd']*100:.2f}%")
        print(f"信息比率: {info:.2f}  风格切换次数: {switches}")
    return result


def identify_switches(result):
    """识别风格切换点"""
    t = result["target"]
    chg = t.diff()
    sw = t[chg != 0]
    return sw


if __name__ == "__main__":
    print("=" * 60)
    print("九因子(6个可实现)全区间回测")
    print("=" * 60)
    r = run_backtest(start="2011-01-01", end="2026-11-30")

    print("\n" + "=" * 60)
    print("2026年复盘区间回测(对齐原文)")
    print("=" * 60)
    r26 = run_backtest(start="2026-01-01", end="2026-11-30")
    sw = identify_switches(r26)
    print("\n2026年风格切换点:")
    for dt, pos in sw.items():
        print(f"  {dt.date()}: {'成长' if pos==1 else '价值'}")

    print("\n" + "=" * 60)
    print("因子复刻状态")
    print("=" * 60)
    for name, status, desc in factor_status():
        print(f"  [{status}] {name}: {desc}")
