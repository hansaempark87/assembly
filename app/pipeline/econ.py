"""Household-economy statistics from the Bank of Korea ECOS Open API.

Fetches the series listed in SERIES (national accounts, household income and
spending survey, distribution, jobs, prices, housing, loans, sentiment, trade)
and writes them to data/source/econ/ecos.json as
{series key: {"stat", "cycle", "items", "rows": [[time, item codes..., value]]}}.
build.py turns this into public/econ-data.json. Minimum wages, which have no
API, are kept by hand in data/source/econ/min-wage.json with their sources.

Needs ECOS_API_KEY. For a local test without a key, ECOS_SAMPLE=1 uses the
public sample key, which returns ten rows per call, over a short window.

    python3 econ.py
"""
import datetime as dt
import json
import os
import time
import urllib.parse
import urllib.request

from common import SRC

OUT = SRC / 'econ' / 'ecos.json'
BASE = 'https://ecos.bok.or.kr/api/StatisticSearch'

# key: (table, cycle, [item code per level, '' = every item], first period)
SERIES = {
    # national accounts, quarterly
    'gdp_q': ('200Y102', 'Q', [''], '2010Q1'),
    # national accounts, yearly (growth, labour share, saving)
    'gdp_a': ('200Y101', 'A', [''], '2000'),
    # household income and spending survey (1+ person households), quarterly, nominal and real
    'hh': ('901Y116', 'Q', [''], '2019Q1'),
    # income distribution indicators, yearly
    'dist': ('901Y112', 'A', [''], '2011'),
    # consumer prices: every item, monthly
    'cpi': ('901Y009', 'M', [''], '2015-01'),
    # labour force survey, monthly
    'jobs': ('901Y027', 'M', [''], '2015-01'),
    # hourly nominal wage index, quarterly
    'wage': ('901Y102', 'Q', ['A10001'], '2015Q1'),
    # base rate, monthly
    'base': ('722Y001', 'M', ['0101000'], '2010-01'),
    # new-loan interest rates (deposit banks), monthly
    'loanrate': ('121Y006', 'M', [''], '2015-01'),
    # house sale and jeonse price indices (KB), monthly
    'house': ('901Y062', 'M', [''], '2010-01'),
    'jeonse': ('901Y063', 'M', [''], '2010-01'),
    # household credit, quarterly
    'credit': ('151Y001', 'Q', ['1000000'], '2010Q1'),
    # bank loan delinquency (1 day+), monthly
    'delinq': ('901Y054', 'M', ['MO3AB', 'AB'], '2010-01'),
    # consumer sentiment, monthly, every index and group
    'csi': ('511Y002', 'M', ['FME', '99988'], '2008-09'),
    # every index and group, recent months only (the full table is too large for one run)
    'csi_by': ('511Y002', 'M', [''], 'recent'),
    # exports and imports (customs), monthly
    'trade': ('901Y118', 'M', [''], '2015-01'),
}


# items kept from the wide tables, so the saved file stays small
CPI_BASKET = ['0', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K', 'L',
              'A01101', 'A01110', 'A01116', 'A01201', 'A01203', 'A01401', 'A01405', 'A01601', 'A01701', 'A02101',
              'B01101', 'D01101', 'D01102', 'D04101', 'D04201', 'D05101', 'D05201', 'F02101', 'G02101', 'G02102',
              'G03203', 'H03102', 'K01112', 'K01126', 'K01127', 'K01129', 'K01130', 'K01133', 'K01135',
              'L03104', 'L03105']
JOBS = ['I61A', 'I61BA', 'I61BB', 'I61BC', 'I61D', 'I61E', 'I61BACBA', 'I61BACBC', 'I61BACBB', 'I61BACAA',
        'I61BACAAA', 'I61BACAAB', 'I61BACAB', 'I61BACB', 'I61BAABB', 'I61BAAEA', 'I61BAAEC', 'I61BAABE', 'I61BAAEK']
LOANRATE = ['BECBLA03', 'BECBLA0302', 'BECBLA03051', 'BECBLA02']
HOUSE = ['P63A', 'P63AD', 'P63ACA', 'P64A', 'P64AD', 'P64ACA']
CSI_RECENT = 25  # months for which every index and group is kept; earlier, the headline index only


def keep(name, row, recent):
    codes = row[1:-1]
    if name == 'cpi':
        return codes[0] in CPI_BASKET
    if name == 'jobs':
        return codes[0] in JOBS
    if name == 'loanrate':
        return codes[0] in LOANRATE
    if name in ('house', 'jeonse'):
        return codes[0] in HOUSE
    return True


def log(msg):
    print(f'{dt.datetime.now().strftime("%H:%M:%S")} {msg}', flush=True)


def period(cycle, d):
    if cycle == 'A':
        return str(d.year)
    if cycle == 'Q':
        return f'{d.year}Q{(d.month - 1) // 3 + 1}'
    return d.strftime('%Y%m')


def get(key, path, start, end):
    url = f'{BASE}/{key}/json/kr/{start}/{end}/{path}'
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                d = json.load(r)
            break
        except Exception as e:  # network hiccup: retry with backoff
            if attempt == 3:
                raise RuntimeError(f'{path}: {e}') from e
            time.sleep(2 ** attempt)
    if 'StatisticSearch' in d:
        s = d['StatisticSearch']
        return s['list_total_count'], s['row']
    res = d.get('RESULT', {})
    if res.get('CODE') == 'INFO-200':  # no data in the window
        return 0, []
    raise RuntimeError(f'{path}: {res}')


def fetch(key, page, table, cycle, items, first, last):
    while items and not items[-1]:  # trailing empty levels: every item
        items = items[:-1]
    path = '/'.join([table, cycle, first.replace('-', ''), last] + [urllib.parse.quote(i) for i in items])
    rows, start = [], 1
    while True:
        total, got = get(key, path, start, start + page - 1)
        rows += got
        if not got or start + page - 1 >= total:
            return rows
        start += page


def save(data):
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))


def main():
    key = os.environ.get('ECOS_API_KEY')
    sample = os.environ.get('ECOS_SAMPLE') == '1'
    if not key and not sample:
        print('ECOS_API_KEY is not set: economy statistics not updated')
        return
    page = 1000
    today = dt.date.today()
    if not key:
        key, page = 'sample', 10
    os.makedirs(OUT.parent, exist_ok=True)
    have = json.load(open(OUT, encoding='utf-8')) if OUT.exists() else {}
    out = {}
    m = today.month - CSI_RECENT
    recent = f'{today.year + (m - 1) // 12}{(m - 1) % 12 + 1:02d}'
    for name, (table, cycle, items, first) in SERIES.items():
        if first == 'recent':
            first = recent
        if sample:  # sample key: a short recent window only
            first = {'A': str(today.year - 3), 'Q': f'{today.year - 1}Q1', 'M': f'{today.year}-01'}[cycle]
        try:
            raw = fetch(key, page, table, cycle, items, first, period(cycle, today))
        except RuntimeError as e:
            log(f'{name}: kept previous data ({e})')
            if name in have:
                out[name] = have[name]
            continue
        rows = []
        for r in raw:
            v = r.get('DATA_VALUE')
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            codes = [r.get(f'ITEM_CODE{i}') for i in (1, 2, 3, 4) if r.get(f'ITEM_CODE{i}')]
            row = [r['TIME'], *codes, v]
            if keep(name, row, recent):
                rows.append(row)
        names, units = {}, {}
        for r in raw:
            for i in (1, 2, 3, 4):
                c = r.get(f'ITEM_CODE{i}')
                if c:
                    names[c] = (r.get(f'ITEM_NAME{i}') or '').strip()
            units[r.get('ITEM_CODE1')] = (r.get('UNIT_NAME') or '').strip()
        out[name] = {'table': table, 'cycle': cycle, 'title': raw[0]['STAT_NAME'] if raw else '', 'names': names,
                     'units': units, 'rows': rows}
        log(f'{name}: {len(rows)} rows')
        save({**have, **out})
    save({**have, **out})
    log(f'economy statistics: {len(out)} series')


if __name__ == '__main__':
    main()
