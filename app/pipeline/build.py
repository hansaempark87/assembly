#!/usr/bin/env python3
"""Rebuild everything the site serves from app/data/source/ (no network).

  app/lib/member-records.js     raw counts per member (served by the API)
  app/data/role-adjustments.json records inside state-office periods
  app/data/coop.json            collaboration index and bonus
  app/public/bills/<id>.json    lead bills, policy areas, partners
  app/lib/score-run.js          percentiles, grades (scripts/compute-scores-stage3.cjs)

Counting rules (published on /notes and /method):
  * Votes: every recorded plenary vote dated within the member's term. Votes
    on a day a seat changed hands are left out for everyone.
    Participation = 찬성, 반대 or 기권.
  * Plenary and committee attendance: the totals printed in the official
    files. Where a file's per-date marks disagree with its printed totals,
    the printed totals are used.
  * Bills: lead-proposed bills proposed up to the bill cut-off; status as of
    the cut-off (passed, reflected in an alternative, withdrawn, rejected,
    pending).
  * Tenure days count up to the bill cut-off.

usage: build.py
"""
import collections, datetime as dt, json, os, re, subprocess, sys

from common import APP, SRC, SCORED_VOTE, STATUSES, days, read_json, read_jsonl, write_json

PASSED = {'원안가결', '수정가결'}
ALT = {'대안반영폐기', '수정안반영폐기'}
INDEPENDENT = '무소속'
MAX_BONUS, MIN_BILLS, MIN_PARTY = 3.0, 5, 3

AREA = {
    '행정안전위원회': '행정·안전', '법제사법위원회': '법무·사법', '보건복지위원회': '보건·복지',
    '국토교통위원회': '국토·교통', '정무위원회': '금융·공정거래', '교육위원회': '교육',
    '기후에너지환경노동위원회': '기후·환경·노동', '환경노동위원회': '기후·환경·노동',
    '재정경제기획위원회': '경제·재정', '기획재정위원회': '경제·재정',
    '농림축산식품해양수산위원회': '농림·해양', '산업통상자원중소벤처기업위원회': '산업·중소기업',
    '과학기술정보방송통신위원회': '과학·방송통신', '문화체육관광위원회': '문화·체육·관광',
    '국방위원회': '국방', '국회운영위원회': '국회 운영', '외교통일위원회': '외교·통일',
    '성평등가족위원회': '성평등·가족', '여성가족위원회': '성평등·가족', '정보위원회': '정보',
}


def area_of(committee):
    if not committee:
        return '미배정'
    return AREA.get(committee, '특별위원회' if '특별위원회' in committee else committee)


def ratio(n, d):
    return n / d if d else None


def ids(s):
    return [x.strip() for x in (s or '').split(',') if x.strip()]


_SUMS = None


def bill_sums():
    """bill number -> three plain lines (data/source/bill-summary.jsonl, written by billsum.py)"""
    global _SUMS
    if _SUMS is None:
        path = APP / 'data' / 'source' / 'bill-summary.jsonl'
        _SUMS = {}
        if path.exists():
            for line in open(path, encoding='utf-8'):
                r = json.loads(line)
                if r.get('s'):
                    _SUMS[r['no']] = r['s']
    return _SUMS


def bill_status(b, cutoff):
    pr, d = b.get('PROC_RESULT'), b.get('PROC_DT')
    if not pr or not d or d > cutoff:
        return 'pending', None
    if pr in PASSED:
        return 'passed', pr
    if pr in ALT:
        return 'alt', pr
    if pr == '철회':
        return 'withdrawn', pr
    return 'rejected', pr


def in_term(m, d):
    return m['term_start'] <= d and (not m['term_end'] or d <= m['term_end'])


class Sources:
    def __init__(self):
        self.meta = read_json('meta.json')
        mj = read_json('members.json')
        self.members = mj['members']
        self.former = mj['former']
        self.by_id = {m['id']: m for m in self.members}
        self.cutoff = self.meta['bills_until']
        self.bills = [b for b in read_jsonl('bills.jsonl') if b['PROPOSE_DT'] <= self.cutoff]
        self.votes = read_jsonl('votes.jsonl')
        self.plenary = read_json('plenary.json')['files']
        self.committee = [r for r in read_jsonl('committee.jsonl') if r['id']]
        self.roles = json.load(open(APP / 'data' / 'member-roles.json', encoding='utf-8'))['roles']

    def coverage(self):
        return {
            'bills_until': self.cutoff,
            'votes_until': max(v['date'] for v in self.votes),
            'plenary_until': max(d for f in self.plenary for d in f['dates']),
            'committee_until': max(r['month'] for r in self.committee),
        }


# ---------- raw records ----------

def records(S):
    vote = collections.defaultdict(lambda: [0, 0, 0])  # eligible, participated, excluded
    for v in S.votes:
        voted = set(v['Y']) | set(v['N']) | set(v['A'])
        for m in S.members:
            if not in_term(m, v['date']):
                continue
            c = vote[m['id']]
            if v['status'] not in SCORED_VOTE:
                c[2] += 1
                continue
            c[0] += 1
            c[1] += m['id'] in voted

    plen = collections.defaultdict(lambda: [0] * 6)
    for f in S.plenary:
        for i, r in f['rows'].items():
            for k in range(6):
                plen[i][k] += r['total'][k]

    cmt = {}
    months = collections.defaultdict(set)
    for r in S.committee:
        t = cmt.setdefault(r['id'], [0] * 6)
        for k in range(6):
            t[k] += r['total'][k]
        months[r['id']].update(d[:7] for d, _ in r['daily'] if d)

    leg = collections.defaultdict(collections.Counter)
    for b in S.bills:
        st, _ = bill_status(b, S.cutoff)
        for i in set(ids(b['RST_MONA_CD'])):
            leg[i]['lead'] += 1
            leg[i][st] += 1
        for i in set(ids(b['PUBL_MONA_CD'])):
            leg[i]['co'] += 1

    out = []
    for m in S.members:
        i = m['id']
        tenure = days(m['term_start'], min(m['term_end'] or S.cutoff, S.cutoff))
        l, v, p = leg[i], vote[i], plen[i]
        c = cmt.get(i)
        row = {
            'id': i, 'name': m['name'], 'hanja_name': m['hanja_name'], 'party': m['party'], 'district': m['district'],
            'committee': m['committee'], 'term_start': m['term_start'], 'term_end': m['term_end'], 'tenure_days': tenure,
            'lead_count': l['lead'], 'lead_passed': l['passed'], 'lead_alternative': l['alt'], 'lead_withdrawn': l['withdrawn'],
            'lead_rejected': l['rejected'], 'lead_pending': l['pending'], 'co_lead_count': l['co'],
            'weighted_score': (l['passed'] + 0.5 * l['alt']) / tenure if tenure > 0 else 0,
            'vote_eligible': v[0], 'vote_participated': v[1], 'vote_excluded': v[2], 'participation_rate': ratio(v[1], v[0]),
            'attendance_meetings': p[0], 'attendance_present': p[1], 'absent_count': p[2], 'leave_count': p[3],
            'travel_count': p[4], 'attendance_rate': ratio(p[1], p[0]),
        }
        if c:
            row.update({'committee_months_covered': len(months[i]), 'committee_meetings_total': c[0], 'committee_present': c[1],
                        'committee_absent': c[2], 'committee_leave': c[3], 'committee_travel': c[4],
                        'committee_attendance_rate': ratio(c[1], c[0])})
        else:
            row.update({k: None for k in ('committee_months_covered', 'committee_meetings_total', 'committee_present',
                                          'committee_absent', 'committee_leave', 'committee_travel', 'committee_attendance_rate')})
        out.append(row)
    return out


# ---------- state-office periods ----------

def role_adjustments(S, recs):
    """Records dated inside a 국회의장·국무총리·국무위원 period, removed from
    numerator and denominator alike (see docs/role-adjustment.md)."""
    rec = {r['id']: r for r in recs}
    plen_daily = collections.defaultdict(dict)
    for f in S.plenary:
        for i, r in f['rows'].items():
            for d, s in zip(f['dates'], r['status']):
                plen_daily[i][d] = s
    cmt_daily = collections.defaultdict(list)
    for r in S.committee:
        cmt_daily[r['id']] += [(d, s) for d, s in r['daily']]

    result = {}
    for mid in sorted({r['member_id'] for r in S.roles if r['kind'] == 'exclude'}):
        m = S.by_id.get(mid)
        if not m:
            continue
        per = [(r['start'], r['end'] or S.cutoff) for r in S.roles if r['member_id'] == mid and r['kind'] == 'exclude']
        inside = lambda d: any(s <= d <= e for s, e in per)
        v_ex = v_part = 0
        for v in S.votes:
            if v['status'] not in SCORED_VOTE or not in_term(m, v['date']) or not inside(v['date']):
                continue
            v_ex += 1
            v_part += mid in v['Y'] or mid in v['N'] or mid in v['A']
        pl = collections.Counter(s for d, s in plen_daily[mid].items() if inside(d) and s in STATUSES)
        cm = collections.Counter(s for d, s in cmt_daily[mid] if d and inside(d))
        role_days = sum(days(max(s, m['term_start']), min(e, m['term_end'] or S.cutoff)) for s, e in per if s <= S.cutoff)
        result[mid] = {
            'name': m['name'],
            'periods': [{'start': s, 'end': e} for s, e in per],
            'role_days': role_days,
            'votes': {'eligible': v_ex, 'participated': v_part, 'api_gap_rows_total': 0},
            'plenary': {'meetings': sum(pl.values()), 'present': pl['출석'], 'absent': pl['결석'],
                        'leave': pl['청가'], 'travel': pl['출장'], 'reported_absence': pl['결석신고서']},
            'committee': {'meetings': sum(cm.values()), 'present': cm['출석'], 'absent': cm['결석'],
                          'leave': cm['청가'], 'travel': cm['출장'], 'reported_absence': cm['결석신고서']},
        }
    return {'generated_from': {'roles': 'member-roles.json', 'source': 'data/source', 'eval_end': S.cutoff}, 'members': result}


# ---------- monthly trend ----------

_TREND = None


def monthly_trend(S):
    """Per member and month: plenary attendance, recorded-vote participation and
    lead bills, plus the month's average over members in office. Shown as a
    plain line chart on the member page; no interpretation is attached."""
    end = S.cutoff[:7]
    months, y, mo = [], 2024, 6
    while f'{y}-{mo:02d}' <= end:
        months.append(f'{y}-{mo:02d}')
        y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
    att = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))
    for f in S.plenary:
        for i, r in f['rows'].items():
            for d, st in zip(f['dates'], r['status']):
                if st in STATUSES and d <= S.cutoff:
                    a = att[i][d[:7]]
                    a[0] += st == '출석'
                    a[1] += 1
    vote = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))
    for v in S.votes:
        if v['status'] not in SCORED_VOTE or v['date'] > S.cutoff:
            continue
        cast = set(v['Y']) | set(v['N']) | set(v['A'])
        for m in S.members:
            if in_term(m, v['date']):
                a = vote[m['id']][v['date'][:7]]
                a[0] += m['id'] in cast
                a[1] += 1
    bills = collections.defaultdict(collections.Counter)
    for b in S.bills:
        if b['PROPOSE_DT'] <= S.cutoff:
            for lead in ids(b['RST_MONA_CD']):
                bills[lead][b['PROPOSE_DT'][:7]] += 1
    rate = lambda a: round(a[0] / a[1], 4) if a and a[1] else None
    out = {}
    for m in S.members:
        i = m['id']
        on = [m['term_start'][:7] <= mo <= (m['term_end'] or '9999')[:7] for mo in months]
        out[i] = {
            'att': [rate(att[i].get(mo)) if ok else None for mo, ok in zip(months, on)],
            'vote': [rate(vote[i].get(mo)) if ok else None for mo, ok in zip(months, on)],
            'bills': [bills[i].get(mo, 0) if ok else None for mo, ok in zip(months, on)],
        }
    def avg(key):
        res = []
        for k in range(len(months)):
            xs = [out[i][key][k] for i in out if out[i][key][k] is not None]
            res.append(round(sum(xs) / len(xs), 4) if xs else None)
        return res
    global _TREND
    _TREND = {'months': months, 'members': out, 'avg': {k: avg(k) for k in ('att', 'vote', 'bills')}}
    return _TREND


# ---------- bill lists, policy areas, collaboration ----------

def bill_lists_and_coop(S, recs, vote_strings):
    members = S.by_id
    # party at proposal: the party printed in the plenary roster of the latest
    # session that started on or before the proposal date
    rost = sorted((f['dates'][0], {i: r['party'] for i, r in f['rows'].items()}) for f in S.plenary)

    def party(mid, date):
        chosen = None
        for start, r in rost:
            if mid in r and (start <= date or chosen is None):
                chosen = r[mid]
            if start > date and chosen is not None:
                break
        return chosen

    cutoff = S.cutoff
    areas = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))
    coop = collections.defaultdict(lambda: {'cross': 0, 'base': 0, 'bills': 0})
    partners = collections.defaultdict(collections.Counter)
    by = collections.defaultdict(list)
    unresolved = collections.Counter()
    for b in S.bills:
        leads_all = ids(b['RST_MONA_CD'])
        leads = [x for x in leads_all if x in members]
        cos = ids(b['PUBL_MONA_CD'])
        st, label = bill_status(b, cutoff)
        reflected = st in ('passed', 'alt')
        d = b['PROPOSE_DT']
        item = {
            'no': b['BILL_NO'], 'name': b['BILL_NAME'], 'proposed': d,
            'status': st, 'result': label, 'decided': b['PROC_DT'] if label else None,
            'committee': b.get('COMMITTEE'), 'co': len(leads_all) > 1,
            'url': f"https://likms.assembly.go.kr/bill/billDetail.do?billId={b['BILL_ID']}",
            'area': area_of(b.get('COMMITTEE')),
        }
        if b['BILL_NO'] in bill_sums():
            item['sum'] = bill_sums()[b['BILL_NO']]
        for lead in leads:
            by[lead].append(item)
            a = areas[lead][item['area']]
            a[0] += 1
            a[1] += reflected
            coop[lead]['bills'] += 1
            lp = party(lead, d)
            for c in cos + [x for x in leads if x != lead]:
                partners[lead][c] += 1
                if not lp or lp == INDEPENDENT:
                    continue
                cp = party(c, d)
                if cp is None:
                    unresolved[c] += 1
                    continue
                if cp == INDEPENDENT:
                    continue
                coop[lead]['base'] += 1
                coop[lead]['cross'] += cp != lp

    for mid in members:
        c = coop[mid]
        c['index'] = c['cross'] / c['base'] if c['base'] else 0.0
        c['eligible'] = c['bills'] >= MIN_BILLS and c['base'] > 0
    by_party = collections.defaultdict(list)
    for mid, m in members.items():
        if coop[mid]['eligible'] and m['party'] != INDEPENDENT:
            by_party[m['party']].append(coop[mid]['index'])
    medians = {p: sorted(v)[len(v) // 2] for p, v in by_party.items() if len(v) >= MIN_PARTY}
    for mid, m in members.items():
        c = coop[mid]
        c['party_median'] = medians.get(m['party'])
        c['excess'] = max(0.0, c['index'] - c['party_median']) if c['eligible'] and c['party_median'] is not None else 0.0
    pos = sorted(coop[mid]['excess'] for mid in members if coop[mid]['excess'] > 0)
    p90 = pos[int(0.9 * (len(pos) - 1))] if pos else 0
    for mid in members:
        c = coop[mid]
        c['bonus'] = round(MAX_BONUS * min(1.0, c['excess'] / p90), 3) if p90 and c['excess'] > 0 else 0.0

    area_counts = collections.defaultdict(list)
    for mid in members:
        for ar, (n, _) in areas[mid].items():
            area_counts[ar].append(n)

    rec = {r['id']: r for r in recs}
    trend = monthly_trend(S)
    tp = APP / 'data' / 'source' / 'audit-topics.json'
    audit_topics = json.load(open(tp, encoding='utf-8')) if tp.exists() else {}
    out_dir = APP / 'public' / 'bills'
    os.makedirs(out_dir, exist_ok=True)
    bad = []
    for mid, m in members.items():
        items = sorted(by.get(mid, []), key=lambda x: (x['decided'] or x['proposed'], x['no']), reverse=True)
        cnt = collections.Counter(i['status'] for i in items)
        r = rec[mid]
        got = (len(items), cnt['passed'], cnt['alt'], cnt['withdrawn'], cnt['rejected'], cnt['pending'])
        exp = (r['lead_count'], r['lead_passed'], r['lead_alternative'], r['lead_withdrawn'], r['lead_rejected'], r['lead_pending'])
        if got != exp:
            bad.append((m['name'], got, exp))
        top = []
        for pid, n in sorted(partners[mid].items(), key=lambda kv: (-kv[1], kv[0])):
            if pid not in members:
                continue
            same = party(pid, cutoff) == m['party']
            top.append({'id': pid, 'name': members[pid]['name'], 'party': members[pid]['party'], 'bills': n, 'same_party': same})
        c = coop[mid]
        data = {
            'cutoff': cutoff,
            'bills': items,
            'areas': [{'area': k, 'bills': n, 'reflected': rr, 'rank': 1 + sum(1 for x in area_counts[k] if x > n)}
                      for k, (n, rr) in sorted(areas[mid].items(), key=lambda kv: (-kv[1][0], kv[0]))],
            'partners': {'same': [p for p in top if p['same_party']][:5], 'other': [p for p in top if not p['same_party']][:5]},
            'coop': {k: c[k] for k in ('cross', 'base', 'bills', 'index', 'eligible', 'party_median', 'excess', 'bonus')},
            'votes': vote_strings.get(mid, ''),
            'trend': {'months': trend['months'], **trend['members'].get(mid, {}), 'avg': trend['avg']},
        }
        if mid in audit_topics:
            data['audit_topics'] = audit_topics[mid]['topics']
        with open(out_dir / f'{mid}.json', 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
    if bad:
        raise SystemExit(f'bill list does not add up to the records: {bad[:5]}')
    stale = {p.stem for p in out_dir.glob('*.json')} - set(members)
    for s in stale:
        os.remove(out_dir / f'{s}.json')

    coop_out = {'rules': {'max_bonus': MAX_BONUS, 'min_bills': MIN_BILLS, 'min_party': MIN_PARTY, 'p90_excess': p90,
                          'party_medians': medians, 'cutoff': cutoff},
                'members': {mid: coop[mid] for mid in members}}
    print(f'coop: p90 excess {p90:.3f}; bonus > 0: {sum(1 for mid in members if coop[mid]["bonus"] > 0)}; '
          f'full: {sum(1 for mid in members if coop[mid]["bonus"] >= MAX_BONUS)}; unresolved co-sponsor refs: {sum(unresolved.values())}')
    return coop_out


# ---------- plenary vote pages ----------

def vote_area(committee):
    if committee == '예산결산특별위원회':
        return '예산·결산'
    if committee == '본회의':
        return '본회의 직접 상정'
    return area_of(committee)


def vote_pages(S):
    """public/vote-data/index.json (every vote, newest first), public/vote-data/<BILL_ID>.json
    (every seat: member, party on the day, choice) and, per member, one character
    per vote in index order: Y yes, N no, A abstain, X absent, . not in office.
    y/n/a (lower case) mark a vote that differs from the choice most members of
    the member's own party made that day (parties of 3 or more voters; not
    independents). `clash` marks votes where the two largest parties' majority
    choices differ."""
    names = {m['id']: m['name'] for m in S.members}
    names.update({k: v for k, v in S.former.items() if k not in names})
    votes = sorted(S.votes, key=lambda v: (v['date'], v['bill_no']), reverse=True)
    out_dir = APP / 'public' / 'vote-data'
    os.makedirs(out_dir, exist_ok=True)
    index, strings = [], {m['id']: [] for m in S.members}
    for v in votes:
        choice = {i: k for k in 'YNAX' for i in v[k]}
        party = {i: p for p, members in v['party'].items() for i in members}
        counts = [len(v[k]) for k in 'YNAX']
        majority = {}
        for p, ids_ in v['party'].items():
            c = collections.Counter(choice[i] for i in ids_ if choice[i] != 'X')
            top = c.most_common(2)
            if p and p != INDEPENDENT and sum(c.values()) >= 3 and (len(top) == 1 or top[0][1] > top[1][1]):
                majority[p] = top[0][0]
        big = sorted(v['party'], key=lambda p: -len(v['party'][p]))[:2]
        clash = len(big) == 2 and all(p in majority for p in big) and majority[big[0]] != majority[big[1]]
        # notable votes get their own link-preview image (pipeline/og.py)
        notable = clash or counts[1] + counts[2] >= 20 or '부결' in (v['result'] or '')
        index.append({'id': v['bill_id'], 'no': v['bill_no'], 'name': v['bill_name'], 'date': v['date'],
                      'result': v['result'], 'kind': v.get('kind'), 'area': vote_area(v.get('committee')),
                      'counts': counts, 'clash': clash, 'og': notable, 'held': v['status'] not in SCORED_VOTE})
        seats = [[i, names.get(i, i), party.get(i, ''), c] for i, c in choice.items()]
        seats.sort(key=lambda x: (x[2], 'YNAX'.index(x[3]), x[1]))
        page = {'id': v['bill_id'], 'no': v['bill_no'], 'name': v['bill_name'], 'date': v['date'], 'result': v['result'],
                'kind': v.get('kind'), 'committee': v.get('committee'), 'og': notable,
                'held': v['status'] not in SCORED_VOTE, 'totals': v['totals'], 'counts': counts,
                'url': f"https://likms.assembly.go.kr/bill/billDetail.do?billId={v['bill_id']}", 'seats': seats}
        with open(out_dir / f"{v['bill_id']}.json", 'w', encoding='utf-8') as f:
            json.dump(page, f, ensure_ascii=False, separators=(',', ':'))
        for mid, acc in strings.items():
            c = choice.get(mid, '.')
            m = majority.get(party.get(mid))
            acc.append(c.lower() if c in 'YNA' and m and c != m else c)
    with open(out_dir / 'index.json', 'w', encoding='utf-8') as f:
        json.dump({'votes': index}, f, ensure_ascii=False, separators=(',', ':'))
    keep = {v['bill_id'] for v in votes} | {'index', 'dissent'}
    for p in out_dir.glob('*.json'):
        if p.stem not in keep:
            os.remove(p)
    # per member: [votes cast (yes/no/abstain), of which differing from own party]
    dissent = {mid: [sum(c in 'YNAyna' for c in acc), sum(c in 'yna' for c in acc)] for mid, acc in strings.items()}
    with open(out_dir / 'dissent.json', 'w', encoding='utf-8') as f:
        json.dump(dissent, f, separators=(',', ':'))
    return {mid: ''.join(acc) for mid, acc in strings.items()}, index


# ---------- parties ----------

def party_data(S):
    """public/party-data.json: what the party page shows beyond member averages.

    Per party (current members, current party): lead bills and how many became
    law, policy areas of those bills, monthly averages, vote cohesion (share of
    the party's cast votes that matched its majority that day) and how often each
    pair of parties' majorities chose the same on recorded votes."""
    party_now = {m['id']: m['party'] for m in S.members}
    groups = collections.defaultdict(list)
    for m in S.members:
        groups[m['party'] or INDEPENDENT].append(m['id'])
    # bills
    bills = collections.defaultdict(lambda: {'lead': 0, 'passed': 0, 'alt': 0, 'areas': collections.Counter()})
    for b in S.bills:
        st, _ = bill_status(b, S.cutoff)
        for p in {party_now[i] for i in ids(b['RST_MONA_CD']) if i in party_now}:
            x = bills[p]
            x['lead'] += 1
            x['passed'] += st == 'passed'
            x['alt'] += st == 'alt'
            x['areas'][area_of(b.get('COMMITTEE'))] += 1
    # votes: cohesion and pairwise agreement of majorities (party on the day)
    coh = collections.defaultdict(lambda: [0, 0])
    pair = collections.defaultdict(lambda: [0, 0])
    split = collections.defaultdict(lambda: [0, 0])  # only votes where the majorities did not all agree
    for v in S.votes:
        if v['status'] not in SCORED_VOTE:
            continue
        choice = {i: k for k in 'YNA' for i in v[k]}
        maj = {}
        for p, ids_ in v['party'].items():
            c = collections.Counter(choice[i] for i in ids_ if i in choice)
            if not p or p == INDEPENDENT or sum(c.values()) < 3:
                continue
            top = c.most_common(2)
            coh[p][0] += top[0][1]
            coh[p][1] += sum(c.values())
            if len(top) == 1 or top[0][1] > top[1][1]:
                maj[p] = top[0][0]
        ps = sorted(maj)
        for a_ in range(len(ps)):
            for b_ in range(a_ + 1, len(ps)):
                for acc in ((pair,) if len(set(maj.values())) == 1 else (pair, split)):
                    x = acc[(ps[a_], ps[b_])]
                    x[0] += maj[ps[a_]] == maj[ps[b_]]
                    x[1] += 1
    trend = _TREND or monthly_trend(S)
    def series(ids_, key, total=False):
        out = []
        for k in range(len(trend['months'])):
            xs = [trend['members'][i][key][k] for i in ids_ if i in trend['members'] and trend['members'][i][key][k] is not None]
            out.append(None if not xs else round(sum(xs) if total else sum(xs) / len(xs), 4))
        return out
    order = sorted(groups, key=lambda p: -len(groups[p]))
    parties = []
    for p in order:
        b = bills.get(p, {'lead': 0, 'passed': 0, 'alt': 0, 'areas': collections.Counter()})
        tot = sum(b['areas'].values()) or 1
        parties.append({
            'party': p, 'seats': len(groups[p]),
            'bills': {'lead': b['lead'], 'passed': b['passed'], 'alt': b['alt'],
                      'areas': [[a, n, round(n / tot, 4)] for a, n in b['areas'].most_common(6)]},
            'cohesion': round(coh[p][0] / coh[p][1], 4) if coh[p][1] else None,
            'votes_counted': coh[p][1],
            'trend': {'att': series(groups[p], 'att'), 'vote': series(groups[p], 'vote'), 'bills': series(groups[p], 'bills')},
        })
    named = [x['party'] for x in parties if x['party'] != INDEPENDENT and x['cohesion'] is not None]
    def rows(acc):
        out = []
        for i, a in enumerate(named):
            for b in named[i + 1:]:
                x = acc[tuple(sorted((a, b)))]
                if x[1] >= 20:
                    out.append([a, b, round(x[0] / x[1], 4), x[1]])
        return out
    agree, agree_split = rows(pair), rows(split)
    with open(APP / 'public' / 'party-data.json', 'w', encoding='utf-8') as f:
        json.dump({'as_of': S.meta['data_as_of'], 'months': trend['months'], 'parties': parties, 'agree': agree, 'agree_split': agree_split},
                  f, ensure_ascii=False, separators=(',', ':'))


# ---------- what changed since the previous update ----------

def load_module(path):
    text = open(path, encoding='utf-8').read()
    return json.loads(text[text.index('export default ') + len('export default '):text.rstrip().rindex(';')])


def weekly(S, cov, vote_index):
    """public/weekly.json: votes, bills and grade changes over the last week.
    The data is checked every morning and rebuilt whenever a new record comes
    out, so data/weekly-state.json keeps one snapshot (ranks and coverage) per
    data date; the comparison base is the latest snapshot at least seven days
    older than this one (the oldest one while there is no week of history)."""
    run = load_module(APP / 'lib' / 'score-run.js')
    as_of = S.meta['data_as_of']
    snap = {i: [s['rank'], s['grade']] for i, s in run['scores'].items()}
    cur = {'as_of': as_of, 'coverage': cov, 'ranks': snap}
    path = APP / 'data' / 'weekly-state.json'
    state = json.load(open(path, encoding='utf-8')) if path.exists() else {}
    snaps = state.get('snaps') or [x for x in (state.get('base'), state.get('current')) if x]
    snaps = [x for x in snaps if x['as_of'] < as_of]
    week_ago = (dt.date.fromisoformat(as_of) - dt.timedelta(days=7)).isoformat()
    older = [x for x in snaps if x['as_of'] <= week_ago]
    base = older[-1] if older else (snaps[0] if snaps else cur)
    snaps = [x for x in snaps if x['as_of'] >= base['as_of']] + [cur]
    write_json(path, {'snaps': snaps}, indent=None)

    # rank/grade history, one entry per data date (kept for trend charts)
    hpath = APP / 'data' / 'rank-history.json'
    hist = json.load(open(hpath, encoding='utf-8')) if hpath.exists() else {'dates': [], 'ranks': {}}
    for snap_ in ([base] if base['as_of'] not in hist['dates'] and base is not cur else []) + [cur]:
        d = snap_['as_of']
        if d in hist['dates']:
            k = hist['dates'].index(d)
        else:
            hist['dates'].append(d)
            k = len(hist['dates']) - 1
        for i, (rank, grade) in snap_['ranks'].items():
            row = hist['ranks'].setdefault(i, [])
            row.extend([None] * (k + 1 - len(row)))
            row[k] = [rank, grade]
    order = sorted(range(len(hist['dates'])), key=lambda k: hist['dates'][k])
    hist = {'dates': [hist['dates'][k] for k in order],
            'ranks': {i: [(row[k] if k < len(row) else None) for k in order] for i, row in hist['ranks'].items()}}
    write_json(hpath, hist, indent=None)

    bc = base['coverage']
    in_votes = lambda d: bc['votes_until'] < d <= cov['votes_until']
    in_bills = lambda d: bool(d) and bc['bills_until'] < d <= cov['bills_until']
    votes = [v for v in vote_index if in_votes(v['date'])]
    contested = lambda v: v['counts'][1] + v['counts'][2]
    highlights = sorted([v for v in votes if v['clash'] or contested(v) >= 20 or '부결' in (v['result'] or '')],
                        key=lambda v: (-v['clash'], -contested(v)))[:6]

    members = S.by_id
    proposed = [b for b in S.bills if in_bills(b['PROPOSE_DT'])]
    decided = []
    for b in S.bills:
        st, label = bill_status(b, S.cutoff)
        if st in ('passed', 'alt') and in_bills(b['PROC_DT']):
            leads = [{'id': i, 'name': members[i]['name'], 'party': members[i]['party']} for i in ids(b['RST_MONA_CD']) if i in members]
            decided.append({'name': b['BILL_NAME'], 'date': b['PROC_DT'], 'status': st, 'result': label, 'leads': leads,
                            'url': f"https://likms.assembly.go.kr/bill/billDetail.do?billId={b['BILL_ID']}"})
    decided.sort(key=lambda x: (x['date'], x['status'] == 'passed'), reverse=True)

    up, down = [], []
    order = 'SABCD'
    for i, (rank, grade) in snap.items():
        if i not in base['ranks'] or i not in members:
            continue
        r0, g0 = base['ranks'][i]
        if g0 == grade or not g0 or not grade:
            continue
        item = {'id': i, 'name': members[i]['name'], 'party': members[i]['party'], 'from': g0, 'to': grade, 'rank_from': r0, 'rank_to': rank}
        (up if order.index(grade) < order.index(g0) else down).append(item)
    up.sort(key=lambda x: x['rank_to'])
    down.sort(key=lambda x: x['rank_to'])

    out = {
        'since': base['as_of'], 'as_of': as_of,
        'windows': {'votes': [bc['votes_until'], cov['votes_until']], 'bills': [bc['bills_until'], cov['bills_until']]},
        'votes': {'total': len(votes), 'clash': sum(v['clash'] for v in votes), 'contested': sum(contested(v) >= 20 for v in votes),
                  'unanimous': sum(contested(v) == 0 for v in votes), 'rejected': sum('부결' in (v['result'] or '') for v in votes),
                  'dates': sorted({v['date'] for v in votes}),
                  'highlights': [{k: v[k] for k in ('id', 'name', 'date', 'result', 'counts', 'clash')} for v in highlights]},
        'bills': {'proposed': len(proposed), 'passed': sum(x['status'] == 'passed' for x in decided),
                  'alt': sum(x['status'] == 'alt' for x in decided), 'highlights': [x for x in decided if x['status'] == 'passed'][:6]},
        'grades': {'up': up, 'down': down},
    }
    with open(APP / 'public' / 'weekly.json', 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))


# ---------- political-leaning quiz ----------

def member_positions(S, vote_index):
    """One left-right score per member from all party-clash votes: the first
    principal component of the member x vote matrix (yes +1, no -1, abstain
    -0.5, absent/not in office left out), oriented so 국민의힘 is positive and
    scaled to -1..1. Pure Python power iteration, no extra dependency."""
    clash = [v['id'] for v in vote_index if v['clash']]
    by_id = {v['bill_id']: v for v in S.votes}
    val = {'Y': 1.0, 'N': -1.0, 'A': -0.5}
    mids = [m['id'] for m in S.members]
    rows = {i: {} for i in mids}
    for j, vid in enumerate(clash):
        v = by_id[vid]
        for k in 'YNA':
            for i in v[k]:
                if i in rows:
                    rows[i][j] = val[k]
    # centre each vote on the members present
    for j in range(len(clash)):
        xs = [r[j] for r in rows.values() if j in r]
        mu = sum(xs) / len(xs) if xs else 0
        for r in rows.values():
            if j in r:
                r[j] -= mu
    keep = [i for i in mids if len(rows[i]) >= 20]
    w = [1.0] * len(clash)
    for _ in range(200):
        sc = {i: sum(x * w[j] for j, x in rows[i].items()) / len(rows[i]) for i in keep}
        w = [sum(sc[i] * rows[i].get(j, 0) for i in keep) for j in range(len(clash))]
        n = sum(x * x for x in w) ** 0.5 or 1
        w = [x / n for x in w]
    sc = {i: sum(x * w[j] for j, x in rows[i].items()) / len(rows[i]) for i in keep}
    party = {m['id']: m['party'] for m in S.members}
    mean = lambda p: (lambda xs: sum(xs) / len(xs) if xs else 0)([sc[i] for i in keep if party[i] == p])
    sign = 1 if mean('국민의힘') >= mean('더불어민주당') else -1
    sc = {i: sign * x for i, x in sc.items()}
    lo, hi = min(sc.values()), max(sc.values())
    return {i: round(2 * (x - lo) / ((hi - lo) or 1) - 1, 3) for i, x in sc.items()}


def quiz_data(S, vote_index, scores):
    qfile = APP / 'data' / 'quiz.json'
    if not qfile.exists():
        return
    questions = json.load(open(qfile, encoding='utf-8'))['questions']
    by_id = {v['bill_id']: v for v in S.votes}
    idx = {v['id']: v for v in vote_index}
    pos = member_positions(S, vote_index)
    out_q, answers = [], {m['id']: [] for m in S.members}
    party_maj = collections.defaultdict(list)
    for q in questions:
        v, x = by_id[q['vote']], idx[q['vote']]
        choice = {i: k for k in 'YNAX' for i in v[k]}
        if q.get('flip'):  # question asks the opposite of the bill: agreeing = voting no
            choice = {i: {'Y': 'N', 'N': 'Y'}.get(k, k) for i, k in choice.items()}
        for mid, acc in answers.items():
            acc.append(choice.get(mid, '.'))
        out_q.append({**{k: q[k] for k in ('topic', 'title', 'law', 'summary', 'pro', 'con')},
                      'flip': bool(q.get('flip')), 'vote': q['vote'], 'date': x['date'], 'result': x['result'], 'counts': x['counts']})
        for p, ids_ in v['party'].items():
            c = collections.Counter(choice[i] for i in ids_ if choice[i] in 'YN')
            party_maj[p].append(('Y' if c['Y'] > c['N'] else 'N' if c['N'] > c['Y'] else '.') if sum(c.values()) >= 3 else '.')
    members = {}
    for m in S.members:
        s = scores.get(m['id'], {})
        members[m['id']] = [m['name'], m['party'], s.get('grade'), pos.get(m['id'])]
    counts = collections.Counter(m['party'] for m in S.members)
    parties = {}
    for p, n in counts.items():
        ps = [pos[m['id']] for m in S.members if m['party'] == p and m['id'] in pos]
        if n >= 3 and ps and p != INDEPENDENT:
            parties[p] = {'pos': round(sum(ps) / len(ps), 3), 'n': n, 'majority': ''.join(party_maj.get(p, [])) or '.' * len(out_q)}
    with open(APP / 'public' / 'quiz-data.json', 'w', encoding='utf-8') as f:
        json.dump({'questions': out_q, 'members': members, 'answers': {k: ''.join(v) for k, v in answers.items()},
                   'parties': parties, 'as_of': S.meta['data_as_of']}, f, ensure_ascii=False, separators=(',', ':'))


# ---------- law finder ----------

TOPICS = [
    ('housing', '전세·주거', ['주택임대차', '전세사기', '주택도시기금', '공공주택', '임대주택', '주거기본', '민간임대', '부동산']),
    ('medical', '의료·건강', ['의료법', '응급의료', '의료인', '지역의사', '공공의료', '국민건강보험', '의과대학', '필수의료', '감염병']),
    ('labor', '일자리·노동', ['근로기준법', '노동조합', '최저임금', '산업안전보건', '고용보험', '중대재해', '파견근로', '임금채권']),
    ('family', '저출생·육아', ['저출산', '저출생', '아동수당', '육아', '모자보건', '영유아보육', '남녀고용평등', '출산', '아이돌봄']),
    ('digital', 'AI·디지털', ['인공지능', '정보통신망', '개인정보', '플랫폼', '전자상거래', '데이터', '전기통신']),
    ('tax', '세금', ['소득세법', '법인세법', '조세특례제한법', '상속세', '부가가치세', '종합부동산세', '지방세']),
    ('pension', '연금·노후', ['국민연금', '기초연금', '노인복지', '퇴직연금', '장기요양']),
    ('youth', '청년', ['청년']),
    ('education', '교육', ['초·중등교육', '고등교육', '학교폭력', '교원', '유아교육', '사립학교', '교육기본법']),
    ('safety', '안전·재난', ['재난', '소방', '안전관리', '산업재해', '시설물']),
    ('traffic', '교통', ['도로교통법', '철도', '자동차관리법', '교통안전', '항공', '여객자동차']),
    ('climate', '환경·에너지', ['기후', '탄소', '대기환경', '자원순환', '재생에너지', '원자력', '전기사업']),
    ('animal', '반려동물', ['동물보호', '반려', '수의사']),
    ('crime', '범죄·처벌', ['형법', '성폭력', '스토킹', '마약', '전기통신금융사기', '아동학대']),
]
ST = {'passed': 'P', 'alt': 'A', 'withdrawn': 'W', 'rejected': 'R', 'pending': 'N'}


def popular(rows, n=10, per_lead=2):
    """Most co-sponsored bills, at most two per lead sponsor so one name does not fill the list."""
    out, seen = [], collections.Counter()
    for r in sorted(rows, key=lambda r: -r['co']):
        lead = r['leads'][0] if r['leads'] else ''
        if seen[lead] >= per_lead:
            continue
        seen[lead] += 1
        out.append(r)
        if len(out) == n:
            break
    return out


def law_data(S, vote_index):
    out = APP / 'public' / 'law-data'
    os.makedirs(out, exist_ok=True)
    names = {m['id']: m['name'] for m in S.members}
    voted = {v['id'] for v in vote_index}
    rows = []
    for b in sorted(S.bills, key=lambda b: (b['PROPOSE_DT'], b['BILL_NO']), reverse=True):
        st, label = bill_status(b, S.cutoff)
        leads = ids(b['RST_MONA_CD'])
        rows.append({'id': b['BILL_ID'], 'no': b['BILL_NO'], 'name': b['BILL_NAME'], 'proposed': b['PROPOSE_DT'],
                     'st': ST[st], 'result': label, 'decided': b['PROC_DT'] if label else None,
                     'area': area_of(b.get('COMMITTEE')), 'leads': leads,
                     'co': len(set(ids(b['PUBL_MONA_CD'])) - set(leads)), 'vote': b['BILL_ID'] in voted})

    def card(r):
        c = {**r, 'leads': [[i, names.get(i) or S.former.get(i) or ''] for i in r['leads']]}
        if r['no'] in bill_sums():
            c['sum'] = bill_sums()[r['no']]
        return c

    topics = []
    for key, label, words in TOPICS:
        hit = [r for r in rows if any(w in r['name'] for w in words)]
        passed = sorted([r for r in hit if r['st'] in 'PA'], key=lambda r: (r['decided'] or '', r['st'] == 'P'), reverse=True)[:12]
        topics.append({'key': key, 'label': label, 'words': words, 'total': len(hit),
                       'passed': sum(r['st'] == 'P' for r in hit), 'alt': sum(r['st'] == 'A' for r in hit),
                       'items': [card(r) for r in passed]})
    clash_laws = sorted([v for v in vote_index if v['clash'] and v['kind'] == '법률안'],
                        key=lambda v: -(v['counts'][1] + v['counts'][2]))[:8]
    home = {
        'as_of': S.meta['data_as_of'], 'cutoff': S.cutoff, 'total': len(rows),
        'counts': {k: sum(r['st'] == c for r in rows) for k, c in ST.items()},
        'topics': topics,
        'clash': [{k: v[k] for k in ('id', 'name', 'date', 'result', 'counts')} for v in clash_laws],
        'popular': [card(r) for r in popular(rows)],
        'recent': [card(r) for r in sorted([r for r in rows if r['st'] == 'P'], key=lambda r: r['decided'], reverse=True)[:10]],
    }
    with open(out / 'home.json', 'w', encoding='utf-8') as f:
        json.dump(home, f, ensure_ascii=False, separators=(',', ':'))
    # compact search index: people and areas are listed once and referred to by position
    # bill row: [BILL_ID, name, proposed, status, decided, area#, [lead#...], co-sponsors, has vote]
    people = sorted({i for r in rows for i in r['leads']})
    pidx = {i: k for k, i in enumerate(people)}
    areas_ = sorted({r['area'] for r in rows})
    aidx = {a: k for k, a in enumerate(areas_)}
    with open(out / 'all.json', 'w', encoding='utf-8') as f:
        json.dump({'people': [[i, names.get(i) or S.former.get(i) or ''] for i in people], 'areas': areas_,
                   'bills': [[r['id'], r['name'], r['proposed'], r['st'], r['decided'] or 0, aidx[r['area']],
                              [pidx[i] for i in r['leads']], r['co'], int(r['vote'])] for r in rows]},
                  f, ensure_ascii=False, separators=(',', ':'))


# ---------- laws that change daily life ----------

HAN = re.compile(r'[\u4e00-\u9fff]')
HAN_FIX = {'长': '장', '时': '시', '间': '간', '内': '내'}  # stray Chinese characters the model sometimes slips in


def no_han(text):
    text = ''.join(HAN_FIX.get(ch, ch) for ch in text)
    return HAN.sub('', text)


LAW_SUFFIX = re.compile(r'(\((대안|[^()]*(의원|위원장|정부)[^()]*)\))+$')


def life_data(vote_index):
    """public/life-data.json: laws the plenary passed that touch daily life, with the plain cards
    pipeline/lifelaw.py wrote (data/source/life-laws.jsonl) and the plenary vote counts."""
    f = SRC / 'life-laws.jsonl'
    cards = {r['no']: r for r in read_jsonl('life-laws.jsonl')} if f.exists() else {}
    laws = [v for v in vote_index if v['kind'] == '법률안' and v['result'] in ('원안가결', '수정가결')]
    items = []
    for v in sorted(laws, key=lambda v: (v['date'], v['no']), reverse=True):
        c = cards.get(v['no'])
        if not c or c.get('life', 0) < 1 or not c.get('title'):
            continue
        items.append({'no': v['no'], 'id': v['id'], 'law': LAW_SUFFIX.sub('', v['name']).strip(), 'date': v['date'],
                      'topic': c['topic'], 'life': c['life'], 'title': no_han(c['title']), 'who': no_han(c.get('who', '')),
                      'ch': [{'b': no_han(x['b']), 'a': no_han(x['a'])} for x in c.get('ch', [])], 'when': no_han(c.get('when', '')), 'y': v['counts'][0], 'n': v['counts'][1]})
    items.sort(key=lambda x: (x['date'], x['life']), reverse=True)  # within a day, laws touching more people first
    read = sum(1 for v in laws if v['no'] in cards)
    with open(APP / 'public' / 'life-data.json', 'w', encoding='utf-8') as fo:
        json.dump({'passed': len(laws), 'read': read, 'last': max((v['date'] for v in laws), default=None),
                   'items': items}, fo, ensure_ascii=False, separators=(',', ':'))


# ---------- household economy (내 살림 지표) ----------

def _prev(t, cycle, years=1):
    """the same period `years` earlier: 202610 -> 202510, 2026Q3 -> 2025Q3, 2026 -> 2025"""
    if cycle == 'A':
        return str(int(t) - years)
    return f'{int(t[:4]) - years}{t[4:]}'


def _yoy(d, cycle, years=1):
    out = {}
    for t, v in d.items():
        p = d.get(_prev(t, cycle, years))
        if p:
            out[t] = round((v / p - 1) * 100, 1)
    return out


def _series(raw, *codes):
    """time -> value for rows whose item codes match `codes` (None matches anything)"""
    out = {}
    for r in raw.get('rows', []):
        c = r[1:-1]
        if all(want is None or (i < len(c) and c[i] == want) for i, want in enumerate(codes)):
            out[r[0]] = r[-1]
    return out


def _pts(d, since=None):
    return [[t, v] for t, v in sorted(d.items()) if since is None or t >= since]


def _year_avg(d):
    by = collections.defaultdict(list)
    for t, v in d.items():
        by[t[:4]].append(v)
    return {y: sum(v) / len(v) for y, v in by.items() if len(v) in (4, 12)}


ECON_LINKS = {  # section -> (poll keywords, life-law topics)
    'income': (['경제', '살림', '소득', '생활형편', '경기'], ['세금·돈']),
    'dist': (['양극화', '분배', '복지', '기본소득', '지원금'], ['복지·연금']),
    'wage': (['최저임금', '임금', '노동'], ['일자리·노동']),
    'jobs': (['일자리', '고용', '취업', '실업'], ['일자리·노동']),
    'prices': (['물가', '생활비', '장바구니'], ['소비자·생활']),
    'housing': (['부동산', '집값', '전세', '주택', '금리', '대출'], ['주거·부동산']),
}


def econ_data():
    """public/econ-data.json from data/source/econ (pipeline/econ.py): national figures next to
    household ones, with year-on-year changes, plus related polls and daily-life laws."""
    f = SRC / 'econ' / 'ecos.json'
    path = APP / 'public' / 'econ-data.json'
    if not f.exists():
        with open(path, 'w', encoding='utf-8') as fo:
            json.dump({'ready': False}, fo)
        return
    E = json.load(open(f, encoding='utf-8'))
    g = lambda k: E.get(k, {})
    names = lambda k: g(k).get('names', {})
    out = {'ready': True}

    # 1. the economy vs the household (quarterly, % on a year earlier)
    gdp = _series(g('gdp_q'), '10211')
    hh_real = _yoy(_series(g('hh'), '2', 'I36T', 'I36A'), 'Q')
    hh_real_inc = _yoy(_series(g('hh'), '2', 'I36D', 'I36A'), 'Q')
    na_rdi = _yoy(_series(g('gdp_q'), '7014'), 'Q')
    cpi = _series(g('cpi'), '0')
    cpi_q = {}
    for t, v in cpi.items():
        cpi_q.setdefault(f'{t[:4]}Q{(int(t[4:]) - 1) // 3 + 1}', []).append(v)
    cpi_q = _yoy({t: sum(v) / len(v) for t, v in cpi_q.items() if len(v) == 3}, 'Q')
    since = '2019Q1'
    out['vs'] = {'gdp': _pts(gdp, since), 'hh_rdi': _pts(hh_real, since), 'hh_inc': _pts(hh_real_inc, since),
                 'na_rdi': _pts(na_rdi, since), 'cpi': _pts(cpi_q, since)}

    # 2. household income and spending, latest quarter, by source and by household type
    def hh_row(kind, acct, grp='I36A'):
        return _series(g('hh'), kind, acct, grp)
    accts = [('I36D', '소득'), ('I36DA1', '근로소득'), ('I36DA2', '사업소득'), ('I36DA3', '재산소득'), ('I36DA4', '이전소득'),
             ('I36T', '처분가능소득'), ('I36F', '소비지출'), ('I36S', '비소비지출')]
    last_q = max(hh_row('1', 'I36D'), default=None)
    if last_q:
        p = _prev(last_q, 'Q')
        rows = []
        for code, label in accts:
            nom, real = hh_row('1', code), hh_row('2', code)
            rows.append({'label': label, 'won': nom.get(last_q), 'prev': nom.get(p),
                         'nom': round((nom[last_q] / nom[p] - 1) * 100, 1) if nom.get(last_q) and nom.get(p) else None,
                         'real': round((real[last_q] / real[p] - 1) * 100, 1) if real.get(last_q) and real.get(p) else None})
        spend = []
        for code in ['I36G', 'I36H', 'I36I', 'I36J', 'I36K', 'I36L', 'I36M', 'I36N', 'I36O', 'I36P', 'I36Q', 'I36R']:
            d = hh_row('1', code)
            if d.get(last_q) and d.get(p):
                spend.append({'label': names('hh').get(code, code).split('.', 1)[-1], 'won': d[last_q],
                              'chg': round((d[last_q] / d[p] - 1) * 100, 1)})
        groups = {grp: _pts(_yoy(hh_row('2', 'I36T', grp), 'Q'), since) for grp in ('I36A', 'I36B', 'I36C')}
        out['hh'] = {'q': last_q, 'rows': rows, 'spend': spend, 'groups': groups,
                     'ratio': {k: hh_row('1', c).get(last_q) for k, c in (('surplus', 'I36V'), ('apc', 'I36W'))}}

    # 3. distribution (yearly) and the labour share
    dist = {}
    for key, code in (('gini', '10'), ('p5', '20'), ('poverty', '90')):
        dist[key] = {'market': _pts(_series(g('dist'), 'I38A', code)), 'disp': _pts(_series(g('dist'), 'I38B', code))}
    quint = {q: _series(g('dist'), 'I38B', f'40{q}') for q in range(1, 6)}
    ly = max(quint[1], default=None)
    if ly:
        dist['quint'] = {'year': ly, 'rows': [{'q': q, 'v': quint[q].get(ly), 'prev': quint[q].get(str(int(ly) - 1))} for q in range(1, 6)]}
    dist['labour_share'] = _pts(_series(g('gdp_a'), '7010200'), '2000')
    dist['comp_vs_surplus'] = {'comp': _pts(_series(g('gdp_q'), '60212'), '2015Q1'), 'surplus': _pts(_series(g('gdp_q'), '60213'), '2015Q1')}
    out['dist'] = dist

    # 4. minimum wage, wages and prices (yearly)
    mw = {str(y): w for y, w in json.load(open(SRC / 'econ' / 'min-wage.json', encoding='utf-8'))['rows']}
    cpi_y, wage_y = _year_avg(cpi), _year_avg(_series(g('wage'), 'A10001'))
    nom_gdp = _series(g('gdp_a'), '50101')
    years = sorted(y for y in mw if str(int(y) - 1) in mw)
    out['wage'] = {'rows': [{'y': y, 'mw': mw[y], 'mw_chg': round((mw[y] / mw[str(int(y) - 1)] - 1) * 100, 1),
                             'cpi': round((cpi_y[y] / cpi_y[str(int(y) - 1)] - 1) * 100, 1) if y in cpi_y and str(int(y) - 1) in cpi_y else None,
                             'wage': round((wage_y[y] / wage_y[str(int(y) - 1)] - 1) * 100, 1) if y in wage_y and str(int(y) - 1) in wage_y else None,
                             'gdp': nom_gdp.get(y)} for y in years]}

    # 5. jobs (monthly)
    jobs = lambda code, adj='I28A': _series(g('jobs'), code, adj)
    lm = max(jobs('I61BA'), default=None)
    if lm:
        pm = _prev(lm, 'M')
        change = lambda code: (round(jobs(code)[lm] - jobs(code)[pm]) if jobs(code).get(lm) is not None and jobs(code).get(pm) is not None else None)
        status = [('I61BACBA', '상용 근로자'), ('I61BACBC', '임시 근로자'), ('I61BACBB', '일용 근로자'),
                  ('I61BACAAA', '고용원 있는 자영업자'), ('I61BACAAB', '고용원 없는 자영업자'), ('I61BACAB', '무급 가족 종사자')]
        inds = [('I61BAABB', '제조업'), ('I61BAABE', '건설업'), ('I61BAAEA', '도소매업'), ('I61BAAEC', '숙박·음식점업'), ('I61BAAEK', '보건·복지')]
        out['jobs'] = {'m': lm, 'rate': _pts(jobs('I61E', 'I28B'), '201501'), 'unemp': _pts(jobs('I61BC', 'I28B'), '201501'),
                       'employed': jobs('I61BA').get(lm), 'employed_chg': change('I61BA'),
                       'status': [{'label': l, 'v': jobs(c).get(lm), 'chg': change(c)} for c, l in status],
                       'inds': [{'label': l, 'v': jobs(c).get(lm), 'chg': change(c)} for c, l in inds]}

    # 6. prices (monthly): headline, categories, a household basket
    cm = max(cpi, default=None)
    if cm:
        basket = []
        for code, name in names('cpi').items():
            d = _series(g('cpi'), code)
            if d.get(cm) and d.get(_prev(cm, 'M')):
                basket.append({'code': code, 'label': name, 'cat': len(code) == 1 and code != '0',
                               'y1': round((d[cm] / d[_prev(cm, 'M')] - 1) * 100, 1),
                               'y5': round((d[cm] / d[_prev(cm, 'M', 5)] - 1) * 100, 1) if d.get(_prev(cm, 'M', 5)) else None})
        out['prices'] = {'m': cm, 'cpi': _pts(_yoy(cpi, 'M'), '201601'), 'items': sorted(basket, key=lambda x: -x['y1'])}

    # 7. housing, rates, debt
    out['housing'] = {
        'base': _pts(_series(g('base'), '0101000'), '201501'),
        'mortgage': _pts(_series(g('loanrate'), 'BECBLA0302'), '201501'),
        'credit_rate': _pts(_series(g('loanrate'), 'BECBLA03051'), '201501'),
        'house': {k: _pts(_yoy(_series(g('house'), c), 'M'), '201501') for k, c in (('all', 'P63A'), ('seoul_apt', 'P63ACA'))},
        'jeonse': {k: _pts(_yoy(_series(g('jeonse'), c), 'M'), '201501') for k, c in (('all', 'P64A'), ('seoul_apt', 'P64ACA'))},
        'credit': _pts(_series(g('credit'), '1000000'), '2015Q1'),
        'credit_yoy': _pts(_yoy(_series(g('credit'), '1000000'), 'Q'), '2016Q1'),
        'delinq': _pts(_series(g('delinq'), 'MO3AB', 'AB'), '201501'),
    }

    # 8. how people feel (consumer sentiment)
    by = g('csi_by')
    sm = max((r[0] for r in by.get('rows', [])), default=None)
    if sm:
        groups = [c for c in names('csi_by') if c[:1] in '9ABCDEF' and c[1:].isdigit()]
        out['mood'] = {'m': sm, 'csi': _pts(_series(g('csi'), 'FME', '99988'), '201501'),
                       'by': {idx: [{'code': c, 'label': names('csi_by')[c], 'v': _series(by, idx, c).get(sm)} for c in groups]
                              for idx in ('FMAA', 'FMBA', 'FMFA', 'FMFB')}}

    # 9. trade
    exp = _series(g('trade'), 'T002')
    out['trade'] = {'exp': _pts({t: round(v / 1e5, 1) for t, v in exp.items()}, '201901'), 'exp_yoy': _pts(_yoy(exp, 'M'), '201901')}

    # related polls and daily-life laws, per section
    polls = json.load(open(APP / 'public' / 'poll-data.json', encoding='utf-8')).get('topics', []) if (APP / 'public' / 'poll-data.json').exists() else []
    life = json.load(open(APP / 'public' / 'life-data.json', encoding='utf-8')).get('items', []) if (APP / 'public' / 'life-data.json').exists() else []
    links = {}
    for sec, (words, topics) in ECON_LINKS.items():
        ps = [t for t in polls if any(w in t['title'] or w in t['question'] for w in words)][:3]
        ls = [x for x in life if x['topic'] in topics and x['life'] == 2][:3]
        links[sec] = {'polls': [{k: t[k] for k in ('date', 'title', 'results', 'url')} for t in ps],
                      'laws': [{k: x[k] for k in ('no', 'date', 'title')} for x in ls]}
    out['links'] = links

    # Statistics Korea tables (pipeline/kosis.py): income deciles, real quintiles, youth jobs,
    # non-regular work, multi-home owners, assets and debt by income quintile
    kf = SRC / 'econ' / 'kosis.json'
    K = json.load(open(kf, encoding='utf-8')) if kf.exists() else {}

    def kp(t, cycle):
        t = str(t)
        if cycle == 'Q' and 'Q' not in t and len(t) == 6:
            n = int(t[4:])
            return f'{t[:4]}Q{n if n <= 4 else (n - 1) // 3 + 1}'
        return t

    def kser(name, itm=None, c1=None, c2=None):
        tab = K.get(name) or {}
        d = {}
        for r in tab.get('rows', []):
            if (itm is None or r['ITM_ID'] == itm) and (c1 is None or r['C1'] == c1) and (c2 is None or r['C2'] == c2):
                try:
                    d[kp(r['PRD_DE'], tab['cycle'])] = float(r['DT'])
                except (TypeError, ValueError):
                    pass
        return d

    chg = lambda d, t, cycle: (round((d[t] / d[_prev(t, cycle)] - 1) * 100, 1) if d.get(t) and d.get(_prev(t, cycle)) else None)
    if K.get('dec'):
        ditm = next((r['ITM_ID'] for r in K['dec']['rows'] if '전체' in (r.get('ITM_NM') or '')), None)
        inc = {f'D{i:02d}': kser('dec', ditm, f'D{i:02d}', 'A') for i in range(1, 11)}
        disp = {k: kser('dec', ditm, k, 'Y1') for k in inc}
        lq = max(disp['D01'], default=None)
        if lq:
            unit = next((r.get('UNIT_NM') or '' for r in K['dec']['rows'] if r['C2'] == 'Y1'), '')
            out['dist']['dec'] = {'q': lq, 'won': 1000 if '천' in unit else 1, 'rows': [{'d': i + 1, 'inc': inc[k].get(lq), 'disp': disp[k].get(lq),
                                                     'inc_chg': chg(inc[k], lq, 'Q'), 'disp_chg': chg(disp[k], lq, 'Q'),
                                                     'surplus': kser('dec', ditm, k, 'Y3').get(lq)}
                                                    for i, k in enumerate(inc)]}
    if K.get('quint_real'):
        itm = next((r['ITM_ID'] for r in K['quint_real']['rows'] if '전체' in (r.get('ITM_NM') or '')), None)
        qs = sorted({r['C1'] for r in K['quint_real']['rows'] if r['C1'] and r['C1'][-1] in '12345'})
        disp = {q: kser('quint_real', itm, q, 'Y1') for q in qs}
        lq = max((t for d in disp.values() for t in d), default=None)
        if lq:
            out['dist']['quint_real'] = {'q': lq, 'rows': [{'q': i + 1, 'disp': disp[q].get(lq), 'chg': chg(disp[q], lq, 'Q')} for i, q in enumerate(qs)]}
    if K.get('wealth'):
        ly = max((r['PRD_DE'] for r in K['wealth']['rows']), default=None)
        get = lambda itm, q: kser('wealth', itm, 'A0100', q).get(ly)
        wunit = next((r.get('UNIT_NM') or '' for r in K['wealth']['rows'] if r['ITM_ID'] == 'T01'), '')
        out['dist']['wealth'] = {'year': ly, 'unit': wunit, 'rows': [{'q': i, 'assets': get('T01', f'B190{i}'), 'debt': get('T03', f'B190{i}'),
                                                      'income': get('T05', f'B190{i}'), 'service': get('T06', f'B190{i}'),
                                                      'ratio': get('T07', f'B190{i}')} for i in range(1, 6)]}
    if K.get('homes'):
        tot, one = kser('homes', 'T001', '000'), kser('homes', 'T001', '010')
        out['dist']['multi_home'] = [[t, round((tot[t] - one[t]) / tot[t] * 100, 1)] for t in sorted(tot) if one.get(t)]
    if K.get('youth') and out.get('jobs'):
        out['jobs']['youth'] = _pts(kser('youth', 'T21', 'A.20', 'B.00'))
        out['jobs']['youth_unemp'] = _pts(kser('youth', 'T22', 'A.20', 'B.00'))
    if K.get('nonreg') and out.get('jobs'):
        out['jobs']['nonreg'] = _pts(kser('nonreg', 'T001', '00'))
    out['cards'] = econ_cards(E, out, kser)
    out['checked'] = dt.date.today().isoformat()
    with open(path, 'w', encoding='utf-8') as fo:
        json.dump(out, fo, ensure_ascii=False, separators=(',', ':'))



# release habits, for "다음 발표" (typical timing; the agencies publish exact calendars)
ECON_NEXT = {  # key: (months after the period ends when it comes out, part of month)
    'money': (2, '하순'), 'gap': (2, '하순'), 'debt': (2, '하순'), 'prices': (1, '초'), 'jobs': (1, '중순'),
    'house': (0, '말'), 'loan': (1, '말'), 'mood': (0, '하순'),
}


def _prev_month(t):
    """'202601' -> '202512'"""
    y, m = int(t[:4]), int(t[4:])
    return f'{y - 1}12' if m == 1 else f'{y}{m - 1:02d}'


def _next_release(period, key):
    """'202611' -> the month the next period is usually published, e.g. '1월 초'"""
    lag, part = ECON_NEXT[key]
    if 'Q' in period:
        y, q = int(period[:4]), int(period[5])
        y, q = (y + 1, 1) if q == 4 else (y, q + 1)
        m = q * 3 + lag
    else:
        y, m = int(period[:4]), int(period[4:]) + 1 + lag
    while m > 12:
        y, m = y + 1, m - 12
    return f'{m}월 {part}'


def _streak(vals, sign=True):
    """how many latest values in a row share the last value's sign (sign=True) or direction of change"""
    if sign:
        last = vals[-1]
        s = (last > 0) - (last < 0)
        n = 0
        for v in reversed(vals):
            if ((v > 0) - (v < 0)) != s or s == 0:
                break
            n += 1
        return s, n
    diffs = [b - a for a, b in zip(vals, vals[1:])]
    return _streak(diffs) if diffs else (0, 0)


def econ_cards(E, out, kser):
    """the eight plain cards at the top of /economy: a question, which way it went against the
    same time a year earlier (and the month before, where seasons do not distort it), a short
    run of recent values, how often it comes out and when the next one is due. No judgement."""
    g = lambda k: E.get(k, {})
    unit_q = {'Q': '분기', 'M': '달'}
    state_path = APP / 'data' / 'econ-state.json'
    state = json.load(open(state_path, encoding='utf-8')) if state_path.exists() else {}
    today = dt.date.today().isoformat()
    cards = []

    SHORT = {'money': '쓸 수 있는 돈', 'prices': '물가', 'jobs': '일하는 사람', 'house': '집값', 'loan': '대출 이자',
             'debt': '가계 빚', 'gap': '소득별 변화', 'mood': '체감 경기'}

    def add(key, icon, q, period, cycle, value, change, change_unit, words, spark, extra=None, streak=None, mom=None, note='', num=None):
        st = state.get(key)
        if not st:
            st = {'period': period, 'seen': None}
        elif st['period'] != period:
            st = {'period': period, 'seen': today}
        state[key] = st
        d = 0 if change is None or abs(change) < (0.05 if change_unit != '명' else 5) else (1 if change > 0 else -1)
        cards.append({'key': key, 'label': SHORT[key], 'num': num, 'icon': icon, 'q': q, 'period': period, 'cycle': cycle, 'value': value,
                      'change': change, 'unit': change_unit, 'dir': d, 'words': words[d + 1] if change is not None else '',
                      'spark': spark[-12:], 'extra': extra, 'mom': mom, 'note': note,
                      'streak': streak, 'next': _next_release(period, key), 'new': st['seen']})

    def run_text(vals, up, down, per):
        s, n = _streak(vals)
        if n >= 2 and s:
            return f'{n}{per} 연속 {up if s > 0 else down}'
        return None

    # 1. money left to spend (real, per household)
    rdi = out['vs']['hh_rdi']
    if rdi:
        t, v = rdi[-1]
        won = _series(g('hh'), '1', 'I36T', 'I36A').get(t)
        add('money', '💰', '쓸 수 있는 돈, 늘었나?', t, 'Q', f'가구당 한 달 {won / 10000:,.0f}만 원' if won else '', v, '%',
            ('줄었어요', '비슷해요', '늘었어요'), rdi, streak=run_text([x[1] for x in rdi], '늘었어요', '줄었어요', '분기'),
            note='세금·보험료·이자를 빼고 실제로 쓸 수 있는 돈. 물가 오른 만큼 빼고 계산')
    # 2. prices
    cpi = _series(g('cpi'), '0')
    yoy = out['prices']['cpi'] if out.get('prices') else []
    if yoy:
        t, v = yoy[-1]
        pm = _prev_month(t)
        mom = round((cpi[t] / cpi[pm] - 1) * 100, 1) if cpi.get(t) and cpi.get(pm) else None
        vals = [x[1] for x in yoy]
        trend = None
        if len(vals) >= 4:
            s, n = _streak(vals, sign=False)
            trend = f'오르는 폭이 {n}달째 {"커지는" if s > 0 else "줄어드는"} 중' if s and n >= 2 else None
        add('prices', '🛒', '물가, 얼마나 올랐나?', t, 'M', '', v, '%', ('내렸어요', '비슷해요', '올랐어요'), yoy, mom=mom, streak=trend,
            note='소비자물가 전체')
    # 3. people in work
    J = out.get('jobs')
    if J and J.get('employed_chg') is not None:
        rate = J['rate']
        mom = round(rate[-1][1] - rate[-2][1], 1) if len(rate) > 1 else None
        emp = _series(g('jobs'), 'I61BA', 'I28A')
        spark = [[t, round(emp[t] - emp[_prev(t, 'M')])] for t in sorted(emp) if emp.get(_prev(t, 'M'))]
        add('jobs', '💼', '일하는 사람, 늘었나?', J['m'], 'M', f'일하는 사람 비율 {rate[-1][1]}%', J['employed_chg'] * 1000, '명',
            ('줄었어요', '비슷해요', '늘었어요'), spark, mom=mom, streak=run_text([x[1] for x in spark], '늘었어요', '줄었어요', '달'),
            note='15세 이상 취업자 수. 비율의 지난달 비교는 계절 영향을 뺀 값')
    # 4. house and jeonse prices
    H = out['housing']
    if H['house']['all']:
        t, v = H['house']['all'][-1]
        js = dict(map(tuple, H['jeonse']['all'])).get(t)
        idx = _series(g('house'), 'P63A')
        pm = _prev_month(t)
        mom = round((idx[t] / idx[pm] - 1) * 100, 2) if idx.get(t) and idx.get(pm) else None
        add('house', '🏠', '집값·전셋값은?', t, 'M', f'전셋값 1년 전보다 {js:+.1f}%' if js is not None else '', v, '%',
            ('내렸어요', '비슷해요', '올랐어요'), H['house']['all'], mom=mom,
            streak=run_text([x[1] for x in H['house']['all']], '올랐어요', '내렸어요', '달'), note='전국 집값(KB국민은행 지수)')
    # 5. loan interest
    if H['mortgage']:
        t, v = H['mortgage'][-1]
        y1 = dict(map(tuple, H['mortgage'])).get(_prev(t, 'M'))
        mom = round(v - H['mortgage'][-2][1], 2) if len(H['mortgage']) > 1 else None
        s, n = _streak([x[1] for x in H['mortgage']], sign=False)
        add('loan', '🏦', '대출 이자는?', t, 'M', f'주택담보대출 금리 연 {v}%', round(v - y1, 2) if y1 is not None else None, '%p',
            ('내렸어요', '비슷해요', '올랐어요'), H['mortgage'], mom=mom,
            streak=f'{n}달째 {"오르는" if s > 0 else "내리는"} 중' if s and n >= 2 else None, note='은행이 그달 새로 내준 주택담보대출 평균 금리')
    # 6. household debt
    if H['credit']:
        t, v = H['credit'][-1]
        cy = dict(map(tuple, H['credit_yoy'])).get(t)
        add('debt', '💳', '가계 빚은?', t, 'Q', f'모두 {v / 1000:,.0f}조 원', cy, '%', ('줄었어요', '비슷해요', '늘었어요'),
            H['credit_yoy'], streak=run_text([x[1] for x in H['credit_yoy']], '늘었어요', '줄었어요', '분기'),
            note='은행 대출과 카드 할부 등을 합친 가계 빚')
    # 7. low vs high income
    dec = out['dist'].get('dec')
    if dec:
        lo, hi = dec['rows'][0], dec['rows'][-1]
        add('gap', '📊', '소득 따라 다르게 변했나?', dec['q'], 'Q', f'하위 10% {lo["disp_chg"]:+.1f}% · 상위 10% {hi["disp_chg"]:+.1f}%',
            None, '%', ('', '', ''), [], extra=[{'label': f'{r["d"]}', 'v': r['disp_chg']} for r in dec['rows']],
            note='소득 순으로 10줄 세웠을 때 각 줄의 쓸 수 있는 돈 변화(금액 그대로)')
    # 8. how people feel
    M = out.get('mood')
    if M and M['csi']:
        t, v = M['csi'][-1]
        mom = round(v - M['csi'][-2][1], 1) if len(M['csi']) > 1 else None
        add('mood', '🙂', '사람들은 경기를 어떻게 느끼나?', t, 'M',
            '"좋아질 것" 응답이 더 많아요' if v > 100 else '"나빠질 것" 응답이 더 많아요' if v < 100 else '반반이에요', None, '', ('', '', ''),
            M['csi'], mom=mom, num=v, note=f'소비자심리지수 {v} (100보다 크면 좋아진다는 응답이 더 많음)')

    with open(state_path, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    return cards


def budget_data():
    """public/budget-data.json from data/source/budget/manual.json (official figures copied with
    their sources while the Open Fiscal Data API is unreachable from the runner)."""
    f = SRC / 'budget' / 'manual.json'
    if not f.exists():
        return
    d = json.load(open(f, encoding='utf-8'))
    t = d['total']
    d['per_day'] = round(t['final'] * 1e4 / 365)  # 억 원 a day
    d['growth'] = round((t['final'] / t['prev'] - 1) * 100, 1)
    for a in d['areas']:
        a['share'] = round(a['amount'] / t['proposal'] * 100, 1)
        a['per_day'] = round(a['amount'] * 1e4 / 365)
    with open(APP / 'public' / 'budget-data.json', 'w', encoding='utf-8') as fo:
        json.dump(d, fo, ensure_ascii=False, separators=(',', ':'))


# ---------- weekly reports (주간 리포트) ----------

def report_pages():
    """public/report/<monday>.html, public/report/index.html and index.json from
    data/source/reports (pipeline/report.py): one plain article per week, rendered on disk
    so readers and crawlers get the full text without scripts."""
    import html as H
    src = SRC / 'reports'
    files = sorted(src.glob('*.json'), reverse=True) if src.exists() else []
    out = APP / 'public' / 'report'
    os.makedirs(out, exist_ok=True)
    tpl = (APP / 'public' / 'guide' / 'vote.html').read_text(encoding='utf-8')
    head, foot = tpl[:tpl.index('<main')], tpl[tpl.index('</main>') + len('</main>'):]
    head = head.replace('<a href="/about" aria-current="page">소개</a>', '<a href="/about">소개</a>')
    esc = lambda v: H.escape(str(v or ''), quote=True)
    kd = lambda iso: f'{int(iso[5:7])}월 {int(iso[8:10])}일'
    reports = [json.load(open(f, encoding='utf-8')) for f in files]
    subnav = ('<nav class="subnav" aria-label="하위 메뉴"><a href="/about">서비스 소개</a><a href="/method">평가 방법</a>'
              '<a href="/notes">데이터 처리 기준</a><a href="/guide/">국회 이해하기</a><a href="/report/"{cur}>주간 리포트</a></nav>')

    def page(title, desc, canonical, body):
        h = head
        h = re.sub(r'<title>.*?</title>', f'<title>{esc(title)} — 일하는 국회</title>', h)
        h = re.sub(r'<meta name="description" content="[^"]*">', f'<meta name="description" content="{esc(desc)}">', h)
        h = re.sub(r'<meta property="og:title" content="[^"]*">', f'<meta property="og:title" content="{esc(title)}">', h)
        h = re.sub(r'<meta property="og:description" content="[^"]*">', f'<meta property="og:description" content="{esc(desc)}">', h)
        h = re.sub(r'<link rel="canonical" href="[^"]*">', f'<link rel="canonical" href="https://assembly-korea.com{canonical}">', h)
        return h + body + foot

    def bars(f):
        rows = (f['plenary'].get('budget_votes') or [])[:2] + [v for v in f['plenary']['most_contested'] if v['split']][:4]
        if not rows:
            return ''
        def row(v):
            t = max(1, v['yes'] + v['no'] + v['abstain'])
            seg = ''.join(f'<i class="{c}" style="flex:{n}"></i>' for c, n in (('y', v['yes']), ('n', v['no']), ('a', v['abstain'])) if n)
            return (f'<li><a href="/vote?id={esc(v["id"])}">{esc(v["name"])}</a><span class="rp-bar" role="img" aria-label="찬성 {v["yes"]}, 반대 {v["no"]}, 기권 {v["abstain"]}">{seg}</span>'
                    f'<small>찬성 {v["yes"]} · 반대 {v["no"]} · 기권 {v["abstain"]}</small></li>')
        return (f'<figure class="rp-votes"><figcaption>주요 표결 결과</figcaption><ul>{"".join(row(v) for v in rows)}</ul>'
                '<p class="rp-key"><span><i class="y"></i>찬성</span><span><i class="n"></i>반대</span><span><i class="a"></i>기권</span></p></figure>')

    index = []
    for i, r in enumerate(reports):
        f = r['facts']
        slug = r['start']
        span = f'{kd(r["start"])} ~ {kd(r["end"])}'
        nums = [('본회의 표결', f'{f["plenary"]["votes"]}건'), ('두 큰 정당 선택이 갈린 표결', f'{f["plenary"]["split_votes"]}건'),
                ('통과한 생활 법', f'{len(f["life_laws"])}건'), ('새로 낸 법안', f'{f["new_bills"]["count"]}건')]
        sections = ''
        for k, sec in enumerate(r['sections']):
            sections += f'<h2>{esc(sec["h"])}</h2>' + ''.join(f'<p>{esc(p)}</p>' for p in sec['paras'])
            if k == 0:
                sections += bars(f)
        by = ('일하는 국회 편집' if r.get('model') == 'editor'
              else '공식 기록에서 뽑은 숫자로 AI가 정리했고, 글 속 숫자가 기록과 같은지 자동으로 확인했습니다')
        newer = reports[i - 1] if i > 0 else None
        older = reports[i + 1] if i + 1 < len(reports) else None
        nav = (f'<nav class="rp-nav">{f"<a href=/report/{older["start"]}>← 지난주</a>" if older else "<span></span>"}'
               f'<a href="/report/">전체 목록</a>{f"<a href=/report/{newer["start"]}>다음 주 →</a>" if newer else "<span></span>"}</nav>')
        body = f"""<main class="doc">
{subnav.format(cur=' aria-current="page"')}
<article class="card prose report">
  <p class="rp-kicker">주간 리포트 · {span}</p>
  <h1>{esc(r['title'])}</h1>
  <p class="muted guide-meta">{esc(by)} · 운영 박상민(데이터 과학자) · <a href="/about#maker">만든 사람</a></p>
  <div class="rp-sum"><b>이번 주 한눈에</b><ul>{''.join(f'<li>{esc(x)}</li>' for x in r['summary'])}</ul></div>
  <dl class="rp-nums">{''.join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a, b in nums)}</dl>
  {sections}
  <p class="rp-more">더 보기: <a href="/votes">본회의 표결</a> · <a href="/changes">바뀌는 법</a> · <a href="/polls">여론</a> · <a href="/budget">내 세금 어디 가나</a></p>
  {nav}
</article>
</main>"""
        desc = ' '.join(r['summary'])[:150]
        (out / f'{slug}.html').write_text(page(f'주간 리포트 {span}: {r["title"]}', desc, f'/report/{slug}', body), encoding='utf-8')
        index.append({'slug': slug, 'date': r['end'], 'span': span, 'title': r['title'], 'summary': r['summary']})

    cards = ''.join(f'<a class="card guide-item rp-item" href="/report/{x["slug"]}"><small>{x["span"]}</small><b>{esc(x["title"])}</b><span>{esc(x["summary"][0])}</span></a>' for x in index)
    body = f"""<main class="doc">
{subnav.format(cur=' aria-current="page"')}
<article class="card prose">
  <h1>주간 리포트</h1>
  <p class="lead">한 주 동안 국회에서 있었던 일을 공식 기록으로 정리합니다. 본회의 표결, 생활이 바뀌는 법, 새로 나온 법안, 여론과 경제 숫자를 매주 월요일 쉬운 말로 묶어 드립니다. 어느 정당이나 정치인도 평가하지 않고 기록만 전합니다.</p>
</article>
<div class="guide-list section">{cards or '<p class="card">첫 리포트를 준비하고 있습니다.</p>'}</div>
</main>"""
    (out / 'index.html').write_text(page('주간 리포트', '한 주 동안 국회에서 있었던 일을 공식 기록으로 쉽게 정리한 주간 리포트입니다.', '/report/', body), encoding='utf-8')
    with open(out / 'index.json', 'w', encoding='utf-8') as fo:
        json.dump({'reports': index}, fo, ensure_ascii=False, separators=(',', ':'))

# ---------- national audit (국정감사) ----------

# committees renamed mid-term: compare under one name
COMMITTEE_ALIAS = {'기획재정위원회': '재정경제기획위원회', '환경노동위원회': '기후에너지환경노동위원회', '여성가족위원회': '성평등가족위원회'}



# ---------- opinion polls ----------

# upcoming national elections (YYYY-MM-DD). Party support is not shown from six days before one
# (election law art. 108). Keep this list current; dates past are ignored.
ELECTIONS = ['2028-04-12']


def poll_data(S):
    """public/poll-data.json from data/source/polls/gallup/*.json (pipeline/polls.py): presidential job
    approval and party support by week, and every policy question with its overall results."""
    d = APP / 'data' / 'source' / 'polls' / 'gallup'
    reports = [json.load(open(f, encoding='utf-8')) for f in sorted(d.glob('*.json'))] if d.exists() else []
    reports = [r for r in reports if r.get('period_end')]
    if not reports:  # still write the file, so the page and the publish step always find it
        with open(APP / 'public' / 'poll-data.json', 'w', encoding='utf-8') as f:
            json.dump({'latest': None, 'weeks': 0, 'blackout': False, 'president': [], 'party_names': [], 'parties': [], 'topics': []}, f)
        return
    reports.sort(key=lambda r: r['period_end'])
    today = dt.date.today()
    blackout = any(0 <= (dt.date.fromisoformat(e) - today).days <= 6 for e in ELECTIONS)
    pres = [[r['period_end'], r['president']['approve'], r['president']['disapprove'], r['president']['name']]
            for r in reports if r.get('president') and r['president'].get('approve') is not None]
    totals = collections.Counter()
    for r in reports[-26:]:
        for p in r.get('parties', []):
            totals[p['party']] += p['pct']
    names = [n for n, _ in totals.most_common() if n != '무당층'][:5] + (['무당층'] if '무당층' in totals else [])
    parties = [] if blackout else [[r['period_end'], {p['party']: p['pct'] for p in r.get('parties', []) if p['party'] in names}]
                                   for r in reports if r.get('parties')]
    topics = []
    for r in reports:
        for t in r.get('topics', []):
            if t.get('results'):
                topics.append({'date': r['period_end'], 'no': r.get('no'), 'url': r['url'], **{k: t[k] for k in ('title', 'question', 'category', 'results', 'summary')}})
    topics.sort(key=lambda t: t['date'], reverse=True)
    last = reports[-1]
    meta = {k: last.get(k) for k in ('source', 'sponsor', 'method', 'sample', 'margin', 'response_rate', 'period_start', 'period_end', 'no', 'url')}
    with open(APP / 'public' / 'poll-data.json', 'w', encoding='utf-8') as f:
        json.dump({'latest': meta, 'weeks': len(reports), 'blackout': blackout, 'president': pres, 'party_names': names,
                   'parties': parties, 'topics': topics}, f, ensure_ascii=False, separators=(',', ':'))

# ---------- pledges ----------

PLEDGE_ORDER = ['done', 'progress', 'delayed', 'notfound']


def pledge_data(S, scores):
    """public/pledge-data.json (every checked member: completion rate and status counts) and a
    'pledges' list in each member's public/bills/<id>.json, from data/source/pledges.json and
    pledge-status.json (pipeline/pledges.py, pledge_check.py). Completion rate = done / all."""
    src, st = APP / 'data' / 'source' / 'pledges.json', APP / 'data' / 'source' / 'pledge-status.json'
    if not (src.exists() and st.exists()):
        return
    pledges, status = json.load(open(src, encoding='utf-8')), json.load(open(st, encoding='utf-8'))
    members = {m['id']: m for m in S.members}
    rows = []
    for mid, v in status.items():
        m = members.get(mid)
        if not m or not v.get('items'):
            continue
        by_ord = {p['ord']: p for p in pledges.get(mid, {}).get('pledges', [])}
        c = {k: sum(i['status'] == k for i in v['items']) for k in PLEDGE_ORDER}
        n = len(v['items'])
        rows.append({'id': mid, 'name': m['name'], 'party': m['party'], 'district': m['district'], 'n': n,
                     'c': [c[k] for k in PLEDGE_ORDER], 'rate': round(c['done'] / n * 100) if n else 0,
                     'grade': (scores.get(mid) or {}).get('grade'), 'checked': v['checked']})
        detail = [{'t': i['title'], 'r': i.get('realm', ''), 's': i['status'], 'why': i['reason'] if i['status'] != 'notfound' else '',
                   'ev': [[e['date'], e['title'], e['link']] for e in i['evidence'][:2]] if i['status'] != 'notfound' else [],
                   'body': by_ord.get(i['ord'], {}).get('body', ''),
                   'src': [[x['date'], x['title'], x['link']] for x in by_ord.get(i['ord'], {}).get('sources', [])[:1]],
                   'ctx': [[x['date'], x['title'], x['answer'], x['link']] for x in i.get('context', [])[:3]]}
                  for i in sorted(v['items'], key=lambda i: (PLEDGE_ORDER.index(i['status']), i['ord']))]
        bf = APP / 'public' / 'bills' / f'{mid}.json'
        if bf.exists():
            d = json.load(open(bf, encoding='utf-8'))
            d['pledges'] = {'checked': v['checked'], 'items': detail}
            with open(bf, 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False, separators=(',', ':'))
    rows.sort(key=lambda r: (-r['rate'], -(r['c'][1] / r['n'] if r['n'] else 0), r['name']))
    total = [sum(r['c'][k] for r in rows) for k in range(4)]
    avg = round(sum(r['rate'] for r in rows) / len(rows)) if rows else 0
    with open(APP / 'public' / 'pledge-data.json', 'w', encoding='utf-8') as f:
        json.dump({'checked': max((r['checked'] for r in rows), default=None), 'avg': avg, 'total': total, 'members': rows},
                  f, ensure_ascii=False, separators=(',', ':'))


def audit_data(S, scores):
    """public/audit.json: audit schedule per year and how much each member spoke.

    Built from data/source/audit_list.json and the per-meeting counts that
    audit.py extracts from the published minutes. A listed meeting is 'done'
    once its minutes are parsed, 'pending' when its date has passed but the
    minutes are not out yet, and 'upcoming' otherwise.
    """
    lst = APP / 'data' / 'source' / 'audit_list.json'
    if not lst.exists():
        return
    listing = json.load(open(lst, encoding='utf-8'))
    today = dt.date.today().isoformat()
    years = {}
    for r in listing:
        y = years.setdefault(r['date'][:4], {'sess': r['sess'], 'meetings': [], 'members': {}, 'committees': {}})
        path = APP / 'data' / 'source' / 'audit' / f"{r['id']}.json"
        m = json.load(open(path, encoding='utf-8')) if path.exists() else None
        y['meetings'].append({'id': r['id'], 'date': r['date'], 'committee': r['committee'], 'pdf': r['pdf'],
                              'status': 'done' if m else 'pending' if r['date'] <= today else 'upcoming',
                              'agencies': m['agencies'] if m else '', 'speakers': len(m['members']) if m else 0,
                              'sum': (APP / 'data' / 'source' / 'audit-summary' / f"{r['id']}.json").exists()})
        if not m:
            continue
        for mid, (turns, chars) in m['members'].items():
            t = y['members'].setdefault(mid, [0, 0, 0])
            t[0] += turns
            t[1] += chars
            t[2] += 1
            c = y['committees'].setdefault(r['committee'], {}).setdefault(mid, [0, 0, 0])
            c[0] += turns
            c[1] += chars
            c[2] += 1
    for y in years.values():
        ds = sorted(x['date'] for x in y['meetings'])
        y['start'], y['end'] = ds[0], ds[-1]
    ids = {mid for y in years.values() for mid in y['members']}
    names = {m['id']: m for m in S.members}
    people = {}
    for mid in ids:
        m = names.get(mid)
        people[mid] = [m['name'], m['party'], scores.get(mid, {}).get('grade')] if m else [S.former.get(mid, mid), None, None]
    with open(APP / 'public' / 'audit.json', 'w', encoding='utf-8') as f:
        json.dump({'as_of': today, 'years': years, 'people': people}, f, ensure_ascii=False, separators=(',', ':'))
    # one file per meeting for its own page: agencies, who spoke, the summary
    out = APP / 'public' / 'audit-data'
    os.makedirs(out, exist_ok=True)
    for y in years.values():
        for mt in y['meetings']:
            src = APP / 'data' / 'source' / 'audit' / f"{mt['id']}.json"
            sm = APP / 'data' / 'source' / 'audit-summary' / f"{mt['id']}.json"
            m = json.load(open(src, encoding='utf-8')) if src.exists() else {'members': {}}
            summary = json.load(open(sm, encoding='utf-8')) if sm.exists() else None
            speakers = sorted(([mid, t, c] for mid, (t, c) in m['members'].items()), key=lambda x: -x[2])
            ppl = {mid: people.get(mid) or [names[mid]['name'], names[mid]['party'], scores.get(mid, {}).get('grade')]
                   if mid in names else [S.former.get(mid, mid), None, None] for mid, *_ in speakers}
            with open(out / f"{mt['id']}.json", 'w', encoding='utf-8') as f:
                json.dump({**mt, 'sess': y['sess'], 'speakers': speakers, 'people': ppl, 
                           'summary': summary and {'overview': summary['overview'], 'members': summary['members']}},
                          f, ensure_ascii=False, separators=(',', ':'))


def highlights():
    """public/highlights.json: the few headline numbers the home page shows for pledges and polls,
    read back from pledge-data.json and poll-data.json so the home page need not load them."""
    out = {}
    pl = APP / 'public' / 'pledge-data.json'
    if pl.exists():
        d = json.load(open(pl, encoding='utf-8'))
        if d.get('members'):
            out['pledges'] = {'checked': d['checked'], 'rate': round(100 * d['total'][0] / max(1, sum(d['total']))),
                              'members': len(d['members']), 'pledges': sum(d['total']),
                              'zero': sum(1 for m in d['members'] if not m['c'][0])}
    po = APP / 'public' / 'poll-data.json'
    if po.exists():
        d = json.load(open(po, encoding='utf-8'))
        if d.get('president'):
            last, prev = d['president'][-1], (d['president'][-2] if len(d['president']) > 1 else None)
            out['polls'] = {'date': last[0], 'approve': last[1], 'disapprove': last[2],
                            'prev': prev[1] if prev and prev[3] == last[3] else None,
                            'topics': len(d.get('topics', [])), 'source': (d.get('latest') or {}).get('source')}
    lf = APP / 'public' / 'life-data.json'
    if lf.exists():
        d = json.load(open(lf, encoding='utf-8'))
        if d.get('items'):
            # example: the newest law that touches many people, everyday topics first
            pref = ['육아·교육', '복지·연금', '주거·부동산', '세금·돈', '건강·의료', '일자리·노동', '소비자·생활']
            wide = [x for x in d['items'] if x['life'] == 2] or d['items']
            last = max(x['date'] for x in wide)
            wide = sorted((x for x in wide if x['date'] == last), key=lambda x: pref.index(x['topic']) if x['topic'] in pref else len(pref))
            out['life'] = {'total': len(d['items']), 'title': wide[0]['title'], 'date': wide[0]['date']}
    ec = APP / 'public' / 'econ-data.json'
    if ec.exists():
        d = json.load(open(ec, encoding='utf-8'))
        if d.get('ready') and d.get('cards'):
            pick = {c['key']: c for c in d['cards']}
            out['econ'] = [{k: pick[key][k] for k in ('icon', 'q', 'change', 'unit', 'dir', 'words')}
                           for key in ('money', 'prices', 'jobs') if key in pick and pick[key]['change'] is not None]
    au = APP / 'public' / 'audit.json'
    if au.exists():
        years = json.load(open(au, encoding='utf-8')).get('years') or {}
        if years:
            y = max(years)
            ms = years[y].get('meetings', [])
            out['audit'] = {'year': y, 'meetings': len(ms), 'done': sum(1 for m in ms if m.get('status') == 'done')}
    with open(APP / 'public' / 'highlights.json', 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))


def main():
    S = Sources()
    recs = records(S)
    cov = S.coverage()
    tmp = APP / 'data' / 'build'
    os.makedirs(tmp, exist_ok=True)

    with open(APP / 'lib' / 'member-records.js', 'w', encoding='utf-8') as f:
        f.write('// Generated by pipeline/build.py from data/source — do not edit by hand.\n')
        f.write('export default ' + json.dumps(recs, ensure_ascii=False, separators=(',', ':')) + ';\n')
    write_json(tmp / 'records.json', {'members': recs})
    write_json(APP / 'data' / 'role-adjustments.json', role_adjustments(S, recs), indent=2)
    vote_strings, vote_index = vote_pages(S)
    write_json(APP / 'data' / 'coop.json', bill_lists_and_coop(S, recs, vote_strings))
    write_json(tmp / 'run-meta.json', {'data_as_of': S.meta['data_as_of'], 'coverage': cov})

    d = APP / 'data'
    subprocess.run(['node', str(APP / 'scripts' / 'compute-scores-stage3.cjs'), str(tmp / 'records.json'),
                    str(d / 'member-roles.json'), str(d / 'role-adjustments.json'), str(d / 'data-corrections.json'),
                    str(d / 'coop.json'), str(tmp / 'run-meta.json'), str(APP / 'lib' / 'score-run.js')], check=True)
    weekly(S, cov, vote_index)
    quiz_data(S, vote_index, load_module(APP / 'lib' / 'score-run.js')['scores'])
    law_data(S, vote_index)
    life_data(vote_index)
    party_data(S)
    audit_data(S, load_module(APP / 'lib' / 'score-run.js')['scores'])
    pledge_data(S, load_module(APP / 'lib' / 'score-run.js')['scores'])
    poll_data(S)
    econ_data()
    budget_data()
    report_pages()
    highlights()
    import og
    og.build_all(recs, load_module(APP / 'lib' / 'score-run.js'), vote_index, APP / 'public' / 'vote-data', S.meta['data_as_of'])
    import stamp
    stamp.main()
    print('coverage', cov, 'members', len(recs))


if __name__ == '__main__':
    sys.exit(main())
