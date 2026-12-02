// GET /economy — headline figures rendered on the server for crawlers.
import { esc, setHtml } from '../lib/seo.js';

const last = (pts) => (pts && pts.length ? pts[pts.length - 1] : null);
const label = (t) => (/Q/.test(t) ? `${t.slice(0, 4)}년 ${t.slice(5)}분기` : t.length === 6 ? `${t.slice(0, 4)}년 ${Number(t.slice(4))}월` : `${t}년`);
const sgn = (v) => `${v > 0 ? '+' : ''}${v}%`;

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
  if (!d.ready) return res;
  const rows = [
    ['경제성장률(실질, 1년 전 대비)', last(d.vs && d.vs.gdp), sgn],
    ['가구당 실질 처분가능소득(1년 전 대비)', last(d.vs && d.vs.hh_rdi), sgn],
    ['소비자물가(1년 전 대비)', last(d.prices && d.prices.cpi), sgn],
    ['고용률', last(d.jobs && d.jobs.rate), (v) => `${v}%`],
    ['기준금리', last(d.housing && d.housing.base), (v) => `${v}%`],
  ].filter(([, p]) => p);
  const html = rows.map(([l, p, f]) => `<div class="po-kpi"><span class="po-kl">${esc(l)}</span><b class="num">${esc(f(p[1]))}</b><small>${esc(label(p[0]))}</small></div>`).join('');
  return new HTMLRewriter().on('#ec-kpis', setHtml(html)).transform(res);
}
