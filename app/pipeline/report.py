"""Weekly report: one plain, neutral article per week, written from the week's records.

For each week (Monday to Sunday, Korea time) this gathers facts from the data the
pipeline already keeps: plenary votes, newly proposed bills, laws that change daily
life (life-laws.jsonl), the weekly Gallup report and economy figures that came out.
An LLM turns only those facts into a short article (title, three-line summary, a
few sections). Each week is written once, to data/source/reports/<monday>.json,
with the facts it was written from. build.py renders the pages.

REPORT_BACKFILL sets how many past weeks to fill in when missing (default 6).
Needs ANTHROPIC_API_KEY.

    python3 report.py
"""
import collections
import datetime as dt
import json
import os
import re

from audit import ask
from common import SRC, read_jsonl

OUT = SRC / 'reports'
LAW_SUFFIX = re.compile(r'(\((대안|[^()]*(의원|위원장|정부)[^()]*)\))+$')

PROMPT = """너는 국회 기록을 시민에게 전하는 중립적인 주간 리포트 편집자다.
아래 사실 묶음은 {start}부터 {end}까지 한 주 동안의 공식 기록이다. 이것만으로 짧은 주간 리포트를 써라.

규칙:
- 사실 묶음에 있는 내용과 숫자만 쓴다. 숫자는 바꾸지 않는다. 없는 내용을 짐작하거나 보태지 않는다.
- 어느 정당·정치인도 칭찬하거나 비판하지 않는다. "충격", "논란", "꼼수" 같은 평가·감정 표현을 쓰지 않는다.
- 정치인 이름은 쓰지 않는다. 정당 이름은 표결에서 정당별 다수 선택을 설명할 때만 쓴다.
- 쉬운 말로 쓴다. 전문 용어는 풀어 쓴다(예: 대안반영 → 비슷한 법안을 합쳐 처리).
- title: 이번 주를 대표하는 내용 한 줄, 30자 이내, 담담하게.
- summary: 이번 주 핵심 세 줄. 줄마다 한 문장, 50자 이내.
- sections: 2~4개. 사실이 있는 주제만 쓴다(본회의 표결, 생활이 바뀌는 법, 새로 나온 법안, 여론, 경제 숫자 중에서).
  각 section은 h(소제목, 20자 이내)와 paras(문단 1~3개, 문단마다 2~4문장).
- 전체 분량은 900~1,500자.
- 본회의가 없었던 주는 그 사실을 한 문장으로만 쓰고 다른 주제로 채운다.

사실 묶음(JSON):
{facts}"""

SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['title', 'summary', 'sections'], 'properties': {
    'title': {'type': 'string'},
    'summary': {'type': 'array', 'items': {'type': 'string'}},
    'sections': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False, 'required': ['h', 'paras'],
                                            'properties': {'h': {'type': 'string'}, 'paras': {'type': 'array', 'items': {'type': 'string'}}}}}}}


def log(msg):
    print(f'{dt.datetime.now().strftime("%H:%M:%S")} {msg}', flush=True)


def weeks(n):
    """the last n complete weeks, newest first, as (monday, sunday)"""
    today = (dt.datetime.utcnow() + dt.timedelta(hours=9)).date()
    last_sunday = today - dt.timedelta(days=today.weekday() + 1)
    return [(last_sunday - dt.timedelta(days=6 + 7 * i), last_sunday - dt.timedelta(days=7 * i)) for i in range(n)]


def vote_facts(votes, start, end):
    out = []
    for v in votes:
        if not (start <= v['date'] <= end):
            continue
        choice = {i: k for k in 'YNA' for i in v[k]}
        majority = {}
        for p, ids in v['party'].items():
            c = collections.Counter(choice[i] for i in ids if i in choice)
            if p and p != '무소속' and len(ids) >= 3 and c:
                majority[p] = {'Y': '찬성', 'N': '반대', 'A': '기권'}[c.most_common(1)[0][0]]
        big = sorted((p for p in v['party'] if p and p != '무소속'), key=lambda p: -len(v['party'][p]))[:2]
        out.append({'id': v['bill_id'], 'name': LAW_SUFFIX.sub('', v['bill_name']).strip(), 'kind': v.get('kind'),
                    'result': v['result'], 'yes': len(v['Y']), 'no': len(v['N']), 'abstain': len(v['A']),
                    'split': len(big) == 2 and all(p in majority for p in big) and majority[big[0]] != majority[big[1]],
                    'party_majority': {p: majority[p] for p in big if p in majority}})
    return out


def facts_for(start, end, votes, bills, life, polls):
    s, e = start.isoformat(), end.isoformat()
    vs = vote_facts(votes, s, e)
    contested = sorted(vs, key=lambda v: -(v['no'] + v['abstain']))[:8]
    passed = [v for v in vs if v['result'] in ('원안가결', '수정가결')]
    new_bills = [b for b in bills if s <= b['PROPOSE_DT'] <= e]
    areas = collections.Counter(b.get('COMMITTEE') or '미배정' for b in new_bills).most_common(5)
    laws = []
    for v in votes:
        if s <= v['date'] <= e and v['bill_no'] in life:
            c = life[v['bill_no']]
            if c.get('life', 0) >= 1 and c.get('title'):
                laws.append({'no': v['bill_no'], 'title': c['title'], 'who': c.get('who', ''), 'topic': c.get('topic', ''), 'life': c['life']})
    laws.sort(key=lambda x: -x['life'])
    poll = None
    wk = [p for p in polls if s <= p.get('period_end', '') <= e]
    if wk:
        p = wk[-1]
        prev = [q for q in polls if q.get('period_end', '') < p['period_end'] and q.get('president')]
        pres = p.get('president') or {}
        poll = {'source': p.get('source'), 'period': f"{p.get('period_start')}~{p.get('period_end')}", 'sample': p.get('sample'),
                'margin': p.get('margin'), 'president_approve': pres.get('approve'), 'president_disapprove': pres.get('disapprove'),
                'previous_approve': (prev[-1]['president'] or {}).get('approve') if prev else None,
                'topics': [{'title': t['title'], 'results': t['results'][:4]} for t in p.get('topics', [])[:4]], 'url': p.get('url')}
    budget = None
    bf = SRC / 'budget' / 'manual.json'
    if bf.exists():
        b = json.load(open(bf, encoding='utf-8'))
        if s <= b['total']['passed'] <= e:
            t = b['total']
            budget = {'year': b['year'], 'final_trillion_won': t['final'], 'proposal_trillion_won': t['proposal'],
                      'previous_year_trillion_won': t['prev'], 'added_by_assembly_trillion_won': round(t['final'] - t['proposal'], 1)}
    return {
        'period': {'start': s, 'end': e},
        'budget_total': budget,
        'plenary': {'days': sorted({v['date'] for v in votes if s <= v['date'] <= e}), 'votes': len(vs), 'passed': len(passed),
                    'split_votes': sum(v['split'] for v in vs), 'most_contested': [v for v in contested if v['kind'] == '법률안'],
                    'budget_votes': [v for v in vs if v['kind'] == '예산안']},
        'life_laws': laws[:6],
        'new_bills': {'count': len(new_bills), 'top_committees': areas},
        'poll': poll,
    }


NUM = re.compile(r'\d[\d,]*(?:\.\d+)?')


def unchecked_numbers(article, facts):
    """numbers in the article that do not appear in the facts (dates and small counts aside)"""
    have = set()
    for n in NUM.findall(json.dumps(facts, ensure_ascii=False)):
        n = n.replace(',', '')
        have |= {n, n.split('.')[0], n.rstrip('0').rstrip('.') if '.' in n else n}  # 825.0 -> 825, 820.9 -> 820 (820조 9천억)
    for v in [x for x in facts['plenary']['most_contested'] + facts['plenary'].get('budget_votes', [])]:
        have.add(str(v['yes'] + v['no'] + v['abstain']))  # 재석 = 찬성 + 반대 + 기권
    text = ' '.join([article['title'], *article['summary'], *[p for s in article['sections'] for p in s['paras']]])
    bad = []
    for n in NUM.findall(text):
        n = n.replace(',', '')
        if n in have or (n.isdigit() and int(n) <= 31):  # days, months and small counts like '3건'
            continue
        bad.append(n)
    return bad


def main():
    if not os.environ.get('ANTHROPIC_API_KEY'):
        print('ANTHROPIC_API_KEY is not set: weekly reports not written')
        return
    import anthropic
    client = anthropic.Anthropic()
    model = os.environ.get('REPORT_MODEL', 'claude-haiku-5-5')
    os.makedirs(OUT, exist_ok=True)
    votes = read_jsonl('votes.jsonl')
    bills = read_jsonl('bills.jsonl')
    life = {r['no']: r for r in read_jsonl('life-laws.jsonl')} if (SRC / 'life-laws.jsonl').exists() else {}
    pdir = SRC / 'polls' / 'gallup'
    polls = sorted((json.load(open(f, encoding='utf-8')) for f in pdir.glob('*.json')), key=lambda p: p.get('period_end', '')) if pdir.exists() else []
    for start, end in weeks(int(os.environ.get('REPORT_BACKFILL', '6'))):
        path = OUT / f'{start.isoformat()}.json'
        if path.exists():
            continue
        facts = facts_for(start, end, votes, bills, life, polls)
        if not facts['plenary']['votes'] and not facts['new_bills']['count'] and not facts['poll']:
            log(f'{start}: nothing to report')
            continue
        try:
            got = ask(client, model, PROMPT.format(start=start, end=end, facts=json.dumps(facts, ensure_ascii=False)), SCHEMA)
        except RuntimeError as e:
            log(f'stop: {e}')
            break
        if not got or not got.get('sections'):
            log(f'{start}: no article')
            continue
        bad = unchecked_numbers(got, facts)
        if bad:
            log(f'{start}: numbers not in the records {bad[:5]}, not published')
            continue
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'start': start.isoformat(), 'end': end.isoformat(), 'model': model, 'written': dt.date.today().isoformat(),
                       **got, 'facts': facts}, f, ensure_ascii=False, indent=1)
        log(f'{start}: {got["title"]}')


if __name__ == '__main__':
    main()
