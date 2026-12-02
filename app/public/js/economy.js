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

  const card = (id, title, sub, body, note) => `<section class="card section ec-sec list-anchor" id="${id}">
    <div class="card-head"><div><h2 class="card-title">${title}</h2>${sub ? `<p class="card-sub">${sub}</p>` : ''}</div></div>${body}
    ${note ? `<p class="ec-note">${note}</p>` : ''}</section>`;

  function render(D) {
    const V = D.vs, HH = D.hh, J = D.jobs, P = D.prices, Hs = D.housing, M = D.mood;
    const g = last(V.gdp), r = last(V.hh_rdi), c = last(P && P.cpi), base = last(Hs.base), csi = M && last(M.csi);
    const kpi = (l, v, meta) => `<div class="po-kpi"><span class="po-kl">${l}</span><b class="num">${v}</b><small>${meta}</small></div>`;
    $('ec-kpis').innerHTML = [
      g && kpi('경제성장률(실질)', sgn(g[1]), `${label(g[0])} · 1년 전 대비`),
      r && kpi('가구 처분가능소득(실질)', sgn(r[1]), `${label(r[0])} · 1년 전 대비`),
      c && kpi('소비자물가', sgn(c[1]), `${label(c[0])} · 1년 전 대비`),
      J && kpi('고용률', `${fx(last(J.rate)[1])}%`, `실업률 ${fx(last(J.unemp)[1])}% · ${label(J.m)}`),
      base && kpi('기준금리', `${fx(base[1], 2)}%`, label(base[0])),
      csi && kpi('소비자심리', fx(csi[1]), `100보다 크면 낙관 · ${label(csi[0])}`),
    ].filter(Boolean).join('');

    let html = '';
    // 1. economy vs household
    const gap = g && r && g[0] === r[0] ? `<p class="ec-lead">${label(g[0])}: 나라 경제는 1년 전보다 <b>${sgn(g[1])}</b> 성장했고, 가구당 실질 처분가능소득은 <b>${sgn(r[1])}</b> 달라졌습니다.</p>` : '';
    html += card('vs', '나라 경제 vs 우리 집 살림', '분기 · 1년 전 같은 분기와 비교한 변화율', `${gap}<div id="ch-vs"></div>${related(D, 'income')}`,
      '실질 = 물가가 오른 만큼을 뺀 값입니다. 처분가능소득 = 소득에서 세금·사회보험료·이자처럼 꼭 나가는 돈(비소비지출)을 뺀, 실제로 쓸 수 있는 돈입니다. 경제성장률은 나라 전체, 처분가능소득은 가구당 평균(가계동향조사)이라 서로 대상과 조사 방식이 다릅니다.');
    // 2. income
    if (HH) {
      html += card('income', '가구 소득·지출의 구성', `${label(HH.q)} · 가구당 월평균 · 1년 전 같은 분기 대비`,
        `<div class="ec-table"><div class="ec-tr ec-th"><span>항목</span><span>금액</span><span>명목</span><span>실질</span></div>
          ${HH.rows.map((x) => `<div class="ec-tr"><span>${esc(x.label)}</span><span class="num">${x.won ? `${fx(x.won / 10000, 1)}만원` : '–'}</span><span class="num ${x.nom < 0 ? 'neg' : ''}">${sgn(x.nom)}</span><span class="num ${x.real < 0 ? 'neg' : ''}">${sgn(x.real)}</span></div>`).join('')}</div>
        <h3 class="ec-h">가구 유형별 실질 처분가능소득 변화</h3><div id="ch-groups"></div>
        <h3 class="ec-h">어디에 더 쓰고 덜 쓰나 (소비지출, 명목)</h3>${bars(HH.spend.map((x) => ({ label: x.label, v: x.chg, won: x.won })), { sub: (x) => `${fx(x.won / 10000, 1)}만원` })}`,
        '명목 = 금액 그대로, 실질 = 물가 변화를 뺀 값입니다. 근로자외가구에는 자영업자·무직 가구 등이 들어갑니다. 출처: 국가데이터처 가계동향조사(1인 이상 가구).');
    }
    // 3. distribution
    const Dd = D.dist;
    html += card('dist', '분배: 나뉘는 몫', '연간 · 처분가능소득 기준은 세금·복지 이후',
      `<div class="ec-grid2"><div><h3 class="ec-h">지니계수 (0에 가까울수록 고르게 나뉨)</h3><div id="ch-gini"></div></div>
        <div><h3 class="ec-h">상대적 빈곤율</h3><div id="ch-pov"></div></div></div>
        ${Dd.quint ? `<h3 class="ec-h">소득 5분위별 평균 처분가능소득 (${Dd.quint.year}년, 1인 기준 균등화)</h3>${bars(Dd.quint.rows.map((x) => ({ label: `${x.q}분위${x.q === 1 ? ' (하위 20%)' : x.q === 5 ? ' (상위 20%)' : ''}`, v: x.prev ? Math.round((x.v / x.prev - 1) * 1000) / 10 : null, amt: x.v })), { sub: (x) => `${fx(x.amt, 0)}만원 · 전년 대비` })}` : ''}
        ${Dd.dec ? `<h3 class="ec-h">소득 10분위별 처분가능소득 (${label(Dd.dec.q)}, 가구당 월평균, 명목, 1년 전 대비)</h3>${bars(Dd.dec.rows.map((x) => ({ label: `${x.d}분위${x.d === 1 ? ' (하위 10%)' : x.d === 10 ? ' (상위 10%)' : ''}`, v: x.disp_chg, amt: x.disp })), { sub: (x) => (x.amt ? `${fx((x.amt * Dd.dec.won) / 10000, 0)}만원` : '') })}` : ''}
        ${Dd.quint_real ? `<h3 class="ec-h">소득 5분위별 실질 처분가능소득 (${label(Dd.quint_real.q)}, 물가 반영, 1년 전 대비)</h3>${bars(Dd.quint_real.rows.map((x) => ({ label: `${x.q}분위${x.q === 1 ? ' (하위 20%)' : x.q === 5 ? ' (상위 20%)' : ''}`, v: x.chg })))}` : ''}
        ${Dd.wealth ? `<h3 class="ec-h">소득 5분위별 자산·부채 (${Dd.wealth.year}년, 가구 평균${Dd.wealth.unit ? `, ${esc(Dd.wealth.unit)}` : ''})</h3>
          <div class="ec-table ec-t5"><div class="ec-tr ec-th"><span>분위</span><span>자산</span><span>부채</span><span>부채/자산</span><span>원리금 상환</span></div>
          ${Dd.wealth.rows.map((x) => `<div class="ec-tr"><span>${x.q}분위</span><span class="num">${fx(x.assets, 0)}</span><span class="num">${fx(x.debt, 0)}</span><span class="num">${x.ratio === null ? '–' : `${fx(x.ratio)}%`}</span><span class="num">${fx(x.service, 0)}</span></div>`).join('')}</div>` : ''}
        <div class="ec-grid2"><div><h3 class="ec-h">피용자보수 비율 (노동 몫)</h3><div id="ch-share"></div></div>
        <div><h3 class="ec-h">임금 총액 vs 기업 영업잉여 증가율</h3><div id="ch-cs"></div></div></div>
        ${Dd.multi_home ? `<h3 class="ec-h">집을 가진 가구 중 2채 이상 가진 가구 비율</h3><div id="ch-multi"></div>` : ''}${related(D, 'dist')}`,
      '시장소득 = 일해서·재산으로 번 소득, 처분가능소득 = 여기서 세금을 내고 연금·복지 등을 받은 뒤의 소득입니다. 두 선의 차이가 세금과 복지로 줄어든 불평등입니다. 피용자보수 비율 = 나라 전체 소득 중 임금으로 나간 몫(피용자보수 ÷ 피용자보수와 영업잉여의 합)입니다. 10분위·5분위별 수치는 가계동향조사(1인 이상 가구), 자산·부채는 가계금융복지조사, 다주택 비율은 주택소유통계입니다. 출처: 국가데이터처(KOSIS), 한국은행 국민계정.');
    // 4. wages
    const Wr = D.wage.rows.slice(-10);
    html += card('wage', '최저임금·임금 vs 물가', '연간 변화율 · 최저임금은 그해 적용 시급',
      `<div class="ec-table ec-t5"><div class="ec-tr ec-th"><span>연도</span><span>최저임금</span><span>인상률</span><span>물가</span><span>시간당 임금</span></div>
        ${Wr.map((x) => `<div class="ec-tr"><span>${x.y}</span><span class="num">${num(x.mw)}원</span><span class="num">${sgn(x.mw_chg)}</span><span class="num">${sgn(x.cpi)}</span><span class="num">${sgn(x.wage)}</span></div>`).join('')}</div>
        <div id="ch-wage"></div>${related(D, 'wage')}`,
      '물가와 시간당 임금은 그해 평균을 전년 평균과 비교했고, 아직 끝나지 않은 해는 비워 둡니다. 시간당 임금은 비농전산업 시간당 명목임금지수입니다. 출처: 최저임금위원회, 국가데이터처 소비자물가, 한국생산성본부.');
    // 5. jobs
    if (J) {
      html += card('jobs', '일자리', `${label(J.m)} · 1년 전 같은 달과 비교한 사람 수 변화`,
        `<div class="ec-grid2"><div><h3 class="ec-h">고용률 (15세 이상 중 일하는 사람)</h3><div id="ch-jobs"></div></div><div><h3 class="ec-h">실업률</h3><div id="ch-unemp"></div></div></div>
        ${J.youth || J.nonreg ? `<div class="ec-grid2">${J.youth ? '<div><h3 class="ec-h">청년(15~29세) 고용률</h3><div id="ch-youth"></div></div><div><h3 class="ec-h">청년(15~29세) 실업률</h3><div id="ch-youth-u"></div></div>' : ''}${J.nonreg ? '<div><h3 class="ec-h">임금근로자 중 비정규직 비율</h3><div id="ch-nonreg"></div></div>' : ''}</div>` : ''}<div class="ec-grid2"><div><h3 class="ec-h">일하는 방식별 (천 명)</h3>${bars(J.status.map((x) => ({ label: x.label, v: x.chg, n: x.v })), { unit: '', fmt: (v) => `${sgn(v, '')}천`, sub: (x) => `${fx(x.n, 0)}천 명` })}</div>
        <div><h3 class="ec-h">업종별 (천 명)</h3>${bars(J.inds.map((x) => ({ label: x.label, v: x.chg, n: x.v })), { unit: '', fmt: (v) => `${sgn(v, '')}천`, sub: (x) => `${fx(x.n, 0)}천 명` })}</div></div>${related(D, 'jobs')}`,
        '고용률·실업률은 계절 요인을 뺀 값, 사람 수 변화는 원래 값입니다. 상용 = 계약 1년 이상, 임시 = 1개월~1년, 일용 = 1개월 미만. 비정규직 비율은 매년 8월 근로형태별 부가조사 기준입니다. 출처: 국가데이터처 경제활동인구조사.');
    }
    // 6. prices
    if (P) {
      const items = P.items.filter((x) => !x.cat && x.code !== '0'), cats = P.items.filter((x) => x.cat);
      html += card('prices', '물가: 장바구니부터', `${label(P.m)} · 1년 전 같은 달 대비`,
        `<div id="ch-cpi"></div><h3 class="ec-h">생활 품목</h3><div class="ec-tabs" role="tablist"><button type="button" class="tab" aria-selected="true" data-p="y1">1년 전 대비</button><button type="button" class="tab" aria-selected="false" data-p="y5">5년 전 대비</button></div>
        <div id="ec-items">${bars(items.map((x) => ({ label: x.label, v: x.y1 })))}</div>
        <h3 class="ec-h">분야별</h3>${bars(cats.map((x) => ({ label: x.label, v: x.y1 })))}${related(D, 'prices')}`,
        '소비자물가지수(2020=100)의 품목별 변화율입니다. (외식)이 붙은 것은 식당에서 사 먹는 값입니다. 출처: 국가데이터처 소비자물가조사.');
    }
    // 7. housing, rates, debt
    const cr = last(Hs.credit);
    html += card('housing', '집·금리·빚', '월별·분기별',
      `<div class="ec-grid2"><div><h3 class="ec-h">금리 (연 %)</h3><div id="ch-rates"></div></div><div><h3 class="ec-h">집값·전셋값 (1년 전 대비)</h3><div id="ch-house"></div></div></div>
        <div class="ec-grid2"><div><h3 class="ec-h">가계 빚 증가율 (1년 전 대비)${cr ? ` · 잔액 ${fx(cr[1] / 1000, 0)}조 원` : ''}</h3><div id="ch-credit"></div></div>
        <div><h3 class="ec-h">은행 가계대출 연체율</h3><div id="ch-delinq"></div></div></div>${related(D, 'housing')}`,
      '대출 금리는 은행이 그달 새로 내준 대출의 평균 금리, 집값·전셋값은 KB국민은행 지수, 가계 빚은 가계대출과 카드 할부 등을 합친 가계신용입니다. 출처: 한국은행, KB국민은행, 은행연합회.');
    // 8. mood
    if (M) {
      html += card('mood', '체감: 사람들은 어떻게 느끼나', `소비자심리 · ${label(M.m)}`,
        `<div id="ch-csi"></div><h3 class="ec-h">집단별 체감</h3><div class="ec-tabs" role="tablist">${[['FMAA', '지금 생활형편'], ['FMBA', '6개월 뒤 생활형편'], ['FMFA', '1년 뒤 물가'], ['FMFB', '1년 뒤 집값']].map(([k, l], i) => `<button type="button" class="tab" aria-selected="${!i}" data-m="${k}">${l}</button>`).join('')}</div><div id="ec-mood"></div>`,
        '소비자동향조사의 지수(CSI)는 100보다 크면 "좋아진다·오른다"는 응답이 더 많다는 뜻입니다. 출처: 한국은행 소비자동향조사.');
    }
    // 9. trade
    html += card('trade', '수출', '월별 · 통관 기준',
      `<div class="ec-grid2"><div><h3 class="ec-h">수출액 (억 달러)</h3><div id="ch-exp"></div></div><div><h3 class="ec-h">1년 전 대비</h3><div id="ch-expy"></div></div></div>`, '출처: 관세청 수출입 총괄(한국은행 경제통계시스템).');
    $('ec-body').innerHTML = html;

    // charts
    lineChart($('ch-vs'), { series: [{ name: '경제성장률(실질)', color: C.a, pts: V.gdp }, { name: '가구당 실질 처분가능소득', color: C.b, pts: V.hh_rdi }, { name: '소비자물가', color: C.c, pts: V.cpi, dash: true }] });
    if (HH) lineChart($('ch-groups'), { series: [{ name: '전체 가구', color: C.a, pts: HH.groups.I36A }, { name: '근로자가구', color: C.d, pts: HH.groups.I36B }, { name: '근로자외가구(자영업 등)', color: C.b, pts: HH.groups.I36C }] });
    lineChart($('ch-gini'), { zero: false, unit: '', series: [{ name: '시장소득', color: C.c, pts: Dd.gini.market }, { name: '처분가능소득', color: C.a, pts: Dd.gini.disp }] });
    lineChart($('ch-pov'), { zero: false, unit: '', series: [{ name: '시장소득', color: C.c, pts: Dd.poverty.market }, { name: '처분가능소득', color: C.a, pts: Dd.poverty.disp }] });
    lineChart($('ch-share'), { zero: false, series: [{ name: '피용자보수 비율', color: C.d, pts: Dd.labour_share }] });
    if (Dd.multi_home) lineChart($('ch-multi'), { zero: false, series: [{ name: '다주택 가구 비율', color: C.e, pts: Dd.multi_home }] });
    lineChart($('ch-cs'), { series: [{ name: '피용자보수(임금 총액)', color: C.d, pts: Dd.comp_vs_surplus.comp }, { name: '총영업잉여', color: C.e, pts: Dd.comp_vs_surplus.surplus }] });
    lineChart($('ch-wage'), { series: [{ name: '최저임금 인상률', color: C.a, pts: Wr.map((x) => [x.y, x.mw_chg]) }, { name: '물가', color: C.c, pts: Wr.filter((x) => x.cpi !== null).map((x) => [x.y, x.cpi]) }, { name: '시간당 임금', color: C.d, pts: Wr.filter((x) => x.wage !== null).map((x) => [x.y, x.wage]) }] });
    if (J) {
      lineChart($('ch-jobs'), { zero: false, series: [{ name: '고용률', color: C.a, pts: J.rate }] });
      lineChart($('ch-unemp'), { zero: false, series: [{ name: '실업률', color: C.b, pts: J.unemp }] });
      if (J.youth) {
        lineChart($('ch-youth'), { zero: false, series: [{ name: '청년 고용률', color: C.a, pts: J.youth }] });
        lineChart($('ch-youth-u'), { zero: false, series: [{ name: '청년 실업률', color: C.b, pts: J.youth_unemp }] });
      }
      if (J.nonreg) lineChart($('ch-nonreg'), { zero: false, series: [{ name: '비정규직 비율', color: C.e, pts: J.nonreg }] });
    }
    if (P) lineChart($('ch-cpi'), { series: [{ name: '소비자물가 상승률', color: C.a, pts: P.cpi }] });
    lineChart($('ch-rates'), { zero: false, series: [{ name: '기준금리', color: C.c, pts: Hs.base }, { name: '주택담보대출', color: C.a, pts: Hs.mortgage }, { name: '일반신용대출', color: C.b, pts: Hs.credit_rate }] });
    lineChart($('ch-house'), { series: [{ name: '집값(전국)', color: C.a, pts: Hs.house.all }, { name: '서울 아파트값', color: C.e, pts: Hs.house.seoul_apt }, { name: '전셋값(전국)', color: C.b, pts: Hs.jeonse.all }] });
    lineChart($('ch-credit'), { series: [{ name: '가계신용 증가율', color: C.a, pts: Hs.credit_yoy }] });
    lineChart($('ch-delinq'), { zero: false, series: [{ name: '연체율(1일 이상)', color: C.b, pts: Hs.delinq }] });
    if (M) lineChart($('ch-csi'), { zero: false, unit: '', base: 100, series: [{ name: '소비자심리지수', color: C.a, pts: M.csi }] });
    lineChart($('ch-exp'), { zero: false, unit: '', series: [{ name: '수출액', color: C.a, pts: D.trade.exp }] });
    lineChart($('ch-expy'), { series: [{ name: '수출 증가율', color: C.a, pts: D.trade.exp_yoy }] });

    // tabs
    document.querySelectorAll('#prices .tab').forEach((b) => b.addEventListener('click', () => {
      document.querySelectorAll('#prices .tab').forEach((t) => t.setAttribute('aria-selected', String(t === b)));
      const items = P.items.filter((x) => !x.cat && x.code !== '0').map((x) => ({ label: x.label, v: x[b.dataset.p] })).filter((x) => x.v !== null).sort((a, z) => z.v - a.v);
      $('ec-items').innerHTML = bars(items);
    }));
    const mood = (k) => {
      const rows = M.by[k].filter((x) => x.v !== null);
      $('ec-mood').innerHTML = `<div class="ec-mood">${rows.map((x) => `<div class="ec-mrow"><span>${esc(x.label)}</span><span class="ec-mtrack"><i style="width:${Math.min(100, (x.v / 150) * 100)}%"></i><em style="left:${(100 / 150) * 100}%"></em></span><b class="num">${x.v}</b></div>`).join('')}</div>`;
    };
    if (M) {
      mood('FMAA');
      document.querySelectorAll('#mood .tab').forEach((b) => b.addEventListener('click', () => {
        document.querySelectorAll('#mood .tab').forEach((t) => t.setAttribute('aria-selected', String(t === b)));
        mood(b.dataset.m);
      }));
    }
  }

  fetch('/econ-data.json').then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status)))).then((D) => {
    if (!D.ready) { $('ec-body').innerHTML = '<div class="card lf-empty">통계를 불러오는 중입니다. 곧 채워집니다.</div>'; return; }
    render(D);
  }).catch((e) => { console.error(e); $('ec-body').innerHTML = '<div class="card error">자료를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.</div>'; });
})();
