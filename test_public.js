#!/usr/bin/env node
// test_public.js (T-0689 part 1): nothing answers someone who is NOT signed in unless public-register.js names it.
//
// 1. The register itself: every line is well formed, every file it names is there, and every file of public/ has a line.
// 2. The list of addresses to ask is made from the code: every quoted text that begins with a slash in server.js and
//    accounts.js, every route of permissions.js, the sample requests test_permissions.js keeps for routes written as a
//    pattern, the samples of the register, and every file and folder of the whole tree by its path, by its bare name and
//    under a made-up folder. A route written as a pattern or a prefix that no asked address fits fails here, so a new
//    one cannot hide from the list.
// 3. Three private copies of the server are started WITHOUT test hooks, as in production: the hosted setup, a self-hosted
//    one, and the single board (no accounts, one shared password). Every address is asked with GET, POST, PUT, PATCH and
//    DELETE, with no cookie and no key. An answer that is not one of the three fixed refusals must be covered by a line of the
//    register; for a line of kind "file" or "static" the bytes must be exactly the file's.
// 4. On the hosted setup every line of the register must still answer, so the register cannot keep lines for addresses
//    that are gone; and every door, link, redirect and built line must give the status written down for a request with
//    nothing in it.
// What this cannot see is said at the end of the file.
// Zero dependencies. Run: node test_public.js   (exit 0 = all green). test_isolation.js runs it too.
//
// SPDX-License-Identifier: FSL-1.1-ALv2
// Copyright (C) 2026 GhostPort Technologies
'use strict';
const { spawn } = require('child_process');
const fs = require('fs'); const os = require('os'); const path = require('path');
const RUN_TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'chamber-testrun-')); process.env.TMPDIR = RUN_TMP;
process.on('exit', () => { try { fs.rmSync(RUN_TMP, { recursive: true, force: true }); } catch {} });
const APP = __dirname;
const { ROWS, KINDS, fits, rowsFor } = require('./public-register.js');
const perm = require('./permissions.js');

let pass = 0, fail = 0;
function check(name, ok, detail = '') { if (ok) { pass++; } else { fail++; console.log(`  FAIL ${name} ${detail}`); } }
const METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'];
const ROUTE_FILES = ['server.js', 'accounts.js'];                           // the only two files that look at the address of a request
const SERVED_FROM = ['public/', 'public/legal/', 'agent/'];                 // a "file" line may name a file in one of these folders only
const read = rel => fs.readFileSync(path.join(APP, rel));
const fileBytes = new Map();
const bytesOf = rel => { if (!fileBytes.has(rel)) { let b = null; try { b = read(rel); } catch {} fileBytes.set(rel, b); } return fileBytes.get(rel); };

// -- what counts as a refusal: the three fixed answers that hand out nothing --------------------------------------------
const NOT_FOUND = bytesOf('public/404.html');
const REFUSALS = ['{"error":"authentication required"}', '{"error":"not signed in"}'];
function refused(a) {
  if (a.status === 401) return REFUSALS.includes(a.body.toString('utf8'));
  if (a.status === 404) return !!NOT_FOUND && a.body.equals(NOT_FOUND);
  return false;
}
// The line of the register that covers an answer, or null. A "file" or "static" line covers only its own file's bytes; a
// "redirect" line only a redirect to the address it names.
function coveredBy(a) {
  for (const r of rowsFor(a.method, a.path)) {
    if (r[2] === 'file' || r[2] === 'static') { const b = bytesOf(r[3]); if (a.status === 200 && b && a.body.equals(b)) return r; continue; }
    if (r[2] === 'redirect') { if (a.status >= 300 && a.status < 400 && a.location === r[3] && !a.body.length) return r; continue; }
    return r;
  }
  return null;
}

// -- the addresses to ask, from the code ---------------------------------------------------------------------------------
// Every quoted text that begins with a slash. More than the routes (a file name, a link in a mail): a wrong guess gets
// "Page not found" and costs nothing.
function quotedPaths(src) {
  const out = [];
  for (const line of src.split('\n')) {
    if (/^\s*\/\//.test(line)) continue;
    for (const mm of line.matchAll(/['"`](\/[A-Za-z0-9_.\/:~-]*)['"`]/g)) if (mm[1].length < 80 && !mm[1].startsWith('//')) out.push(mm[1]);
  }
  return out;
}
// The routes written as a pattern anchored at a slash, p.match(/^\/.../) or /^\/.../.test(p): the same reading as in
// test_permissions.js (also with a / inside a [...] class).
const patternRoutes = line => [...line.matchAll(/(?:url\.pathname|\bp)\.match\((\/\^(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^\/\\\n\[])*\/[a-z]*)\)/g)].map(mm => mm[1])
  .concat([...line.matchAll(/(\/\^(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^\/\\\n\[])*\/[a-z]*)\.(?:test|exec)\((?:url\.pathname|p)\)/g)].map(mm => mm[1]));
const prefixRoutes = line => [...line.matchAll(/(?:url\.pathname|\bp)\.startsWith\('(\/[^']*)'\)/g)].map(mm => mm[1]);
const toRegExp = lit => { const i = lit.lastIndexOf('/'); return new RegExp(lit.slice(1, i), lit.slice(i + 1)); };
function codePatterns() {
  const pats = [], pres = [];
  for (const file of ROUTE_FILES) for (const line of read(file).toString('utf8').split('\n')) {
    if (/^\s*\/\//.test(line)) continue;
    for (const lit of patternRoutes(line)) if (/^\/\^\\\//.test(lit)) pats.push({ file, lit });       // an address begins with a slash: /^\/...  (p is also the name of other things)
    for (const pre of prefixRoutes(line)) if (!pre.startsWith('//')) pres.push({ file, pre });   // '//' is the check for an address that is not in plain form; such an address is refused before any route
  }
  return { pats, pres };
}
// Sample addresses for routes written as a pattern that nothing else in the list fits. Made-up ids; every one is refused.
const SAMPLES = ['/api/tickets/T-0001/approve'];
function walk(dir, out = { files: [], dirs: [] }) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (e.name === '.git' || e.name === 'node_modules') continue;
    const f = path.join(dir, e.name), rel = path.relative(APP, f).split(path.sep).join('/');
    if (e.isDirectory()) { out.dirs.push(rel); walk(f, out); } else if (e.isFile()) out.files.push(rel);
  }
  return out;
}
function askList() {
  const ask = new Map();                                                    // "METHOD path" -> where the address came from
  const want = (m, p, why) => { const k = `${m} ${p}`; if (!ask.has(k)) ask.set(k, why); };
  const all = (p, why) => { for (const m of METHODS) want(m, p, why); };
  for (const file of ROUTE_FILES) for (const p of quotedPaths(read(file).toString('utf8'))) all(p, file);
  for (const r of perm.RULES) for (const rt of r.routes) all(rt.split(' ')[1].replace(/:[A-Za-z]+/g, 'x1'), 'permissions.js');
  for (const mm of read('test_permissions.js').toString('utf8').matchAll(/'(?:GET|POST|PUT|PATCH|DELETE) (\/[^' ]+)'/g)) all(mm[1], 'a sample in test_permissions.js');
  for (const r of ROWS) all(r[5] || r[1], 'the register');
  for (const p of SAMPLES) all(p, 'a sample in this test');
  for (const p of ['/.git/config', '/.git/HEAD', '/.env', '/chamber.env', '/data/chamber.json', '/accounts.json', '/public', '/public/', '/legal/', '/agent/']) all(p, 'made up');
  const tree = walk(APP);
  for (const rel of [...tree.files, ...tree.dirs]) for (const p of new Set(['/' + rel, '/' + rel.split('/').pop(), '/x/y/' + rel.split('/').pop()])) all(p, 'the tree: ' + rel);
  return { ask, tree };
}

// -- the register itself -------------------------------------------------------------------------------------------------
// T-0749: the made-up tickets a public page may show as an example; a page that is not named here may show none.
const TICKET_EXAMPLES = { 'public/help.html': ['T-0071', 'T-0012'], 'public/landing.html': ['T-0231'], 'public/demo.html': ['T-0231', 'T-0232', 'T-0233'],
  'public/index.html': ['T-0000'] };   // T-0000: the empty heading of the review box, filled when it opens
function registerChecks(tree) {
  console.log('the register of public addresses');
  const bad = [], seen = new Set();
  for (const r of ROWS) {
    const id = `${r[0]} ${r[1]}`;
    if (!Array.isArray(r) || r.length < 5 || r.length > 6 || r.some(c => typeof c !== 'string' || !c)) { bad.push(`${id}: a line is five or six texts`); continue; }
    if (!['GET', 'POST', 'ANY'].includes(r[0])) bad.push(`${id}: method`);
    if (!/^\/[A-Za-z0-9_.\/:-]*$/.test(r[1]) || r[1].includes('//')) bad.push(`${id}: address`);
    if (!KINDS.includes(r[2])) bad.push(`${id}: kind ${r[2]}`);
    if (seen.has(`${id} ${r[3]}`)) bad.push(`${id}: twice`); seen.add(`${id} ${r[3]}`);
    if (r[1].includes(':') !== (r.length === 6)) bad.push(`${id}: a line has a sample when, and only when, its address has a :code part`);
    if (r[5] && !fits(r[1], r[5])) bad.push(`${id}: the sample does not fit the address`);
    if (r[2] === 'file' && !(SERVED_FROM.some(d => r[3].startsWith(d) && !r[3].slice(d.length).includes('/')) && tree.files.includes(r[3]))) bad.push(`${id}: ${r[3]} is not a file of ${SERVED_FROM.join(', ')}`);
    if (r[2] === 'static' && !(r[0] === 'ANY' && r[3] === 'public' + r[1] && !r[1].slice(1).includes('/') && tree.files.includes(r[3]))) bad.push(`${id}: a static line is ANY /<name> for the file public/<name>`);
    if (r[2] === 'redirect' && !r[3].startsWith('/')) bad.push(`${id}: a redirect names the address it goes to`);
  }
  check('every line of the register is well formed: a known method and kind, a file that is there and lies in public/, public/legal/ or agent/, a sample for every :code', !bad.length, bad.join('; '));
  // T-0749 (the owner's rule of 16 Dec 2026: nothing internal reaches a public page by itself): no page the register hands out shows one of
  // our ticket numbers. Read from each page: everything but its comments and styles (so a word inside a tag counts too: a title or a
  // placeholder is shown), and of its scripts everything outside a comment, because a text a script draws is shown as well. A made-up
  // ticket that a page shows as an example is named in TICKET_EXAMPLES; nothing else may stand there. Not looked at: comments (the source,
  // T-0692). The reading of scripts is simple on purpose: a line ends at two slashes that do not follow a colon, and a slash-star that
  // stands inside a text opens a comment for this check, so a number behind one of those on the same line is not seen.
  const TN = /\bT-\d{3,4}\b/g, pages = [...new Set(ROWS.filter(r => (r[2] === 'file' || r[2] === 'static') && /\.html$/.test(r[3])).map(r => r[3]))].sort(), shown = [];
  const shownIn = html => { const scripts = [];
    const rest = html.replace(/<script\b[^>]*>([\s\S]*?)<\/script\s*>/gi, (m, body) => { scripts.push(body); return ' '; }).replace(/<style\b[\s\S]*?<\/style\s*>/gi, ' ').replace(/<!--[\s\S]*?-->/g, ' ');
    const drawn = scripts.join('\n').split('\n').map(l => l.replace(/(^|[^:])\/\/[\s\S]*$/, '$1')).join('\n').replace(/\/\*[\s\S]*?\*\//g, ' ');
    return [...new Set([...(rest.match(TN) || []), ...(drawn.match(TN) || [])])]; };
  for (const p of pages) for (const n of shownIn(String(bytesOf(p) || ''))) if (!(TICKET_EXAMPLES[p] || []).includes(n)) shown.push(`${p}: ${n}`);
  const planted = shownIn('<p title="T-0005">See <b>Owner lock</b> (T-0222).</p><!-- T-0001 --><style>/* T-0007 */</style><script>// T-0002\nconst a = "x (T-0003)"; // T-0004\nconst u = "https://x.test/a", b = `y T-0008`; /* T-0006 */\n</script>').join();
  check('T-0749: a planted page is read rightly: a number in its text, inside a tag and in two texts of its script (one behind a web address) are seen, and none of the five in its comments and its style (so the next check can fail)', planted === 'T-0005,T-0222,T-0003,T-0008', planted);
  check(`T-0749: no page of the register shows an internal ticket number (${pages.length} pages: all but comments and styles, and the scripts outside their comments), except the made-up examples named in TICKET_EXAMPLES`,
    pages.length >= 10 && Object.keys(TICKET_EXAMPLES).every(p => pages.includes(p)) && !shown.length, JSON.stringify(shown.slice(0, 12)));
  const inPublic = tree.files.filter(f => /^public\/[^/]+$/.test(f)), staticRows = ROWS.filter(r => r[2] === 'static').map(r => r[3]);
  const noRow = inPublic.filter(f => !staticRows.includes(f)), noFile = staticRows.filter(f => !inPublic.includes(f));
  check('every file of public/ has a "static" line in the register (a new file there is a new public address), and every such line has its file', !noRow.length && !noFile.length, JSON.stringify({ noRow, noFile }));
}

// -- can the list of addresses miss a route? -----------------------------------------------------------------------------
function listChecks(ask) {
  console.log('the list of addresses to ask');
  const planted = quotedPaths(String.raw`if (p === '/peek') a(); if (['/one', "/two"].includes(p)) b(); const u = ${'`'}/three${'`'};
// if (p === '/commented') c();
const s = 'no slash first'; const d = '//host/x';`);
  check('the reading of the code finds a planted address written with each kind of quote, in a comparison and in a list, and not one in a comment line (so the next checks can fail)', JSON.stringify(planted) === '["/peek","/one","/two","/three"]', JSON.stringify(planted));
  const pp = patternRoutes(String.raw`if (p.match(/^\/planted-peek\/([a-z0-9]{12})$/)) a(); if (/^\/planted-look\/[^/]+$/.test(url.pathname)) b();`), pf = prefixRoutes(String.raw`if (url.pathname.startsWith('/planted-open/') && p.startsWith('/planted-wide')) c();`);
  const asked = [...new Set([...ask.keys()].map(k => k.slice(k.indexOf(' ') + 1)))];
  const unfit = lits => lits.filter(lit => { let re; try { re = toRegExp(lit); } catch { return true; } return !asked.some(p => re.test(p)); });
  check('a planted route written as a pattern, and one written as a prefix, are read from the code, and no asked address fits the planted patterns (so the next check can fail)',
    pp.length === 2 && unfit(pp).length === 2 && JSON.stringify(pf) === '["/planted-open/","/planted-wide"]' && !asked.some(p => p.startsWith('/planted-')), JSON.stringify([pp, pf]));
  const { pats, pres } = codePatterns();
  const lost = [...new Set(unfit(pats.map(x => x.lit)).map(lit => `pattern ${lit}`).concat(pres.filter(x => !asked.some(p => p.startsWith(x.pre) && (p.length > x.pre.length || x.pre === '/'))).map(x => `prefix ${x.pre}`)))];
  check(`every route written as a pattern (${pats.length} places) or as a prefix (${pres.length} places) in server.js and accounts.js is asked with an address that fits it (add a sample to SAMPLES in this file, or to the register when it is public)`, pats.length > 20 && pres.length > 5 && !lost.length, lost.join(' | '));
  const a = (method, p, status, body, location) => ({ method, path: p, status, body: Buffer.isBuffer(body) ? body : Buffer.from(body || ''), location: location || '' });
  const help = bytesOf('public/help.html'), theme = bytesOf('public/theme.js');
  const unit = [
    coveredBy(a('GET', '/roadmap', 200, 'x')) === null,                              // an address with no line
    coveredBy(a('GET', '/help', 200, 'not the Help page')) === null,                 // a "file" line covers its file's bytes only
    !!help && coveredBy(a('GET', '/help', 200, help))?.[1] === '/help',
    coveredBy(a('DELETE', '/help', 200, help)) === null,                             // another method
    !!theme && coveredBy(a('PUT', '/x/y/theme.js', 200, theme))?.[2] === 'static',   // a file of public/ under any folder, any method
    coveredBy(a('GET', '/x/y/theme.js', 200, 'something else')) === null,
    coveredBy(a('GET', '/app', 302, '', '/login'))?.[2] === 'redirect' && coveredBy(a('GET', '/app', 302, '', '/elsewhere')) === null && coveredBy(a('GET', '/app', 200, 'a page')) === null,
    coveredBy(a('GET', '/report/abcdefgh12345678', 404, 'This report link is not valid any more.'))?.[2] === 'link' && coveredBy(a('GET', '/report/a/b', 200, 'x')) === null,
    refused(a('GET', '/api/me', 401, '{"error":"authentication required"}')) && refused(a('GET', '/account/me', 401, '{"error":"not signed in"}')) && !!NOT_FOUND && refused(a('GET', '/nothing', 404, NOT_FOUND)),
    !refused(a('POST', '/account/login', 401, '{"error":"Wrong email/username or password."}')) && !refused(a('POST', '/hooks/x', 404, '{"error":"unknown webhook"}')) && !refused(a('GET', '/x', 200, NOT_FOUND)) && !refused(a('GET', '/x', 403, '')) && !refused(a('GET', '/x', 404, '{"error":"not found"}')),
  ];
  check('made-up answers are judged rightly: an address with no line, other bytes than the file\'s, another method and a redirect to another place are NOT covered; a refusal is only one of the three fixed answers (a 401 or 404 with words of its own counts as an answer)', unit.every(Boolean), JSON.stringify(unit));
}

// What each line that is not a file answers, on the hosted copy, to this test's request: no sign-in and nothing in it. A door
// that begins to say yes to such a request, or a link that begins to work with a made-up code, fails here. (What an answer
// SAYS is for parts 4 and 5 of T-0689.) A new line of these kinds needs its status here.
const STATUS = {
  'GET /changelog': [200], 'GET /account/config': [200], 'GET /api/health': [200],
  'GET /.well-known/assetlinks.json': [404],                                 // no Android key in the copy
  'GET /source': [200, 500], 'GET /source/': [200, 500],                     // 500 where the tree has no code history (a plain copy of the files)
  'GET /app': [302], 'GET /app/': [302], 'GET /requests': [302], 'GET /pricing': [302],
  'POST /account/signup': [400], 'POST /account/login': [401], 'POST /account/login/totp': [400], 'POST /account/login/passkey/options': [400], 'POST /account/login/passkey': [400],
  'POST /account/logout': [200], 'POST /account/reset-request': [503] /* no mail server in the copy */, 'POST /account/reset': [400], 'POST /account/contact': [400],
  'POST /account/pair/start': [200], 'GET /account/pair/status': [200], 'POST /api/login': [403], 'POST /webhooks/stripe': [400],
  'GET /account/invite/:code': [404], 'GET /account/verify/:code': [302], 'GET /report/:code': [404], 'GET /report-mail/:code': [404], 'POST /report-mail/:code': [404], 'POST /hooks/:code': [404],
};

// -- the real thing ------------------------------------------------------------------------------------------------------
const SETUPS = { 'hosted': {}, 'self-hosted': { CHAMBER_SELF_HOSTED: '1' }, 'single board': { CHAMBER_ACCOUNTS: null, CHAMBER_PASSWORD: 'a-password-for-this-test' } };
const sleep = ms => new Promise(r => setTimeout(r, ms));
// One request with no sign-in. An answer that does not end (a stream) is cut after 4 seconds and kept with its status.
async function one(base, method, p) {
  const ac = new AbortController(), stop = setTimeout(() => ac.abort(), 15000); let cut;
  try {
    const r = await fetch(base + p, { method, redirect: 'manual', headers: method === 'GET' || method === 'OPTIONS' ? {} : { 'Content-Type': 'application/json' }, body: method === 'GET' || method === 'OPTIONS' ? undefined : '{}', signal: ac.signal });
    const body = await Promise.race([r.arrayBuffer().then(b => Buffer.from(b), () => null), new Promise(res => { cut = setTimeout(() => res(null), 4000); })]);
    if (body === null) { ac.abort(); return { method, path: p, status: r.status, body: Buffer.from('(the answer did not end within 4 seconds: a stream?)'), location: '' }; }
    return { method, path: p, status: r.status, body, location: r.headers.get('location') || '' };
  } finally { clearTimeout(stop); clearTimeout(cut); }
}
async function askAll(setup, ask) {
  let srv, tmp, base, log, up = false;
  const stopCopy = async () => {
    if (srv && srv.exitCode === null && srv.signalCode === null) { const exited = new Promise(r => srv.on('exit', r)); srv.kill(); await Promise.race([exited, sleep(3000)]); }
    for (let i = 0; tmp && i < 5; i++) { try { fs.rmSync(tmp, { recursive: true, force: true }); break; } catch { await sleep(200); } }
  };
  const gone = () => srv.exitCode !== null || srv.signalCode !== null;
  for (let attempt = 0; attempt < 3 && !up; attempt++) {                    // a port that is taken: try another one
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'chamber-public-'));
    const port = 20000 + Math.floor(Math.random() * 12000);                 // below 32768, where Linux takes the ports of outgoing connections from
    base = `http://127.0.0.1:${port}`;
    // Every CHAMBER_ setting this test was started with is dropped first (the app reads no others): a copy cannot be pointed at a
    // real accounts file, a real mail server, a key keeper or real payment keys, wherever the test is run from.
    const env = { ...Object.fromEntries(Object.entries(process.env).filter(([k]) => !k.startsWith('CHAMBER_'))), CHAMBER_ACCOUNTS: '1', CHAMBER_STRIPE_SECRET: 'sk_test_dummy', CHAMBER_STRIPE_WEBHOOK_SECRET: 'whsec_dummy', CHAMBER_STRIPE_PRICE: 'price_dummy',
      CHAMBER_PUBLIC_URL: base, CHAMBER_PORT: String(port), CHAMBER_HOST: '127.0.0.1', CHAMBER_WRITES_PER_MINUTE: '100000', CHAMBER_DATA: path.join(tmp, 'chamber.json'),
      CHAMBER_REVIEWS: path.join(tmp, 'reviews.json'), CHAMBER_TICKETS_FILE: path.join(tmp, 'tickets.json'), CHAMBER_TICKETS_CLI: path.join(APP, 'tickets-cli.js'), CHAMBER_FLEET_URL: 'http://127.0.0.1:9/none' };
    // (so: no CHAMBER_TEST_HOOKS. The copies run without test hooks, as in production.)
    for (const [k, v] of Object.entries(SETUPS[setup])) { if (v === null) delete env[k]; else env[k] = v; }
    srv = spawn(process.execPath, ['--disable-warning=ExperimentalWarning', path.join(APP, 'server.js')], { env, stdio: ['ignore', 'pipe', 'pipe'] });
    log = ''; srv.stdout.on('data', d => log += d); srv.stderr.on('data', d => log += d);
    for (let i = 0; i < 100 && !up && !gone(); i++) { try { up = (await fetch(base + '/api/health', { signal: AbortSignal.timeout(2000) })).status === 200; } catch {} if (!up) await sleep(100); }
    if (!up) await stopCopy();
  }
  if (!up) throw new Error('the private copy did not start in three tries: ' + String(log).slice(-300));
  const out = [];
  try {
    for (const k of ask.keys()) {
      const method = k.slice(0, k.indexOf(' ')), p = k.slice(k.indexOf(' ') + 1);
      let a = null, why = '';
      for (let attempt = 0; attempt < 2 && !a; attempt++) {
        try { a = await one(base, method, p); } catch (e) { why = String(e?.cause?.code || e?.name || e).slice(0, 60); if (e?.name === 'AbortError' || gone()) break; await sleep(200); }   // one more try for a connection that broke
      }
      out.push(a || { method, path: p, status: 0, body: Buffer.from(gone() ? 'no answer: the server stopped at this request' : `no answer (${why})`), location: '' });
      if (!a && gone()) break;
    }
    out.options = [];
    for (const p of ['/', '/api/me', '/account/login', '/theme.js', '/no/such/page']) { try { const a = await one(base, 'OPTIONS', p); out.options.push(`${a.status}:${a.body.length}`); } catch { out.options.push('no answer'); } }
  } finally { await stopCopy(); }
  return out;
}

(async () => {
  const { ask, tree } = askList();
  registerChecks(tree);
  listChecks(ask);
  for (const setup of Object.keys(SETUPS)) {
    console.log(`no sign-in, ${setup}: ${ask.size} requests`);
    let answers; try { answers = await askAll(setup, ask); } catch (e) { check(`the ${setup} copy answers`, false, String(e.message || e).slice(0, 300)); continue; }
    const open = answers.filter(a => !refused(a)), alive = new Set(), stray = [];
    for (const a of open) { const r = coveredBy(a); if (r) alive.add(r); else stray.push(`${a.method} ${a.path} -> ${a.status} (${a.body.length} bytes: ${a.body.subarray(0, 40).toString('utf8').replace(/\s+/g, ' ')})`); }
    check(`${setup}: nothing answers someone who is not signed in unless a line of public-register.js covers it (${open.length} of ${answers.length} requests got an answer)`, open.length > 20 && !stray.length, `${stray.length} not covered: ` + stray.slice(0, 12).join(' | '));
    check(`${setup}: OPTIONS is answered 204 with nothing in it, for any address`, answers.options.every(x => x === '204:0'), JSON.stringify(answers.options));
    if (setup === 'hosted') {
      const dead = ROWS.filter(r => !alive.has(r)).map(r => `${r[0]} ${r[1]} (${r[3]})`);
      check(`hosted: every one of the ${ROWS.length} lines of the register still answers as it says (take out a line whose address is gone)`, !dead.length, dead.join(' | '));
      const odd = [], open29 = ROWS.filter(r => r[2] !== 'file' && r[2] !== 'static');
      for (const r of open29) {
        const id = `${r[0]} ${r[1]}`, want = STATUS[id], got = answers.find(a => a.method === r[0] && a.path === (r[5] || r[1]));
        if (!want) odd.push(`${id}: no status written down in STATUS`); else if (!got) odd.push(`${id}: not asked`); else if (!want.includes(got.status)) odd.push(`${id}: ${got.status}, written down ${want.join(' or ')}`);
      }
      for (const id of Object.keys(STATUS)) if (!open29.some(r => `${r[0]} ${r[1]}` === id)) odd.push(`${id}: in STATUS but not a line of the register`);
      check(`hosted: each of the ${open29.length} lines that is a door, a link, a redirect or built gives the status written down for a request with no sign-in and nothing in it`, open29.length > 20 && !odd.length, odd.join(' | '));
    }
  }
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error('test_public.js crashed:', e); process.exit(1); });

// WHAT THIS TEST CANNOT SEE
// - An address that is refused as asked here and answers only with something after a question mark, or only with a body
//   or header this test does not send (a valid code, a signature).
// - A route whose address is put together while the server runs, or tested in a way the reading above does not know
//   (not a quoted text, not a pattern anchored at a slash, not startsWith).
// - Whether a page that a person wrote, and the built answers, SAY too much: the scan and the planted-data test of
//   T-0689 (parts 4 and 5) are for that. This test only says which addresses hand out something, and from where.
// - HEAD is not asked (it is GET without the body).
