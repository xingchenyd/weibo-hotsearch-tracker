# -*- coding: utf-8 -*-
"""按「图片下载对照表.xlsx」重下全部配图，命名与数据集完全一致。

用法（在仓库根目录执行）：
    python scripts/download_pics_from_urls.py
    python scripts/download_pics_from_urls.py --workers 4 --limit 50

行为：
- 读取 dataset_boards/六榜数据集/图片下载对照表.xlsx（列：图片引用/事件序号/张号/
  目标文件名/事件名/榜单/微博原图文件名/原图URL）
- 把 orj360 等缩略规格自动升级为 large 原图
- 按「目标文件名」保存到 dataset_boards/六榜数据集/事件图/（如 12-3.jpg）
- 幂等：已存在且大于 500 字节则跳过；失败重试 3 次，清单写 _failed.txt

注意：
- 新浪图床对带浏览器 UA 的请求会返回 403，裸 urllib 反而 200，故不加 UA。
- 原帖被删除或图床清理后，对应 URL 可能 404，此时该张无法恢复；
  _failed.txt 会记录这些文件名与 HTTP 状态。
"""
import argparse
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

import openpyxl

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
BOARD_DIR = os.path.join(ROOT, 'dataset_boards', '六榜数据集')
XLSX = os.path.join(BOARD_DIR, '图片下载对照表.xlsx')
OUT_DIR = os.path.join(BOARD_DIR, '事件图')

SIZE_TAGS = ('orj360', 'thumbnail', 'bmiddle', 'mw2000', 'small', 'thumb150')


def to_large(url):
    for size in SIZE_TAGS:
        if f'/{size}/' in url:
            return url.replace(f'/{size}/', '/large/')
    return url


def grab(name, url):
    path = os.path.join(OUT_DIR, name)
    if os.path.exists(path) and os.path.getsize(path) > 500:
        return ('skip', name, '')
    url = to_large(url)
    last = ''
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                data = r.read()
            if len(data) > 500:
                with open(path, 'wb') as f:
                    f.write(data)
                return ('ok', name, str(len(data)))
            last = f'too small {len(data)}'
        except Exception as e:
            last = f'{type(e).__name__}: {e}'
        time.sleep(0.6 * (attempt + 1))
    return ('fail', name, last)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--limit', type=int, default=0, help='只处理前 N 张，0 表示全部')
    args = ap.parse_args()

    if not os.path.exists(XLSX):
        print(f'缺少映射表：{XLSX}', flush=True)
        return 1
    os.makedirs(OUT_DIR, exist_ok=True)

    wb = openpyxl.load_workbook(XLSX, read_only=True, data_only=True)
    rows = list(wb.active.iter_rows(min_row=2, values_only=True))
    wb.close()
    tasks = [(str(r[3]), str(r[7])) for r in rows if r[3] and r[7] and str(r[7]).startswith('http')]
    if args.limit:
        tasks = tasks[:args.limit]

    print(f'映射表 {len(rows)} 行，待处理 {len(tasks)} 张，并发 {args.workers}', flush=True)
    counts = {'ok': 0, 'skip': 0, 'fail': 0}
    failed = []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(grab, n, u) for n, u in tasks]
        for i, fut in enumerate(as_completed(futs), 1):
            status, name, info = fut.result()
            counts[status] += 1
            if status == 'fail':
                failed.append((name, info))
            if i % 200 == 0 or i == len(tasks):
                print(f'进度 {i}/{len(tasks)} 成功{counts["ok"]} 跳过{counts["skip"]} '
                      f'失败{counts["fail"]} 用时{time.time()-t0:.0f}s', flush=True)

    if failed:
        with open(os.path.join(OUT_DIR, '_failed.txt'), 'w', encoding='utf-8') as f:
            for name, info in failed:
                f.write(f'{name}\t{info}\n')
        print(f'失败清单：{os.path.join(OUT_DIR, "_failed.txt")}', flush=True)
    print(f'完成：成功 {counts["ok"]} / 跳过 {counts["skip"]} / 失败 {counts["fail"]}', flush=True)
    print(f'目录：{OUT_DIR}', flush=True)
    return 0 if not failed else 2


if __name__ == '__main__':
    sys.exit(main())
