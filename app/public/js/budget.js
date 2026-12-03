// /budget — 내 세금 어디 가나: the national budget by area, in plain words (public/budget-data.json).
(function () {
  const { esc } = window.NA;
  const $ = (id) => document.getElementById(id);
  const jo = (v) => `${v.toLocaleString('ko-KR', { maximumFractionDigits: 1 })}조 원`;
  const eok = (v) => (v >= 10000 ? `${Math.floor(v / 10000)}조 ${(v % 10000).toLocaleString('ko-KR')}억 원` : `${v.toLocaleString('ko-KR')}억 원`);
  const md = (iso) => { const [y, m, d] = iso.split('-').map(Number); return `${y}년 ${m}월 ${d}일`; };

  function render(D) {
    const t = D.total, y = D.year;
    $('bd-lead').textContent = `${y}년 나라 예산을 쉬운 말로 보여 드려요. 분야를 누르면 자세히 볼 수 있어요.`;
    const card = (icon, label, big, small) => `<div class="card ec-card"><div class="ec-q"><span class="ec-ic" aria-hidden="true">${icon}</span>${label}</div><div class="ec-big">${big}</div><div class="ec-when">${small}</div></div>`;
    $('bd-cards').innerHTML = [
      card('💰', `${y}년 나라 예산`, jo(t.final), `${md(t.passed)} 국회 통과`),
      card('📈', `${y - 1}년보다`, `<span class="ec-arrow">▲</span>${D.growth}%`, `${jo(t.prev)} → ${jo(t.final)}`),
      card('📅', '하루로 치면', eok(D.per_day), '1년 365일로 나눈 값'),
      card('🏛', '국회에서 바뀐 금액', `<span class="ec-arrow">▲</span>${jo(Math.round((t.final - t.proposal) * 10) / 10)}`, `정부안 ${jo(t.proposal)}에서`),
    ].join('');

    $('bd-basis').textContent = `${D.areas_basis}`;
    const max = Math.max(...D.areas.map((a) => a.amount));
    $('bd-list').innerHTML = D.areas.map((a) => `<details class="bd-row">
      <summary>
        <span class="bd-ic" aria-hidden="true">${a.icon}</span>
        <span class="bd-name">${esc(a.plain)}</span>
        <span class="bd-bar"><i style="width:${(a.amount / max) * 100}%"></i></span>
        <span class="bd-amt num">${jo(a.amount)}</span>
        <span class="bd-chg num">▲${a.chg}%</span>
      </summary>
      <div class="bd-more">
        <p><b>${esc(a.name)}</b> 분야 · 전체 예산의 약 ${a.share}%</p>
        <p>${y - 1}년보다 <b>${a.chg}%</b> 늘었어요. 하루로 치면 <b>${eok(a.per_day)}</b>이에요.</p>
        ${a.final ? `<p>국회 확정 금액: <b>${jo(a.final)}</b></p>` : '<p class="muted">국회 확정 금액은 정부 발표 후 반영합니다.</p>'}
      </div>
    </details>`).join('');

    const src = [...t.sources, ...D.area_sources];
    $('bd-src').innerHTML = `<ul class="bd-srcs">${src.map((s) => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.label)}</a></li>`).join('')}</ul>
      <p class="ec-note">총액(${jo(t.final)})과 국회 표결 결과(찬성 ${t.vote.yes}명 · 반대 ${t.vote.no}명 · 기권 ${t.vote.abstain}명)는 ${md(t.passed)} 국회 통과 기준입니다. 분야별 금액은 정부가 국회에 낸 안(정부안) 기준이고, 국회 심사로 바뀐 분야별 최종 금액은 정부가 발표하면 바꿔 넣습니다. 분야 금액은 공식 발표 그대로 옮겼으며, 분야끼리 일부 겹치는 부분이 있어 모두 더하면 총액과 조금 다릅니다. 나라 빚 비율(국내총생산 대비)은 정부안 ${t.debt_ratio.proposal}%에서 국회 확정 ${t.debt_ratio.final}%입니다.</p>`;
  }

  fetch('/budget-data.json').then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status)))).then(render)
    .catch((e) => { console.error(e); $('bd-cards').innerHTML = '<div class="card error">자료를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.</div>'; });
})();
