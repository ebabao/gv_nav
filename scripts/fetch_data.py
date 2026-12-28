# -*- coding: utf-8 -*-
"""
多源备用 · 增量行情拉取器
=====================================================================
设计原则(显式步骤 + 约束，复用现有脚本与目录约定，不重写策略)：
  1. 增量：只读现有 CSV 最新交易日之后的数据，历史行一律不改动。
  2. 多源备用：每个品种配置「源优先级链」，主源失败自动降级到备源。
  3. 熔断：每个源每次调用最多 1 次(不重试)，避免密集请求再次触发免费源黑名单。
  4. 口径校验：写入前校验 日期严格递增 / 收盘价>0 / 成交额>0 / 增量行数合理，
     任一项不过即判该源本次失败，降级到下一源。
  5. 缺失跳过不编造：全链失败则保留旧数据，如实记入 fetch_status.json，绝不填充假值。
  6. 双目录同步：上层 data/ 与 engine/data/ 保持一致(md5 同源)。

源优先级链(经实测 2026-12-08 全部可用、口径已对齐)：
  指数(含amount)  : 腾讯 stock_zh_index_daily_tx → 新浪 stock_zh_index_daily(无amount,仅close) → baostock
  ETF(仅需close)  : 新浪 fund_etf_hist_sina → 腾讯 stock_zh_index_daily_tx → baostock
  融资余额        : 东财 stock_margin_sse → baostock

用法：
  python3.11 scripts/fetch_data.py            # 增量拉取到最新交易日
  python3.11 scripts/fetch_data.py --dry-run  # 只打印计划，不写文件
"""
import os, sys, json, time, argparse, datetime as dt
import warnings
warnings.filterwarnings('ignore')
import pandas as pd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE_DATA = os.path.join(BASE, 'engine', 'data')
UPPER_DATA = os.path.join(os.path.dirname(BASE), 'data')  # /workspace/gv_rotation/data
TZ = dt.timezone(dt.timedelta(hours=8))

# 指数：腾讯源(含amount) → 新浪(仅OHLCV) → baostock
INDEX = {
    'growth_idx': {'tx': 'sz399370', 'sina': 'sz399370', 'bs': 'sz.399370'},
    'value_idx':  {'tx': 'sz399371', 'sina': 'sz399371', 'bs': 'sz.399371'},
    'cyb_idx':    {'tx': 'sz399006', 'sina': 'sz399006', 'bs': 'sz.399006'},
    'hs300':      {'tx': 'sh000300', 'sina': 'sh000300', 'bs': 'sh.000300'},
}
# ETF：新浪(close) → 腾讯 → baostock
ETF = {
    'etf_cyb':  {'sina': 'sz159915', 'tx': 'sz159915', 'bs': 'sz.159915'},
    'etf_kc50': {'sina': 'sh588000', 'tx': 'sh588000', 'bs': 'sh.588000'},
    'etf_div':  {'sina': 'sh512890', 'tx': 'sh512890', 'bs': 'sh.512890'},
}
IDX_COLS = ['date', 'open', 'high', 'low', 'close', 'volume', 'amount']
MARGIN_COLS = ['date', '融资余额', '融资买入额', '融券余量', '融券余量金额', '融券卖出量', '融资融券余额']
MAX_NEW = 15          # 单次增量最多15行(防异常全量覆盖)
CAP = '2026-12-31'    # 拉取上限日，防止未来脏数据

# baostock 全局熔断：它是三级兜底源且每次login都算请求，一旦失败本轮不再重试
_BS_STATE = {'available': True}


def log(msg):
    print(f'[{dt.datetime.now(TZ).strftime("%H:%M:%S")}] {msg}', flush=True)


def _path(name, upper=False):
    return os.path.join(UPPER_DATA if upper else ENGINE_DATA, f'{name}.csv')


def read_old(name):
    df = pd.read_csv(_path(name))
    if 'date' not in df.columns:
        df = df.rename(columns={df.columns[0]: 'date'})  # dividend_panel 无名索引兼容
    df['date'] = df['date'].astype(str).str.slice(0, 10)
    return df


def last_date(df):
    return df['date'].iloc[-1]


def write_both(name, df):
    for upper in (False, True):
        p = _path(name, upper)
        if os.path.isdir(os.path.dirname(p)):
            df.to_csv(p, index=False)


# ---------------- 源适配器（每个只调用1次，失败即抛异常由上层降级） ----------------
def src_tx(sym):
    import akshare as ak
    raw = ak.stock_zh_index_daily_tx(symbol=sym)  # 含 amount，口径同原CSV(已验证12-04对齐)
    out = pd.DataFrame({
        'date': pd.to_datetime(raw['date']).dt.strftime('%Y-%m-%d'),
        'open': raw['open'], 'high': raw['high'], 'low': raw['low'],
        'close': raw['close'], 'volume': raw['volume'],
        'amount': raw['amount'] if 'amount' in raw.columns else float('nan'),
    })
    return out


def _src_sina_index(sym):
    import akshare as ak
    raw = ak.stock_zh_index_daily(symbol=sym)
    return _norm_sina(raw)


def _src_sina_etf(sym):
    import akshare as ak
    raw = ak.fund_etf_hist_sina(symbol=sym)
    return _norm_sina(raw)


def _norm_sina(raw):
    out = pd.DataFrame({'date': pd.to_datetime(raw['date']).dt.strftime('%Y-%m-%d'),
                        'close': pd.to_numeric(raw['close'], errors='coerce')})
    for c in ['open', 'high', 'low', 'volume', 'amount']:
        out[c] = pd.to_numeric(raw[c], errors='coerce') if c in raw.columns else float('nan')
    return out[IDX_COLS]


def src_bs(sym):
    import baostock as bs
    if not _BS_STATE['available']:
        raise RuntimeError('baostock 本轮已熔断，跳过')
    lg = bs.login()
    if lg.error_code != '0':
        _BS_STATE['available'] = False  # 全局熔断，后续品种不再尝试
        bs.logout()
        raise RuntimeError(f'baostock login {lg.error_code}:{lg.error_msg}')
    try:
        rs = bs.query_history_k_data_plus(sym, 'date,open,high,low,close,volume,amount',
                                          start_date='2009-01-01', end_date=CAP,  # baostock 需 YYYY-MM-DD
                                          frequency='d')
        if rs.error_code != '0':
            raise RuntimeError(f'bs query {rs.error_code}:{rs.error_msg}')
        rows = []
        while rs.error_code == '0' and rs.next():
            rows.append(rs.get_row_data())
        out = pd.DataFrame(rows, columns=rs.fields)
        for c in ['open', 'high', 'low', 'close', 'volume', 'amount']:
            out[c] = pd.to_numeric(out[c], errors='coerce')
        out['date'] = out['date'].astype(str)
        return out[IDX_COLS]
    finally:
        bs.logout()


def src_margin_em(_sym=None):
    import akshare as ak
    raw = ak.stock_margin_sse(start_date='20090101', end_date=CAP.replace('-', ''))
    out = raw.rename(columns={'信用交易日期': 'date'})
    out['date'] = out['date'].astype(str).str.slice(0, 8)  # 保持与现有CSV一致的YYYYMMDD
    for c in MARGIN_COLS[1:]:
        if c not in out.columns:
            out[c] = float('nan')
    return out[MARGIN_COLS]


def src_margin_bs(_sym=None):
    if not _BS_STATE['available']:
        raise RuntimeError('baostock 本轮已熔断，跳过')
    # baostock 免费接口无融资余额明细字段，此源仅作占位；如实失败，不编造
    raise RuntimeError('baostock 无融资余额字段，跳过')


FETCHERS = {'tx': src_tx, 'sina': _src_sina_index, 'sina_etf': _src_sina_etf, 'bs': src_bs,
            'margin_em': src_margin_em, 'margin_bs': src_margin_bs}


def validate(new, old, need_amount, date_fmt='%Y-%m-%d'):
    """口径校验：返回 (合格增量df or None, 原因)。"""
    new = new.dropna(subset=['date']).drop_duplicates('date').sort_values('date').copy()
    # 统一为可比较的日期键（保留原格式用于写回）
    key_new = pd.to_datetime(new['date'], format=date_fmt, errors='coerce')
    key_old = pd.to_datetime(last_date(old), format=date_fmt, errors='coerce')
    cap_dt = pd.to_datetime(CAP, format='%Y-%m-%d')
    # 盘中保护：北京时间 15:30 前拒绝写入当日 K 线，避免未收盘残线进入回测
    now_bj = dt.datetime.now(TZ)
    last_done = now_bj.replace(hour=0, minute=0, second=0, microsecond=0)
    if (now_bj.hour, now_bj.minute) < (15, 30):
        last_done = last_done - dt.timedelta(days=1)
    cap_dt = min(cap_dt, pd.Timestamp(last_done.date()))
    new = new[key_new.notna() & (key_new > key_old) & (key_new <= cap_dt)]
    if new.empty:
        return None, '无新增交易日'
    if len(new) > MAX_NEW:
        return None, f'增量{len(new)}行>{MAX_NEW}，疑似全量污染，拒绝写入'
    if 'close' in new.columns and not (pd.to_numeric(new['close'], errors='coerce') > 0).all():
        return None, '收盘价非正'
    # 复权口径一致性：重叠日收盘价与存量中位数比值须接近1（拦截前复权/不复权混拼）
    if not need_amount and 'close' in new.columns:
        on = new.copy()
        on['dk'] = pd.to_datetime(on['date'], format=date_fmt, errors='coerce')
        oo = old.copy()
        oo['dk'] = pd.to_datetime(oo['date'], format=date_fmt, errors='coerce')
        m = on.merge(oo[['dk', 'close']], on='dk', suffixes=('_n', '_o')).dropna()
        if len(m) >= 3:
            ratio = (pd.to_numeric(m['close_n']) / pd.to_numeric(m['close_o'])).median()
            if abs(ratio - 1.0) > 0.01:
                return None, f'复权口径不一致(重叠日价格比值{ratio:.4f}≠1)，拒绝混拼'
    if need_amount and 'amount' in new.columns:
        amt = pd.to_numeric(new['amount'], errors='coerce')
        if amt.notna().any() and not (amt.dropna() > 0).all():
            return None, '成交额非正'
    return new.reset_index(drop=True), ''


def update_one(name, chain, need_amount, dry_run, status, date_fmt='%Y-%m-%d'):
    old = read_old(name)
    old_cols = list(old.columns)
    ld = last_date(old)
    for src in chain:
        fn = FETCHERS.get(src)
        if fn is None:
            continue
        try:
            raw = fn(chain[src])
            # 对齐历史列结构：多退少补(缺失列=NaN，如实反映，不编造)
            new, why = validate(raw, old, need_amount, date_fmt)
            if new is None:
                if why == '无新增交易日':
                    # 主源连接正常、数据已是最新 → 幂等成功，不再降级
                    log(f'  [{name}] 源 {src}: 已是最新(截至{ld})，跳过')
                    status.append({'item': name, 'source': src, 'status': 'current', 'as_of': ld})
                    return True
                log(f'  [{name}] 源 {src}: {why}，降级')
                continue
            new = new.reindex(columns=old_cols)
            # 降级源缺关键列(如新浪无amount)时如实标注，不编造填充
            degraded = bool(need_amount and 'amount' in old_cols and new['amount'].isna().any())
            merged = pd.concat([old, new], ignore_index=True)
            if dry_run:
                log(f'  [{name}] 源 {src}: 将新增 {len(new)} 行({list(new["date"])})'
                    + (' [降级缺amount]' if degraded else '') + ' [dry-run]')
            else:
                write_both(name, merged)
                log(f'  [{name}] 源 {src}: 新增 {len(new)} 行 {list(new["date"])} 最新={last_date(new)}'
                    + (' [降级缺amount]' if degraded else ''))
            status.append({'item': name, 'source': src, 'status': 'ok',
                           'added': len(new), 'dates': list(new['date']), 'as_of': last_date(new),
                           'degraded': degraded})
            return True
        except Exception as e:
            log(f'  [{name}] 源 {src} 失败: {type(e).__name__}:{str(e)[:60]}，降级')
            status.append({'item': name, 'source': src, 'status': 'fail', 'reason': str(e)[:120]})
            time.sleep(0.3)  # 轻量退避，不重试该源
    # 全链失败：保留旧数据，如实标注
    log(f'  [{name}] 全部源失败，保留旧数据(截至{ld})')
    if not any(s['item'] == name and s['status'] == 'ok' for s in status):
        status.append({'item': name, 'source': None, 'status': 'skip',
                       'reason': '所有源均失败，保留旧数据', 'as_of': ld})
    return False


def regen_derived(status):
    """cyb_idx_amt 从 cyb_idx 重建(date,close,amount)，保证与行情同步。"""
    cyb = read_old('cyb_idx')
    out = cyb[['date', 'close', 'amount']].copy() if 'amount' in cyb.columns else cyb[['date', 'close']].copy()
    write_both('cyb_idx_amt', out)
    log(f'  [cyb_idx_amt] 重建 {len(out)} 行，最新={last_date(out)}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    log(f'=== 多源增量拉取开始 dry_run={args.dry_run} ===')
    status = []
    # [1] 指数：腾讯 → 新浪 → baostock
    for name, syms in INDEX.items():
        update_one(name, {k: syms[k] for k in ('tx', 'sina', 'bs')}, True, args.dry_run, status)
    # [2] ETF：新浪(fund) → 腾讯 → baostock
    for name, syms in ETF.items():
        chain = {'sina_etf': syms['sina'], 'tx': syms['tx'], 'bs': syms['bs']}
        update_one(name, chain, False, args.dry_run, status)
    # [3] 融资余额：东财 → (baostock占位失败)
    update_one('margin_sse', {'margin_em': None, 'margin_bs': None}, False, args.dry_run,
               status, date_fmt='%Y%m%d')
    # [4] 派生
    if not args.dry_run:
        regen_derived(status)

    # [5] 审计
    ok = sum(1 for s in status if s.get('status') == 'ok')
    current = sum(1 for s in status if s.get('status') == 'current')
    fail = sum(1 for s in status if s.get('status') == 'fail')
    skip = sum(1 for s in status if s.get('status') == 'skip')
    report = {
        'run_id': dt.datetime.now(TZ).strftime('%Y%m%dT%H%M%S'),
        'summary': {'ok': ok, 'current': current, 'fail': fail, 'skip': skip},
        'rows': status,
    }
    if not args.dry_run:
        with open(os.path.join(BASE, 'data', 'fetch_status.json'), 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
    log(f'=== 完成：新增{ok} 已最新{current} 源失败尝试{fail} 全链跳过{skip} ===')
    return 0


if __name__ == '__main__':
    sys.exit(main())
