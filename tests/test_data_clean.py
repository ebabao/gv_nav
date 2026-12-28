# -*- coding: utf-8 -*-
"""数据清洗专项回归测试：拆分复权、官方停牌延续、幂等性、回测区间无缺失与无假跌幅。"""
import os, sys, json, unittest
import pandas as pd
import numpy as np

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'engine'))
import data_clean
from strategy import build_price_panel
from backtest import calc_etf_returns


class TestDataClean(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cal = data_clean.trading_calendar()
        cls.bt_cal = cls.cal[cls.cal >= pd.Timestamp('2021-01-01')]
        cls.div_s, cls.div_a = data_clean.clean_close_series('etf_div', cls.cal)
        cls.cyb_s, cls.cyb_a = data_clean.clean_close_series('etf_cyb', cls.cal)

    def test_01_audit_all_pass_and_json_serializable(self):
        rep = data_clean.audit_report()
        self.assertTrue(rep['all_pass'], '清洗审计必须全部通过')
        self.assertEqual(rep['expected_first_trade_date'], '2021-01-04')
        json.dumps(rep)  # 可被标准 json 序列化（无 numpy.bool_ 混入）

    def test_02_div_split_adjustment_and_suspension(self):
        # 2021-10-21 原始收盘 1.639，1:2 拆分后前复权应为 0.8195
        self.assertAlmostEqual(float(self.div_s.loc['2021-10-21']), 0.8195, places=6)
        # 2021-10-22 官方拆分停牌：价格前向延续、当日收益 0
        self.assertAlmostEqual(float(self.div_s.loc['2021-10-22']), 0.8195, places=6)
        # 2021-10-25 复牌真实跌幅约 -2.26%，绝不能出现未复权的 -51.13% 假跌幅
        r_res = self.div_s.pct_change()
        self.assertAlmostEqual(float(r_res.loc['2021-10-25']), 0.801 / 0.8195 - 1, places=5)
        self.assertGreater(float(r_res.loc['2021-10-25']), -0.10, '拆分假跌幅未消除')
        # 全回测区间价值腿无超过 -15% 的异常单日暴跌
        r_bt = self.div_s.reindex(self.bt_cal).pct_change().dropna()
        self.assertGreater(float(r_bt.min()), -0.15)

    def test_03_cyb_suspension_fill(self):
        self.assertIn('2021-02-08', self.cyb_a['suspension_fills_in_backtest'])
        self.assertAlmostEqual(float(self.cyb_s.loc['2021-02-08']), float(self.cyb_s.loc['2021-02-05']), places=6)
        self.assertEqual(float(self.cyb_s.pct_change().loc['2021-02-08']), 0.0)

    def test_04_idempotent_and_raw_untouched(self):
        raw = pd.read_csv(os.path.join(BASE, 'engine', 'data', 'etf_div.csv'))
        s2, _ = data_clean.clean_close_series('etf_div', self.cal, raw_df=raw)
        pd.testing.assert_series_equal(self.div_s, s2)
        raw_pre = pd.to_numeric(raw.loc[raw['date'] == '2021-10-20', 'close']).iloc[0]
        clean_pre = float(self.div_s.loc['2021-10-20'])
        # 原始 CSV 未被改写（仍是不复权价格，约为清洗价的 2 倍）
        self.assertAlmostEqual(raw_pre / clean_pre, 2.0, places=6)

    def test_05_panel_and_returns_clean_in_2021(self):
        panel = build_price_panel()
        ret = calc_etf_returns(panel)
        p21 = panel.loc[panel.index >= '2021-01-01']
        for col in ['cyb_px', 'kc50_px', 'div_px', 'hs300_px']:
            self.assertEqual(p21[col].isna().sum(), 0, f'{col} 2021后含NaN')
            self.assertTrue((p21[col] > 0).all(), f'{col} 含非正价格')
        self.assertEqual(ret['growth_leg'].loc['2021-01-01':].isna().sum(), 0)
        self.assertEqual(ret['value_leg'].loc['2021-01-01':].isna().sum(), 0)
        # 真实涨停/大波动保留，未被错误截断（2024-09-30 创业板ETF 20%涨停）
        self.assertAlmostEqual(float(ret['cyb'].loc['2024-09-30']), 0.20, delta=0.001)


if __name__ == '__main__':
    unittest.main(verbosity=2)
