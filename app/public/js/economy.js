// /economy — 내 살림 지표: national figures next to household ones (public/econ-data.json,
// built from Bank of Korea ECOS statistics by pipeline/econ.py and build.py).
(function () {
  const { esc, num } = window.NA;
  const $ = (id) => document.getElementById(id);
  const C = { a: '#2a78d6', b: '#e0812f', c: '#7a8794', d: '#2fa37a', e: '#8a5cd6' };

  // ---- periods ----
  const isQ = (t) => /Q/.test(t);
  const label = (t) => (isQ(t) ? `${t.slice(0, 4)}년 ${t.slice(5)}분기` : t.length === 6 ? `${t.slice(0, 4)}년 ${Number(t.slice(4))}월` : `${t}년`);
  const short = (t) => (isQ(t) ? `${t.slice(2, 4)}.${t.slice(5)}Q` : t.length === 6 ? `${t.slice(2, 4)}.${Number(t.slice(4))}` : `${t.slice(2)}년`);
  const sgn = (v, unit = '%') => (v === null || v === undefined ? '–' : `${v > 0 ? '+' : ''}${v.toLocaleString('ko-KR', { maximumFractionDigits: 1 })}${unit}`);
  const fx = (v, d = 1) => (v === null || v === undefined ? '–' : v.toLocaleString('ko-KR', { maximumFractionDigits: d }));
  const last = (pts) => (pts && pts.length ? pts[pts.length - 1] : null);
  const at = (pts, t) => { const p = (pts || []).find((x) => x[0] === t); return p ? p[1] : null; };

  // ---- line chart: several series over shared periods, negative values allowed ----
  function lineChart(host, { series: all, unit = '%', zero = true, base = null }) {
    if (!host) return;
    const series = all.filter((s) => s.pts && s.pts.length);
    const times = [...new Set(series.flatMap((s) => s.pts.map((p) => p[0])))].sort();
    if (!times.length) { host.innerHTML = '<p class="muted">자료가 아직 없습니다.</p>'; return; }
    if (times.length === 1) times.unshift(times[0]);
    const vals = series.flatMap((s) => s.pts.map((p) => p[1]));
    let lo = Math.min(...vals, zero ? 0 : Infinity, base ?? Infinity), hi = Math.max(...vals, zero ? 0 : -Infinity, base ?? -Infinity);
    const pad = (hi - lo) * 0.08 || 1; lo -= pad; hi += pad;
    const W = Math.max(300, Math.min(1000, host.clientWidth || 700)), H = W < 500 ? 210 : 260, L = 40, R = 12, T = 12, B = 26;
    const x = (i) => L + (i * (W - L - R)) / Math.max(1, times.length - 1);
    const y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
    const idx = new Map(times.map((t, i) => [t, i]));
    const path = (pts) => pts.map((p, k) => `${k ? 'L' : 'M'}${x(idx.get(p[0])).toFixed(1)},${y(p[1]).toFixed(1)}`).join('');
    const step = niceStep((hi - lo) / 4);
    const ticks = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(Math.abs(v) < step / 1000 ? 0 : Math.round(v * 1e6) / 1e6);
    const dec = Math.max(0, -Math.floor(Math.log10(step)));
    const grid = ticks.map((v) => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" class="${v === 0 || v === base ? 'ec-zero' : 'tr-grid'}"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end" class="tr-tick">${v.toFixed(dec)}</text>`).join('');
    const every = Math.max(1, Math.ceil(times.length / (W < 500 ? 4 : 7)));
    const n = times.length - 1;
    const xl = times.map((t, i) => ((i % every === 0 && n - i >= every * 0.6) || i === n ? `<text x="${x(i)}" y="${H - 6}" text-anchor="${i === times.length - 1 ? 'end' : 'middle'}" class="tr-tick">${short(t)}</text>` : '')).join('');
    host.innerHTML = `<div class="po-chart"><svg viewBox="0 0 ${W} ${H}" class="trend" role="img" aria-label="${esc(series.map((s) => `${s.name} ${label(last(s.pts)[0])} ${fx(last(s.pts)[1])}${unit}`).join(', '))}">${grid}${xl}
      ${series.map((s) => `<path d="${path(s.pts)}" fill="none" stroke="${s.color}" stroke-width="${s.thin ? 1.5 : 2.5}" ${s.dash ? 'stroke-dasharray="5 4"' : ''} stroke-linejoin="round"/>`).join('')}
      <line class="po-cross" x1="0" x2="0" y1="${T}" y2="${H - B}" visibility="hidden"/>
      ${series.map((s, k) => `<circle class="po-pt" data-k="${k}" r="4" fill="${s.color}" visibility="hidden"/>`).join('')}
      <rect x="${L}" y="0" width="${W - L - R}" height="${H}" fill="transparent"/></svg><div class="po-tip" hidden></div></div>
      <div class="legend">${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join('')}</div>`;
    const svg = host.querySelector('svg'), tip = host.querySelector('.po-tip'), cross = host.querySelector('.po-cross');
    const show = (i) => {
      const t = times[i];
      cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); cross.setAttribute('visibility', 'visible');
      host.querySelectorAll('.po-pt').forEach((c) => { const v = at(series[c.dataset.k].pts, t); if (v === null) c.setAttribute('visibility', 'hidden'); else { c.setAttribute('cx', x(i)); c.setAttribute('cy', y(v)); c.setAttribute('visibility', 'visible'); } });
      tip.hidden = false;
      tip.innerHTML = `<b>${label(t)}</b>${series.map((s) => { const v = at(s.pts, t); return v === null ? '' : `<span><i style="background:${s.color}"></i>${esc(s.name)} <b class="num">${fx(v, 2)}${unit}</b></span>`; }).join('')}`;
      tip.style.left = `${Math.min(Math.max((x(i) / W) * 100, 18), 82)}%`;
    };
    const pick = (ev) => { const r = svg.getBoundingClientRect(); const px = ((ev.clientX - r.left) / r.width) * W; show(Math.max(0, Math.min(times.length - 1, Math.round(((px - L) / (W - L - R)) * (times.length - 1))))); };
    svg.addEventListener('pointermove', pick); svg.addEventListener('pointerdown', pick);
    svg.addEventListener('pointerleave', () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); host.querySelectorAll('.po-pt').forEach((c) => c.setAttribute('visibility', 'hidden')); });
  }
  function niceStep(s) {
    const p = 10 ** Math.floor(Math.log10(s || 1)), n = s / p;
    return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
  }

  // ---- horizontal bars around zero ----
  function bars(all, { unit = '%', fmt = (v) => sgn(v, unit), sub = () => '' } = {}) {
    const rows = all.filter((r) => r.v !== null && r.v !== undefined);
    if (!rows.length) return '<p class="muted">자료가 아직 없습니다.</p>';
    const max = Math.max(...rows.map((r) => Math.abs(r.v ?? 0)), 0.1);
    return `<div class="ec-bars">${rows.map((r) => {
      const w = (Math.abs(r.v ?? 0) / max) * 50;
      return `<div class="ec-bar"><span class="ec-bl">${esc(r.label)}${sub(r) ? `<small>${sub(r)}</small>` : ''}</span>
        <span class="ec-track"><i class="${(r.v ?? 0) < 0 ? 'neg' : 'pos'}" style="${(r.v ?? 0) < 0 ? `right:50%;width:${w}%` : `left:50%;width:${w}%`}"></i></span>
        <b class="num ec-bv ${(r.v ?? 0) < 0 ? 'neg' : 'pos'}">${fmt(r.v)}</b></div>`;
    }).join('')}</div>`;
  }

  // ---- related polls and laws under a section ----
  function related(D, key) {
    const L = (D.links || {})[key];
    if (!L || (!L.polls.length && !L.laws.length)) return '';
    const poll = (t) => `<li><a href="${esc(/^https?:/.test(t.url) ? t.url : '#')}" target="_blank" rel="noopener">${esc(t.title)}</a>
      <small>${t.results.slice(0, 3).map((r) => `${esc(r.label)} ${r.pct}%`).join(' · ')} · ${esc(t.date)}</small></li>`;
    const law = (x) => `<li><a href="/changes#L${esc(x.no)}">${esc(x.title)}</a><small>${esc(x.date)} 국회 통과</small></li>`;
    return `<div class="ec-rel">${L.polls.length ? `<div><h3>같은 주제 여론</h3><ul>${L.polls.map(poll).join('')}</ul><a class="ec-more" href="/polls">여론 더 보기 →</a></div>` : ''}
      ${L.laws.length ? `<div><h3>관련해 국회를 통과한 법</h3><ul>${L.laws.map(law).join('')}</ul><a class="ec-more" href="/changes">바뀌는 법 더 보기 →</a></div>` : ''}</div>`;
  }

  // ---- a folding detail section; a card at the top opens it ----
  const OF = { 'd-money': ['money'], 'd-prices': ['prices'], 'd-jobs': ['jobs'], 'd-house': ['house', 'loan', 'debt'], 'd-gap': ['gap'], 'd-mood': ['mood'] };
  let CARDS = [];
  const section = (id, title, sub, body, note) => `<details class="card section ec-sec" id="${id}">
    <summary><span><b class="card-title">${title}</b>${sub ? `<small>${sub}</small>` : ''}</span><i class="ec-chev" aria-hidden="true"></i></summary>
    <div class="ec-body">${OF[id] ? summary(CARDS.filter((c) => OF[id].includes(c.key))) : ''}${body}${note ? `<p class="ec-note">${note}</p>` : ''}</div></details>`;

  // ---- plain wording ----
  const CYCLE = { M: '매달', Q: '3개월마다', A: '1년마다' };
  const amount = (v, unit) => {
    if (v === null || v === undefined) return '';
    const a = Math.abs(v);
    if (unit === '명') {
      const man = Math.floor(a / 10000), cheon = Math.round((a % 10000) / 1000);
      return `${man ? `${man}만` : ''}${cheon ? ` ${cheon}천` : ''} 명`.trim();
    }
    return `${fx(a, unit === '%p' ? 2 : 1)}${unit}`;
  };
  const arrow = (d) => (d > 0 ? '▲' : d < 0 ? '▼' : '–');
  const md = (iso) => { const [, m, d] = iso.split('-').map(Number); return `${m}월 ${d}일`; };
  const recent = (iso) => iso && (Date.now() - new Date(iso).getTime()) / 864e5 <= 7;

  // a tiny trend line; for changes, a line at zero
  function spark(pts, zero) {
    if (!pts || pts.length < 2) return '';
    const vals = pts.map((p) => p[1]);
    let lo = Math.min(...vals, zero ? 0 : Infinity), hi = Math.max(...vals, zero ? 0 : -Infinity);
    if (hi === lo) { hi += 1; lo -= 1; }
    const W = 120, H = 34, x = (i) => (i * W) / (vals.length - 1), y = (v) => 3 + (1 - (v - lo) / (hi - lo)) * (H - 6);
    const z = zero ? `<line x1="0" x2="${W}" y1="${y(0)}" y2="${y(0)}" class="ec-sz"/>` : '';
    return `<svg class="ec-spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">${z}<polyline points="${vals.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ')}"/><circle cx="${x(vals.length - 1)}" cy="${y(vals[vals.length - 1])}" r="2.6"/></svg>`;
  }
  function deciles(rows) {
    const max = Math.max(...rows.map((r) => Math.abs(r.v || 0)), 0.1);
    return `<div class="ec-dec" aria-hidden="true">${rows.map((r) => `<span><i style="height:${(Math.abs(r.v || 0) / max) * 50}%;${(r.v || 0) < 0 ? 'top:50%' : 'bottom:50%'}"></i></span>`).join('')}</div>
      <div class="ec-dec-l"><span>소득 하위</span><span>상위</span></div>`;
  }

  const shortPeriod = (t) => (isQ(t) ? `${t.slice(5)}분기` : t.length === 6 ? `${Number(t.slice(4))}월` : `${t}년`);
  const unitOf = (c) => (c.unit === '명' ? '' : c.unit);
  const bigNum = (c) => {
    if (c.key === 'gap' && c.extra) {
      const lo = c.extra[0].v, hi = c.extra[c.extra.length - 1].v;
      return `<span class="ec-two"><small>하위</small>${arrow(lo)}${fx(Math.abs(lo))}%<small>상위</small>${arrow(hi)}${fx(Math.abs(hi))}%</span>`;
    }
    if (c.key === 'mood') return `${fx(c.num)}<small class="ec-u">/ 100 보통</small>`;
    if (c.change === null || c.change === undefined) return '–';
    const v = c.unit === '명' ? `${fx(Math.abs(c.change) / 10000, 1)}만 명` : `${fx(Math.abs(c.change), c.unit === '%p' ? 2 : 1)}${unitOf(c)}`;
    return `<span class="ec-arrow">${arrow(c.dir)}</span>${v}`;
  };

  // the card: name, one number, the month it covers. Everything else is in the details.
  function topCard(c) {
    return `<a class="card ec-card" href="#d-${c.key}" data-open="d-${c.key}" aria-label="${esc(c.label)} 자세히 보기">
      <div class="ec-q"><span class="ec-ic" aria-hidden="true">${c.icon}</span>${esc(c.label)}${recent(c.new) ? '<i class="ec-dot" title="새로 나옴"></i>' : ''}</div>
      <div class="ec-big">${bigNum(c)}</div>
      <div class="ec-when">${c.key === 'mood' ? '' : '1년 전보다 · '}${shortPeriod(c.period)}</div>
    </a>`;
  }

  // inside the details: the full sentence for each card in that section
  function summary(cards) {
    return `<div class="ec-sum">${cards.map((c) => {
      const main = c.change === null || c.change === undefined ? esc(c.value)
        : `1년 전 같은 때보다 <b>${c.dir ? `${amount(c.change, c.unit)} ${c.words}` : c.words}</b>${c.value ? ` · ${esc(c.value)}` : ''}`;
      const mom = c.mom !== null && c.mom !== undefined
        ? `지난달보다 ${c.mom === 0 ? '같아요' : `${arrow(c.mom)} ${fx(Math.abs(c.mom), 2)}${c.key === 'mood' ? '' : c.key === 'jobs' || c.key === 'loan' ? '%p' : '%'}`}` : '';
      return `<div class="ec-sum-r"><div class="ec-sum-h">${c.icon} ${esc(c.label)}${recent(c.new) ? ` <b class="ec-new">${md(c.new)} 새로 나옴</b>` : ''}</div>
        <p>${main}</p>${mom || c.streak ? `<p class="ec-sum-s">${[mom, c.streak && esc(c.streak)].filter(Boolean).join(' · ')}</p>` : ''}
        ${c.note ? `<p class="ec-sum-n">${esc(c.note)}</p>` : ''}
        <p class="ec-sum-m">${label(c.period)} 기준 · ${CYCLE[c.cycle]} 발표 · 다음 발표 보통 ${esc(c.next)}</p></div>`;
    }).join('')}</div>`;
  }

  function render(D) {
    const V = D.vs, HH = D.hh, J = D.jobs, P = D.prices, Hs = D.housing, M = D.mood, Dd = D.dist;
    const cards = D.cards || [];
    CARDS = cards;

    // when the figures were last checked, and what came out lately
    const fresh = cards.filter((c) => recent(c.new));
    $('ec-update').innerHTML = `<span>📅 매일 아침 새 통계를 확인합니다 · 마지막 확인 <b>${md(D.checked)}</b></span>
      ${fresh.length ? `<span>새로 나온 통계: ${fresh.map((c) => `${esc(c.label)}(${md(c.new)})`).join(", ")}</span>` : ''}`;
    $('ec-cards').innerHTML = cards.map(topCard).join('');

    let html = '';
    // money
    if (HH) {
      html += section('d-money', '💰 쓸 수 있는 돈', `${label(HH.q)} · 가구당 한 달 평균`,
        `${V.gdp.length ? `<p class="ec-lead">같은 기간 나라 경제는 1년 전보다 <b>${sgn(last(V.gdp)[1])}</b> 커졌고, 가구당 쓸 수 있는 돈은 물가 오른 만큼 빼고 <b>${sgn(last(V.hh_rdi)[1])}</b> 달라졌어요.</p>` : ''}
        <h3 class="ec-h">나라 경제 크기 vs 가구가 쓸 수 있는 돈 (1년 전 같은 때보다)</h3><div id="ch-vs"></div>
        <h3 class="ec-h">돈이 어디서 들어오고 어디로 나가나</h3>
        <div class="ec-table"><div class="ec-tr ec-th"><span>항목</span><span>한 달</span><span>그대로</span><span>물가 빼고</span></div>
          ${HH.rows.map((x) => `<div class="ec-tr"><span>${esc(WORD[x.label] || x.label)}</span><span class="num">${x.won ? `${fx(x.won / 10000, 0)}만 원` : '–'}</span><span class="num">${sgn(x.nom)}</span><span class="num">${sgn(x.real)}</span></div>`).join('')}</div>
        <h3 class="ec-h">직장인 가구 vs 자영업 등 가구 (쓸 수 있는 돈, 물가 빼고)</h3><div id="ch-groups"></div>
        <h3 class="ec-h">어디에 더 쓰고 덜 쓰나 (금액 그대로)</h3>${bars(HH.spend.map((x) => ({ label: x.label, v: x.chg, won: x.won })), { sub: (x) => `한 달 ${fx(x.won / 10000, 1)}만 원` })}
        ${related(D, 'income')}`,
        '쓸 수 있는 돈 = 번 돈에서 세금·건강보험료·연금보험료·대출 이자처럼 꼭 나가는 돈을 뺀 나머지. "물가 빼고"는 그동안 물가가 오른 만큼을 빼서, 실제로 살 수 있는 양이 늘었는지 본 값입니다. 경제 크기는 나라 전체, 쓸 수 있는 돈은 가구 평균이라 서로 조사 방법이 다릅니다. 출처: 국가데이터처 가계동향조사, 한국은행.');
    }
    // prices
    if (P) {
      const items = P.items.filter((x) => !x.cat && x.code !== '0'), cats = P.items.filter((x) => x.cat);
      html += section('d-prices', '🛒 물가', `${label(P.m)} 기준`,
        `<h3 class="ec-h">물가가 1년 전보다 얼마나 올랐나</h3><div id="ch-cpi"></div>
        <h3 class="ec-h">생활 품목별</h3><div class="ec-tabs" role="tablist"><button type="button" class="tab" aria-selected="true" data-p="y1">1년 전보다</button><button type="button" class="tab" aria-selected="false" data-p="y5">5년 전보다</button></div>
        <div id="ec-items">${bars(items.map((x) => ({ label: x.label, v: x.y1 })))}</div>
        <h3 class="ec-h">분야별</h3>${bars(cats.map((x) => ({ label: x.label, v: x.y1 })))}${related(D, 'prices')}`,
        '(외식)이 붙은 품목은 식당에서 사 먹는 값입니다. 출처: 국가데이터처 소비자물가조사.');
    }
    // jobs and wages
    if (J) {
      const Wr = D.wage.rows.slice(-10);
      html += section('d-jobs', '💼 일자리와 임금', `${label(J.m)} 기준`,
        `<div class="ec-grid2"><div><h3 class="ec-h">15세 이상 중 일하는 사람 비율</h3><div id="ch-jobs"></div></div><div><h3 class="ec-h">일자리를 찾는 사람 비율 (실업률)</h3><div id="ch-unemp"></div></div></div>
        <div class="ec-grid2"><div><h3 class="ec-h">일하는 방식별, 1년 전보다 늘고 준 사람</h3>${bars(J.status.map((x) => ({ label: x.label, v: x.chg, n: x.v })), { unit: '', fmt: (v) => `${sgn(v, '')}천`, sub: (x) => `지금 ${fx(x.n / 10, 0)}만 명` })}</div>
        <div><h3 class="ec-h">업종별, 1년 전보다 늘고 준 사람</h3>${bars(J.inds.map((x) => ({ label: x.label, v: x.chg, n: x.v })), { unit: '', fmt: (v) => `${sgn(v, '')}천`, sub: (x) => `지금 ${fx(x.n / 10, 0)}만 명` })}</div></div>
        ${J.youth || J.nonreg ? `<div class="ec-grid2">${J.youth ? '<div><h3 class="ec-h">청년(15~29세) 중 일하는 사람 비율</h3><div id="ch-youth"></div></div>' : ''}${J.nonreg ? '<div><h3 class="ec-h">월급 받는 사람 중 비정규직 비율</h3><div id="ch-nonreg"></div></div>' : ''}</div>` : ''}
        <h3 class="ec-h">최저임금·임금·물가, 1년에 얼마나 올랐나</h3>
        <div class="ec-table ec-t5"><div class="ec-tr ec-th"><span>연도</span><span>최저 시급</span><span>최저임금</span><span>물가</span><span>평균 시급</span></div>
          ${Wr.map((x) => `<div class="ec-tr"><span>${x.y}</span><span class="num">${num(x.mw)}원</span><span class="num">${sgn(x.mw_chg)}</span><span class="num">${sgn(x.cpi)}</span><span class="num">${sgn(x.wage)}</span></div>`).join('')}</div>
        ${related(D, 'jobs')}${related(D, 'wage')}`,
        '상용 = 계약 1년 이상, 임시 = 1개월~1년, 일용 = 1개월 미만. 일하는 사람 비율·실업률 그래프는 계절 영향을 뺀 값입니다. 평균 시급은 시간당 임금 지수, 물가·평균 시급은 그해 평균이며 아직 끝나지 않은 해는 비워 둡니다. 출처: 국가데이터처 경제활동인구조사, 최저임금위원회, 한국생산성본부.');
    }
    // housing, loans, debt
    const cr = last(Hs.credit);
    html += section('d-house', '🏠 집·대출·빚', '매달·3개월마다',
      `<div class="ec-grid2"><div><h3 class="ec-h">집값·전셋값 (1년 전보다)</h3><div id="ch-house"></div></div><div><h3 class="ec-h">대출 금리 (연 %)</h3><div id="ch-rates"></div></div></div>
      <div class="ec-grid2"><div><h3 class="ec-h">가계 빚이 1년 전보다 늘어난 비율${cr ? ` · 지금 ${fx(cr[1] / 1000, 0)}조 원` : ''}</h3><div id="ch-credit"></div></div>
      <div><h3 class="ec-h">은행 가계대출 중 제때 못 갚은 비율 (연체율)</h3><div id="ch-delinq"></div></div></div>${related(D, 'housing')}`,
      '대출 금리는 은행이 그달 새로 내준 대출의 평균, 집값·전셋값은 KB국민은행 지수, 가계 빚은 대출과 카드 할부 등을 합친 금액입니다. 출처: 한국은행, KB국민은행, 은행연합회.');
    // income gaps
    if (Dd.dec || Dd.quint_real || Dd.wealth) {
      html += section('d-gap', '📊 소득 따라 다르게 변했나', Dd.dec ? `${label(Dd.dec.q)} 기준` : '',
        `${Dd.dec ? `<h3 class="ec-h">소득 순으로 10줄 세웠을 때, 줄마다 쓸 수 있는 돈 변화 (금액 그대로, 1년 전보다)</h3>${bars(Dd.dec.rows.map((x) => ({ label: x.d === 1 ? '하위 10%' : x.d === 10 ? '상위 10%' : `아래에서 ${x.d}번째 줄`, v: x.disp_chg, amt: x.disp })), { sub: (x) => (x.amt ? `한 달 ${fx((x.amt * Dd.dec.won) / 10000, 0)}만 원` : '') })}` : ''}
        ${Dd.quint_real ? `<h3 class="ec-h">5줄로 나눠, 물가 오른 만큼 빼고 본 변화</h3>${bars(Dd.quint_real.rows.map((x) => ({ label: x.q === 1 ? '하위 20%' : x.q === 5 ? '상위 20%' : `아래에서 ${x.q}번째 줄`, v: x.chg })))}` : ''}
        ${Dd.wealth ? `<h3 class="ec-h">소득 5줄별 재산과 빚 (${Dd.wealth.year}년, 가구 평균, ${esc(Dd.wealth.unit || '만원')})</h3>
          <div class="ec-table ec-t5"><div class="ec-tr ec-th"><span>소득</span><span>재산</span><span>빚</span><span>재산 대비 빚</span><span>1년 원금·이자</span></div>
          ${Dd.wealth.rows.map((x) => `<div class="ec-tr"><span>${x.q === 1 ? '하위 20%' : x.q === 5 ? '상위 20%' : `${x.q}번째 줄`}</span><span class="num">${fx(x.assets, 0)}</span><span class="num">${fx(x.debt, 0)}</span><span class="num">${x.ratio === null ? '–' : `${fx(x.ratio)}%`}</span><span class="num">${fx(x.service, 0)}</span></div>`).join('')}</div>` : ''}
        ${related(D, 'dist')}`,
        '"하위 10%"는 소득이 적은 쪽부터 줄 세웠을 때 맨 아래 10% 가구입니다. 출처: 국가데이터처 가계동향조사·가계금융복지조사.');
    }
    // mood
    if (M) {
      html += section('d-mood', '🙂 사람들이 느끼는 경기', `${label(M.m)} 기준`,
        `<h3 class="ec-h">경기가 좋아질 거라는 응답 vs 나빠질 거라는 응답 (100보다 크면 좋아진다 쪽이 많음)</h3><div id="ch-csi"></div>
        <h3 class="ec-h">누가 어떻게 느끼나</h3><div class="ec-tabs" role="tablist">${[['FMAA', '지금 형편'], ['FMBA', '6개월 뒤 형편'], ['FMFA', '1년 뒤 물가'], ['FMFB', '1년 뒤 집값']].map(([k, l], i) => `<button type="button" class="tab" aria-selected="${!i}" data-m="${k}">${l}</button>`).join('')}</div><div id="ec-mood"></div>`,
        '한국은행이 매달 2,500가구에 묻는 조사입니다. 100이면 "좋아진다(오른다)"와 "나빠진다(내린다)"가 반반입니다. 출처: 한국은행 소비자동향조사.');
    }
    // deeper
    html += section('d-deep', '🔎 더 깊이 보기', '전문 지표',
      `<div class="ec-grid2"><div><h3 class="ec-h">소득 불평등 정도 (지니계수, 0에 가까울수록 고르게 나뉨)</h3><div id="ch-gini"></div></div>
        <div><h3 class="ec-h">중간 소득의 절반도 못 버는 사람 비율 (상대적 빈곤율)</h3><div id="ch-pov"></div></div></div>
      <div class="ec-grid2"><div><h3 class="ec-h">나라 소득 중 월급으로 나간 몫 (피용자보수 비율)</h3><div id="ch-share"></div></div>
        <div><h3 class="ec-h">월급 총액 vs 기업 이익, 1년 전보다 늘어난 비율</h3><div id="ch-cs"></div></div></div>
      <div class="ec-grid2">${Dd.multi_home ? '<div><h3 class="ec-h">집 가진 가구 중 2채 이상 가진 비율</h3><div id="ch-multi"></div></div>' : ''}
        <div><h3 class="ec-h">수출 (1년 전보다)</h3><div id="ch-expy"></div></div></div>`,
      '"세금·복지 전"은 일하고 재산으로 번 소득만, "세금·복지 후"는 세금을 내고 연금·복지를 받은 뒤의 소득입니다. 두 선 사이가 세금과 복지로 줄어든 차이입니다. 출처: 국가데이터처, 한국은행 국민계정, 관세청.');
    $('ec-body').innerHTML = html;

    // charts are drawn when a section opens (hidden boxes have no width)
    const draw = {
      'd-money': () => {
        lineChart($('ch-vs'), { series: [{ name: '나라 경제 크기(실질 성장률)', color: C.a, pts: V.gdp }, { name: '가구가 쓸 수 있는 돈(물가 빼고)', color: C.b, pts: V.hh_rdi }, { name: '물가', color: C.c, pts: V.cpi, dash: true }] });
        lineChart($('ch-groups'), { series: [{ name: '전체 가구', color: C.a, pts: HH.groups.I36A }, { name: '직장인 가구', color: C.d, pts: HH.groups.I36B }, { name: '자영업 등 가구', color: C.b, pts: HH.groups.I36C }] });
      },
      'd-prices': () => lineChart($('ch-cpi'), { series: [{ name: '물가 (1년 전보다)', color: C.a, pts: P.cpi }] }),
      'd-jobs': () => {
        lineChart($('ch-jobs'), { zero: false, series: [{ name: '일하는 사람 비율', color: C.a, pts: J.rate }] });
        lineChart($('ch-unemp'), { zero: false, series: [{ name: '실업률', color: C.b, pts: J.unemp }] });
        if (J.youth) lineChart($('ch-youth'), { zero: false, series: [{ name: '청년 중 일하는 사람 비율', color: C.a, pts: J.youth }] });
        if (J.nonreg) lineChart($('ch-nonreg'), { zero: false, series: [{ name: '비정규직 비율', color: C.e, pts: J.nonreg }] });
      },
      'd-house': () => {
        lineChart($('ch-house'), { series: [{ name: '집값(전국)', color: C.a, pts: Hs.house.all }, { name: '서울 아파트값', color: C.e, pts: Hs.house.seoul_apt }, { name: '전셋값(전국)', color: C.b, pts: Hs.jeonse.all }] });
        lineChart($('ch-rates'), { zero: false, series: [{ name: '한국은행 기준금리', color: C.c, pts: Hs.base }, { name: '주택담보대출', color: C.a, pts: Hs.mortgage }, { name: '신용대출', color: C.b, pts: Hs.credit_rate }] });
        lineChart($('ch-credit'), { series: [{ name: '가계 빚 (1년 전보다)', color: C.a, pts: Hs.credit_yoy }] });
        lineChart($('ch-delinq'), { zero: false, series: [{ name: '연체율', color: C.b, pts: Hs.delinq }] });
      },
      'd-mood': () => lineChart($('ch-csi'), { zero: false, unit: '', base: 100, series: [{ name: '소비자심리지수', color: C.a, pts: M.csi }] }),
      'd-deep': () => {
        lineChart($('ch-gini'), { zero: false, unit: '', series: [{ name: '세금·복지 전', color: C.c, pts: Dd.gini.market }, { name: '세금·복지 후', color: C.a, pts: Dd.gini.disp }] });
        lineChart($('ch-pov'), { zero: false, series: [{ name: '세금·복지 전', color: C.c, pts: Dd.poverty.market }, { name: '세금·복지 후', color: C.a, pts: Dd.poverty.disp }] });
        lineChart($('ch-share'), { zero: false, series: [{ name: '월급으로 나간 몫', color: C.d, pts: Dd.labour_share }] });
        lineChart($('ch-cs'), { series: [{ name: '월급 총액', color: C.d, pts: Dd.comp_vs_surplus.comp }, { name: '기업 이익(영업잉여)', color: C.e, pts: Dd.comp_vs_surplus.surplus }] });
        if (Dd.multi_home) lineChart($('ch-multi'), { zero: false, series: [{ name: '2채 이상', color: C.e, pts: Dd.multi_home }] });
        lineChart($('ch-expy'), { series: [{ name: '수출', color: C.a, pts: D.trade.exp_yoy }] });
      },
    };
    const drawn = new Set();
    document.querySelectorAll('details.ec-sec').forEach((el) => el.addEventListener('toggle', () => {
      if (el.open && !drawn.has(el.id) && draw[el.id]) { drawn.add(el.id); draw[el.id](); }
    }));
    // a top card opens its section (cards for loans and debt share the housing section)
    const target = (id) => ({ 'd-loan': 'd-house', 'd-debt': 'd-house' }[id] || id);
    $('ec-cards').addEventListener('click', (e) => {
      const a = e.target.closest('[data-open]');
      if (!a) return;
      e.preventDefault();
      const el = $(target(a.dataset.open));
      if (!el) return;
      el.open = true;
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
      history.replaceState(null, '', `#${el.id}`);
    });
    const h = target(location.hash.slice(1));
    if (h && $(h)) { $(h).open = true; setTimeout(() => $(h).scrollIntoView({ block: 'start' }), 50); }

    // tabs
    document.querySelectorAll('#d-prices .tab').forEach((b) => b.addEventListener('click', () => {
      document.querySelectorAll('#d-prices .tab').forEach((t) => t.setAttribute('aria-selected', String(t === b)));
      const items = P.items.filter((x) => !x.cat && x.code !== '0').map((x) => ({ label: x.label, v: x[b.dataset.p] })).filter((x) => x.v !== null).sort((a, z) => z.v - a.v);
      $('ec-items').innerHTML = bars(items);
    }));
    const mood = (k) => {
      const rows = M.by[k].filter((x) => x.v !== null);
      $('ec-mood').innerHTML = `<div class="ec-mood">${rows.map((x) => `<div class="ec-mrow"><span>${esc(x.label)}</span><span class="ec-mtrack"><i style="width:${Math.min(100, (x.v / 150) * 100)}%"></i><em style="left:${(100 / 150) * 100}%"></em></span><b class="num">${x.v}</b></div>`).join('')}</div>`;
    };
    if (M) {
      mood('FMAA');
      document.querySelectorAll('#d-mood .tab').forEach((b) => b.addEventListener('click', () => {
        document.querySelectorAll('#d-mood .tab').forEach((t) => t.setAttribute('aria-selected', String(t === b)));
        mood(b.dataset.m);
      }));
    }
  }
  const WORD = { 소득: '번 돈 전체', 근로소득: '월급', 사업소득: '장사·사업으로 번 돈', 재산소득: '이자·배당·임대료', 이전소득: '연금·지원금 등 받은 돈',
    처분가능소득: '쓸 수 있는 돈', 소비지출: '생활비로 쓴 돈', 비소비지출: '세금·보험료·이자' };

  fetch('/econ-data.json').then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status)))).then((D) => {
    if (!D.ready) { $('ec-cards').innerHTML = '<div class="card lf-empty">통계를 불러오는 중입니다. 곧 채워집니다.</div>'; return; }
    render(D);
  }).catch((e) => { console.error(e); $('ec-cards').innerHTML = '<div class="card error">자료를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.</div>'; });
})();
