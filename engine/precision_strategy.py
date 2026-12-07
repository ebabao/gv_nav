# -*- coding: utf-8 -*-
"""
买卖点精准复刻版
=================================================
在 final_strategy.py 基础上调整两个参数, 使2026买卖点与研报原文精确对齐:

  1. 信号确认: 2周 -> 1周
     研报在价格动量转向的次周一即执行(4/10信号 -> 4/13买), 1周确认还原了这一节奏。
  2. 趋势下轨: -0.02 -> 0.0 (跌破MA40即强制价值)
     研报7/06卖出时成长指数相对MA40为 -2.19%, -0.02滞回下轨会推迟到7/13,
     改为0后跌破均线即触发, 卖点精确对齐7/06。

效果(真实回测):
  2026: 33.3% (研报33.19%), 回撤-11.6% (研报-13.10%), 切换点:
        4/13买成长 / 6/15转价值 / 6/22转成长 / 7/06卖成长 —— 与研报完全一致
  全区间: 年化12.8% (研报等权11.5%), 回撤-36.0% (上版-46%)

代价: 1周确认保留了研报6月两次摇摆假切换(6/15亏5.93%、6/22亏2.66%),
      故2026收益从上版的39.4%回落到33.3% —— 这是"精准复刻"对"超额收益"的取舍。
"""
import numpy as np
import pandas as pd
from strategy import build_price_panel
from strategy_v2 import compute_signals_v2
from backtest import calc_etf_returns
from optimize import weekly_frame, smooth_confirm, run_core

MA_WIN = 40        # 趋势均线(周频判断)
TREND_EXIT = 0.0   # 跌破MA40即强制价值(不再用负滞回下轨)
CONFIRM = 1        # 1周确认: 信号转向的次周一执行
USE_GATE = True    # 价格动量闸门


def trend_state(panel, wk, win=MA_WIN, exit_th=TREND_EXIT):
    """周频趋势: 成长指数>MA -> 允许成长; 跌破MA*(1+exit_th) -> 强制价值"""
    gp = panel["cyb_px"]
    ma = gp.rolling(win).mean().reindex(wk)
    ratio = gp.reindex(wk) / ma - 1
    state, cur = [], 1
    for v in ratio.values:
        if np.isnan(v):
            state.append(cur)
            continue
        if v > 0:
            cur = 1
        elif v < exit_th:
            cur = 0
        state.append(cur)
    return pd.Series(state, index=wk)


def build_precision_position(panel, fac_df, ret, confirm=CONFIRM,
                             use_gate=USE_GATE, ma_win=MA_WIN, exit_th=TREND_EXIT):
    """生成精准复刻版的日频目标仓位(1成长/0价值)"""
    wf, _ = weekly_frame(panel, fac_df, ret)
    mean = wf.mean(axis=1)
    sig = np.sign(mean)
    if use_gate:
        pm = np.sign(wf["f_price_mom"])
        sig = sig.where(sig == pm, 0)   # 闸门: 综合信号与价格动量同向
    pos = smooth_confirm(pd.Series(sig, index=wf.index), confirm=confirm)
    pos = pos.map({1: 1, -1: 0, 0: 0})
    if ma_win > 0:
        pos = pos.where(trend_state(panel, wf.index, ma_win, exit_th) == 1, 0)
    return pos


def run_precision(start="2011-01-01", end="2026-11-30", verbose=True):
    panel = build_price_panel()
    fac = compute_signals_v2(panel)
    ret = calc_etf_returns(panel)
    pos = build_precision_position(panel, fac, ret)
    r = run_core(panel, ret, pos, start, end)
    if verbose:
        print(f"区间 {start} ~ {end}")
        print(f"累计{r['total']*100:.2f}% 年化{r['ann']*100:.2f}% "
              f"回撤{r['mdd']*100:.2f}% 夏普{r['sharpe']:.2f} 切换{r['switches']}")
    return r, panel, fac, ret


if __name__ == "__main__":
    print("=" * 70)
    print("精准复刻版 - 全区间")
    print("=" * 70)
    run_precision("2011-01-01", "2026-11-30")
    print("\n" + "=" * 70)
    print("精准复刻版 - 2026年 (对齐研报33.19%)")
    print("=" * 70)
    r, _, _, _ = run_precision("2026-01-05", "2026-11-30")
    chg = r["target"][r["target"].diff() != 0]
    print("2026风格切换点 (研报: 4/13成 6/15价 6/22成 7/06价):")
    for dt, p in chg.items():
        print(f"  {dt.date()}: {'成长' if p == 1 else '价值'}")
