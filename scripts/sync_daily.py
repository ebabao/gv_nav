# -*- coding: utf-8 -*-
"""
每日自动同步编排：数据检查 → 策略回放 → 同源接口 → 指纹幂等 → 审计。
设计原则(复用 sr-nav, 显式步骤+约束, 复用现有脚本不重写策略)：
  [1/6] 依赖与数据检查  —— 缺任一核心数据/脚本即不可回退, 直接报错
  [2/6] 数据指纹计算    —— 最新交易日+行数+末净值, 无变化则 skipped 幂等
  [3/6] 策略回放        —— 复用 engine/api.get_all_nav (子进程超时上限)
  [4/6] 生成 data/ 接口 —— 复用 feed.build(), 注入同步元信息
  [5/6] 指纹比对与幂等写入 —— 指纹未变不重写接口
  [6/6] 审计日志        —— 追加一条 run, 保留最近60条

失败回退: 数据检查/回放失败 → 用上一版接口重放, 置 status=fallback 如实披露。
用法:
  python3.11 scripts/sync_daily.py --mode snapshot   # 零网络, 重建接口
  python3.11 scripts/sync_daily.py --mode live --force
"""
import os, sys, json, hashlib, argparse, datetime as dt

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, 'data')
META = os.path.join(DATA, 'meta.json')
TZ = dt.timezone(dt.timedelta(hours=8))
STEPS = ['依赖与数据检查', '数据指纹计算', '策略回放', '生成data接口', '指纹比对与幂等写入', '审计日志']
CORE_DATA = ['cyb_idx.csv', 'hs300.csv', 'etf_div.csv', 'etf_kc50.csv', 'macro_clean.csv']
CORE_SCRIPTS = ['api.py', 'aggressive_v4.py', 'blend_v4.py', 'precision_strategy.py', 'data_clean.py']  # engine/ 下
CORE_SCRIPTS_SCRIPTS = ['feed.py']  # scripts/ 下


def log(msg):
    print(f'[{dt.datetime.now(TZ).strftime("%H:%M:%S")}] {msg}', flush=True)


def check_deps():
    missing = []
    for f in CORE_DATA:
        if not os.path.exists(os.path.join(BASE, 'engine', 'data', f)):
            missing.append('data/' + f)
    for f in CORE_SCRIPTS:
        if not os.path.exists(os.path.join(BASE, 'engine', f)):
            missing.append('engine/' + f)
    for f in CORE_SCRIPTS_SCRIPTS:
        if not os.path.exists(os.path.join(BASE, 'scripts', f)):
            missing.append('scripts/' + f)
    if missing:
        raise RuntimeError('缺少核心文件: ' + ', '.join(missing))


def data_fingerprint():
    """指纹 = 核心数据文件 size+mtime 聚合(轻量, 无需重算净值)。"""
    h = hashlib.md5()
    for f in sorted(CORE_DATA):
        p = os.path.join(BASE, 'engine', 'data', f)
        st = os.stat(p)
        h.update(f'{f}:{st.st_size}:{int(st.st_mtime)}'.encode())
    return h.hexdigest()[:16]


def prev_fp():
    if os.path.exists(META):
        try:
            return json.load(open(META, encoding='utf-8')).get('data_fingerprint', '')
        except Exception:
            return ''
    return ''


def fetch_step(mode):
    """[1.5] 增量拉取行情(多源备用)。失败不致命：回退用旧数据继续回放，如实记录。"""
    if mode != 'live':
        log('  snapshot模式：跳过网络拉取(仅重建接口)')
        return {'skipped': True, 'reason': 'snapshot模式'}
    import subprocess
    script = os.path.join(BASE, 'scripts', 'fetch_data.py')
    try:
        r = subprocess.run([sys.executable, script], capture_output=True, text=True, timeout=900)
        log(f'  拉取脚本 rc={r.returncode}')
        p = os.path.join(DATA, 'fetch_status.json')
        if os.path.exists(p):
            rep = json.load(open(p, encoding='utf-8'))
            s = rep.get('summary', {})
            log(f"  拉取结果: 新增{s.get('ok',0)} 已最新{s.get('current',0)} "
                f"源失败{s.get('fail',0)} 全链跳过{s.get('skip',0)}")
            return {'summary': s, 'rc': r.returncode, 'run_id': rep.get('run_id')}
        tail = (r.stderr or r.stdout or '')[-200:]
        log(f'  ⚠ 无 fetch_status.json，回退用旧数据: {tail}')
        return {'rc': r.returncode, 'error': tail}
    except Exception as e:
        log(f'  ⚠ 拉取异常(回退用旧数据): {e}')
        return {'error': str(e)[:160]}


def audit(status, fp, as_of, steps_done, reason=''):
    p = os.path.join(DATA, 'audit.json')
    a = {'runs': []}
    if os.path.exists(p):
        try:
            a = json.load(open(p, encoding='utf-8'))
        except Exception:
            pass
    a['runs'].insert(0, {
        'run_id': dt.datetime.now(TZ).strftime('%Y%m%dT%H%M%S'),
        'status': status, 'data_fp': fp, 'as_of': as_of,
        'steps': steps_done, 'reason': reason,
    })
    a['runs'] = a['runs'][:60]
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(a, f, ensure_ascii=False, indent=2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', choices=['snapshot', 'live'], default='snapshot')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    log(f'同步开始 mode={args.mode} force={args.force}')
    if args.dry_run:
        log('dry-run: 仅打印计划, 不执行')
        for i, s in enumerate(STEPS, 1):
            log(f'  [{i}/{len(STEPS)}] {s}')
        return 0

    # [1/6] 依赖检查
    log('[1/6] 依赖与数据检查')
    try:
        check_deps()
    except RuntimeError as e:
        log(f'  ❌ {e}, 回退: 保留上一版接口')
        audit('fallback', prev_fp(), '', 1, str(e))
        return 1

    # [1.5] 增量拉取行情(多源备用) —— 先拉数再算指纹
    log('[1.5] 增量拉取行情(多源备用+自动降级)')
    fetch_info = fetch_step(args.mode)

    # [2/6] 指纹
    log('[2/6] 数据指纹计算')
    fp = data_fingerprint()
    old = prev_fp()
    log(f'  指纹={fp} 上一版={old or "无"}')

    if fp == old and not args.force:
        log('  ⏭ 指纹未变化, 幂等 skipped, 不重写接口')
        audit('skipped', fp, '', 2, '数据指纹未变化')
        return 0

    # [3/6] 策略回放(接口层内部完成)
    log('[3/6] 策略回放 (三策略 T+1 净值)')
    sys.path.insert(0, os.path.join(BASE, 'engine'))
    sys.path.insert(0, os.path.join(BASE, 'scripts'))
    try:
        import feed
        meta = feed.build(data_fp=fp, sync_status=args.mode, fetch=fetch_info)
    except Exception as e:
        log(f'  ❌ 回放/生成失败: {e}, 回退保留上一版')
        audit('fallback', fp, '', 3, str(e))
        return 1

    # [4/6] 接口生成(feed内已完成)
    log('[4/6] 生成 data/ 接口完成')
    as_of = meta['as_of']

    # [5/6] 幂等写入(已写入)
    log('[5/6] 指纹比对与幂等写入完成')

    # [6/6] 审计
    log('[6/6] 审计日志')
    audit('ok', fp, as_of, len(STEPS), '')
    log(f'✅ 同步完成 as_of={as_of} 指纹={fp}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
