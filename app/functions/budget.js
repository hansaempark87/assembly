// GET /budget — budget total and areas rendered on the server for crawlers.
import { esc, setHtml } from '../lib/seo.js';

export async function onRequestGet({ env, request, next }) {
  const res = await next();
  if (!res.headers.get('content-type')?.includes('text/html')) return res;
  let d;
  try {
    const r = await env.ASSETS.fetch(new URL('/budget-data.json', request.url));
    if (!r.ok) return res;
    d = await r.json();
  } catch {
    return res;
  }
  const t = d.total;
  const cards = `<div class="card ec-card"><div class="ec-q">${d.year}년 나라 예산</div><div class="ec-big">${t.final}조 원</div><div class="ec-when">${esc(t.passed)} 국회 통과 · ${d.year - 1}년보다 ${d.growth}% 증가</div></div>`;
  const list = d.areas.map((a) => `<p>${esc(a.icon)} ${esc(a.plain)}(${esc(a.name)}): ${a.amount}조 원, ${d.year - 1}년보다 ${a.chg}% 증가</p>`).join('');
  return new HTMLRewriter().on('#bd-cards', setHtml(cards)).on('#bd-list', setHtml(list)).transform(res);
}
