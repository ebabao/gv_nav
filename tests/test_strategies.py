# -*- coding: utf-8 -*-
"""回归测试：三策略指标对齐基线 + 无前视校验 + 接口契约。"""
import os, sys, unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'engine'))
import api

# 冻结基线（来自已交付报告，严格无前视T+1口径）
# 主引擎已于 2026-12 扶正为研报对齐版（周频九因子投票，无闸门无MA40），基线随之更新；
# 副引擎V4 / 组合版V4 未改动，基线保持不变。
BASELINE = {
    # 主引擎2026-12新增沪深300系统性风险闸门：回撤-43%->-26%、年化15.85%->18.63%、夏普0.73->1.01。
    # 2026-12补2015-2019超大单/主力资金月频数据（东方财富妙想，与现有83月重叠验证0差异）：
    # 资金因子覆盖2020->2015，年化18.63%->19.68%、夏普1.01->1.04，2026买卖点与最新成长信号不变。
    'main':       {'cagr': 0.1968, 'mdd': -0.2602, 'sharpe': 1.04, 'final': 17.25},
    'aggressive': {'cagr': 0.2014, 'mdd': -0.2251, 'sharpe': 1.06, 'final': 18.35},
    'blend':      {'cagr': 0.2078, 'mdd': -0.1792, 'sharpe': 1.10, 'final': 19.97},
    # 高配版·日频精准 v4.4 上线：命中率52%、ETF年化高于主引擎、回撤更浅。
    'premium':    {'cagr': 0.2234, 'mdd': -0.2204, 'sharpe': 1.12, 'final': 24.44},
    # 第五组合·四引擎等权补回版 v4.5 上线：四引擎真实仓位等权，回撤最浅、夏普/卡玛最高。
    'fifth':      {'cagr': 0.2056, 'mdd': -0.1626, 'sharpe': 1.18, 'final': 19.38},
}
TOL = {'cagr': 0.005, 'mdd': 0.005, 'sharpe': 0.03, 'final': 0.15}


class TestStrategyBaseline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.navs = api.get_all_nav()

    def test_01_baseline_metrics(self):
        """三策略核心指标对齐冻结基线（防策略逻辑被误改）。"""
        for k, exp in BASELINE.items():
            got = api.summarize(self.navs[k])
            for m, ev in exp.items():
                gv = got[m]
                self.assertIsNotNone(gv, f'{k}.{m} 不应为None')
                self.assertLess(abs(gv-ev), TOL[m],
                                f'{k}.{m}: 期望{ev:.4f}±{TOL[m]}, 实际{gv:.4f}')

    def test_02_blend_dual_outperform(self):
        """组合版V4收益回撤双超副引擎V4。"""
        b, a = api.summarize(self.navs['blend']), api.summarize(self.navs['aggressive'])
        self.assertGreater(b['cagr'], a['cagr'], '组合版年化应高于副引擎')
        self.assertGreater(b['mdd'], a['mdd'], '组合版回撤应浅于副引擎')
        self.assertGreater(b['sharpe'], a['sharpe'], '组合版夏普应高于副引擎')

    def test_03_no_lookahead_length(self):
        """三策略净值长度一致、同起止（口径统一）。"""
        lengths = {k: len(v) for k, v in self.navs.items()}
        self.assertEqual(len(set(lengths.values())), 1, f'净值长度不一致: {lengths}')
        # 结束日动态对齐数据面板最后交易日（数据更新后不再手改断言）
        for k, v in self.navs.items():
            self.assertEqual(str(v.index[0].date()), '2011-01-04')
            self.assertEqual(str(v.index[-1].date()), api.END_DEFAULT)

    def test_04_nav_sanity(self):
        """净值恒正、无NaN。"""
        for k, v in self.navs.items():
            self.assertTrue((v > 0).all(), f'{k} 净值时而负')
            self.assertEqual(v.isna().sum(), 0, f'{k} 净值含NaN')

    def test_05_premium_hit_and_contract(self):
        """高配版契约：命中率>45%、全区间年化高于主引擎、信号含premium。"""
        d = api.daily_engine()
        self.assertGreater(d['hit'], 0.45, f"高配版命中率应>45%, 实际{d['hit']:.3f}")
        self.assertIn('perf', d)
        s = api.latest_signal()
        self.assertIn('premium', s['engines'])

    def test_06_flow_has_premium(self):
        """调仓流水包含高配版引擎记录。"""
        rows = api.rebalance_log()
        self.assertTrue(any(r['engine'] == 'premium' for r in rows),
                        '调仓流水应包含高配版(premium)记录')

    def test_07_fifth_contract(self):
        """第五组合契约：等权补回版回撤最浅、信号含 fifth、流水含 fifth。"""
        s = api.summarize(self.navs['fifth'])
        self.assertGreater(s['mdd'], api.summarize(self.navs['main'])['mdd'],
                           '等权补回版回撤应浅于主引擎')
        self.assertGreater(s['mdd'], api.summarize(self.navs['premium'])['mdd'],
                           '等权补回版回撤应浅于高配版')
        sig = api.latest_signal()
        self.assertIn('fifth', sig['engines'], '信号应包含第五组合')
        rows = api.rebalance_log()
        self.assertTrue(any(r['engine'] == 'fifth' for r in rows),
                        '调仓流水应包含第五组合(fifth)记录')


class TestAPIMore(unittest.TestCase):
    def test_monthly_shape(self):
        nav = api.get_nav('blend')
        m = api.monthly_returns(nav)
        self.assertIn('2026', m)
        self.assertIn('1', m['2026'])

    def test_yearly_shape(self):
        nav = api.get_nav('blend')
        y = api.yearly_stats(nav)
        self.assertTrue(any(r['year'] == 2026 for r in y))

    def test_signal_engine(self):
        s = api.latest_signal()
        self.assertIn(s['regime'], ['单边牛', '震荡/熊'])
        self.assertEqual(s['hot_fuse_count'], 2, '过热熔断全区间应触发2次')

    def test_invalid_strategy(self):
        with self.assertRaises(KeyError):
            api.get_nav('unknown')


if __name__ == '__main__':
    unittest.main(verbosity=2)
