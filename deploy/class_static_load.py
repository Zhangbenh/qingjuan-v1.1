#!/usr/bin/env python3
"""Bounded, read-only cold-resource check with 27 independent HTTP clients."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import math
from pathlib import Path
import re
import threading
import time
import urllib.error
import urllib.request

ORIGIN = 'https://zhangbenchley.cn'


def stats(values):
    values = sorted(values)
    return {'count': len(values), 'p50Ms': round(values[math.ceil(len(values) * .5)-1], 2),
            'p95Ms': round(values[math.ceil(len(values) * .95)-1], 2),
            'maxMs': round(max(values), 2)} if values else {'count': 0}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--run', action='store_true')
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args()
    if not args.run:
        print(json.dumps({'networkAccessed': False, 'clients': 27, 'businessWrites': 0}))
        return
    abort, stop = threading.Event(), threading.Event()
    lock = threading.Lock()
    probes, errors = [], []
    phase = ['baseline']

    def probe():
        consecutive = 0
        i = 0
        while not stop.is_set():
            start = time.perf_counter()
            path = '/' if i % 2 == 0 else '/hardware'
            status, error = None, None
            try:
                with urllib.request.urlopen(ORIGIN + path, timeout=3) as response:
                    status = response.status
                    response.read()
            except Exception as exc:
                error = type(exc).__name__
            elapsed = (time.perf_counter() - start) * 1000
            with lock:
                probes.append({'phase': phase[0], 'status': status, 'ms': elapsed, 'error': error})
            consecutive = consecutive + 1 if status != 200 or error else 0
            if consecutive >= 2:
                errors.append('WEBSITE_GUARD')
                abort.set()
            i += 1
            stop.wait(max(.01, 1 - elapsed / 1000))

    monitor = threading.Thread(target=probe, daemon=True)
    monitor.start()
    try:
        time.sleep(20)
        if abort.is_set():
            raise RuntimeError('Website baseline failed')
        with urllib.request.urlopen(ORIGIN + '/qingjuan/live/login', timeout=10) as response:
            html = response.read()
            if response.headers.get('Content-Encoding') == 'gzip':
                html = gzip.decompress(html)
        assets = list(dict.fromkeys(re.findall(rb'(?:src|href)="(/qingjuan/assets/[^"]+)"', html)))
        if not 1 <= len(assets) <= 4:
            raise RuntimeError('Unexpected public static asset inventory')
        paths = ['/qingjuan/live/login'] + [x.decode() for x in assets]
        assert all(re.fullmatch(r'/qingjuan/(?:live/login|assets/[A-Za-z0-9._/-]+)', x) for x in paths)
        barrier = threading.Barrier(27)

        def student(slot):
            barrier.wait(timeout=15)
            started = time.perf_counter()
            total, gzip_count = 0, 0
            try:
                for path in paths:
                    if abort.is_set():
                        return {'slot': slot, 'ok': False, 'error': 'GUARD_ABORT'}
                    req = urllib.request.Request(ORIGIN + path,
                        headers={'Accept-Encoding': 'gzip', 'User-Agent': 'Qingjuan-27-static-check'})
                    with urllib.request.urlopen(req, timeout=10) as response:
                        if response.status != 200 or not response.url.startswith(ORIGIN + '/qingjuan/'):
                            raise RuntimeError('Unexpected response')
                        gzip_count += response.headers.get('Content-Encoding') == 'gzip'
                        while chunk := response.read(64 * 1024):
                            total += len(chunk)
                            if total > 8 * 1024 * 1024 or abort.is_set():
                                raise RuntimeError('Transfer guard')
                return {'slot': slot, 'ok': True, 'wireBytes': total,
                        'gzipResponses': gzip_count, 'elapsedMs': (time.perf_counter()-started)*1000}
            except Exception as exc:
                return {'slot': slot, 'ok': False, 'error': type(exc).__name__}

        phase[0] = 'load'
        with ThreadPoolExecutor(max_workers=27) as pool:
            results = list(pool.map(student, range(1, 28)))
        phase[0] = 'after'
        time.sleep(5)
        report = {'ok': all(x['ok'] for x in results) and not abort.is_set(),
                  'clients': 27, 'businessWrites': 0, 'coreAssets': len(assets),
                  'successful': sum(x['ok'] for x in results),
                  'completion': stats([x['elapsedMs'] for x in results if x['ok']]),
                  'totalWireBytes': sum(x.get('wireBytes', 0) for x in results),
                  'website': {k: stats([x['ms'] for x in probes if x['phase'] == k])
                              for k in ['baseline', 'load', 'after']},
                  'websiteFailures': sum(x['status'] != 200 or bool(x['error']) for x in probes),
                  'guardAborted': abort.is_set(), 'results': results, 'probes': probes}
        args.out.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        args.out.write_text(json.dumps(report, indent=2))
        args.out.chmod(0o600)
        print(json.dumps({k: v for k, v in report.items() if k not in ['results', 'probes']}))
        if not report['ok']:
            raise SystemExit(1)
    finally:
        stop.set()
        monitor.join(timeout=4)


if __name__ == '__main__':
    main()
