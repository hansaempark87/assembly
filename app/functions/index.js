// GET / — the dashboard shell with its headline figures filled in on the
// server, so crawlers see the same numbers and the week's summary before the
// client script runs.
import { loadAll, homeKpis, setHtml, setText, esc } from '../lib/seo.js';
import { run } from '../lib/scoring.js';

const md = (iso) => { const [, m, d] = iso.split('-').map(Number); return `${m}월 ${d}일`; };

function weeklyHtml(w) {
  const v = w.votes, b = w.bills, g = w.grades;
  const parts = [];
  parts.push(v.total ? `<p>본회의 표결 ${v.total}건(여야 대립 ${v.clash}건 · 만장일치 ${v.unanimous}건)이 있었습니다.</p>` : '<p>이번 주에는 본회의 표결이 없었습니다.</p>');
  parts.push(`<p>의원이 대표발의한 법안 ${b.proposed}건이 새로 들어왔고, 법안 반영은 ${b.passed + b.alt}건(가결 ${b.passed} · 대안반영 ${b.alt})입니다.</p>`);
  if (v.highlights && v.highlights.length) parts.push(`<ul>${v.highlights.map((x) => `<li><a href="/vote?id=${encodeURIComponent(x.id)}">${esc(x.name)}</a> · 찬성 ${x.counts[0]} · 반대 ${x.counts[1]} · ${esc(x.result || '')}</li>`).join('')}</ul>`);
  const moved = [...g.up.map((x) => `${esc(x.name)}(${esc(x.from)}→${esc(x.to)})`), ...g.down.map((x) => `${esc(x.name)}(${esc(x.from)}→${esc(x.to)})`)];
  if (moved.length) parts.push(`<p>등급이 바뀐 의원: ${moved.join(', ')}</p>`);
  return parts.join('');
}

export async function onRequestGet({ env, request, next }) {
  const res = await next();
  if (!res.headers.get('content-type')?.includes('text/html')) return res;
  const members = loadAll();
  const evaluated = members.filter((m) => m.eligible).length;
  let w = null;
  try {
    const r = await env.ASSETS.fetch(new URL('/weekly.json', request.url));
    if (r.ok) w = await r.json();
  } catch { /* the client fills it in */ }
  let rw = new HTMLRewriter()
    .on('#run-info', setText(`${run.data_as_of} 기준 · 제22대 국회의원 ${members.length}명 중 ${evaluated}명 평가`))
    .on('#kpis', setHtml(homeKpis(members)));
  if (w) {
    rw = rw.on('#weekly-sub', setText(`최근 일주일(${md(w.since)} 이후) 새로 들어온 기록`))
      .on('#weekly', setHtml(weeklyHtml(w)));
  }
  return rw.transform(res);
}
