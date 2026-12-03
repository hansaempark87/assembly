"""National budget by area, from the Open Fiscal Data (열린재정) Open API.

Service TotalExpenditure5 (총지출 기준 세부사업 예산) lists every budget line of a
year. This adds them up by area (분야), sector (부문) and ministry (소관) and
writes data/source/budget/budget.json. A small probe (whether the service
answers, the field names, one sample row) goes to data/source/budget/probe.json
so a failing run can be read without the key. The key is never written.

Needs OPENFISCAL_API_KEY.

    python3 budget.py
"""
import datetime as dt
import json
import os
import re
import time
import urllib.parse
import urllib.request

from common import SRC

DIR = SRC / 'budget'
BASE = 'https://openapi.openfiscaldata.go.kr'
SERVICE = 'TotalExpenditure5'
YEARS = range(2018, dt.date.today().year + 2)
GROUP = ('FLD_NM', 'SECT_NM', 'OFFC_NM')  # area, sector, ministry
DETAIL = re.compile(r'(PGM|ACTV|SACTV|SUB|BZ|PRJ)')  # project-level names are not kept


def log(msg):
    print(f'{dt.datetime.now().strftime("%H:%M:%S")} {msg}', flush=True)


def call(key, params):
    q = urllib.parse.urlencode({'Key': key, 'Type': 'json', **params})
    url = f'{BASE}/{SERVICE}?{q}'
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                final, body = r.geturl(), r.read().decode('utf-8', 'replace')
            if 'error' in final.split('?')[0].lower():
                return {'ok': False, 'why': 'redirected to an error page', 'status': r.status}
            try:
                return {'ok': True, 'data': json.loads(body)}
            except ValueError:
                return {'ok': False, 'why': 'not JSON', 'head': body[:200]}
        except Exception as e:
            last = str(e)
            time.sleep(2 ** attempt)
    return {'ok': False, 'why': last}


def unpack(d):
    """{SERVICE: [{'head': [{'list_total_count': n}, {'RESULT': {...}}]}, {'row': [...]}]} -> (n, rows, result)"""
    total, rows, result = 0, [], None
    block = d.get(SERVICE) if isinstance(d, dict) else None
    if block is None and isinstance(d, dict):
        result = d.get('RESULT')
        return 0, [], result
    for part in block or []:
        for h in part.get('head', []):
            total = h.get('list_total_count', total)
            result = h.get('RESULT', result)
        rows += part.get('row', [])
    return total, rows, result


def amount(v):
    try:
        return float(str(v).replace(',', ''))
    except (TypeError, ValueError):
        return None


def main():
    key = os.environ.get('OPENFISCAL_API_KEY')
    if not key:
        print('OPENFISCAL_API_KEY is not set: budget not updated')
        return
    os.makedirs(DIR, exist_ok=True)
    probe = {'checked': dt.datetime.now().isoformat(timespec='seconds'), 'service': SERVICE, 'years': {}}
    out_path = DIR / 'budget.json'
    out = json.load(open(out_path, encoding='utf-8')) if out_path.exists() else {'years': {}}
    for year in YEARS:
        first = call(key, {'pIndex': 1, 'pSize': 5, 'FSCL_YY': year})
        if not first['ok']:
            probe['years'][year] = {'ok': False, **{k: v for k, v in first.items() if k != 'ok'}}
            log(f'{year}: {first.get("why")}')
            continue
        total, rows, result = unpack(first['data'])
        probe['years'][year] = {'ok': True, 'total': total, 'result': result,
                                'fields': sorted(rows[0]) if rows else [], 'sample': rows[0] if rows else None}
        log(f'{year}: {total} budget lines')
        if not total:
            continue
        sums, fields = {}, sorted(rows[0]) if rows else []
        group = [f for f in GROUP if f in fields] or [f for f in fields if f.endswith('_NM') and not DETAIL.search(f)][:3]
        amts = [f for f in fields if f.endswith('AMT')]
        page, got = 1, 0
        while got < total:
            res = call(key, {'pIndex': page, 'pSize': 1000, 'FSCL_YY': year})
            if not res['ok']:
                log(f'{year} page {page}: {res.get("why")}')
                break
            _, rows, _ = unpack(res['data'])
            if not rows:
                break
            for r in rows:
                k = tuple((r.get(g) or '').strip() for g in group)
                s = sums.setdefault(k, {a: 0.0 for a in amts})
                for a in amts:
                    v = amount(r.get(a))
                    if v is not None:
                        s[a] += v
            got += len(rows)
            page += 1
        if got:
            out['years'][str(year)] = {'lines': got, 'group': group, 'amounts': amts,
                                       'rows': [[*k, *(round(v[a]) for a in amts)] for k, v in sorted(sums.items())]}
            log(f'{year}: {got} lines added up into {len(sums)} groups')
    with open(DIR / 'probe.json', 'w', encoding='utf-8') as f:
        json.dump(probe, f, ensure_ascii=False, indent=1)
    if out['years']:
        out['checked'] = probe['checked']
        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False, separators=(',', ':'))


if __name__ == '__main__':
    main()
