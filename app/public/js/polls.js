(function () {
  const { esc, num, kdate, pager, partyColor } = window.NA;
  const $ = (id) => document.getElementById(id);
  const PAGE = 12;
  const RANGES = [['26', '6개월'], ['52', '1년'], ['all', '전체']];
  const st = { cat: '', q: '', p: 1, range: '52', parties: null };
  let D = null;
  const pct = (v) => (v === null || v === undefined ? '–' : `${v}%`);
  const sliceRange = (rows) => (st.range === 'all' ? rows : rows.slice(-Number(st.range)));

  // weekly line chart with a readout that follows the pointer (or a tap)
  function lineChart(host, { dates, series, lo = 0, hi = 100 }) {
    const W = Math.max(300, Math.min(1000, host.clientWidth || 700)), H = W < 500 ? 200 : 250, L = 36, R = 12, T = 12, B = 26;
    const x = (i) => L + (i * (W - L - R)) / Math.max(1, dates.length - 1);
    const y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
    const path = (vals) => vals.reduce((a, v, i) => (v === null || v === undefined ? a : `${a}${i === 0 || vals[i - 1] === null || vals[i - 1] === undefined ? 'M' : 'L'}${x(i).toFixed(1)},${y(v).toFixed(1)}`), '');
    const ticks = [lo, Math.round((lo + hi) / 2), hi].map((v) => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" class="tr-grid"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end" class="tr-tick">${v}%</text>`).join('');
    const every = Math.max(1, Math.ceil(dates.length / (W < 500 ? 4 : 7)));
    const xl = dates.map((d, i) => (i % every === 0 ? `<text x="${x(i)}" y="${H - 6}" text-anchor="middle" class="tr-tick">${d.slice(2, 4)}.${Number(d.slice(5, 7))}</text>` : '')).join('');
    host.innerHTML = `<div class="po-chart"><svg viewBox="0 0 ${W} ${H}" class="trend" role="img" aria-label="${esc(series.map((s) => `${s.name} 최근 ${pct(s.vals[s.vals.length - 1])}`).join(', '))}">${ticks}${xl}
      ${series.map((s) => `<path d="${path(s.vals)}" fill="none" stroke="${s.color}" stroke-width="2.5" stroke-linejoin="round"/>`).join('')}
      <line class="po-cross" x1="0" x2="0" y1="${T}" y2="${H - B}" visibility="hidden"/>
      ${series.map((s, k) => `<circle class="po-pt" data-k="${k}" r="4" fill="${s.color}" visibility="hidden"/>`).join('')}
      <rect x="${L}" y="0" width="${W - L - R}" height="${H}" fill="transparent" class="po-hit"/></svg>
      <div class="po-tip" hidden></div></div>`;
    const svg = host.querySelector('svg'), tip = host.querySelector('.po-tip'), cross = host.querySelector('.po-cross');
    const show = (i) => {
      cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); cross.setAttribute('visibility', 'visible');
      host.querySelectorAll('.po-pt').forEach((c) => { const v = series[c.dataset.k].vals[i]; if (v === null || v === undefined) c.setAttribute('visibility', 'hidden'); else { c.setAttribute('cx', x(i)); c.setAttribute('cy', y(v)); c.setAttribute('visibility', 'visible'); } });
      tip.hidden = false;
      tip.innerHTML = `<b>${kdate(dates[i])} 조사</b>${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)} <b class="num">${pct(s.vals[i])}</b></span>`).join('')}`;
      const left = (x(i) / W) * 100;
      tip.style.left = `${Math.min(Math.max(left, 18), 82)}%`;
    };
    const pick = (ev) => { const r = svg.getBoundingClientRect(); const px = ((ev.clientX - r.left) / r.width) * W; show(Math.max(0, Math.min(dates.length - 1, Math.round(((px - L) / (W - L - R)) * (dates.length - 1))))); };
    svg.addEventListener('pointermove', pick); svg.addEventListener('pointerdown', pick);
    svg.addEventListener('pointerleave', () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); host.querySelectorAll('.po-pt').forEach((c) => c.setAttribute('visibility', 'hidden')); });
  }
  const rangeTabs = (id) => `<div class="tabs" role="tablist" data-for="${id}">${RANGES.map(([k, l]) => `<button type="button" class="tab" role="tab" data-r="${k}" aria-selected="${st.range === k}">${l}</button>`).join('')}</div>`;
  const delta = (a, b) => (a === null || b === null || a === undefined || b === undefined ? '' : a === b ? '전주와 같음' : `전주 ${a > b ? '▲' : '▼'}${Math.abs(a - b)}%p`);

  function kpis() {
    const P = D.president, last = P[P.length - 1], prev = P[P.length - 2] || [];
    const party = D.parties.length ? D.parties[D.parties.length - 1][1] : {};
    const pprev = D.parties.length > 1 ? D.parties[D.parties.length - 2][1] : {};
    const top = D.party_names.filter((n) => n !== '무당층').slice(0, 2);
    const card = (label, value, meta, dot) => `<div class="po-kpi"><span class="po-kl">${dot ? `<i class="dot-key" style="background:${dot}"></i>` : ''}${label}</span><b class="num">${value}</b><small>${meta}</small></div>`;
    $('po-kpis').innerHTML = card('대통령 직무 긍정', pct(last && last[1]), `부정 ${pct(last && last[2])} · ${delta(last && last[1], prev[1])}`)
      + (D.blackout ? card('정당 지지도', '–', '선거일 전 6일간 공표 금지') : top.map((n) => card(esc(n), pct(party[n]), delta(party[n], pprev[n]), partyColor(n))).join(''));
  }

  function charts() {
    const all = [];
    D.president.forEach((r, i) => { if (i && r[3] !== D.president[i - 1][3]) all.push([r[0], null, null, '']); all.push(r); });
    const P = sliceRange(all);
    $('po-pres').innerHTML = `<div class="card-head"><div><h2 class="card-title">대통령 직무 평가</h2><p class="card-sub">매주 · 그래프를 누르거나 올리면 그 주의 값 · 끊긴 구간은 대통령 교체·직무정지 기간</p></div>${rangeTabs('pres')}</div><div id="po-pres-chart"></div>
      <div class="legend"><span><i style="background:var(--pl-done)"></i>잘하고 있다</span><span><i style="background:var(--pl-late)"></i>잘못하고 있다</span></div>`;
    lineChart($('po-pres-chart'), { dates: P.map((r) => r[0]), series: [{ name: '잘하고 있다', color: 'var(--pl-done)', vals: P.map((r) => r[1]) }, { name: '잘못하고 있다', color: 'var(--pl-late)', vals: P.map((r) => r[2]) }] });
    if (D.blackout || !D.parties.length) {
      $('po-party').innerHTML = '<h2 class="card-title">정당 지지도</h2><p class="muted">선거일 전 6일간은 정당 지지도를 공표할 수 없어 표시하지 않습니다.</p>';
    } else {
      if (!st.parties) st.parties = new Set([...D.party_names.filter((n) => n !== '무당층').slice(0, 2), '무당층']);
      const rows = sliceRange(D.parties);
      const on = D.party_names.filter((n) => st.parties.has(n));
      const vals = rows.flatMap((r) => on.map((n) => r[1][n]).filter((v) => v !== undefined));
      const hi = Math.min(100, Math.ceil((Math.max(10, ...vals) + 5) / 10) * 10);
      $('po-party').innerHTML = `<div class="card-head"><div><h2 class="card-title">정당 지지도</h2><p class="card-sub">매주 · 정당을 눌러 켜고 끄기</p></div>${rangeTabs('party')}</div><div id="po-party-chart"></div>
        <div class="chips po-pick">${D.party_names.map((n) => `<button type="button" class="chip${st.parties.has(n) ? ' on' : ''}" data-p="${esc(n)}" aria-pressed="${st.parties.has(n)}"><i class="dot-key" style="background:${n === '무당층' ? 'var(--text-3)' : partyColor(n)}"></i>${esc(n)}</button>`).join('')}</div>`;
      lineChart($('po-party-chart'), { dates: rows.map((r) => r[0]), hi, series: on.map((n) => ({ name: n, color: n === '무당층' ? 'var(--text-3)' : partyColor(n), vals: rows.map((r) => (r[1][n] === undefined ? null : r[1][n])) })) });
      $('po-party').querySelectorAll('.po-pick .chip').forEach((b) => b.addEventListener('click', () => {
        const n = b.dataset.p;
        if (st.parties.has(n)) { if (st.parties.size > 1) st.parties.delete(n); } else st.parties.add(n);
        charts();
      }));
    }
    document.querySelectorAll('.tabs[data-for] .tab').forEach((b) => b.addEventListener('click', () => { st.range = b.dataset.r; charts(); }));
  }

  // one question: a single 100% bar split into the answers, labels underneath
  const SHADE = ['#26313d', '#5d6977', '#98a2ad', '#cdd3d9', '#e7eaed'];
  function topicCard(t) {
    const tot = t.results.reduce((a, r) => a + r.pct, 0) || 100;
    return `<article class="po-item">
      <div class="po-head"><span class="po-cat-tag">${esc(t.category)}</span><span class="muted num">${kdate(t.date)}</span></div>
      <h3>${esc(t.title)}</h3>
      <div class="po-stack" role="img" aria-label="${esc(t.results.map((r) => `${r.label} ${r.pct}%`).join(', '))}">${t.results.map((r, i) => `<span style="flex:${r.pct};background:${SHADE[Math.min(i, 4)]};color:${i < 2 ? '#fff' : '#26313d'}">${(r.pct / tot) > 0.09 ? `${r.pct}%` : ''}</span>`).join('')}</div>
      <div class="po-keys">${t.results.map((r, i) => `<span><i style="background:${SHADE[Math.min(i, 4)]}"></i>${esc(r.label)} <b class="num">${r.pct}%</b></span>`).join('')}</div>
      <p class="po-foot">${esc(t.question)} · <a href="${esc(/^https?:/.test(t.url) ? t.url : '#')}" target="_blank" rel="noopener">원문${t.no ? ` 제${t.no}호` : ''}</a></p>
    </article>`;
  }

  function topics() {
    const q = st.q.replace(/\s+/g, '');
    const counts = {};
    D.topics.forEach((t) => { counts[t.category] = (counts[t.category] || 0) + 1; });
    const cats = Object.keys(counts).sort((a, b) => counts[b] - counts[a]);
    $('po-cats').innerHTML = ['', ...cats].map((c) => `<button type="button" class="chip po-cat${st.cat === c ? ' on' : ''}" data-c="${esc(c)}">${c ? `${esc(c)} <small>${counts[c]}</small>` : '전체'}</button>`).join('');
    const rows = D.topics.filter((t) => (!st.cat || t.category === st.cat) && (!q || (t.title + t.question).replace(/\s+/g, '').includes(q)));
    $('po-sub').textContent = `매주 새 질문 · 지금까지 ${num(D.topics.length)}개 · 최신 순`;
    $('po-topics').innerHTML = rows.length ? rows.slice((st.p - 1) * PAGE, st.p * PAGE).map(topicCard).join('') : '<p class="muted">해당하는 조사가 없습니다.</p>';
    $('po-cats').querySelectorAll('.po-cat').forEach((b) => b.addEventListener('click', () => { st.cat = b.dataset.c; st.p = 1; topics(); }));
    pager($('po-more'), { total: rows.length, page: st.p, size: PAGE, anchor: $('po-topics-card'), onGo: (p) => { st.p = p; topics(); } });
  }

  fetch('/poll-data.json').then((r) => (r.ok ? r.json() : Promise.reject(new Error('여론조사 데이터를 불러오지 못했습니다')))).then((d) => {
    D = d;
    if (!D.weeks) { $('meta').textContent = '여론조사 자료를 모으는 중입니다. 잠시 후 다시 확인해 주세요.'; ['po-pres', 'po-party', 'po-topics-card'].forEach((id) => { $(id).hidden = true; }); return; }
    const L = D.latest;
    $('meta').textContent = `한국갤럽 주간 조사 · 최근 ${kdate(L.period_start)}~${kdate(L.period_end)} · 매주 금요일 갱신`;
    $('po-info').textContent = `조사기관 ${L.source} · 의뢰 ${L.sponsor} · 조사방법 ${L.method} · 전국 만 18세 이상 ${num(L.sample)}명 · 표본오차 ${String(L.margin).replace(/\s*\(95% 신뢰수준\)/, '')}(95% 신뢰수준) · 응답률 ${String(L.response_rate).replace(/\(.*\)/, '').trim()} · 최근 조사 기준`;
    kpis();
    charts();
    topics();
    let t0;
    window.addEventListener('resize', () => { clearTimeout(t0); t0 = setTimeout(charts, 200); });
    $('po-q').addEventListener('input', (e) => { st.q = e.target.value; st.p = 1; topics(); });
  }).catch((e) => { $('po-kpis').innerHTML = `<div class="card error">${esc(e.message)}</div>`; });
})();
