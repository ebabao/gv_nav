# -*- coding: utf-8 -*-
"""停更巡检(一行中文汇报): 距上次同步超阈值小时判定停摆。
退出码: 0=正常 1=接口异常 2=停摆(可restart)。"""
import os, sys, json, argparse, datetime as dt, subprocess

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
META = os.path.join(BASE, 'data', 'meta.json')
TZ = dt.timezone(dt.timedelta(hours=8))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--threshold', type=int, default=26)
    ap.add_argument('--restart', action='store_true')
    args = ap.parse_args()

    if not os.path.exists(META):
        print('❌ meta.json 缺失, 同步链异常, 总条数0 最新条目距今未知 动作=检查接口')
        return 1
    try:
        m = json.load(open(META, encoding='utf-8'))
        last = dt.datetime.fromisoformat(m['sync']['last_sync'])
        as_of = dt.date.fromisoformat(m['as_of'])
    except Exception as e:
        print(f'❌ meta 解析失败({e}), 动作=检查接口')
        return 1

    now = dt.datetime.now(TZ)
    hours = (now - last).total_seconds()/3600
    # 数据新鲜度: 最新交易日距今(自然日)
    stale_days = (now.date()-as_of).days
    if hours > args.threshold:
        print(f'⚠️ 同步停摆: 最新条目距今{hours:.1f}小时>{args.threshold}小时(数据as_of={as_of}, 滞后{stale_days}天), 动作=重启daily_sync')
        if args.restart:
            subprocess.run(['gh', 'workflow', 'run', 'daily_sync.yml'], cwd=BASE, capture_output=True)
        return 2
    print(f'✅ 同步链正常: 最新条目距今{hours:.1f}小时(数据as_of={as_of}, 滞后{stale_days}天), 动作=无')
    return 0


if __name__ == '__main__':
    sys.exit(main())
