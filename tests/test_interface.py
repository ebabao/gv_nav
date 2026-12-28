# -*- coding: utf-8 -*-
"""回归测试：数据接口契约(feed) + 同步幂等。"""
import os, sys, json, unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, 'data')
REQUIRED = ['meta.json','nav.json','overview.json','monthly.json',
            'yearly.json','signal.json','drawdown.json','audit.json','clean.json']


class TestDataInterface(unittest.TestCase):
    def test_01_required_files(self):
        for f in REQUIRED:
            p = os.path.join(DATA, f)
            self.assertTrue(os.path.exists(p), f'缺少接口 {f}')
            with open(p, encoding='utf-8') as fh:
                json.load(fh)   # JSON合法

    def test_02_meta_schema(self):
        with open(os.path.join(DATA,'meta.json'), encoding='utf-8') as _f:
            m = json.load(_f)
        self.assertEqual(m['schema'], 'growth-value-rotation-nav/v1')
        # as_of 动态对齐 nav 最后交易日（数据更新后不再手改断言）
        with open(os.path.join(DATA,'nav.json'), encoding='utf-8') as _nf:
            nav = json.load(_nf)
        self.assertEqual(m['as_of'], nav['dates'][-1])
        self.assertIn('main', m['strategies'])
        self.assertEqual(m['version'], 'v4.6')
        self.assertEqual(m['start'], '2021-01-01')
        self.assertTrue(m['clean']['all_pass'])

    def test_03_nav_alignment(self):
        with open(os.path.join(DATA,'nav.json'), encoding='utf-8') as _f:
            nav = json.load(_f)
        n = len(nav['dates'])
        self.assertEqual(nav['dates'][0], '2021-01-04', '净值必须自2021年首个交易日开始')
        self.assertTrue(all(d >= '2021-01-01' for d in nav['dates']))
        for k in ['main','aggressive','blend','premium','fifth']:
            self.assertEqual(len(nav[k]), n, f'{k}长度与dates不符')
            self.assertTrue(all(v>0 for v in nav[k]), f'{k}含非正净值')

    def test_04_overview_consistency(self):
        with open(os.path.join(DATA,'overview.json'), encoding='utf-8') as _f:
            ov = json.load(_f)
        self.assertAlmostEqual(ov['blend']['cagr'], 0.3151, delta=0.005)
        self.assertAlmostEqual(ov['blend']['mdd'], -0.1792, delta=0.005)
        self.assertGreater(ov['blend']['cagr'], ov['main']['cagr'])
        for k, v in ov.items():
            self.assertEqual(v['start'], '2021-01-04', f'{k}绩效起点非2021')

    def test_05_signal(self):
        with open(os.path.join(DATA,'signal.json'), encoding='utf-8') as _f:
            s = json.load(_f)
        self.assertEqual(s['hot_fuse_count'], 1)
        self.assertIn('regime', s)

    def test_06_monthly_yearly_2021_only(self):
        for fn in ['monthly.json', 'yearly.json']:
            with open(os.path.join(DATA, fn), encoding='utf-8') as fh:
                obj = json.load(fh)
            for k in ['main', 'aggressive', 'blend', 'premium', 'fifth']:
                if fn == 'monthly.json':
                    self.assertTrue(all(y >= '2021' for y in obj[k].keys()))
                else:
                    self.assertTrue(all(r['year'] >= 2021 for r in obj[k]))
        with open(os.path.join(DATA, 'flow.json'), encoding='utf-8') as fh:
            fl = json.load(fh)
        self.assertTrue(all(r['date'] >= '2021-01-01' for r in fl['rows']))


if __name__ == '__main__':
    unittest.main(verbosity=2)
