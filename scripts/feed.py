# -*- coding: utf-8 -*-
"""
同源接口构建器 (feed)：把四策略真实回测输出转成看板 data/*.json。
设计原则(复用 sr-nav 模式)：
  - 唯一转换器：看板 index.html 只 fetch data/ 接口, 不含任何硬编码数据。
  - 数值全部来自真实回测(engine/api.py), 不编造。
  - 月度/年度统计口径与回归测试一致。

生成接口：
  meta.json / nav.json / overview.json / monthly.json / yearly.json /
  signal.json / factor.json / flow.json / drawdown.json / audit.json

五策略：main(主引擎·研报对齐版) / aggressive(副引擎V4) / blend(组合版V4) /
        premium(高配版·日频精准，v4.4 上线) /
        fifth(第五组合·四引擎等权补回版，v4.5 上线)
"""
import os, sys, json, hashlib
import datetime as dt

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'engine'))
import api

DATA = os.path.join(BASE, 'data')
TZ = dt.timezone(dt.timedelta(hours=8))
os.makedirs(DATA, exist_ok=True)

# 看板五策略：main / aggressive / blend / premium(高配版·日频精准, v4.4上线)
#            / fifth(第五组合·四引擎等权补回版, v4.5上线)
STRAT_KEYS = ['main', 'aggressive', 'blend', 'premium', 'fifth']


def r(x, n=6):
    try:
        v = float(x)
        return round(v, n) if v == v else None
    except Exception:
        return None


def jwrite(name, obj):
    with open(os.path.join(DATA, name), 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, separators=(',', ':'))


def build(data_fp='', sync_status='snapshot', fallback=False, fetch=None):
    navs = api.get_all_nav()
    # --- meta ---
    meta = {
        'schema': api.SCHEMA,
        'name': '成长价值轮动 · 开源金工复刻版 (GV Rotation)',
        'version': 'v4.6',
        'start': api.START_DEFAULT, 'end': api.END_DEFAULT,
        'bars': len(navs['blend']),
        'as_of': str(navs['blend'].index[-1].date()),
        'data_fingerprint': data_fp,
        'price_convention': '成长=创业板ETF(159915)50%+科创50ETF(588000)50%; 价值=红利低波ETF(512890)100%真实场内行情; 回测自2021-01-04起, 价值腿全程真实ETF数据不再使用无风险利率代理',
        'calc': '回测区间2021年起(v4.6: 去掉2021年前回测, 2021年前行情仅用于MA250/动量等因子预热, 不展示不计入绩效); 数据先经统一清洗: 512890按官方1:2拆分比例前复权、官方停牌日前向延续、剔除重复/非交易日/无效价格, 保留真实涨跌停与折溢价波动; 严格无前视T+1(信号截至t-1收盘, t日执行), 成本COMM0.02%+SLIP0.05%; 主引擎=九因子周频投票+沪深300系统性风险闸门; 高配版=九因子日频等权+MA5+5日确认; 第五组合=四引擎真实成长仓位等权平均',
        'clean': api.cleaning_report(),
        'strategies': api.STRATEGY_META,
        'sync': {
            'last_sync': dt.datetime.now(TZ).isoformat(timespec='seconds'),
            'status': sync_status, 'fallback': fallback,
            'fetch': fetch or {},
        },
    }
    jwrite('meta.json', meta)

    # --- nav: 四策略净值(日频) ---
    nav_obj = {'dates': [str(d.date()) for d in navs['blend'].index]}
    for k in STRAT_KEYS:
        nav_obj[k] = [round(float(v), 6) for v in navs[k].values]
    jwrite('nav.json', nav_obj)

    # --- overview: 核心指标 ---
    overview = {k: api.summarize(navs[k]) for k in STRAT_KEYS}
    for k in overview:
        overview[k]['name'] = api.STRATEGY_META[k]['name']
    jwrite('overview.json', overview)

    # --- monthly: 月度收益热力图（自 2021 年起） ---
    y0 = int(api.START_DEFAULT[:4])
    y1 = int(navs['blend'].index[-1].year)
    years = list(range(y0, y1 + 1))
    monthly = {k: api.monthly_returns(navs[k], years) for k in STRAT_KEYS}
    jwrite('monthly.json', monthly)

    # --- yearly: 分年统计(五策略, 2021年起) ---
    yearly = {k: api.yearly_stats(navs[k]) for k in STRAT_KEYS}
    jwrite('yearly.json', yearly)

    # --- clean: 数据清洗审计报告（单独落盘，便于下载核查） ---
    jwrite('clean.json', meta['clean'])

    # --- signal: 最新信号与持仓 ---
    sig = api.latest_signal()
    jwrite('signal.json', sig)

    # --- factor: 九因子监控（最新打分/状态/信号统计/数据源抓取准确率） ---
    jwrite('factor.json', api.factor_monitor())

    # --- flow: 调仓流水（主/组合/高配三引擎历史有效调仓，按日期倒序） ---
    flow_rows = api.rebalance_log()
    flow = {
        'as_of': str(navs['blend'].index[-1].date()),
        'total': len(flow_rows),
        'threshold': 0.05,
        'rows': flow_rows,
    }
    jwrite('flow.json', flow)

    # --- drawdown: 各策略回撤水下面积 ---
    dd_obj = {k: api.drawdown_series(navs[k]) for k in STRAT_KEYS}
    jwrite('drawdown.json', dd_obj)

    # --- aligned: 研报对齐版(选项1)对照数据, 纯增量不影响现有三引擎 ---
    aligned = None
    try:
        a = api.aligned_engine('2026-01-01', api.END_DEFAULT)
        aligned = {
            'name': a['name'], 'desc': a['desc'],
            'dates': [str(d.date()) for d in a['nav'].index],
            'nav': [round(float(v), 6) for v in a['nav'].values],
            'latest': a['latest'],
            'perf': a['perf'],
            'switches_2026': a['switches_2026'],
        }
        jwrite('aligned.json', aligned)
    except Exception as e:
        # 对齐版依赖周频资金数据; 缺失时跳过, 不影响主看板
        aligned = {'error': str(e)}
        jwrite('aligned.json', aligned)

    # --- bundle.js: 数据内联为JS变量, 供 file:// 直接打开(不受CORS限制) ---
    bundle = {
        'meta': meta,
        'nav': nav_obj,
        'overview': overview,
        'monthly': monthly,
        'yearly': yearly,
        'signal': sig,
        'factor': api.factor_monitor(),
        'flow': flow,
        'drawdown': dd_obj,
        'aligned': aligned,
    }
    with open(os.path.join(DATA, 'bundle.js'), 'w', encoding='utf-8') as f:
        f.write('window.GV_DATA=' + json.dumps(bundle, ensure_ascii=False, separators=(',', ':')) + ';')

    return meta


if __name__ == '__main__':
    fp = sys.argv[1] if len(sys.argv) > 1 else ''
    m = build(data_fp=fp)
    print('接口生成完成:', ', '.join(sorted(os.listdir(DATA))))
    print('as_of:', m['as_of'], 'bars:', m['bars'])
