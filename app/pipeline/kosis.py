"""Statistics Korea (KOSIS) Open API: finds and fetches household tables ECOS lacks.

Step one (this file today): search KOSIS for the tables the economy page needs
(income by decile, jobs by type, home ownership, assets and debt) and save the
matches with their item codes to data/source/econ/kosis-catalog.json, so the
right table ids can be fixed in TABLES. Step two: fetch every table listed in
TABLES to data/source/econ/kosis.json.

Needs KOSIS_API_KEY.

    python3 kosis.py
"""
import datetime as dt
import json
import os
import time
import urllib.parse
import urllib.request

from common import SRC

DIR = SRC / 'econ'
SEARCH = 'https://kosis.kr/openapi/statisticsSearch.do'
META = 'https://kosis.kr/openapi/statisticsData.do'
DATA = 'https://kosis.kr/openapi/Param/statisticsParameterData.do'

TERMS = ['소득10분위별 가구당 가계수지', '소득5분위별 가구당 가계수지', '가구당 월평균 가계수지 소득분위',
         '근로형태별 임금근로자', '비정규직 근로자', '자영업자 고용원', '청년층 고용률', '주택소유통계 무주택',
         '가계금융복지조사 자산 부채 소득분위', '연령별 고용률']

# key: (orgId, tblId, period cycle, number of latest periods, extra parameters)
GSH = 'A+B4+B5+B6+B7+B701+F+W+W1+W4+W6+Y1+Y3+Y4'
TABLES = {
    # household income and spending by income decile (all of Korea, 1+ person households), nominal
    'dec': ('101', 'DT_1L9U104', 'Q', 12, {'itmId': 'T110', 'objL2': GSH}),
    # the same by quintile, real (inflation removed)
    'quint_real': ('101', 'DT_1L9U122', 'Q', 12, {'objL2': GSH}),
    # youth (15-29) employment and unemployment rates
    'youth': ('101', 'DT_1DE9046S', 'M', 72, {'itmId': 'T21+T22', 'objL1': 'A.20', 'objL2': 'B.00'}),
    # share of non-regular wage workers, all of Korea
    'nonreg': ('101', 'DT_1YL15002', 'A', 20, {'itmId': 'T001+T002+T003', 'objL1': '00'}),
    # households owning homes, by number of homes owned
    'homes': ('101', 'DT_1OH0406', 'A', 11, {'itmId': 'T001'}),
    # assets, debt and debt service by income quintile (household finance survey)
    'wealth': ('101', 'DT_1HDAAA18', 'A', 9, {'objL1': 'A0100', 'objL2': 'ALL'}),
}


def log(msg):
    print(f'{dt.datetime.now().strftime("%H:%M:%S")} {msg}', flush=True)


def call(url, params):
    q = urllib.parse.urlencode({**params, 'format': 'json', 'jsonVD': 'Y'})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(f'{url}?{q}', timeout=60) as r:
                d = json.load(r)
            break
        except Exception as e:
            if attempt == 3:
                raise RuntimeError(str(e)) from e
            time.sleep(2 ** attempt)
    if isinstance(d, dict) and d.get('err'):
        raise RuntimeError(f"{d.get('err')} {d.get('errMsg')}")
    return d


def discover(key):
    found = {}
    for term in TERMS:
        try:
            rows = call(SEARCH, {'method': 'getList', 'apiKey': key, 'searchNm': term, 'sort': 'RANK', 'startCount': 1, 'resultCount': 8})
        except RuntimeError as e:
            log(f'search {term}: {e}')
            continue
        hits = []
        for r in rows[:8]:
            hit = {k: r.get(k) for k in ('ORG_ID', 'ORG_NM', 'TBL_ID', 'TBL_NM', 'STAT_ID', 'STAT_NM', 'STRT_PRD_DE', 'END_PRD_DE', 'MT_ATITLE')}
            if len(hits) < 3:  # item and classification codes for the best matches
                try:
                    hit['items'] = [{k: m.get(k) for k in ('OBJ_ID', 'OBJ_NM', 'ITM_ID', 'ITM_NM', 'UP_ITM_ID', 'UNIT_NM')}
                                    for m in call(META, {'method': 'getMeta', 'type': 'ITM', 'apiKey': key,
                                                         'orgId': hit['ORG_ID'], 'tblId': hit['TBL_ID']})][:400]
                except RuntimeError as e:
                    hit['items_error'] = str(e)
            hits.append(hit)
        found[term] = hits
        log(f'search {term}: {len(hits)} tables')
    with open(DIR / 'kosis-catalog.json', 'w', encoding='utf-8') as f:
        json.dump(found, f, ensure_ascii=False, indent=1)


def fetch(key):
    path = DIR / 'kosis.json'
    out = json.load(open(path, encoding='utf-8')) if path.exists() else {}
    for name, (org, tbl, cycle, count, extra) in TABLES.items():
        base = {'method': 'getList', 'apiKey': key, 'orgId': org, 'tblId': tbl, 'prdSe': cycle,
                'newEstPrdCnt': count, 'itmId': 'ALL', 'objL1': 'ALL'}
        rows = None
        # if a list of codes is refused, ask for every code instead (build.py picks what it needs)
        for params in ({**base, **extra}, {**base, **{k: 'ALL' for k in extra}}):
            try:
                rows = call(DATA, params)
                break
            except RuntimeError as e:
                log(f'{name}: {e}')
        if rows is None:
            continue
        out[name] = {'table': tbl, 'cycle': cycle,
                     'rows': [{k: r.get(k) for k in ('PRD_DE', 'ITM_ID', 'ITM_NM', 'C1', 'C1_NM', 'C2', 'C2_NM', 'C3', 'C3_NM', 'UNIT_NM', 'DT')} for r in rows]}
        log(f'{name}: {len(rows)} rows')
    if out:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False, separators=(',', ':'))


def main():
    key = os.environ.get('KOSIS_API_KEY')
    if not key:
        print('KOSIS_API_KEY is not set: KOSIS tables not updated')
        return
    os.makedirs(DIR, exist_ok=True)
    if not (DIR / 'kosis-catalog.json').exists() or os.environ.get('KOSIS_DISCOVER') == '1':
        discover(key)
    fetch(key)


if __name__ == '__main__':
    main()
