# -*- coding: utf-8 -*-
"""
积极版 · 副引擎 (Aggressive Engine)
=================================================
独立于主引擎(precision_strategy.py), 不改动任何主引擎文件。

学习 ebabao/sr-nav 的"震荡 vs 单边牛"判断与回撤控制方法论:
  1) Regime 状态机 (单边牛=1 / 震荡熊=0)
     - Kaufman 效率比率 ER(20): |净位移| / 路径总长。高=单边趋势干净, 低=来回震荡。
     - 方向: 成长/价值比价 20周动量 > 0。
     - 环境: 沪深300 > MA120*(1+hs_exit)。
     - 滞回带进入/退出, shift(1) 滞后一周生效, 无未来函数。
  2) 牛市关阀 (抓大部分牛市收益)
     - 单边牛: 关闭价格动量闸门 + 关闭 MA40 强制过滤 -> 满仓成长吃主升浪。
     - 震荡/熊: 保留精准版三重阀门(闸门+1周确认+MA40) -> 控回撤。
  3) 回撤断路器 cooldown (ebabao v0.12)
     - 基于策略自身净值高水位(路径依赖): 回撤 <= cb_dd_start 触发。
     - 退守价值 cb_days 个交易日后强制回补 + 重置高水位(打断死亡螺旋)。
     - T日收盘判定, T+1执行, 零前视。与 regime 取或, 不叠加。

与精准版的关系: 同一批九因子信号, 精准版全程开阀对齐研报买卖点;
积极版按 regime 动态开关阀门, 目标是在牛市阶段显著扩大收益、同时用断路器压回撤。
"""
import numpy as np
import pandas as pd

from strategy import build_price_panel
from strategy_v2 import compute_signals_v2
from backtest import calc_etf_returns, COMM, SLIP
from optimize import weekly_frame, smooth_confirm
from precision_strategy import trend_state

# ---------------- Regime 参数 ----------------
ER_WIN     = 20      # 效率比率窗口(日)
ER_ENTER   = 0.28    # 进入单边牛: ER > 此值
ER_EXIT    = 0.20    # 退出单边牛: ER < 此值
MOM_WIN    = 20      # 成长/价值比价动量窗口(周)
MOM_ENTER  = 0.03    # 进入: 比价20周动量 > 3%
MOM_EXIT   = -0.02   # 退出: 比价20周动量 < -2%
HS_WIN     = 120     # 沪深300牛熊均线(日)
HS_EXIT    = -0.02   # 沪深300需 > MA120*(1-2%)

# ---------------- 信号/阀门参数 ----------------
CONFIRM     = 1      # 确认周数(与精准版一致, 保买卖点精度)
MA_WIN      = 40     # 趋势均线
TREND_EXIT  = 0.0    # 非牛时 MA40 下轨

# ---------------- 断路器参数 ----------------
CB_DD_START = -0.12  # 回撤触阈值(相对自身净值高水位) —— 网格最优: 收益最高且回撤可控
CB_DAYS     = 10     # 退守价值持续交易日数 —— 熔断仅22次, 减少收益稀释


def _weekly_index(panel):
    return panel.index.to_series().groupby(
        [panel.index.isocalendar().year, panel.index.isocalendar().week]
    ).tail(1).index


def er_regime(panel, er_win=ER_WIN, er_enter=ER_ENTER, er_exit=ER_EXIT,
              mom_win=MOM_WIN, mom_enter=MOM_ENTER, mom_exit=MOM_EXIT,
              hs_win=HS_WIN, hs_exit=HS_EXIT):
    """
    单边牛状态机: 返回周频 Series(1=单边牛/0=震荡熊), shift(1) 无未来函数。
    """
    gv = panel["g_close"] / panel["v_close"]
    er = (gv - gv.shift(er_win)).abs() / (gv.diff().abs().rolling(er_win).sum())
    wk = _weekly_index(panel)
    er_w = er.reindex(wk)
    mom_w = gv.reindex(wk) / gv.reindex(wk).shift(mom_win) - 1
    hs = panel["hs300_px"].reindex(wk)
    hs_ratio = hs / hs.rolling(hs_win).mean() - 1

    state, cur = [], 0
    for i, dt in enumerate(wk):
        e, m, h = er_w.iloc[i], mom_w.iloc[i], hs_ratio.iloc[i]
        if np.isnan(e) or np.isnan(m) or np.isnan(h):
            state.append(cur)
            continue
        if cur == 0 and (e > er_enter) and (m > mom_enter) and (h > hs_exit):
            cur = 1
        elif cur == 1 and ((e < er_exit) or (m < mom_exit)):
            cur = 0
        state.append(cur)
    return pd.Series(state, index=wk).shift(1)


def build_positions(panel, fac_df, ret, confirm=CONFIRM, ma_win=MA_WIN,
                    trend_exit=TREND_EXIT):
    """
    生成两套周频目标仓位:
      pos_bull  : 牛市用 —— 只做九因子投票+确认, 关闸门/关MA40
      pos_guard : 非牛用 —— 精准版三重阀门(闸门+确认+MA40)
    """
    wf, _ = weekly_frame(panel, fac_df, ret)
    mean = wf.mean(axis=1)
    sig = np.sign(mean)

    # === 牛市仓位: 关阀 ===
    pos_bull = smooth_confirm(pd.Series(sig, index=wf.index), confirm=confirm)
    pos_bull = pos_bull.map({1: 1, -1: 0, 0: 0})

    # === 非牛仓位: 精准版三重阀门 ===
    pm = np.sign(wf["f_price_mom"])
    sig_g = sig.where(sig == pm, 0)          # 价格动量闸门
    pos_g = smooth_confirm(pd.Series(sig_g, index=wf.index), confirm=confirm)
    pos_g = pos_g.map({1: 1, -1: 0, 0: 0})
    pos_guard = pos_g.where(trend_state(panel, wf.index, ma_win, trend_exit) == 1, 0)

    return pos_bull, pos_guard


def run_aggressive(panel, ret, pos_bull, pos_guard, regime,
                   start, end, cb_dd_start=CB_DD_START, cb_days=CB_DAYS,
                   use_breaker=True, verbose=True):
    """
    逐日回测(路径依赖, 零前视):
      - regime=1 -> pos_bull(关阀); regime=0 -> pos_guard(开阀)
      - cooldown: 自身回撤触阈值 -> 退守价值 cb_days 日 -> 回补+重置高水位
    """
    dates_all = panel.index
    # 信号用完整历史(shift已含), 回测只遍历区间内日期, nav从1.0起
    bt_dates = dates_all[(dates_all >= pd.Timestamp(start)) & (dates_all <= pd.Timestamp(end))]

    # regime 映射到日频: 取最近一个<=当日的周末信号(周末收盘算, 当日及之后有效)
    reg_daily = regime.reindex(dates_all, method="ffill").fillna(0)
    # 仓位周频 -> 日频: ffill 后再 shift(1) 交易日(周末算, 下一交易日执行)
    bull_daily = pos_bull.reindex(dates_all, method="ffill").shift(1)
    guard_daily = pos_guard.reindex(dates_all, method="ffill").shift(1)

    nav, peak = 1.0, 1.0
    cb_end_idx, cb_events = -1, 0
    navs, targets, dds = [], [], []
    pos_prev = 0

    g_ret = ret["growth_leg"].reindex(dates_all).fillna(0)
    v_ret = ret["value_leg"].reindex(dates_all).fillna(0)

    for j, dt in enumerate(bt_dates):
        # ---- 今日持仓: cooldown 优先 ----
        if use_breaker and j <= cb_end_idx:
            pos_t = 0
        else:
            base = bull_daily.loc[dt] if reg_daily.loc[dt] == 1 else guard_daily.loc[dt]
            pos_t = 0 if pd.isna(base) else int(base)

        # ---- 盯市(昨日持仓已由上一轮决定, 这里用 pos_t 作为今日持仓) ----
        asset_ret = g_ret.loc[dt] if pos_t == 1 else v_ret.loc[dt]
        turnover = abs(pos_t - pos_prev)
        nav *= (1 + asset_ret - turnover * (COMM + SLIP))
        pos_prev = pos_t
        if nav > peak:
            peak = nav
        dd = nav / peak - 1.0

        # ---- 收盘后判定 cooldown(T日算, T+1起退守) ----
        if use_breaker and (dd <= cb_dd_start) and (j > cb_end_idx):
            cb_end_idx = j + int(cb_days)
            cb_events += 1
            peak = nav  # 重置高水位, 防"越退越低"重复触发

        navs.append(nav)
        targets.append(pos_t)
        dds.append(dd)

    nav_s = pd.Series(navs, index=bt_dates)
    tgt_s = pd.Series(targets, index=bt_dates)
    sr = nav_s.pct_change().fillna(0)
    r = sr.dropna()
    years = len(r) / 244
    total = nav_s.iloc[-1] - 1
    ann = (1 + total) ** (1 / years) - 1 if years > 0 else 0
    vol = r.std() * np.sqrt(244)
    sharpe = (r.mean() * 244) / vol if vol > 0 else 0
    mdd = (nav_s / nav_s.cummax() - 1).min()
    switches = int((tgt_s.diff().abs() > 0).sum())

    if verbose:
        print(f"区间 {start} ~ {end}")
        print(f"累计{total*100:.2f}% 年化{ann*100:.2f}% 回撤{mdd*100:.2f}% "
              f"夏普{sharpe:.2f} 切换{switches} 熔断{cb_events}次")
    return dict(total=total, ann=ann, mdd=mdd, sharpe=sharpe, switches=switches,
                nav=nav_s, target=tgt_s, dd=pd.Series(dds, index=bt_dates),
                cb_events=cb_events)


def run_full(start="2011-01-01", end="2026-12-04", verbose=True):
    panel = build_price_panel()
    fac = compute_signals_v2(panel)
    ret = calc_etf_returns(panel)
    regime = er_regime(panel)
    pos_bull, pos_guard = build_positions(panel, fac, ret)
    r = run_aggressive(panel, ret, pos_bull, pos_guard, regime, start, end, verbose=verbose)
    return r, panel, fac, ret, regime, pos_bull, pos_guard


if __name__ == "__main__":
    print("=" * 70)
    print("积极版副引擎 - 全区间")
    print("=" * 70)
    r, panel, fac, ret, regime, pb, pg = run_full("2011-01-01", "2026-12-04")
    print(f"单边牛周占比: {regime.fillna(0).mean()*100:.1f}%")
    print("\n" + "=" * 70)
    print("积极版副引擎 - 2026年")
    print("=" * 70)
    r26, *_ = run_full("2026-01-05", "2026-12-04")
    chg = r26["target"][r26["target"].diff() != 0]
    print("2026切换点:")
    for dt, p in chg.items():
        print(f"  {dt.date()}: {'成长' if p == 1 else '价值'}")
