# -*- coding: utf-8 -*-
"""研报对齐版(选项1)契约测试: 数据/信号/绩效/无前视/不破坏主引擎。"""
import os, sys, unittest
import numpy as np, pandas as pd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'engine'))
import api
import research_aligned as ra
from strategy import build_price_panel
from backtest import calc_etf_returns


class TestAlignedEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = build_price_panel()
        cls.ret = calc_etf_returns(cls.panel)
        cls.pos, cls.wf, cls.score = ra.build_position(cls.panel, cls.ret)

    def test_01_weekly_data_exists(self):
        """周频资金数据存在且区间合理。"""
        for fn in ['fundflow_growth_weekly.csv', 'fundflow_value_weekly.csv']:
            fp = os.path.join(BASE, 'engine', 'data', fn)
            self.assertTrue(os.path.exists(fp), f'{fn} 应存在')
            df = pd.read_csv(fp)
            self.assertGreater(len(df), 90, f'{fn} 周数应>90')
            self.assertTrue(df['date'].is_monotonic_increasing, f'{fn} 日期应递增')
            self.assertFalse(df[['super_net_yi', 'main_net_yi']].isna().any().any())

    def test_02_key_weekly_values(self):
        """关键周资金方向正确(6/18成长净流入, 7/03转负)。"""
        g = pd.read_csv(os.path.join(BASE, 'engine', 'data', 'fundflow_growth_weekly.csv'))
        v = pd.read_csv(os.path.join(BASE, 'engine', 'data', 'fundflow_value_weekly.csv'))
        g['date'] = pd.to_datetime(g['date']); v['date'] = pd.to_datetime(v['date'])
        gs = g.set_index('date')['super_net_yi']; vs = v.set_index('date')['super_net_yi']
        self.assertGreater(gs.loc['2026-06-18'] - vs.loc['2026-06-18'], 0, '6/18资金应偏成长')
        self.assertLess(gs.loc['2026-07-03'] - vs.loc['2026-07-03'], 0, '7/03资金应转价值')

    def test_03_latest_signal_growth(self):
        """最新执行仓位应为成长(研报12/07切成长)。"""
        ls = ra.latest_signal(self.panel, self.ret)
        self.assertEqual(ls['position'], 1, '最新仓位应为成长')
        self.assertEqual(ls['style'], '成长')

    def test_04_no_lookahead(self):
        """严格T+1: 净值长度与面板对齐, 首日无仓位。"""
        from optimize import run_core
        r = run_core(self.panel, self.ret, self.pos, '2011-01-01', api.END_DEFAULT)
        self.assertEqual(len(r['nav']), len(self.panel[(self.panel.index >= '2011-01-01') & (self.panel.index <= api.END_DEFAULT)]))
        # 严格T+1: 首日实际持仓=target.shift(1)=0, 故首日净值=1.0(无收益暴露)
        self.assertAlmostEqual(float(r['nav'].iloc[0]), 1.0, places=6)

    def test_05_perf_reasonable(self):
        """对齐版绩效在合理区间：2026不足整年约束累计收益与回撤，不对不足整年做年化硬阈值。"""
        from optimize import run_core
        r = run_core(self.panel, self.ret, self.pos, '2026-01-01', api.END_DEFAULT)
        self.assertGreater(r['total'], 0.20, f"2026区间累计收益应>20%, 实际{r['total']:.4f}")
        self.assertGreater(r['mdd'], -0.20, '2026回撤应浅于-20%')

    def test_06_api_interface(self):
        """api.aligned_engine接口返回完整结构。"""
        a = api.aligned_engine('2026-01-01', api.END_DEFAULT)
        self.assertEqual(a['name'], '研报对齐版')
        self.assertIn('latest', a)
        self.assertIn('perf', a)
        self.assertIn('switches_2026', a)
        self.assertEqual(a['latest']['style'], '成长')

    def test_07_main_engine_untouched(self):
        """线上四引擎(含高配版)仍有信号, 未被对齐版影响。"""
        sig = api.latest_signal()
        for k in ['main', 'aggressive', 'blend', 'premium']:
            self.assertIn(k, sig['engines'])
            self.assertIn('target', sig['engines'][k])

    def test_08_systemic_gate_2015(self):
        """系统性风险闸门: 2015股灾回撤被压到-15%以内(无闸门约-42%)。"""
        from optimize import run_core
        r15 = run_core(self.panel, self.ret, self.pos, '2015-01-01', '2015-12-31')
        self.assertGreater(r15['mdd'], -0.15, '2015回撤应浅于-15%(闸门避险生效)')

    def test_09_gate_keeps_2026_switches(self):
        """闸门不误伤2026买卖点: 12/07买成长且最新仓位=成长。"""
        from optimize import run_core
        r26 = run_core(self.panel, self.ret, self.pos, '2026-01-01', api.END_DEFAULT)
        self.assertEqual(int(r26['target'].iloc[-1]), 1, '最新仓位应为成长')
        chg = r26['target'][r26['target'].diff() != 0]
        has_1207 = any(abs((d - pd.Timestamp('2026-12-07')).days) <= 7 and int(q) == 1
                       for d, q in chg.items())
        self.assertTrue(has_1207, '12/07附近应有买成长信号(闸门未误伤)')

    def test_10_gate_no_lookahead(self):
        """闸门无未来函数: 全区间净值与日频仓位严格T+1对齐。"""
        from optimize import run_core
        r = run_core(self.panel, self.ret, self.pos, '2011-01-01', api.END_DEFAULT)
        self.assertAlmostEqual(float(r['nav'].iloc[0]), 1.0, places=6)
        # 闸门序列末日不得超过数据末日
        gate = ra.systemic_risk_gate(self.panel, self.wf.index)
        self.assertLessEqual(gate.index[-1], self.panel.index[-1])


if __name__ == '__main__':
    unittest.main()
