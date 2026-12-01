"""What changes in daily life: plain cards for laws the plenary passed.

Takes every bill of kind 법률안 that the plenary passed (votes.jsonl), reads its
official summary (BPMBILLSUMMARY) and asks an LLM, in neutral words, whether the
law touches ordinary people's daily life, which life topic it belongs to, who it
affects and what changes. Results go to data/source/life-laws.jsonl, one row per
bill, so each law is read once. Newest laws first; LIFE_LAW_MAX caps one run.
Needs ASSEMBLY_API_KEY and ANTHROPIC_API_KEY.

    python3 lifelaw.py
"""
import datetime as dt
import os

from audit import ask
from common import SRC, api, read_jsonl, write_jsonl

OUT = 'life-laws.jsonl'
BATCH = 6
TEXT_MAX = 2200
PASSED = {'원안가결', '수정가결'}
TOPICS = ['주거·부동산', '일자리·노동', '육아·교육', '건강·의료', '복지·연금', '세금·돈', '교통·안전',
          '소비자·생활', '디지털·통신', '환경·동물', '농어촌·지역', '기타']

PROMPT = """너는 국회를 통과한 법을 시민에게 쉽게 알려 주는 중립적인 생활 정보 편집자다.
아래 법안마다 공식 요약문(제안이유 및 주요내용)을 읽고, 이 법이 보통 사람의 생활에서 무엇을 바꾸는지 정리하라.

규칙:
- 공식 요약문에 적힌 내용만 쓴다. 추측하거나 보태지 않는다.
- 한글로만 쓴다. 한자·중국어 글자를 섞지 않는다.
- 제안자의 주장·평가·정치적 표현(정권, 무책임, 시급한, 혐오, 의혹 등)은 절대 옮기지 않는다. 정당·정치인 이름도 쓰지 않는다.
- life: 보통 사람의 일상에 직접 닿는 정도.
  2 = 많은 사람이 겪는 일(집, 일, 돈, 세금, 건강, 육아, 교통, 소비 등)이 바뀜
  1 = 특정 집단(특정 직업, 피해자, 장애인, 농어민, 소상공인 등)의 생활이 바뀜
  0 = 행정 절차·기관 운영·명칭 정리·특별검사·조사위원회·국가 기념 등 일상과 거리가 멂
- topic: 가장 가까운 분야 하나 ({topics}).
- title: 무엇이 바뀌는지 한 줄. 25자 이내. 법 이름을 쓰지 말고 바뀌는 내용을 쓴다. 과장·감탄 없이 담담하게.
  (예: "전세사기 피해자, 살던 집 우선 매수 가능", "육아휴직 급여 상한 인상")
- who: 영향을 받는 사람. 15자 이내 (예: "전세 세입자", "만 8세 이하 자녀 부모").
- changes: 바뀌는 내용 1~3개. 각각 before(지금은 어떤지, 요약문에 현행 내용이 나올 때만, 없으면 빈 문자열)와 after(앞으로 어떻게 되는지). 각 40자 이내, "~함"이 아니라 "~해야 한다", "~받을 수 있다"처럼 쉬운 말로 끝맺는다.
- when: 요약문에 시행 시기가 적혀 있으면 그대로 짧게(예: "공포 후 6개월"), 없으면 빈 문자열.
- life가 0이면 title, who, changes는 간단히 쓰거나 비워도 된다.

법안:
{items}"""

SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['bills'], 'properties': {
    'bills': {'type': 'array', 'items': {
        'type': 'object', 'additionalProperties': False,
        'required': ['no', 'life', 'topic', 'title', 'who', 'changes', 'when'],
        'properties': {
            'no': {'type': 'string'},
            'life': {'type': 'integer', 'enum': [0, 1, 2]},
            'topic': {'type': 'string', 'enum': TOPICS},
            'title': {'type': 'string'},
            'who': {'type': 'string'},
            'changes': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
                                                   'required': ['before', 'after'],
                                                   'properties': {'before': {'type': 'string'}, 'after': {'type': 'string'}}}},
            'when': {'type': 'string'}}}}}}


def log(msg):
    print(f'{dt.datetime.now().strftime("%H:%M:%S")} {msg}', flush=True)


def passed_laws():
    rows = [v for v in read_jsonl('votes.jsonl') if v.get('kind') == '법률안' and v.get('result') in PASSED and v.get('bill_no')]
    return sorted(rows, key=lambda v: (v['date'], v['bill_no']), reverse=True)


def official(no):
    try:
        _, rows = api('BPMBILLSUMMARY', BILL_NO=no)
    except RuntimeError as e:
        log(f'skip {no}: {e}')
        return None
    return (rows[0].get('SUMMARY') or '').strip() if rows else ''


def main():
    if not os.environ.get('ANTHROPIC_API_KEY'):
        print('ANTHROPIC_API_KEY is not set: life-law cards not updated')
        return
    import anthropic
    client = anthropic.Anthropic()
    model = os.environ.get('LIFE_LAW_MODEL', 'claude-haiku-5-5')
    budget = int(os.environ.get('LIFE_LAW_MAX', '300'))
    have = read_jsonl(OUT) if (SRC / OUT).exists() else []
    done = {r['no'] for r in have}
    todo = [v for v in passed_laws() if v['bill_no'] not in done][:budget]
    log(f'laws to read: {len(todo)} (already {len(done)})')
    new = []
    for i in range(0, len(todo), BATCH):
        chunk = []
        for v in todo[i:i + BATCH]:
            text = official(v['bill_no'])
            if text is None:
                continue
            if not text:
                new.append({'no': v['bill_no'], 'life': 0, 'empty': True})  # no official summary: keep, ask once
                continue
            chunk.append((v, text[:TEXT_MAX]))
        if not chunk:
            continue
        items = '\n\n'.join(f"[{v['bill_no']}] {v['bill_name']}\n{t}" for v, t in chunk)
        try:
            got = ask(client, model, PROMPT.format(items=items, topics=', '.join(TOPICS)), SCHEMA)
        except RuntimeError as e:
            log(f'stop: {e}')
            break
        by = {r['no']: r for r in (got or {}).get('bills', [])}
        for v, _ in chunk:
            r = by.get(v['bill_no'])
            if not r:
                continue
            changes = [{'b': c['before'].strip(), 'a': c['after'].strip()} for c in r['changes'] if c['after'].strip()][:3]
            new.append({'no': v['bill_no'], 'life': r['life'], 'topic': r['topic'], 'title': r['title'].strip(),
                        'who': r['who'].strip(), 'ch': changes, 'when': r['when'].strip(), 'model': model})
        log(f'read {min(i + BATCH, len(todo))}/{len(todo)}')
        if (i // BATCH) % 10 == 9:  # save as we go, so a time limit does not lose the run
            write_jsonl(OUT, sorted(have + new, key=lambda r: r['no']))
    write_jsonl(OUT, sorted(have + new, key=lambda r: r['no']))
    log(f'life-law cards: {len(new)} new, {len(have) + len(new)} kept')


if __name__ == '__main__':
    main()
