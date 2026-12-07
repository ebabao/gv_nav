# -*- coding: utf-8 -*-
"""看板拼装器：skeleton.html + CSS + ECharts + app.js -> index.html

CSS / ECharts 首次从既有 index.html 提取并固化到 webapp/ 下，
之后重复构建不再依赖旧 index.html，保证可复现。
"""
import os, re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(BASE, 'webapp')
IDX = os.path.join(BASE, 'index.html')


def read(p):
    with open(p, encoding='utf-8') as f:
        return f.read()


def write(p, s):
    with open(p, 'w', encoding='utf-8') as f:
        f.write(s)


css_p = os.path.join(WEB, 'theme.css')
ech_p = os.path.join(WEB, 'echarts.min.js')

if not (os.path.exists(css_p) and os.path.exists(ech_p)):
    old = read(IDX)
    if not os.path.exists(css_p):
        write(css_p, re.search(r'<style>(.*?)</style>', old, re.S).group(1))
    if not os.path.exists(ech_p):
        write(ech_p, re.search(r'<script>(.*?)</script>', old, re.S).group(1))

sk = read(os.path.join(WEB, 'skeleton.html'))
out = (sk.replace('__CSS__', read(css_p))
         .replace('__ECHARTS__', read(ech_p))
         .replace('__APP__', read(os.path.join(WEB, 'app.js'))))
write(IDX, out)
print('index.html 拼装完成:', len(out), 'chars')
