# -*- coding: utf-8 -*-
"""
日频精准引擎 (daily_precision) —— 精准度优化候选, 默认不上线
==============================================================
根因: 主引擎 weekly_frame 用 tail(1) 周频降采样, 造成"周末因子快照 vs 下周超额"
      对齐错位, 人为把方向命中率压到26%。研报是日频方向信号, 命中率60%。

优化: 保持九因子与沪深300系统性风险闸门完全不变, 仅把合成链条从
      "周频快照 + 1周确认"改为"日频等权 + MA平滑 + N日确认":
        score_d = 九因子日频等权.mean(axis=1)
        score_s = score_d.rolling(SMOOTH, min_periods=1).mean()
        pos     = smooth_confirm(sign(score_s), confirm=CONFIRM)
        pos     = pos.where(闸门==1, 0)
        hold    = pos.shift(1)   # 严格T+1

验证口径(2021-01-08~2026-07-31, ETF腿, 手续费0.02%+滑点0.05%):
      MA5+确认5日: 命中率52.3%(vs主引擎26%), 年化33.66%(vs28.22%), 回撤-22.04%(vs-23.95%)
      全区间年化22.33%(vs19.67%), IR1.42(vs~1.0)
代价: 2026调仓节点相对主引擎偏移(6月买点晚3~7天), 最新信号仍=成长。
      故作为候选对照, 是否扶正由用户决定。

严格无前视: 信号当日收盘生成, hold=pos.shift(1)次日执行; 闸门只用沪深300历史收盘。
"""
import numpy as np
import pandas as pd
import research_aligned as ra
from optimize import smooth_confirm
from backtest import calc_etf_returns
from strategy import build_price_panel

SMOOTH = 5      # 日频score平滑窗口(交易日)
CONFIRM = 5     # 连续N日同向才切换
COMM, SLIP = 0.0002, 0.0005


def build_position_daily(panel, ret, fac=None, smooth=SMOOTH, confirm=CONFIRM,
                         use_sys_gate=True):
    """日频精准合成 -> 日频风格仓位(1成长/0价值), 返回(pos, score_s)。"""
    if fac is None:
        fac = ra.build_factors(panel)
    score_d = fac.mean(axis=1)
    score_s = score_d.rolling(smooth, min_periods=1).mean()
    raw = pd.Series(np.sign(score_s), index=score_s.index)
    pos = smooth_confirm(raw, confirm=confirm).map({1: 1, -1: 0, 0: 0})
    if use_sys_gate:
        wk = panel.index.to_series().groupby(
            [panel.index.isocalendar().year, panel.index.isocalendar().week]
        ).tail(1).index
        gate = ra.systemic_risk_gate(panel, wk)
        gate_d = gate.reindex(panel.index, method='ffill').fillna(1)
        pos = pos.where(gate_d.reindex(pos.index).fillna(1).values == 1, 0)
    return pos, score_s


def run(panel=None, ret=None, start="2011-01-04", end=None,
        smooth=SMOOTH, confirm=CONFIRM):
    """日频精准引擎回测。返回含 target/hold/nav/命中率/节点 的字典。"""
    if panel is None:
        panel = build_price_panel()
    if ret is None:
        ret = calc_etf_returns(panel)
    if end is None:
        end = str(pd.Timestamp(panel.index[-1]).date())
    pos, score_s = build_position_daily(panel, ret, smooth=smooth, confirm=confirm)
    target = pos.reindex(panel.index).fillna(0)
    hold = target.shift(1).fillna(0)
    asset_ret = pd.Series(np.where(hold == 1, ret["growth_leg"], ret["value_leg"]),
                          index=panel.index).fillna(0)
    turnover = hold.diff().abs().fillna(0)
    strat_ret = asset_ret - turnover * (COMM + SLIP)
    # 命中率: 当日score方向 vs 次日超额
    ex_d = ret["growth_leg"] - ret["value_leg"]
    fwd = ex_d.shift(-1)
    s0 = pd.Series(np.sign(score_s), index=score_s.index).replace(0, np.nan).ffill()
    ok = s0.notna() & fwd.notna() & (s0 != 0)
    hit = float((np.sign(fwd[ok]) == s0[ok]).mean()) if ok.sum() else float('nan')
    mask = (panel.index >= pd.Timestamp(start)) & (panel.index <= pd.Timestamp(end))
    sr = strat_ret[mask]
    nav = (1 + sr).cumprod()
    years = len(sr) / 244
    ann = nav.iloc[-1] ** (1 / years) - 1 if years > 0 else 0
    mdd = (nav / nav.cummax() - 1).min()
    vol = sr.std() * np.sqrt(244)
    sharpe = (sr.mean() * 244) / vol if vol > 0 else 0
    ex = sr - ((ret["growth_leg"] + ret["value_leg"]) / 2)[sr.index].fillna(0)
    ir = ex.mean() * 244 / (ex.std() * np.sqrt(244)) if ex.std() > 0 else 0
    return dict(target=target, hold=hold, nav=nav, daily_pos=pos, score=score_s,
                ann=ann, mdd=mdd, sharpe=sharpe, ir=ir, hit=hit,
                switches=int((turnover[mask] > 0).sum()))


def nodes_2026(target):
    t = target[(target.index >= '2026-01-01') &
               (target.index <= pd.Timestamp('2026-12-08'))]
    c = t[t.diff().fillna(0) != 0]
    return [' '.join([d.strftime('%m/%d'), '成' if v == 1 else '价']) for d, v in c.items()]


if __name__ == "__main__":
    r = run()
    print("日频精准引擎 MA%d+确认%d:" % (SMOOTH, CONFIRM))
    print("  全区间: 年化%.2f%% 回撤%.2f%% 夏普%.2f IR%.2f 命中率%.1f%%" %
          (r['ann']*100, r['mdd']*100, r['sharpe'], r['ir'], r['hit']*100))
    panel = build_price_panel()
    ret = calc_etf_returns(panel)
    r2 = run(panel, ret, '2021-01-08', '2026-07-31')
    print("  ETF口径2021起: 年化%.2f%% 回撤%.2f%% IR%.2f 命中率%.1f%%" %
          (r2['ann']*100, r2['mdd']*100, r2['ir'], r2['hit']*100))
    print("  2026节点:", ' '.join(nodes_2026(r['target'])))
    print("  最新:", '成长' if r['target'].iloc[-1] == 1 else '价值')
