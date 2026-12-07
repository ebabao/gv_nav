# -*- coding: utf-8 -*-
"""部署一致性校验: 线上 meta 落后于仓库则下发重新部署。
退出码: 0=一致 1=线上meta读取失败 2=线上落后(已restart-deploy)。"""
import os, sys, json, argparse, subprocess, urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
META = os.path.join(BASE, 'data', 'meta.json')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pages-url', default='')
    ap.add_argument('--restart-deploy', action='store_true')
    args = ap.parse_args()

    local = json.load(open(META, encoding='utf-8'))
    local_fp = local.get('data_fingerprint', '')
    if not args.pages_url:
        print('ℹ️ 未配置 PAGES_URL, 跳过线上比对(配置后可启用部署自愈)')
        return 0
    try:
        with urllib.request.urlopen(args.pages_url.rstrip('/') + '/data/meta.json', timeout=15) as r:
            remote = json.load(r)
        remote_fp = remote.get('data_fingerprint', '')
    except Exception as e:
        print(f'⚠️ 线上 meta 读取失败({e}), 本轮跳过部署自愈')
        return 1
    if remote_fp != local_fp:
        print(f'⚠️ 线上看板落后于仓库: 线上fp={remote_fp} 仓库fp={local_fp}, 下发重新部署')
        if args.restart_deploy:
            subprocess.run(['gh', 'workflow', 'run', 'deploy_pages.yml'], cwd=BASE, capture_output=True)
        return 2
    print(f'✅ 线上部署与仓库一致(fp={local_fp}), 无需重新部署')
    return 0


if __name__ == '__main__':
    sys.exit(main())
