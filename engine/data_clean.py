# -*- coding: utf-8 -*-
"""
统一价格数据清洗层 (data_clean)
=====================================================================
原则：纯函数、幂等、不改写原始 CSV、不编造价格、不消除真实市场涨跌。

清洗规则（按顺序执行）：
  1. 日期解析：非法日期行剔除；按日期去重(保留最后一条)并严格升序排列。
  2. 收盘价有效性：非数值 / NaN / <=0 的行剔除。
  3. 官方公司行动复权（仅份额拆分，无现金分红影响区间）：
     - 512890 (etf_div) 于 2021-10-22 实施 1:2 份额拆分（10-21 为权益登记日，10-22 停牌，
       10-25 复牌）。对 2021-10-22 之前的收盘价统一乘 0.5（前复权到当前价格尺度）。
       该系数对拆分前历史固定、对拆分后及未来增量恒为 1，故幂等且与每日增量兼容。
     - 159915 / 588000 / 沪深300 在 2021 年后经与腾讯前复权逐日比对无拆分、无现金分红偏离。
  4. 交易日历对齐与非交易日剔除：以成长/价值指数共同交易日历为准 reindex，
     自动剔除周末/节假日脏行及超出指数最新交易日的盘中残线。
  5. 官方停牌日前向延续（ffill）：仅对已上市区间内的缺失交易日延续前一交易日收盘价，
     停牌日收益记 0，复牌日反映真实累计涨跌（不用指数代替、不后填预支未来价格）：
     - 159915: 2021-02-08 持有人大会计票停牌（易方达公告，2-09 复牌）
     - 512890: 2021-10-22 份额拆分停牌（华泰柏瑞公告，10-25 复牌）
     上市前 leading NaN 一律保留，不虚构 ETF 上市前行情。
"""
import os
import pandas as pd
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, 'data')
BACKTEST_START = '2021-01-01'

# 官方公告核实过的公司行动表（factor 乘在 effective_date 之前的收盘价上）
CORP_ACTIONS = {
    'etf_div': [
        {
            'effective_date': '2021-10-22',
            'factor': 0.5,
            'kind': '份额拆分',
            'ratio': '1:2',
            'ref': '上交所公告 512890_20211013_1_2Xtwl8uy.pdf；华泰柏瑞2021-10-25拆分结果公告',
        },
    ],
}

# 官方公告核实过的停牌日（用于审计核对，清洗本身对全部官方停牌通用 ffill）
KNOWN_SUSPENSIONS = {
    'etf_cyb': ['2021-02-08'],
    'etf_div': ['2021-10-22'],
}

ETF_NAMES = ('etf_cyb', 'etf_kc50', 'etf_div', 'hs300')


def load_raw(name, data_dir=DATA_DIR):
    df = pd.read_csv(os.path.join(data_dir, f'{name}.csv'))
    if 'date' not in df.columns:
        df = df.rename(columns={df.columns[0]: 'date'})
    return df


def clean_close_series(name, calendar, raw_df=None):
    """返回 (清洗后 close Series[索引=calendar], 该标的清洗审计 dict)。纯函数幂等。"""
    df = load_raw(name) if raw_df is None else raw_df.copy()
    calendar = pd.DatetimeIndex(pd.Series(pd.to_datetime(calendar)).dropna().unique()).sort_values()

    audit = {'name': name, 'raw_rows': int(len(df))}
    # 1. 日期清洗与去重排序
    dt_idx = pd.to_datetime(df['date'], errors='coerce')
    bad_dt = int(dt_idx.isna().sum())
    df = df.loc[dt_idx.notna()].copy()
    df.index = dt_idx[dt_idx.notna()]
    df.index.name = 'date'
    dup_rows = int(df.index.duplicated(keep='last').sum())
    df = df.loc[~df.index.duplicated(keep='last')]
    monotonic_before_sort = bool(df.index.is_monotonic_increasing)
    df = df.sort_index()

    # 2. 收盘价有效性
    close = pd.to_numeric(df['close'], errors='coerce')
    invalid_px = int((close.isna() | (close <= 0)).sum())
    close = close.loc[close.notna() & (close > 0)].copy()

    # 3. 公司行动前复权
    actions_log = []
    for act in CORP_ACTIONS.get(name, []):
        eff = pd.Timestamp(act['effective_date'])
        pre_mask = close.index < eff
        pre_n = int(pre_mask.sum())
        raw_pre_last = float(close.loc[pre_mask].iloc[-1]) if pre_n else None
        close.loc[pre_mask] = close.loc[pre_mask] * float(act['factor'])
        post_vals = close.loc[close.index >= eff]
        actions_log.append({
            'kind': act['kind'], 'ratio': act['ratio'], 'effective_date': act['effective_date'],
            'factor': act['factor'], 'adjusted_rows': pre_n, 'ref': act['ref'],
            'last_pre_close_after_adj': round(raw_pre_last * act['factor'], 6) if raw_pre_last is not None else None,
            'first_post_close': round(float(post_vals.iloc[0]), 6) if len(post_vals) else None,
        })

    # 4. 对齐交易日历（剔除非交易日/盘中残线）+ 5. 上市区间内 ffill 停牌
    cal_set = set(calendar)
    outside_span_rows = int(((close.index < calendar.min()) | (close.index > calendar.max())).sum())
    non_cal_rows = int(sum(1 for d in close.index if calendar.min() <= d <= calendar.max() and d not in cal_set))
    s = close.reindex(calendar)
    first_valid = s.first_valid_index()
    filled_dates = []
    if first_valid is not None:
        span = s.loc[first_valid:]
        na_before = span.isna()
        s.loc[first_valid:] = span.ffill()
        filled_dates = [d for d, is_na in na_before.items() if is_na]

    # 审计指标（2021 回测窗口内）
    bt_cal = calendar[calendar >= pd.Timestamp(BACKTEST_START)]
    s_bt = s.reindex(bt_cal)
    r_bt = s_bt.pct_change()
    filled_in_bt = [str(d.date()) for d in filled_dates if d >= pd.Timestamp(BACKTEST_START)]

    audit.update({
        'dropped_bad_date': bad_dt,
        'dropped_duplicates': dup_rows,
        'unsorted_before_clean': (not monotonic_before_sort),
        'dropped_invalid_close': invalid_px,
        'outside_calendar_span_rows': outside_span_rows,
        'non_trading_day_rows_removed': non_cal_rows,
        'actions': actions_log,
        'suspension_fills_in_backtest': filled_in_bt,
        'backtest_rows': int(len(bt_cal)),
        'backtest_nan_days': int(s_bt.isna().sum()),
        'min_daily_ret': round(float(r_bt.min()), 6) if r_bt.notna().any() else None,
        'max_daily_ret': round(float(r_bt.max()), 6) if r_bt.notna().any() else None,
    })
    return s, audit


def trading_calendar(data_dir=DATA_DIR):
    g = pd.read_csv(os.path.join(data_dir, 'growth_idx.csv'))
    v = pd.read_csv(os.path.join(data_dir, 'value_idx.csv'))
    gdt = pd.to_datetime(g.iloc[:, 0], errors='coerce')
    vdt = pd.to_datetime(v.iloc[:, 0], errors='coerce')
    common = sorted(set(gdt.dropna()).intersection(set(vdt.dropna())))
    return pd.DatetimeIndex(common)


def audit_report():
    """生成全标的清洗审计汇总，供 feed/看板披露与回归测试断言。"""
    cal = trading_calendar()
    bt_cal = cal[cal >= pd.Timestamp(BACKTEST_START)]
    items = {}
    all_pass = True
    for name in ETF_NAMES:
        s, a = clean_close_series(name, cal)
        # 硬校验：回测区间价格不得有 NaN、非正值，且不允许残留 <-35% 的未复权拆分悬崖
        s_bt = s.reindex(bt_cal)
        checks = {
            'no_nan_in_backtest': bool(a['backtest_nan_days'] == 0),
            'positive_price': bool((s_bt > 0).all() and s_bt.notna().all()),
            'no_split_cliff': bool(s_bt.pct_change().dropna().min() > -0.35),
            'unique_calendar': bool(s.index.is_unique and s.index.is_monotonic_increasing),
        }
        a['checks'] = checks
        a['pass'] = all(checks.values())
        all_pass = all_pass and a['pass']
        items[name] = a
    return {
        'backtest_start': BACKTEST_START,
        'expected_first_trade_date': str(bt_cal[0].date()),
        'last_trade_date': str(bt_cal[-1].date()),
        'all_pass': bool(all_pass),
        'assets': items,
        'rules': [
            '剔除非法日期/重复日期/非正或非数值收盘价/非交易日行',
            '512890 按官方公告 1:2 比例对 2021-10-22 前收盘价做前复权(×0.5)，消除10-25的-51.13%拆分假跌幅',
            '官方停牌日价格前向延续(当日收益0、复牌反映累计涨跌)：159915 2021-02-08、512890 2021-10-22',
            '上市前缺失保留NaN不后填；保留2024-09/10等真实涨停/溢价波动不做截断',
        ],
    }
