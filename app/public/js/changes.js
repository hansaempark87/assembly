// /changes — laws the plenary passed that touch daily life, as plain cards
// (public/life-data.json, built from pipeline/lifelaw.py).
(function () {
  const { esc, num } = window.NA;
  const $ = (id) => document.getElementById(id);
  const PAGE = 20;
  const state = { topic: '', q: '', wide: false, shown: PAGE };
  let D = null;

  const md = (iso) => { const [, m, d] = iso.split('-').map(Number); return `${m}월 ${d}일`; };
  const ym = (iso) => { const [y, m] = iso.split('-').map(Number); return `${y}년 ${m}월`; };

  function filtered() {
    const q = state.q.trim();
    return D.items.filter((x) => (!state.topic || x.topic === state.topic) && (!state.wide || x.life === 2) &&
      (!q || [x.title, x.who, x.law, x.topic, ...x.ch.map((c) => `${c.b} ${c.a}`)].join(' ').includes(q)));
  }

  function card(x) {
    const rows = x.ch.map((c) => `<li>${c.b ? `<span class="lf-step"><b class="lf-now">지금</b><span>${esc(c.b)}</span></span>` : ''}
        <span class="lf-step"><b class="lf-next">앞으로</b><span>${esc(c.a)}</span></span></li>`).join('');
    return `<article class="card lf-card" id="L${esc(x.no)}">
      <div class="lf-top"><span class="lf-topic">${esc(x.topic)}</span><span class="lf-date">${md(x.date)} 국회 통과</span>
        ${x.when ? `<span class="lf-when">시행 ${esc(x.when)}</span>` : ''}</div>
      <h3 class="lf-title">${esc(x.title)}</h3>
      ${x.who ? `<p class="lf-who"><span>대상</span>${esc(x.who)}</p>` : ''}
      ${rows ? `<ul class="lf-ch">${rows}</ul>` : ''}
      <div class="lf-foot">
        <span class="lf-law">${esc(x.law)}</span>
        <span class="lf-acts">
          <a href="/vote?id=${encodeURIComponent(x.id)}">찬성 ${num(x.y)} · 반대 ${num(x.n)} · 표결 보기</a>
          <button type="button" class="lf-share" data-no="${esc(x.no)}" aria-label="이 카드 링크 복사">공유</button>
        </span>
      </div>
    </article>`;
  }

  function renderTopics() {
    const count = {};
    D.items.forEach((x) => { if (!state.wide || x.life === 2) count[x.topic] = (count[x.topic] || 0) + 1; });
    const total = Object.values(count).reduce((a, b) => a + b, 0);
    const order = Object.keys(count).sort((a, b) => (a === '기타') - (b === '기타') || count[b] - count[a]);
    $('lf-topics').innerHTML = [['', '전체', total], ...order.map((t) => [t, t, count[t]])]
      .map(([k, l, n]) => `<button type="button" class="chip${state.topic === k ? ' on' : ''}" data-t="${esc(k)}" aria-pressed="${state.topic === k}">${esc(l)} <b class="num">${num(n)}</b></button>`).join('');
  }

  function renderList() {
    const list = filtered();
    if (!list.length) {
      $('lf-list').innerHTML = `<div class="card lf-empty">${D.items.length ? '조건에 맞는 법이 없습니다. 분야나 검색어를 바꿔 보세요.' : '법 내용을 정리하고 있습니다. 매일 아침 새로 통과한 법이 더해집니다.'}</div>`;
      $('lf-more').innerHTML = '';
      return;
    }
    const part = list.slice(0, state.shown);
    let html = '';
    let month = '';
    part.forEach((x) => {
      const m = x.date.slice(0, 7);
      if (m !== month) {
        month = m;
        const n = list.filter((y) => y.date.slice(0, 7) === m).length;
        html += `<h2 class="lf-month">${ym(x.date)} <span class="muted num">${num(n)}건</span></h2>`;
      }
      html += card(x);
    });
    $('lf-list').innerHTML = html;
    $('lf-more').innerHTML = list.length > state.shown
      ? `<button type="button" class="btn" id="lf-next">더 보기 (${num(list.length - state.shown)}건 남음)</button>` : '';
  }

  function render() { renderTopics(); renderList(); }

  function openHash() {
    const no = decodeURIComponent(window.location.hash.replace(/^#L/, ''));
    if (!no || no === window.location.hash) return;
    const i = D.items.findIndex((x) => x.no === no);
    if (i < 0) return;
    Object.assign(state, { topic: '', q: '', wide: false, shown: Math.max(PAGE, i + 1) });
    $('lf-q').value = '';
    $('lf-wide').checked = false;
    render();
    const el = $(`L${no}`);
    if (el) { el.classList.add('lf-hit'); el.scrollIntoView({ block: 'center' }); }
  }

  async function copy(no, btn) {
    const url = `${window.location.origin}/changes#L${no}`;
    const x = D.items.find((y) => y.no === no);
    try {
      if (navigator.share) { await navigator.share({ title: x ? x.title : '바뀌는 법', text: x ? `${x.title} — 일하는 국회` : '', url }); return; }
      await navigator.clipboard.writeText(url);
      btn.textContent = '복사됨';
      setTimeout(() => { btn.textContent = '공유'; }, 1500);
    } catch (_) { /* cancelled or blocked */ }
  }

  function bind() {
    $('lf-topics').addEventListener('click', (e) => {
      const b = e.target.closest('[data-t]');
      if (!b) return;
      state.topic = b.dataset.t;
      state.shown = PAGE;
      render();
    });
    let t;
    $('lf-q').addEventListener('input', (e) => {
      clearTimeout(t);
      t = setTimeout(() => { state.q = e.target.value; state.shown = PAGE; renderList(); }, 150);
    });
    $('lf-wide').addEventListener('change', (e) => {
      state.wide = e.target.checked;
      state.shown = PAGE;
      if (state.topic && !D.items.some((x) => x.topic === state.topic && (!state.wide || x.life === 2))) state.topic = '';
      render();
    });
    $('lf-more').addEventListener('click', (e) => {
      if (e.target.id !== 'lf-next') return;
      state.shown += PAGE;
      renderList();
    });
    $('lf-list').addEventListener('click', (e) => {
      const b = e.target.closest('.lf-share');
      if (b) copy(b.dataset.no, b);
    });
    window.addEventListener('hashchange', openHash);
  }

  fetch('/life-data.json').then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status)))).then((d) => {
    D = d;
    const wide = d.items.filter((x) => x.life === 2).length;
    $('meta').textContent = d.last
      ? `최근 본회의 ${md(d.last)} · 통과한 법 ${num(d.passed)}건 중 생활 법 ${num(d.items.length)}건 (많은 사람에게 해당 ${num(wide)}건)`
      : '';
    bind();
    render();
    openHash();
  }).catch(() => {
    $('lf-list').innerHTML = '<div class="card error">자료를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.</div>';
  });
})();
