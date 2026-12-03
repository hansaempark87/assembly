// GET /economy — the plain top cards rendered on the server for crawlers.
import { esc, setHtml } from '../lib/seo.js';

const label = (t) => (/Q/.test(t) ? `${t.slice(0, 4)}년 ${t.slice(5)}분기` : t.length === 6 ? `${t.slice(0, 4)}년 ${Number(t.slice(4))}월` : `${t}년`);

export async function onRequestGet({ env, request, next }) {
  const res = await next();
  if (!res.headers.get('content-type')?.includes('text/html')) return res;
  let d;
  try {
    const r = await env.ASSETS.fetch(new URL('/econ-data.json', request.url));
    if (!r.ok) return res;
    d = await r.json();
  } catch {
    return res;
  }
  if (!d.ready || !d.cards) return res;
  const html = d.cards.map((c) => {
    const what = c.change === null || c.change === undefined ? c.value : `1년 전 같은 때보다 ${Math.abs(c.change)}${c.unit === '명' ? '명' : c.unit} ${c.words}${c.value ? ` · ${c.value}` : ''}`;
    return `<div class="card ec-card"><div class="ec-q">${esc(c.icon)} ${esc(c.q)}</div><div class="ec-big ec-big-t">${esc(what)}</div><div class="ec-meta"><span>${esc(label(c.period))} 기준</span></div></div>`;
  }).join('');
  return new HTMLRewriter().on('#ec-cards', setHtml(html)).transform(res);
}
