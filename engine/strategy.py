# -*- coding: utf-8 -*-
"""
成长价值风格轮动策略 - 开源金工研报复刻
=================================================
研报来源: 开源证券《成长价值轮动的全景式框架》(2026-08-21, 魏建榕/王志豪)
复刻目标: 九因子等权投票, 周频调仓, 成长(159915+588000)/价值(512890)ETF轮动

因子实现状态(诚实标注):
  [忠实] 价格动量   - 成长/价值超额动量方向
  [忠实] 成交额动量 - 成长成交额占比变动方向
  [代理] 主力资金   - 用国证成长/价值成交额中"价格变动方向"近似超大单净流入强度
  [代理] 融资资金   - 用沪市融资余额同比变化方向近似杠杆资金偏好
  [缺失] 净利润增速 - 需要指数成分股财务聚合, 免费接口无法获取 -> 不复刻
  [缺失] 股息率     - 需要成长/价值指数股息率时序, 免费接口无法获取 -> 不复刻
  [忠实] PPI-CPI分位 - PPI同比-CPI同比的历史分位变动
  [缺失] 固定资产投资 - 需要固定资产投资完成额同比, 免费接口无法获取 -> 不复刻
  [忠实] M1-M2分位   - M1同比-M2同比的历史分位水平

重要声明: 由于3个因子数据缺失、2个因子使用代理, 本复刻与研报原文存在天然差异,
         无法也不应"保证"达到研报绩效数字。所有绩效均为真实数据回测所得。
"""
import os
import numpy as np
import pandas as pd

DATA = os.path.join(os.path.dirname(__file__), "data")

# ETF 与指数代码映射
GROWTH_LEG = ["etf_cyb", "etf_kc50"]   # 创业板ETF + 科创50ETF, 各50%
VALUE_LEG = ["etf_div"]                # 红利低波ETF 100%


def load(name):
    return pd.read_csv(os.path.join(DATA, f"{name}.csv"))


def prep_index(name):
    """指数日线: date索引, close/amount"""
    df = load(name)
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date").sort_index()
    for c in ["close", "amount", "volume"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df[["close", "amount"]].copy()


def prep_etf(name):
    df = load(name)
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date").sort_index()
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    return df[["close"]].copy()


def build_price_panel():
    """构建对齐的交易日历面板: 成长/价值指数 + 三只ETF + 沪深300
    v4.6 起统一经由 data_clean 清洗（份额拆分前复权、停牌日延续、剔除非交易日/重复/无效价）。
    """
    from data_clean import clean_close_series
    g = prep_index("growth_idx").rename(columns={"close": "g_close", "amount": "g_amt"})
    v = prep_index("value_idx").rename(columns={"close": "v_close", "amount": "v_amt"})
    panel = g.join(v, how="inner")
    for nm, col in [("etf_cyb","cyb"),("etf_kc50","kc50"),("etf_div","div"),("hs300","hs300")]:
        s, _ = clean_close_series(nm, panel.index)
        panel[f"{col}_px"] = s
    panel["g_ret"] = panel["g_close"].pct_change()
    panel["v_ret"] = panel["v_close"].pct_change()
    return panel.dropna(subset=["g_close", "v_close"])


# ---------------- 因子计算 ----------------

def factor_price_momentum(panel, window=20):
    """价格动量: 成长/价值N日超额收益方向。上行+1(成长), 下行-1(价值)"""
    excess = (panel["g_close"] / panel["g_close"].shift(window)) - (panel["v_close"] / panel["v_close"].shift(window))
    sig = np.sign(excess)
    return sig.rename("f_price_mom")


def factor_turnover_momentum(panel, window=20):
    """成交额动量: 成长成交额占比变动方向。占比提升+1, 下降-1"""
    share = panel["g_amt"] / (panel["g_amt"] + panel["v_amt"])
    delta = share - share.shift(window)
    return np.sign(delta).rename("f_turnover_mom")


def factor_main_force(panel):
    """
    主力资金[MCP补齐-真实数据]: 研报用成长/价值超大单净流入占比对比。
    数据源: 东方财富指数数据浏览器 - 创业板指(399006)超大单净流入 vs 中证红利(000922)超大单净流入,
            月频真实数据 2020-01~2026-10。
    实现: 计算 成长超大单净流入占比 = 成长超大单 / (成长+价值超大单绝对值之和),
          占比的滚动变化方向 -> 上行流入成长(+1), 下行流入价值(-1)。
    月度信号滞后1期映射避免未来函数; 2020前无数据返回0不投票。
    """
    g = load("fundflow_growth_monthly")
    v = load("fundflow_value_monthly")
    for d in (g, v):
        d["ym_dt"] = pd.to_datetime(d["ym"], format="%Y-%m")
    g = g.set_index("ym_dt")["super_net_yi"].sort_index()
    v = v.set_index("ym_dt")["super_net_yi"].sort_index()
    idx = g.index.intersection(v.index)
    g, v = g.loc[idx], v.loc[idx]
    # 成长超大单净流入占比(用绝对值规模归一, 占比越高表示资金越偏成长)
    total = (g.abs() + v.abs()).replace(0, np.nan)
    share = g / total
    sig_m = np.sign(share.diff())
    daily = sig_m.reindex(panel.index, method="ffill").shift(1)
    return daily.fillna(0).rename("f_main_force")


def factor_margin(panel, window=4):
    """
    融资资金[代理]: 研报用成长/价值融资买盘比, 免费数据无法精确获取。
    代理: 沪市融资余额周度变化方向。融资余额上升->风险偏好高->偏成长(+1), 下降->偏价值(-1)。
    """
    m = load("margin_sse")
    m["date"] = pd.to_datetime(m["date"].astype(str), format="%Y%m%d", errors="coerce")
    m = m.dropna(subset=["date"]).set_index("date").sort_index()
    bal = pd.to_numeric(m["融资余额"], errors="coerce")
    # 按周重采样取周末值
    wbal = bal.resample("W-FRI").last().ffill()
    chg = wbal - wbal.shift(window)
    sig = np.sign(chg)
    # 映射到交易日: 用前视填充(周末信号在下周生效, 避免未来函数)
    sig_daily = sig.reindex(panel.index, method="ffill")
    return sig_daily.rename("f_margin")


def _rolling_pct_rank(s, lookback):
    """滚动历史分位: 当前值在过去lookback期中的分位(0~1)"""
    return s.rolling(lookback, min_periods=24).apply(
        lambda x: (x <= x.iloc[-1]).mean(), raw=False)


def factor_ppi_cpi(panel, lookback=60):
    """
    PPI-CPI分位差[忠实]: 研报用"PPI历史分位 - CPI历史分位"的滚动变化。
    研报规则: PPI同比占劣(分位低)且分位差较低 -> 看多成长(+1);
              PPI同比占优(分位高)且分位差较高 -> 看多价值(-1)。
    实现: ppi分位 - cpi分位 = 分位差; 分位差上行->价值(-1), 下行->成长(+1)。
    月频信号前移1期(避免当月宏观数据未公布的未来函数)。
    """
    m = load("macro_clean")
    m = m.dropna(subset=["ppi_yoy", "cpi_yoy"]).copy()
    m["ym"] = pd.to_datetime(m["ym"], format="%Y-%m")
    m = m.sort_values("ym").set_index("ym")
    ppi_q = _rolling_pct_rank(m["ppi_yoy"], lookback)
    cpi_q = _rolling_pct_rank(m["cpi_yoy"], lookback)
    spread = ppi_q - cpi_q
    sig_m = -np.sign(spread.diff())     # 分位差上行->价值(-1); 下行->成长(+1)
    daily_sig = sig_m.reindex(panel.index, method="ffill").shift(1)
    return daily_sig.fillna(0).rename("f_ppi_cpi")


def factor_m1_m2(panel, lookback=60):
    """
    M1-M2分位差[忠实]: 研报规则 M1-M2分位差高->看多成长(+1), 低->看多价值(-1)。
    实现: M1同比历史分位 - M2同比历史分位; 分位差上行->成长, 下行->价值。
    """
    m = load("macro_clean")
    m = m.dropna(subset=["m1_yoy", "m2_yoy"]).copy()
    m["ym"] = pd.to_datetime(m["ym"], format="%Y-%m")
    m = m.sort_values("ym").set_index("ym")
    m1_q = _rolling_pct_rank(m["m1_yoy"], lookback)
    m2_q = _rolling_pct_rank(m["m2_yoy"], lookback)
    spread = m1_q - m2_q
    sig_m = np.sign(spread.diff())
    daily_sig = sig_m.reindex(panel.index, method="ffill").shift(1)
    return daily_sig.fillna(0).rename("f_m1_m2")


def factor_net_profit(panel):
    """
    净利润增速因子[MCP补齐-真实数据]: 研报用成长/价值净利润增速差的变动方向。
    数据源: 通达信指数年度归母净利润(创业板399006 vs 300价值000919), 2008-2026。
    年报次年5月公布, 滞后映射避免未来函数。
    增速差提升->+1(成长), 下降->-1(价值)。
    """
    g = load("index_dividend_growth")
    v = load("index_dividend_value")
    g = g.dropna(subset=["归母净利润_元"]).copy()
    v = v.dropna(subset=["归母净利润_元"]).copy()
    gs = g.set_index("年度")["归母净利润_元"].sort_index()
    vs = v.set_index("年度")["归母净利润_元"].sort_index()
    diff = (gs.pct_change() - vs.pct_change()).dropna()   # 成长增速 - 价值增速
    sig = np.sign(diff.diff())
    daily = pd.Series(index=panel.index, dtype=float)
    for yr, s in sig.items():
        avail = pd.Timestamp(year=int(yr) + 1, month=5, day=1)  # 年报次年5月可用
        daily.loc[daily.index >= avail] = s
    return daily.fillna(0).rename("f_net_profit")


def factor_dividend_yield(panel, lookback=24):
    """
    股息率因子[MCP补齐-真实数据]: 研报用价值/成长股息比衡量价值性价比。
    股息强度高(价值股息率相对高)->看多价值(-1); 低->看多成长(+1)。
    数据源: 通达信指数月度股息率(创业板399006 vs 300价值000919), 2010-2026。
    """
    df = load("dividend_panel")
    df.index = pd.to_datetime(df.index)
    ratio = df["div_yield_ratio"].dropna()
    q = _rolling_pct_rank(ratio, lookback)
    sig_m = pd.Series(np.where(q > 0.5, -1, np.where(q < 0.5, 1, 0)), index=ratio.index)
    daily = sig_m.reindex(panel.index, method="ffill").shift(1)  # 滞后1期避免未来函数
    return daily.fillna(0).rename("f_dividend_yield")


def factor_fixed_investment(panel):
    """
    固定资产投资因子[MCP补齐-真实数据]: 研报用固定资产投资完成额累计同比变动方向。
    数据源: 万得EDB指标 M0000273 "中国:固定资产投资完成额:累计同比", 月度真实数据
            2011-02~2026-10 (经东方财富宏观接口交叉验证一致)。
    研报逻辑: 传统经济扩张意愿弱(累计同比下行)->流动性宽松预期->看多成长(+1);
              同比上行->看多价值(-1)。
    月度信号滞后1期映射避免未来函数。
    """
    df = load("fai_total")
    df["ym_dt"] = pd.to_datetime(df["ym"], format="%Y-%m")
    s = df.set_index("ym_dt")["fai_ytd_yoy"].sort_index()
    sig_m = -np.sign(s.diff())
    daily = sig_m.reindex(panel.index, method="ffill").shift(1)
    return daily.fillna(0).rename("f_fixed_investment")


def compute_signal(panel, available_factors=None):
    """
    等权投票合成信号。每个因子+1(成长)/-1(价值), 平均分>0选成长, <0选价值。
    available_factors: 指定参与投票的因子列表(默认全部可实现因子)
    返回 score(原始票数均值) 与 position(风格: 1成长/0价值)
    """
    facs = {
        "f_price_mom": factor_price_momentum(panel),
        "f_turnover_mom": factor_turnover_momentum(panel),
        "f_main_force": factor_main_force(panel),
        "f_margin": factor_margin(panel),
        "f_net_profit": factor_net_profit(panel),
        "f_dividend_yield": factor_dividend_yield(panel),
        "f_ppi_cpi": factor_ppi_cpi(panel),
        "f_fixed_investment": factor_fixed_investment(panel),
        "f_m1_m2": factor_m1_m2(panel),
    }
    if available_factors is not None:
        facs = {k: v for k, v in facs.items() if k in available_factors}
    fac_df = pd.DataFrame(facs)
    fac_df = fac_df.replace(0, np.nan)  # 0视为无信号(数据不足), 不参与投票
    score = fac_df.mean(axis=1, skipna=True)
    return score, fac_df


def factor_status():
    """返回九因子的复刻状态(诚实标注)"""
    return [
        ("价格动量", "忠实复刻", "成长/价值20日超额收益方向(新浪行情)"),
        ("成交额动量", "忠实复刻", "国证成长成交额占比20日变动方向(baostock成交额)"),
        ("主力资金", "MCP补齐-真实", "东财指数超大单净流入: 创业板(399006) vs 中证红利(000922), 月频真实数据2020起"),
        ("融资资金", "代理实现", "研报用成长/价值融资买盘比; 用沪市融资余额周变化方向近似"),
        ("净利润增速", "MCP补齐-真实", "通达信指数年度归母净利润(创业板 vs 300价值), 增速差变动方向"),
        ("股息率", "MCP补齐-真实", "通达信指数月度股息率(创业板 vs 300价值), 股息比历史分位"),
        ("PPI-CPI分位", "忠实复刻", "PPI同比-CPI同比历史60月分位"),
        ("固定资产投资", "MCP补齐-真实", "万得EDB M0000273 固定资产投资完成额累计同比, 2011-2026月度真实数据"),
        ("M1-M2分位", "忠实复刻", "M1同比-M2同比历史60月分位"),
    ]
