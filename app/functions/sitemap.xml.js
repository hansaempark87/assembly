// GET /sitemap.xml — static pages, the guide articles and one URL per member.
// Individual vote pages are left out (and marked noindex): they are mostly
// numbers, and AdSense counts thin pages against the site. Audit meeting
// summaries are machine-written and stay out too; weekly reports are in.
import { run, allMembers } from '../lib/scoring.js';

export const GUIDES = ['bill-process', 'vote', 'attendance', 'audit', 'lawmaker', 'committee', 'budget', 'party', 'polls', 'stats', 'petition', 'glossary'];

export async function onRequestGet({ env, request }) {
  const origin = new URL(request.url).origin;
  // weekly reports (public/report/index.json, written by pipeline/build.py); machine-written
  // audit meeting summaries are left out and served noindex
  let reports = [];
  try {
    const r = await env.ASSETS.fetch(new URL('/report/index.json', origin));
    if (r.ok) reports = (await r.json()).reports || [];
  } catch {
    reports = [];
  }
  const lastmod = (run.data_as_of || run.created_at).slice(0, 10);
  const urls = ['/', '/report/', '/members', '/pledges', '/polls', '/economy', '/budget', '/changes', '/guide/', '/audit', '/votes', '/laws', '/quiz', '/region', '/party', '/compare', '/method', '/notes', '/about', '/privacy', '/terms']
    .map((p) => [`${origin}${p}`, lastmod])
    .concat(GUIDES.map((g) => [`${origin}/guide/${g}`, lastmod]))
    .concat(reports.map((r) => [`${origin}/report/${r.slug}`, r.date]))
    .concat(allMembers().map((m) => [`${origin}/member?id=${encodeURIComponent(m.id)}`, lastmod]));
  const body =
    '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
    urls.map(([u, d]) => `  <url><loc>${u.replace(/&/g, '&amp;')}</loc><lastmod>${d}</lastmod></url>`).join('\n') +
    '\n</urlset>\n';
  return new Response(body, { headers: { 'content-type': 'application/xml; charset=utf-8' } });
}
