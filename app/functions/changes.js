// GET /changes — the newest daily-life law cards rendered on the server for crawlers.
import { esc, setHtml, setText } from '../lib/seo.js';

export async function onRequestGet({ env, request, next }) {
  const res = await next();
  if (!res.headers.get('content-type')?.includes('text/html')) return res;
  let d;
  try {
    const r = await env.ASSETS.fetch(new URL('/life-data.json', request.url));
    if (!r.ok) return res;
    d = await r.json();
  } catch {
    return res;
  }
  if (!d.items || !d.items.length) return res;
  const md = (iso) => { const [, m, day] = iso.split('-').map(Number); return `${m}월 ${day}일`; };
  const cards = d.items.slice(0, 30).map((x) => `<article class="card lf-card"><div class="lf-top"><span class="lf-topic">${esc(x.topic)}</span><span class="lf-date">${md(x.date)} 국회 통과</span></div>
    <h3 class="lf-title">${esc(x.title)}</h3>${x.who ? `<p class="lf-who"><span>대상</span>${esc(x.who)}</p>` : ''}
    <ul class="lf-ch">${x.ch.map((c) => `<li>${c.b ? `<span class="lf-step"><b class="lf-now">지금</b><span>${esc(c.b)}</span></span>` : ''}<span class="lf-step"><b class="lf-next">앞으로</b><span>${esc(c.a)}</span></span></li>`).join('')}</ul>
    <div class="lf-foot"><span class="lf-law">${esc(x.law)}</span></div></article>`).join('');
  return new HTMLRewriter()
    .on('#meta', setText(`최근 본회의 ${md(d.last)} · 통과한 법 ${d.passed}건 중 생활 법 ${d.items.length}건`))
    .on('#lf-list', setHtml(cards))
    .transform(res);
}
