/**
 * ato hub sync — Cloudflare Worker
 *
 * Stores the hub's data as one JSON document in Workers KV so the phone and
 * the mini PC see the same thing.
 *
 * Needs, in the Cloudflare dashboard (Settings → Variables and Secrets / Bindings):
 *   HUB        KV namespace binding
 *   HUB_TOKEN  secret — the sync key generated in the hub's settings
 *
 * API (all calls need  Authorization: Bearer <HUB_TOKEN>):
 *   GET  /data  → { data, rev, updatedAt }        (data is null until the first save)
 *   PUT  /data  ← { data, baseRev, by }
 *               → 200 { rev, updatedAt }           saved
 *               → 409 { data, rev, updatedAt }     someone saved first: merge and retry
 *
 *   POST /reminders ← sent by the "hub reminders" iPhone Shortcut. Body is JSON {"text": "..."}
 *                     (or the same text as a plain body): one open reminder per line,
 *                        list name || title || due date (ISO 8601, may be empty)
 *                   → 200 { lists, count, updatedAt }
 *   GET  /reminders → { lists: [{ name, items: [{ title, due }] }], count, updatedAt }
 *                     (updatedAt is null until the Shortcut first runs)
 *
 * Reminders are kept under their own KV key, apart from the hub data, so they
 * never clash with the phone or the mini PC saving.
 */

const ALLOWED_ORIGINS = ['https://andyami.github.io'];
const KEY = 'hub';
const MAX_BYTES = 2 * 1024 * 1024;
const REM_KEY = 'reminders';
const REM_MAX_BYTES = 256 * 1024;
const REM_MAX_ITEMS = 500;

function cors(origin) {
  const ok = ALLOWED_ORIGINS.includes(origin);
  return {
    'Access-Control-Allow-Origin': ok ? origin : ALLOWED_ORIGINS[0],
    'Access-Control-Allow-Methods': 'GET, PUT, POST, OPTIONS',
    'Access-Control-Allow-Headers': 'Authorization, Content-Type',
    'Access-Control-Max-Age': '86400',
    'Vary': 'Origin'
  };
}

function json(body, status, origin) {
  return new Response(JSON.stringify(body), {
    status,
    headers: Object.assign({ 'Content-Type': 'application/json', 'Cache-Control': 'no-store' }, cors(origin))
  });
}

function sameToken(a, b) {
  if (typeof a !== 'string' || typeof b !== 'string' || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

// "list || title || due" lines → [{ name, items: [{ title, due }] }], lists in the order they first appear
function parseReminders(text) {
  const lists = [], byName = {};
  let count = 0;
  String(text).split(/\r?\n/).forEach(function (line) {
    if (count >= REM_MAX_ITEMS) return;
    const parts = line.split('||').map(function (x) { return x.trim(); });
    if (parts.length < 2 || !parts[1]) return;
    const name = parts[0].slice(0, 60) || 'reminders';
    const due = (parts[2] || '').slice(0, 40);
    if (!byName[name]) { byName[name] = { name: name, items: [] }; lists.push(byName[name]); }
    byName[name].items.push({ title: parts[1].slice(0, 200), due: due });
    count++;
  });
  return { lists: lists, count: count };
}

export default {
  async fetch(request, env) {
    const origin = request.headers.get('Origin') || '';
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors(origin) });

    const url = new URL(request.url);
    if (url.pathname !== '/data' && url.pathname !== '/reminders') return json({ error: 'not found' }, 404, origin);

    if (!env.HUB || !env.HUB_TOKEN || env.HUB_TOKEN.length < 24) {
      return json({ error: 'worker not set up: add the HUB binding and HUB_TOKEN secret' }, 500, origin);
    }
    const auth = request.headers.get('Authorization') || '';
    const token = auth.startsWith('Bearer ') ? auth.slice(7) : '';
    if (!sameToken(token, env.HUB_TOKEN)) return json({ error: 'wrong sync key' }, 401, origin);

    if (url.pathname === '/reminders') {
      if (request.method === 'GET') {
        const rem = (await env.HUB.get(REM_KEY, 'json')) || { lists: [], count: 0, updatedAt: null };
        return json(rem, 200, origin);
      }
      if (request.method === 'POST' || request.method === 'PUT') {
        const raw = await request.text();
        if (raw.length > REM_MAX_BYTES) return json({ error: 'too large' }, 413, origin);
        let text = raw;
        try { const b = JSON.parse(raw); if (b && typeof b.text === 'string') text = b.text; } catch (e) { /* plain text body */ }
        const rem = parseReminders(text);
        rem.updatedAt = new Date().toISOString();
        await env.HUB.put(REM_KEY, JSON.stringify(rem));
        return json(rem, 200, origin);
      }
      return json({ error: 'method not allowed' }, 405, origin);
    }

    const stored = (await env.HUB.get(KEY, 'json')) || { data: null, rev: 0, updatedAt: null };

    if (request.method === 'GET') return json(stored, 200, origin);

    if (request.method === 'PUT') {
      const text = await request.text();
      if (text.length > MAX_BYTES) return json({ error: 'too large' }, 413, origin);
      let body;
      try { body = JSON.parse(text); } catch (e) { return json({ error: 'bad json' }, 400, origin); }
      if (!body || typeof body.data !== 'object' || body.data === null || body.data.version !== 1) {
        return json({ error: 'not hub data' }, 400, origin);
      }
      if ((Number(body.baseRev) || 0) !== stored.rev) return json(stored, 409, origin);
      const next = {
        data: body.data,
        rev: stored.rev + 1,
        updatedAt: new Date().toISOString(),
        by: String(body.by || '').slice(0, 40)
      };
      await env.HUB.put(KEY, JSON.stringify(next));
      return json({ rev: next.rev, updatedAt: next.updatedAt }, 200, origin);
    }

    return json({ error: 'method not allowed' }, 405, origin);
  }
};
