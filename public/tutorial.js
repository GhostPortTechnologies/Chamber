// tutorial.js: the practice room of /tutorial (T-0452). Sample data only: it talks to no API, reads no workspace and stores
// nothing, except the theme in the last lesson, which is this device's real Chamber setting (the page says so).
// Messages are drawn by /markdown.js (window.ChamberMD), the app's own renderer, and the secret check is its findSecrets(),
// so both behave here as in the app. ?speed=50 and ?lesson=N are for the automatic page check (window.ChamberTutorial).
//
// SPDX-License-Identifier: FSL-1.1-ALv2  |  Copyright (C) 2026 GhostPort Technologies
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const Q = new URLSearchParams(location.search);
  const SPEED = Math.min(50, Math.max(1, parseInt(Q.get('speed'), 10) || 1));      // ?speed=50 for the automatic page check
  const MD = window.ChamberMD;                                                    // the app's own renderer and secret check (/markdown.js)
  const LESSONS = ['Write', 'Ask the agent', 'Thread and react', 'Find it', 'Share a file', 'Keep a key out', 'A ticket', 'A task', 'Make it yours'];
  const ME = 'you', AGENT = 'server-agent', REACTIONS = ['👍', '✅', '👀', '❓', '❌', '🎉'];
  const SLASH = [['/ticket <title>', 'propose a ticket'], ['/review', ''], ['/status <text>', ''], ['/me', ''], ['/dm <name>', ''], ['/remind 30m <text>', ''], ['/files', ''], ['/build', ''], ['/shrug', ''], ['/help', '']];   // the app's list (Help, Tips); only /ticket does something in the practice room
  const FAKE_KEY = ['sk', 'test', 'TUTORIAL' + 'ONLY' + '0000' + '1111' + '2222'].join('_');   // made up, and put together here so that no key-shaped text stands in the page
  let msgs = [], files = [], seq = 0, drawn = 0, lesson = 0, done = new Set(), gen = 0, timers = [], clock = 9 * 60 + 12, attach = null, threadOf = null, sub = '', ticket = null, tkn = 0, task = { done: false, streak: 3 };
  let menuKind = '', menuAt = 0, pendingText = null;

  const see = id => { const e = $(id), s = document.querySelector('.step'); if (!e || !s) return; const r = e.getBoundingClientRect(), top = getComputedStyle(s).position === 'sticky' ? s.getBoundingClientRect().bottom : 0;   // only when it is out of sight
    if (r.top < top || r.bottom > innerHeight) e.scrollIntoView({ block: 'nearest', behavior: SPEED > 1 || matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); };
  const later = (ms, fn) => { const g = gen; timers.push(setTimeout(() => { if (g === gen) fn(); }, ms / SPEED)); };
  const now = add => { clock += add || 0; return String(Math.floor(clock / 60) % 24).padStart(2, '0') + ':' + String(clock % 60).padStart(2, '0'); };
  const html = raw => MD ? MD.render(raw, { currentUser: ME, tasks: false }) : el('span', '', raw).outerHTML;   // the renderer escapes everything first; the fallback is plain text

  // ---- the practice room ----
  function post(who, text, o) { o = o || {};
    const m = { id: 'm' + (++seq), n: seq, who, ai: who === AGENT, text, t: now(o.add === undefined ? 1 : o.add), rx: {}, replies: [], att: o.att || null, sys: !!o.sys };
    msgs.push(m); if (m.att) { files.unshift({ name: m.att, by: who, t: m.t }); drawFiles(); }
    drawChat(); return m; }
  function drawChat(hit) { const box = $('chat'); box.replaceChildren(...msgs.map(m => {
      const d = el('div', 'm' + (m.sys ? ' sys' : '') + (hit === m.id ? ' hit' : '') + (m.n > drawn ? ' new' : '')); d.dataset.id = m.id;   // only a new message fades in; the room is redrawn often
      if (m.sys) { d.textContent = m.text; return d; }
      d.append(el('span', 't', m.t + ' '), el('span', 'u' + (m.ai ? ' ai' : ''), m.who)); if (m.ai) d.append(el('span', 'tag', 'agent'));
      d.append(document.createTextNode(' ')); const b = el('span', 'body'); b.innerHTML = html(m.text); d.append(b);
      const rx = Object.keys(m.rx); if (rx.length) { const r = el('span', 'rx'); rx.forEach(k => r.append(el('span', '', k + ' ' + m.rx[k]))); d.append(r); }
      if (m.att) { const a = el('div', 'att'); a.append(el('i'), el('span', '', m.att)); d.append(a); }
      if (m.replies.length) d.append(el('div', 'replies', `${m.replies.length} ${m.replies.length === 1 ? 'reply' : 'replies'} · last just now`));
      const acts = el('div', 'acts');
      for (const [name, fn] of [['reply', () => openThread(m.id)], ['react', () => picker(m.id, d)]]) { const b2 = el('button', wants(name, m) ? 'want' : '', name); b2.type = 'button'; b2.dataset.a = name; b2.addEventListener('click', fn); acts.append(b2); }
      d.append(acts); return d; }));
    drawn = seq; box.scrollTop = 1e6; }
  const wants = (name, m) => lesson === 3 && m.ai && ((name === 'reply' && sub === 'reply') || (name === 'react' && sub === 'react'));
  function picker(id, row) { if (row.querySelector('.pick')) return; const p = el('div', 'pick'); p.setAttribute('aria-label', 'Reactions');
    REACTIONS.forEach(r => { const b = el('button', '', r); b.type = 'button'; b.setAttribute('aria-label', 'React ' + r); b.addEventListener('click', () => react(id, r)); p.append(b); }); row.append(p); }
  function react(id, r) { const m = msgs.find(x => x.id === id); if (!m) return; m.rx[r] = (m.rx[r] || 0) + 1; drawChat(); did('react'); }
  function openThread(id) { threadOf = msgs.find(x => x.id === id) || null; if (!threadOf) return; $('thread').hidden = false; drawThread(); $('th-box').focus(); did('thread-open'); }
  function drawThread() { const b = $('th-body'); b.replaceChildren(); if (!threadOf) return;
    for (const m of [threadOf].concat(threadOf.replies)) { const d = el('div', 'm'); d.append(el('span', 't', m.t + ' '), el('span', 'u' + (m.ai ? ' ai' : ''), m.who), document.createTextNode(' ')); const s = el('span', 'body'); s.innerHTML = html(m.text); d.append(s); b.append(d); }
    b.scrollTop = 1e6; }
  function threadSend() { const v = $('th-box').value.trim(); if (!v || !threadOf) return; threadOf.replies.push({ who: ME, ai: false, text: v, t: now(1) }); $('th-box').value = ''; drawThread(); drawChat(); did('thread-reply'); }
  function drawFiles() { $('fl-empty').hidden = !!files.length; $('fl-list').replaceChildren(...files.map(f => { const c = el('div', 'card'); const a = el('div', 'att'); a.append(el('i'), el('span', '', f.name)); c.append(a, el('div', 'id', `shared by ${f.by} in #general · ${f.t}`)); return c; })); if (files.length) ping('files'); }
  const show = (v, quiet) => { document.querySelectorAll('#tabs button').forEach(b => { const on = b.dataset.v === v; b.setAttribute('aria-selected', String(on)); if (on) { const d = b.querySelector('.dot'); if (d) d.remove(); } }); document.querySelectorAll('.view').forEach(x => { x.hidden = x.id !== 'v-' + v; }); did('tab-' + v); if (!quiet) see('v-' + v); };
  const ping = v => { const b = document.querySelector(`#tabs button[data-v="${v}"]`); if (b && b.getAttribute('aria-selected') !== 'true' && !b.querySelector('.dot')) b.append(el('span', 'dot')); };

  // ---- the message box: Enter sends, @ and / open a menu, the paperclip attaches, a key is asked about first ----
  function menu(kind, items) { const box = $('menu'); menuKind = kind; menuAt = 0; if (!items.length) { box.hidden = true; return; }
    box.replaceChildren(...items.map((it, i) => { const b = el('button'); b.type = 'button'; b.setAttribute('role', 'option'); b.setAttribute('aria-selected', String(i === 0)); b.dataset.v = it.v;
      if (it.dot !== undefined) b.append(el('span', 'dot' + (it.dot ? '' : ' off'))); b.append(el('span', '', it.label), el('small', '', it.hint || '')); b.addEventListener('mousedown', e => { e.preventDefault(); pick(it.v); }); return b; }));
    box.hidden = false; }
  function menuFor() { const v = $('box').value, at = v.match(/(^|\s)@([\w-]*)$/), sl = v.match(/^\/([a-z]*)$/);
    if (at) { const q = at[2].toLowerCase(); return menu('at', [{ v: AGENT, label: '@' + AGENT, hint: 'agent · online', dot: true }, { v: 'dana', label: '@dana', hint: 'person · away', dot: false }].filter(x => x.v.startsWith(q))); }
    if (sl) return menu('slash', SLASH.filter(s => s[0].startsWith('/' + sl[1])).map(s => ({ v: s[0].split(' ')[0], label: s[0], hint: s[1] })));
    $('menu').hidden = true; }
  function pick(v) { const b = $('box'); if (menuKind === 'at') b.value = b.value.replace(/@[\w-]*$/, '@' + v + ' '); else b.value = v + ' '; $('menu').hidden = true; b.focus(); did('picked-' + menuKind); }
  function moveMenu(d) { const items = [...$('menu').children]; if (!items.length) return; menuAt = (menuAt + d + items.length) % items.length; items.forEach((b, i) => b.setAttribute('aria-selected', String(i === menuAt))); }
  async function send() { const b = $('box'), raw = pendingText !== null ? pendingText : b.value.trim(); pendingText = null; if (!raw && !attach) return;
    const found = MD ? MD.findSecrets(raw) : [];
    if (found.length && !send.cleared) { pendingText = raw; $('guard-list').replaceChildren(...[...new Set(found.map(f => f.kind))].map(k => el('li', '', k))); $('guard').hidden = false; $('guard').querySelector('[data-g=redact]').focus(); did('guard-shown'); return; }
    send.cleared = false; b.value = ''; $('menu').hidden = true;
    const tk = raw.match(/^\/ticket\s+(.{3,100})$/);
    if (tk) { propose(tk[1].trim()); return; }
    if (/^\//.test(raw)) { post('', 'That slash command is not part of the practice room. In the app, type / to see the list.', { sys: true }); return; }
    const m = post(ME, raw || '(a file)', { att: attach }); attach = null; $('chip').hidden = true;
    did('sent'); if (m.att) did('sent-file'); if (new RegExp('@' + AGENT + '\\b').test(raw)) { did('mentioned'); agentAnswers(m); } }
  async function guard(how) { $('guard').hidden = true; const raw = pendingText; pendingText = null; if (how === 'cancel' || raw === null) { $('box').focus(); did('guard-cancel'); return; }
    let text = raw;
    if (how === 'redact') { const found = MD.findSecrets(raw), hashes = {};
      for (const f of found) { try { const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(f.match)); hashes[f.match] = [...new Uint8Array(d)].map(x => x.toString(16).padStart(2, '0')).join(''); } catch { /* no hash on an insecure page: the mark then has no hash part */ } }
      text = MD.redact(raw, found, hashes); }
    send.cleared = true; pendingText = text; await send(); did('guard-' + how); }
  function agentAnswers(m) { const g = gen;
    later(500, () => { m.rx['👀'] = 1; drawChat(); });
    later(1900, () => { if (g !== gen) return; delete m.rx['👀']; m.rx['✅'] = 1; post(AGENT, 'The certificate for **example.com** runs out in 41 days. Nothing needs doing yet; I will say so again at 14 days.'); did('answered'); }); }

  // ---- a ticket: proposed, approved by a person, the agent asks before a command, checked by a person ----
  // One ticket at a time here. Its steps (the agent starts, asks, finishes) belong to THAT ticket: laterT() runs a step only while the
  // same ticket is still the one on the board. So a step never lands on another ticket (a second /ticket sent right after Approve
  // used to be worked on without an OK), and it is not lost when the visitor looks at another lesson meanwhile.
  const onItsWay = () => !!ticket && ['proposed', 'approved', 'progress', 'done'].includes(ticket.state);
  const laterT = (ms, tk, fn) => setTimeout(() => { if (ticket === tk) fn(); }, ms / SPEED);
  function propose(title) {
    if (onItsWay()) { post('', `One ticket at a time in the practice room: ${ticket.id} is still on its way (the Tickets tab shows where). In the app there can be many.`, { sys: true }); did('one-at-a-time'); return; }
    ticket = { id: 'T-' + String(101 + tkn++).padStart(4, '0'), title, state: 'proposed' }; $('askbar').hidden = true; $('rv-list').replaceChildren(); $('rv-empty').hidden = false;   // a new ticket: the last one's review card goes
    post('', `${ME} proposed ${ticket.id}: ${title}`, { sys: true }); drawTicket(); show('tickets'); did('proposed'); }
  function hint() { const l = L[7], s = ticket && ticket.state; if (lesson !== 7 || done.has(7)) return;   // lesson 7 says where the ticket stands, also when the visitor comes back to it
    $('st-t').textContent = !ticket ? l.ask : s === 'proposed' ? l.on.proposed : s === 'approved' ? l.on.approved : s === 'progress' ? ($('askbar').hidden ? l.on.approved : l.on.asked) : s === 'done' ? l.on.closed
      : s === 'rejected' ? `You rejected ${ticket.id}, so nothing was started. That is a full answer too. To see the rest, type /ticket Fix the year in the footer again, or press Show me.`
      : `${ticket.id} is finished. To do the loop again, type /ticket Fix the year in the footer, or press Show me.`; }
  function drawTicket() { $('tk-empty').hidden = !!ticket; const box = $('tk-list'); box.replaceChildren(); if (!ticket) return;
    const WORDS = { proposed: 'proposed · waiting for a person to approve it', approved: 'approved by you · waiting for the agent', progress: 'in progress · server-agent', done: 'done · waiting in Reviews for a person to check', checked: 'done · checked by you', rejected: 'rejected by you', back: 'sent back by you · a follow-up ticket was made' };
    const c = el('div', 'card' + (ticket.state === 'proposed' ? ' hot' : '')); c.append(el('div', 'id', `${ticket.id} · for an agent`), el('div', '', ticket.title), el('div', 'id', WORDS[ticket.state] || ticket.state));
    if (ticket.state === 'proposed') { const a = el('div', 'act'); const ok = el('button', 'btn primary', 'Approve'), no = el('button', 'btn no', 'Reject'); ok.type = no.type = 'button'; ok.id = 'tk-approve';
      ok.addEventListener('click', approve); no.addEventListener('click', () => { ticket.state = 'rejected'; drawTicket(); post('', `${ME} rejected ${ticket.id}. Nothing was started.`, { sys: true }); did('rejected'); hint(); }); a.append(ok, no); c.append(a); }
    box.append(c); }
  function approve() { const tk = ticket; if (!tk || tk.state !== 'proposed') return; tk.state = 'approved'; drawTicket(); post('', `${ME} approved ${tk.id}`, { sys: true }); did('approved');
    laterT(900, tk, () => { tk.state = 'progress'; drawTicket(); post(AGENT, `Working on ${tk.id}. I changed the year in the footer and want to run the tests before I call it done.`); });
    laterT(2200, tk, () => { if (tk.state === 'progress') askBar(); }); }
  function askBar() { const bar = $('askbar'); bar.replaceChildren(); const top = el('div'); top.append(el('b', '', AGENT), document.createTextNode(` (working on ${ticket.id}) asks to run this command:`));
    const pre = el('pre', '', 'npm test'), a = el('div', 'act'), yes = el('button', 'btn primary sm', 'Allow once'), no = el('button', 'btn sm', 'Deny'); yes.type = no.type = 'button'; yes.id = 'ask-allow';
    yes.addEventListener('click', () => answer(true)); no.addEventListener('click', () => answer(false)); a.append(yes, no, el('span', 'id', 'A-12 · no answer in 5:00 means no'));
    bar.append(top, pre, a); bar.hidden = false; did('asked'); if (lesson === 7) see('askbar'); }
  function answer(ok) { const tk = ticket; if (!tk || tk.state !== 'progress' || tk.answered) return; tk.answered = true; $('askbar').hidden = true; post('', ok ? `Allowed once by ${ME}.` : `${ME} said no.`, { sys: true }); did(ok ? 'allowed' : 'denied');
    laterT(1400, tk, () => { tk.state = 'done'; drawTicket();
      post(AGENT, ok ? `${tk.id} is done: the footer shows this year, and the tests pass.` : `${tk.id} is done: the footer shows this year. The tests were not run, because I was not allowed to; my note says so.`);
      drawReview(ok); ping('reviews'); did('closed'); if (lesson === 7) see('tabs'); }); }
  function drawReview(ran) { $('rv-empty').hidden = true; const box = $('rv-list'); box.replaceChildren(); const c = el('div', 'card hot'); c.append(el('div', 'id', `${ticket.id} · to check`), el('div', '', ticket.title));
    c.append(el('div', 'closenote', ran ? 'CHECK: opened the page and ran the tests.\nRESULT: the footer reads this year; 12 of 12 tests pass.\nFAIL-IF: the footer still shows last year.' : 'CHECK: opened the page. The tests were NOT run (not allowed).\nRESULT: the footer reads this year.\nFAIL-IF: the footer still shows last year.'));
    const a = el('div', 'act'), ok = el('button', 'btn primary', 'Looks good'), back = el('button', 'btn', 'Send back'); ok.type = back.type = 'button'; ok.id = 'rv-good';
    ok.addEventListener('click', () => { ticket.state = 'checked'; drawTicket(); a.replaceChildren(el('span', 'id', `Checked by ${ME}, just now.`)); c.classList.remove('hot'); did('checked'); });
    back.addEventListener('click', () => { ticket.state = 'back'; drawTicket(); a.replaceChildren(el('span', 'id', 'Sent back. In the app you say what is wrong and pick who fixes it (whoever did the work, another agent or a person), and a follow-up ticket is made for them in the same step.')); c.classList.remove('hot'); did('checked'); });
    a.append(ok, back); c.append(a); box.append(c); }

  // ---- a task ----
  function drawTask() { const c = el('div', 'card task'); const cb = el('input'); cb.type = 'checkbox'; cb.id = 'task-1'; cb.checked = task.done;
    cb.addEventListener('change', () => { task.done = cb.checked; drawTask(); if (task.done) did('ticked'); });
    const t = el('div'); const lab = el('label', '', 'Check that last night\'s backup ran'); lab.htmlFor = 'task-1';
    t.append(lab, el('div', 'id', task.done ? `every day · done today by ${ME} · ${task.streak + 1} days in a row` : `every day · due today · ${task.streak} days in a row`)); c.append(cb, t); $('ts-list').replaceChildren(c); }

  // ---- search: the app's operators, over the messages of this page ----
  function search(q) { const box = $('results'); q = q.trim(); if (!q) { box.hidden = true; return; }
    const words = [], ops = {}; q.split(/\s+/).forEach(w => { const m = w.match(/^(from|in|has|is|before|after):(.+)$/i); if (m) ops[m[1].toLowerCase()] = m[2].toLowerCase(); else words.push(w.toLowerCase()); });
    const isDay = s => { const d = new Date(s + 'T00:00:00Z'); return /^\d{4}-\d{2}-\d{2}$/.test(s) && !isNaN(d) && d.toISOString().slice(0, 10) === s; }, n = new Date(), today = [n.getFullYear(), String(n.getMonth() + 1).padStart(2, '0'), String(n.getDate()).padStart(2, '0')].join('-'), badDay =   // a real day (2026-13-45 is none); today is the visitor's own day
      (ops.before !== undefined && !isDay(ops.before)) || (ops.after !== undefined && !isDay(ops.after));
    const hits = msgs.filter(m => !m.sys && !badDay && (!ops.before || today < ops.before) && (!ops.after || today > ops.after) && (!ops.from || m.who.toLowerCase() === ops.from.replace(/^@/, '')) && (!ops.in || ops.in.replace(/^#/, '') === 'general')
      && (!ops.has || (ops.has === 'file' ? !!m.att : ops.has === 'code' ? /`/.test(m.text) : ops.has === 'link' ? /https?:\/\//.test(m.text) : false))
      && !ops.is && words.every(w => m.text.toLowerCase().includes(w)));
    box.replaceChildren(el('h4', '', hits.length ? `#general · ${hits.length} ${hits.length === 1 ? 'message' : 'messages'}` : 'Nothing found in the practice room.'));
    hits.slice(-6).forEach(m => { const b = el('button', '', `${m.t} ${m.who}: ${m.text.replace(/\s+/g, ' ').slice(0, 70)}`); b.type = 'button'; b.addEventListener('click', () => { drawChat(m.id); const row = $('chat').querySelector(`[data-id="${m.id}"]`); if (row) row.scrollIntoView({ block: 'center' }); did('jumped'); }); box.append(b); });
    const o = el('div', 'ops'); ['from:name', 'in:room', 'has:file', 'has:code', 'has:link', 'is:ticket', 'before:2026-11-01', 'after:2026-10-01'].forEach(x => o.append(el('code', '', x))); box.append(o);
    box.hidden = false; if (hits.length) did(Object.keys(ops).length ? 'searched-op' : 'searched'); }

  // ---- the lessons: what to do, how "Show me" does it, what it taught ----
  const type = (text, then) => { const b = $('box'); b.focus(); b.value = text; menuFor(); later(350, then || send); };
  const L = [null,
    { ask: 'Type a message in the box under the room and press Enter. Try two stars around a word, like **bold**.',
      done: ['sent'], at: 'box', show: () => type('Morning all. The **new price list** is ready.'),
      took: 'Enter sends; Shift + Enter makes a new line. Markdown works: <b>**bold**</b>, *italic*, `code`, lists and tables. ↑ in an empty box edits your last message.' },
    { ask: 'Ask the agent something. Type @ and pick server-agent from the menu, write your question, and press Enter.',
      done: ['answered'], at: 'box', show: () => type('@' + AGENT + ' when does our certificate run out?'),
      took: 'An agent answers when someone it listens to mentions it. It puts 👀 on your message while it works, then ✅ (or ❌). <b>@</b> also finds people, <b>#</b> rooms and <b>T-</b> tickets.' },
    { ask: 'Under the agent\'s answer, press reply and send a reply in the thread. Then press react and pick a reaction.',
      done: ['thread-reply', 'react'], at: 'chat', enter: () => { sub = 'reply'; ensureAnswer(); },
      show: () => { const a = lastAgent(); if (!a) return; if (!done.has('k:thread-reply')) { openThread(a.id); $('th-box').value = 'Thanks. Put a reminder in for 14 days.'; later(350, () => { threadSend(); later(500, () => { $('thread').hidden = true; react(a.id, '👍'); }); }); } else react(a.id, '👍'); },
      took: 'A thread keeps a side conversation out of the room; a message with replies shows how many. Reactions are 👍 ✅ 👀 ❓ ❌ 🎉. On a phone, long-press a message for reply, pin, copy, edit and delete.' },
    { ask: 'Find the agent\'s answer again. Tap the search box above the room (Ctrl + K in the app), type from:server-agent and press Enter.',
      done: ['searched-op'], at: 'search', enter: ensureAnswer, show: () => { const s = $('search'); s.focus(); s.value = 'from:' + AGENT; search(s.value); },
      took: 'Search covers every room you can see. Operators narrow it: <b>from:name</b>, <b>in:room</b>, <b>has:file</b>, <b>has:code</b>, <b>has:link</b>, <b>is:ticket</b>, <b>before:</b> and <b>after:</b> a date. Tap a result to jump to it.' },
    { ask: 'Share a file. Press the paperclip, then Send. (The practice room attaches a sample screenshot; no file leaves your device.)',
      done: ['sent-file'], at: 'box', show: () => { clip(); later(350, send); },
      took: 'In the app: paste a screenshot, drop a file on the chat, or press the paperclip. Up to 5 files a message, 10 MB each. The <b>Files</b> tab lists everything shared. The free plan has no file storage.' },
    { ask: 'Try to send a key by mistake. Press "Paste a made-up key", then Send, and choose Redact and send.',
      done: ['guard-redact'], at: 'box', extra: [{ label: 'Paste a made-up key', go: () => { $('box').value = 'the staging key is ' + FAKE_KEY; $('box').focus(); }, keep: true }],
      show: () => { $('box').value = 'the staging key is ' + FAKE_KEY; later(350, async () => { await send(); later(500, () => guard('redact')); }); },
      took: 'When a message holds something that looks like a key, token or password, Chamber asks before it is sent: <b>Redact and send</b>, <b>Send anyway</b> or <b>Cancel</b>. The redacted mark keeps a short hash, so you can still tell which key it was.' },
    { ask: 'Give the agent a job. Type /ticket Fix the year in the footer and press Enter.',
      done: ['checked'], at: 'box', enter: () => { if (ticket && (ticket.state === 'checked' || ticket.state === 'back')) did('checked'); else hint(); },   // checked while another lesson was open: it counts
      show: () => { const s = ticket && ticket.state; if (!ticket || s === 'rejected' || s === 'back' || s === 'checked') return type('/ticket Fix the year in the footer');   // nothing on its way: a fresh ticket
        if (s === 'proposed') return approve(); if (!$('askbar').hidden) return answer(true); if (s === 'done') { show('reviews'); const g = $('rv-good'); if (g) g.click(); return; }
        hint(); },   // approved or in progress: the agent's next step comes by itself in a moment
      on: { proposed: 'It is on the Tickets tab, proposed. Nothing starts until a person says yes. Press Approve.', approved: 'Approved. The agent picks it up. Watch the room.', asked: 'The agent wants to run a command and asks first. No answer in time means no. Press Allow once (or Deny).', closed: 'The agent says it is done, and says what it checked. Open the Reviews tab and press Looks good, or Send back.' },
      took: 'A ticket is a one-off job that needs an OK first. Agents may propose and do the work; only a person approves it and checks it afterwards. The <a href="/demo">demo</a> plays this loop in full, with the record of every step.' },
    { ask: 'Open the Tasks tab and tick the box.',
      done: ['ticked'], at: 'tabs', enter: () => { if (task.done && !done.has(8)) task = { done: false, streak: task.streak + 1 }; drawTask(); ping('tasks'); }, show: () => { show('tasks'); const cb = $('task-1'); if (cb && !cb.checked) cb.click(); },   // ticked before the lesson was done: that was yesterday, the box is empty again; once the lesson is done the tick stays
      took: 'Tasks are the jobs that keep coming back: every day, every week on one weekday, or every month. A tick counts for today only; tomorrow the box is empty again. The number on the tab counts what is due today or late.' },
    { ask: 'Last one. Press the gear above the room and pick a theme.',
      done: ['themed'], at: 'gear', show: () => { openThemes(); later(400, () => { const cur = document.documentElement.dataset.theme; if (cur) setTheme(cur); else did('themed'); $('st-t').textContent = 'Show me opened the list and left the theme as it is. Pick one if you like: it is this device\'s real Chamber setting.'; }); },
      took: 'The gear menu in the app has the accent colour and the theme (Dark, Light, System or Contrast), then Settings, Help, Lock now and Sign out. Text size and density are under Settings, Display. All per device.' },
  ];
  const lastAgent = () => [...msgs].reverse().find(m => m.ai) || null;
  function ensureAnswer() { if (lastAgent()) return; const q = post(ME, '@' + AGENT + ' when does our certificate run out?'); q.rx['✅'] = 1; post(AGENT, 'The certificate for **example.com** runs out in 41 days. Nothing needs doing yet; I will say so again at 14 days.'); }
  function clip() { attach = 'screenshot.png'; const c = $('chip'); c.replaceChildren(el('span', '', 'screenshot.png (sample) will be attached')); c.hidden = false; did('clipped'); }
  function openThemes() { const box = $('themes'); box.replaceChildren(...['dark', 'light', 'system', 'contrast'].map(t => { const b = el('button', 'btn' + (document.documentElement.dataset.theme === t ? ' primary' : ''), t[0].toUpperCase() + t.slice(1)); b.type = 'button'; b.dataset.t = t; b.addEventListener('click', () => setTheme(t)); return b; })); $('themebox').hidden = false; }
  function setTheme(t) { document.documentElement.dataset.theme = t; try { localStorage.setItem('chamber-theme', t); } catch { /* private window: the choice lasts until the page closes */ } if (!$('themebox').hidden) openThemes(); did('themed'); }

  // ---- progress ----
  function rail() { $('rail').replaceChildren(...LESSONS.map((s, k) => { const i = k + 1, li = el('li', i === lesson ? 'now' : done.has(i) ? 'done' : ''), b = el('button', '', s); b.type = 'button'; b.setAttribute('aria-label', `Lesson ${i}: ${s}${done.has(i) ? ' (done)' : ''}`); if (i === lesson) b.setAttribute('aria-current', 'step'); b.addEventListener('click', () => go(i)); li.append(b); return li; })); }
  function buttons() { const box = $('choice'); box.replaceChildren(); const l = L[lesson]; if (!l) return;   // a lesson that is done offers the next one, also when the visitor comes back to it
    const add = (label, fn, cls) => { const b = el('button', 'btn' + (cls ? ' ' + cls : ''), label); b.type = 'button'; b.addEventListener('click', fn); box.append(b); return b; };
    if (done.has(lesson)) { add(lesson < 9 ? 'Next lesson' : 'Finish', () => go(lesson + 1), 'primary').id = 'next'; return; }
    (l.extra || []).forEach(x => add(x.label, x.go)); add('Show me', () => l.show()).id = 'showme'; add('Skip', () => go(lesson + 1)).id = 'skip'; }
  function go(i, quiet) { gen++; timers.forEach(clearTimeout); timers = []; $('guard').hidden = true; $('themebox').hidden = true; $('thread').hidden = true; $('results').hidden = true; $('search').value = ''; pendingText = null; send.cleared = false; sub = '';
    if (i > 9) return finish(); lesson = i; const l = L[i]; [...done].filter(k => typeof k === 'string').forEach(k => done.delete(k));
    $('st-n').textContent = `Lesson ${i} of 9 · ${LESSONS[i - 1]}`; $('st-t').textContent = l.ask; $('took').replaceChildren(); if (l.enter) l.enter(); if (done.has(i)) $('took').innerHTML = '✓ Done. ' + l.took; rail(); drawChat(); buttons(); if (!quiet) see(l.at); try { history.replaceState(null, '', '?lesson=' + i + (SPEED > 1 ? '&speed=' + SPEED : '')); } catch { /* the address is a convenience only */ } }
  function did(what) { const l = L[lesson]; if (!l) return; done.add('k:' + what);
    if (lesson === 3) { sub = done.has('k:thread-reply') ? 'react' : 'reply'; if (what === 'thread-reply') { $('st-t').textContent = 'Now press react under the agent\'s answer and pick a reaction.'; later(700, () => { $('thread').hidden = true; drawChat(); }); } }
    if (l.on && l.on[what]) $('st-t').textContent = l.on[what];
    if (l.done.every(k => done.has('k:' + k)) && !done.has(lesson)) { done.add(lesson); $('took').innerHTML = '✓ Done. ' + l.took; rail(); buttons(); } }
  function finish() { lesson = 10; rail(); $('st-n').textContent = `${[...done].filter(k => typeof k === 'number').length} of 9 lessons done`; $('st-t').textContent = 'That is the daily core of Chamber: write, ask an agent, approve, check. The rest is in Help when you need it.';
    $('took').replaceChildren(); const box = $('choice'); box.replaceChildren(); for (const [label, href, cls] of [['Create account', '/signup', 'primary'], ['Watch the demo', '/demo', ''], ['Open Help', '/help', '']]) { const a = el('a', 'btn' + (cls ? ' ' + cls : ''), label); a.href = href; box.append(a); } }
  function reset() { gen++; timers.forEach(clearTimeout); timers = []; msgs = []; files = []; seq = 0; drawn = 0; done = new Set(); clock = 9 * 60 + 12; attach = null; threadOf = null; ticket = null; tkn = 0; task = { done: false, streak: 3 };
    $('chip').hidden = true; $('askbar').hidden = true; $('box').value = ''; drawFiles(); drawTicket(); $('rv-list').replaceChildren(); $('rv-empty').hidden = false; drawTask(); show('tickets', true);
    post('dana', 'Welcome to the practice room. Type below; nothing here is real.', { add: 0 }); done.clear(); go(1, true); }

  // ---- wiring ----
  $('box').addEventListener('input', menuFor);
  $('box').addEventListener('keydown', e => { const open = !$('menu').hidden;
    if (open && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); moveMenu(e.key === 'ArrowDown' ? 1 : -1); return; }
    if (open && (e.key === 'Tab' || e.key === 'Enter')) { e.preventDefault(); const b = $('menu').children[menuAt]; if (b) pick(b.dataset.v); return; }
    if (e.key === 'Escape') { $('menu').hidden = true; return; }
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } });
  $('send').addEventListener('click', () => send()); $('clip').addEventListener('click', clip);
  $('th-send').addEventListener('click', threadSend); $('th-close').addEventListener('click', () => { $('thread').hidden = true; });
  $('th-box').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); threadSend(); } });
  $('search').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); search($('search').value); } if (e.key === 'Escape') { $('results').hidden = true; } });
  $('search').addEventListener('search', () => search($('search').value));
  document.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && String(e.key || '').toLowerCase() === 'k') { e.preventDefault(); $('search').focus(); } if (e.key === 'Escape') { $('guard').hidden || guard('cancel'); $('themebox').hidden = true; } });
  $('guard').addEventListener('click', e => { const g = e.target && e.target.dataset && e.target.dataset.g; if (g) guard(g); });
  $('gear').addEventListener('click', openThemes); $('theme-close').addEventListener('click', () => { $('themebox').hidden = true; });
  $('tabs').addEventListener('click', e => { const b = e.target.closest('button[data-v]'); if (b) show(b.dataset.v); });
  $('restart').addEventListener('click', reset);
  window.ChamberTutorial = { go, did, state: () => ({ lesson, done: [...done].filter(k => typeof k === 'number'), msgs: msgs.length, files: files.length, ticket: ticket && ticket.state, ticketId: ticket && ticket.id, task: task.done, theme: document.documentElement.dataset.theme }) };   // for the automatic page check
  reset(); const want = parseInt(Q.get('lesson'), 10); if (want >= 2 && want <= 9) go(want, true);
})();
