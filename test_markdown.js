#!/usr/bin/env node
// SPDX-License-Identifier: FSL-1.1-ALv2  |  Copyright (C) 2026 GhostPort Technologies
// test_markdown.js — fixtures for public/markdown.js (T-0068): markdown, syntax colours, language guess, task boxes, secret guard.
// Run: node test_markdown.js   (exit 0 = all green). test_isolation.js requires this file and folds the result into its count.
'use strict';
const MD = require('./public/markdown.js');
function run(quiet) {
  let pass = 0, fail = 0;
  const check = (name, ok, detail = '') => { if (ok) { pass++; if (!quiet) console.log(`  ok   ${name}`); } else { fail++; console.log(`  FAIL ${name} ${detail}`); } };
  const r = (raw, ctx) => MD.render(raw, ctx || {});
  const has = (raw, frag, ctx) => { const h = r(raw, ctx); return [h.includes(frag), h]; };
  const t = (name, raw, frag, ctx) => { const [ok, h] = has(raw, frag, ctx); check(name, ok, JSON.stringify(h)); };
  const not = (name, raw, frag, ctx) => { const [ok, h] = has(raw, frag, ctx); check(name, !ok, JSON.stringify(h)); };
  console.log('markdown (T-0068)');
  t('heading 1', '# Title', '<h1 class="md">Title</h1>');
  t('heading 3 with trailing hashes', '### Sub ###', '<h3 class="md">Sub</h3>');
  not('four hashes is not a heading', '#### nope', '<h4');
  t('horizontal rule', 'a\n---\nb', '<hr class="md">');
  t('blockquote joins its lines', '> one\n> two', '<blockquote class="md">one<br>two</blockquote>');
  t('bullets', '- a\n- b', '<ul class="md"><li>a</li><li>b</li></ul>');
  t('numbered list', '1. a\n2) b', '<ol class="md"><li>a</li><li>b</li></ol>');
  t('nested list by indent', '- a\n  - a1\n- b', '<ul class="md"><li>a</li><ul class="md"><li>a1</li></ul><li>b</li></ul>');
  t('task box unchecked, disabled when not editable', '- [ ] buy milk', '<li class="task"><label><input type="checkbox" data-task="0" disabled> <span>buy milk</span></label></li>');
  t('task box checked and editable', '- [x] done', '<li class="task done"><label><input type="checkbox" data-task="0" checked> <span>done</span></label></li>', { tasks: true });
  t('task boxes are numbered in order', '- [ ] a\n- plain\n- [x] b', 'data-task="1" checked');
  t('table with header and alignment', '| a | b |\n|---|--:|\n| 1 | 2 |', '<table class="md"><thead><tr><th>a</th><th style="text-align:right">b</th></tr></thead><tbody><tr><td>1</td><td style="text-align:right">2</td></tr></tbody></table>');
  not('a lone pipe line is not a table', '| just text |\nnext', '<table');
  t('bold', 'say **hi** now', 'say <b>hi</b> now');
  t('italic with stars', 'a *b* c', 'a <i>b</i> c');
  t('italic with underscores', 'a _b_ c', 'a <i>b</i> c');
  not('snake_case words are not italic', 'use snake_case_name here', '<i>');
  not('math stars are not italic', '2 * 3 * 4', '<i>');
  t('strikethrough', '~~old~~ new', '<s>old</s> new');
  t('inline code protects its contents', 'run `a **b** c`', '<code class="inline">a **b** c</code>');
  t('markdown link', 'see [docs](https://example.com/x?y=1)', '<a href="https://example.com/x?y=1" target="_blank" rel="noopener noreferrer">docs</a>');
  not('javascript: links are never made', '[x](javascript:alert(1))', '<a href="javascript');
  t('bare url autolinks and trailing punctuation stays out', 'go to https://example.com/a.', '<a href="https://example.com/a" target="_blank" rel="noopener noreferrer">https://example.com/a</a>.');
  t('ticket ids link', 'see T-0068 now', '<a href="#" class="tlink" data-ticket="T-0068" title="open ticket">T-0068</a>');
  t('commit shas link when a repo is known', 'fixed in 5e0ef8a', '<a href="https://r.example/commit/5e0ef8a"', { repoUrl: 'https://r.example' });
  not('no sha links without a repo', 'fixed in 5e0ef8a', 'shalink');
  not('a hex word with no digit is not a sha', 'the word deadbeef', 'shalink', { repoUrl: 'https://r.example' });
  t('mentions', 'hi @alice', '<span class="mention">@alice</span>');
  t('my mention is marked', 'hi @Alice', '<span class="mention me">@Alice</span>', { currentUser: 'alice' });
  not('an email is not a mention', 'mail a@b.com', 'mention');
  t('html is escaped', '<script>alert(1)</script>', '&lt;script&gt;alert(1)&lt;/script&gt;');
  not('attributes cannot be broken out of', '[x](https://e.com/" onclick="y)', 'onclick="');
  t('single newline is a line break', 'a\nb', 'a<br>b');
  t('a blank line is a visible gap; several count once', 'a\n\n\nb', 'a<br><br>b');
  check('a paragraph before a list gets no extra break', r('a\n- b') === 'a<ul class="md"><li>b</li></ul>', r('a\n- b'));
  check('a code box between two lines of text gets no extra blank lines around it', !/<br>/.test(MD.render('Here it is:\n```bash\nls -la\n```\nDone.')) && /Here it is:<pre/.test(MD.render('Here it is:\n```bash\nls -la\n```\nDone.')) && /<\/pre>Done\./.test(MD.render('Here it is:\n```bash\nls -la\n```\nDone.')));
  check('two paragraphs still get their gap, also after a code box', MD.render('a\n```\nx\n```\nb\n\nc').endsWith('b<br><br>c'));
  t('fenced code with a language is highlighted', '```js\nconst x = 1;\n```', '<span class="tok-key">const</span> x = <span class="tok-num">1</span>;');
  t('fenced code without a language is guessed', '```\n{"a": 1}\n```', 'data-lang="json"');
  t('json keys are coloured', '```json\n{"name": "x"}\n```', '<span class="tok-key">&quot;name&quot;</span>');
  t('code fences keep markdown literal inside', '```\n**not bold** - [ ] no box\n```', '**not bold** - [ ] no box');
  not('nothing inside a fence becomes a task box', '```\n- [ ] no\n```', 'type="checkbox"');
  t('a custom code block renderer is used', '```py\nx\n```', '<em>py:x</em>', { codeBlock: (l, c) => `<em>${l}:${c}</em>` });
  t('diff blocks colour lines', '```diff\n--- a\n+++ b\n@@ -1 +1 @@\n-x\n+y\n```', '<span class="d-del">-x</span>\n<span class="d-add">+y</span>');
  t('python comments and strings', '```python\nx = "a # b"  # note\n```', '<span class="tok-com"># note</span>');
  t('bash keywords', '```bash\nsudo systemctl restart nginx\n```', '<span class="tok-key">sudo</span> <span class="tok-key">systemctl</span>');
  check('numbered highlight wraps every line', MD.highlight('a\nb', 'text', true) === '<span class="line">a</span><span class="line">b</span>', MD.highlight('a\nb', 'text', true));
  t('js comments after strings with a hash or slashes', '```js\nconst u = "http://x/#a"; // note\n```', '<span class="tok-str">&quot;http://x/#a&quot;</span>; <span class="tok-com">// note</span>');
  { // T-0685: a block opened with four backticks (or more) holds lines of three; three is as it was
    const f3 = '`'.repeat(3), f4 = '`'.repeat(4), f5 = '`'.repeat(5), boxes = h => (h.match(/<pre/g) || []).length;
    const body = " const open = '" + f3 + "bash';\n-" + f3 + "old\n+" + f3 + "js\n " + f3 + "\n+the line after the inner three";
    const part = r('REVIEW 0123456789abcdef part 1/1\n' + f4 + 'diff\n' + body + '\n' + f4, { codeBlock: (l, c) => '<pre>' + l + '|' + c + '</pre>' });
    check('T-0685: a block opened with four backticks holds lines of three: ONE box with every line in it, the language read, nothing outside', part === 'REVIEW 0123456789abcdef part 1/1<pre>diff|' + body + '</pre>', JSON.stringify(part));
    const five = r(f5 + '\na ' + f4 + ' line of four\n' + f3 + '\n' + f5, { codeBlock: (l, c) => '<pre>' + c + '</pre>' });
    check('T-0685: a block opened with five holds a line of four and a line of three', five === '<pre>a ' + f4 + ' line of four\n' + f3 + '</pre>', JSON.stringify(five));
    const two = r(f3 + 'js\nconst a = 1;\n' + f3 + '\nbetween\n' + f3 + '\nplain\n' + f3);
    check('T-0685: two blocks of three in one message are still two boxes with the text between them', boxes(two) === 2 && /<\/pre>between<pre/.test(two), JSON.stringify(two));
    const fall = r(f4 + '\nopened with four, closed with three\n' + f3 + '\nafter', { codeBlock: (l, c) => '<pre>' + c + '</pre>' });
    check('T-0685: four backticks with no four after them open a block as before (the first three count)', boxes(fall) === 1 && fall.endsWith('after'), JSON.stringify(fall));
    const open = r('an opening run that is never closed: ' + f4 + '\nstays text');
    check('T-0685: a run that is never closed stays text', boxes(open) === 0 && /stays text/.test(open), JSON.stringify(open));
  }
  { // T-0725: a block that opens and ends on ONE line holds the words between its two runs; a review's fingerprint is no commit link
    const f3 = '`'.repeat(3), f4 = '`'.repeat(4), box = { codeBlock: (l, c) => '<pre>' + l + '|' + c + '</pre>' }, repo = { repoUrl: 'https://example.test/repo' };
    const one = r('run ' + f3 + 'ls -la' + f3 + ' here', box);
    check('T-0725: three backticks, words and three backticks on ONE line: the words are the code, none of them is taken for the language, and the text around stays', one === 'run <pre>|ls -la</pre> here', JSON.stringify(one));
    const two = r(f3 + 'a b' + f3 + ' and ' + f3 + 'c' + f3, box);
    check('T-0725: two such blocks on one line are two boxes with the text between them', two === '<pre>|a b</pre> and <pre>|c</pre>', JSON.stringify(two));
    const sp = [r(f3 + ' ls ' + f3, box), r(f3 + 'word' + f3, box)];
    check('T-0725: the spaces inside the two runs are left out, and a single word between them is the code', sp[0] === '<pre>|ls</pre>' && sp[1] === '<pre>|word</pre>', JSON.stringify(sp));
    const many = r(f3 + 'js title\nconst a = 1;\n' + f3 + ' after', box);
    check('T-0725: a block over several lines is as before: the first word is the language and the rest of that line is left out', many === '<pre>js|const a = 1;</pre> after', JSON.stringify(many));
    const four = [r(f4 + 'a ' + f3 + ' b' + f4, box), r(f4 + '\nx ' + f3 + 'y' + f3 + ' z\n' + f4, box)];
    check('T-0725: a one-line block opened with four ends at four, and one-line blocks inside a block of four stay its text', four[0] === '<pre>|a ' + f3 + ' b</pre>' && four[1] === '<pre>|x ' + f3 + 'y' + f3 + ' z</pre>', JSON.stringify(four));
    const fp = ['REVIEW 0123456789abcdef part 1/2', 'PASS 0123456789abcdef', 'FAIL 0123456789abcdef the count is wrong', '**PASS** 0123456789abcdef', 'PASS **0123456789abcdef**'].map(x => r(x, repo));
    check('T-0725: the 16 digits after REVIEW, PASS or FAIL are a fingerprint, not a commit: no commit link, also in bold', fp.every(h => !/shalink/.test(h) && h.includes('0123456789abcdef')), JSON.stringify(fp));
    const sha = ['fixed in 5e0ef8a', 'PASS 5e0ef8a', 'PASS 0123456789abcdef0123456789abcdef01234567', 'see 0123456789abcdef', 'PASSED 0123456789abcdef', 'BYPASS 0123456789abcdef'].map(x => r(x, repo));
    check('T-0725: every other run of hex digits is a commit link as before (7 or 40 digits after PASS, 16 after another word)', sha.every(h => (h.match(/class="shalink"/g) || []).length === 1), JSON.stringify(sha));
    // The block rule by itself (MD.fences) against three patterns, on small made-up messages: every row of up to five pieces, and 20,000
    // longer rows from a fixed seed. The patterns are fine for small messages; two of them need time by the cube of a run's length.
    const live = new RegExp(f3 + '([a-zA-Z0-9_+#.-]*)[^\\n]*\\n?([\\s\\S]*?)' + f3, 'g');                                // the rule that was live until this change
    const b685 = new RegExp('(`{3,})([a-zA-Z0-9_+#.-]*)[^\\n]*\\n?([\\s\\S]*?)\\1', 'g');                                 // T-0685 part B's rule (never live)
    const asPat = new RegExp('(`{3,})(?:([^\\n]*?)(?<!`)\\1|([a-zA-Z0-9_+#.-]*)[^\\n]*\\n([\\s\\S]*?)(?<!`)\\1|\\1(`*))', 'g');   // the new rule written as a pattern: a later run on the same line, a later run on a later line, the run itself
    const reader = typeof MD.fences === 'function' ? MD.fences : () => 'this renderer has no block rule of its own';
    const via = { reader: (raw, b) => reader(raw, (lang, code) => '<' + (b.push([lang, code]) - 1) + '>'),
      live: (raw, b) => raw.replace(live, (m, lang, code) => '<' + (b.push([lang, code.replace(/\n$/, '')]) - 1) + '>'),
      b685: (raw, b) => raw.replace(b685, (m, run, lang, code) => '<' + (b.push([lang, code.replace(/\n$/, '')]) - 1) + '>'),
      asPat: (raw, b) => raw.replace(asPat, (m, run, one, lang, code, self) => '<' + (b.push(one !== undefined ? ['', one.trim()] : self !== undefined ? ['', ''] : [lang, code.replace(/\n$/, '')]) - 1) + '>') };
    const how = (name, raw) => { const b = []; return JSON.stringify([via[name](raw, b), b]); };
    const twoOnALine = /`{3}[^\n]*[^`\n][^\n]*`{3}/, longer = /`{4}/;                                                   // a line with two runs of three or more; a run longer than three
    const msgs = new Set(), P = ['`', f3, f4, 'a', 'js', ' ', '\n'], Q = ['`', '``', f3, f3, f4, f4, '`'.repeat(5), '`'.repeat(6), 'a', 'js', 'x y', ' ', ' ', '\n', '\n', '\n'];
    const rows = (s, n) => { msgs.add(s); if (n) for (const x of P) rows(s + x, n - 1); };
    rows('', 5);
    let seed = 725; const rnd = n => (seed = seed * 48271 % 2147483647) % n;
    for (let i = 0; i < 20000; i++) { let s = ''; for (let n = 7 + rnd(8); n > 0; n--) s += Q[rnd(Q.length)]; msgs.add(s); }
    const bad = { asPat: [], live: [], b685: [] }; let nLive = 0, nB = 0;
    for (const s of msgs) {
      const got = how('reader', s), alone = !twoOnALine.test(s);
      if (got !== how('asPat', s)) bad.asPat.push(s);
      if (alone && !longer.test(s)) { nLive++; if (got !== how('live', s)) bad.live.push(s); }
      if (alone) { nB++; if (got !== how('b685', s)) bad.b685.push(s); }
    }
    check('T-0725: the block rule read by hand gives what the same rule written as a pattern gives, on every small made-up message (' + msgs.size + ')', !bad.asPat.length && msgs.size > 30000, bad.asPat.length + ' differ, the first: ' + JSON.stringify(bad.asPat.slice(0, 3)));
    check('T-0725: where the runs are three backticks, one on a line at most, the block rule gives what the live pattern gave (' + nLive + ' messages)', !bad.live.length && nLive > 5000, bad.live.length + ' differ, the first: ' + JSON.stringify(bad.live.slice(0, 3)));
    check('T-0725: where no line has two runs, however long they are, the block rule gives what the pattern of T-0685 part B gave (' + nB + ' messages)', !bad.b685.length && nB > 20000, bad.b685.length + ' differ, the first: ' + JSON.stringify(bad.b685.slice(0, 3)));
    // Time: the small size first, and nothing after the first slow call: a rule that needs time by the cube of a run or of a word fails
    // here in a second and is never tried on the big size (minutes). The last shape: the pattern that was live until this change needed
    // 3 seconds for three backticks and 2,500 letters.
    const ms = s => { const t0 = process.hrtime.bigint(); MD.render(s, {}); return Number(process.hrtime.bigint() - t0) / 1e6; };
    const shapes = { 'n backticks': n => '`'.repeat(n), 'n backticks and words after them': n => '`'.repeat(n) + ' and then some words', 'two lines of n/2 backticks': n => '`'.repeat(n / 2) + '\n' + '`'.repeat(n / 2), 'three backticks and n letters with no end': n => '`'.repeat(3) + 'x'.repeat(n) };
    let slow = '';
    for (const n of [2000, 20000]) for (const [what, make] of Object.entries(shapes)) { if (slow) break; const t = ms(make(n)); if (t >= 250) slow = what + ', n = ' + n + ': ' + Math.round(t) + ' ms'; }
    check('T-0725: a message of 20,000 backticks is drawn in under a quarter of a second: alone, with words after it, and as two lines of 10,000; and so are three backticks with 20,000 letters after them and no end (2,000 are tried first)', !slow, slow);
    // T-0748 (1): the block rule looks for every line end ONCE, however many blocks stand on a line. Counted, not timed: the text is handed
    // over as a String object whose indexOf adds up the characters it passes, and the answer must be the plain text's answer.
    { let looked = 0; class Counted extends String { indexOf(what, from) { const at = super.indexOf(what, from); looked += (at === -1 ? this.length : at) - (from || 0) + 1; return at; } }
      const one = (f3 + 'a' + f3 + ' ').repeat(2000), texts = { 'one line of 2,000 one-line blocks with no line end': one, 'two such lines of 1,000 and a block over three lines after them': one.slice(0, 8000) + '\n' + one.slice(0, 8000) + '\n' + f3 + 'js\nconst a = 1;\n' + f3 };
      const got = Object.entries(texts).map(([what, s]) => { looked = 0; const b = [], c = []; const out = reader(new Counted(s), (lang, code) => '<' + (b.push([lang, code]) - 1) + '>');
        return { what, chars: s.length, looked, boxes: b.length, same: out === reader(s, (lang, code) => '<' + (c.push([lang, code]) - 1) + '>') && JSON.stringify(b) === JSON.stringify(c) }; });
      check('T-0748: the block rule looks for every line end once, however many blocks a line holds: for 2,000 one-line blocks on one line, and for two such lines with a block over three lines after them, it passes fewer characters than three times the text (counted, not timed) and gives the boxes it gives for the plain text',
        got.every(g => g.same && g.boxes >= 2000 && g.looked > 0 && g.looked <= 3 * g.chars), JSON.stringify(got)); }
    // T-0748 (2): "only the code" of a text (the Code tab's switch) reads its blocks by the same rule. Where the runs are three backticks, one on a
    // line at most, that is what the tab's own pattern gave until now; a block of four and a block on one line are read as a message draws them.
    { const only = typeof MD.codeOnly === 'function' ? MD.codeOnly : () => 'this renderer has no codeOnly';
      const tab = raw => { const re = new RegExp(f3 + '[^\\n]*\\n([\\s\\S]*?)' + f3, 'g'), b = []; let m; while ((m = re.exec(raw)) !== null) b.push(m[1].replace(/\n$/, '')); return b.length ? b.join('\n\n') : null; };   // the pattern that stood in the page
      const differ = []; let nTab = 0;
      for (const s of msgs) if (!twoOnALine.test(s) && !longer.test(s)) { nTab++; if (only(s) !== tab(s)) differ.push(s); }
      const four = only('words\n' + f4 + 'js\nconst a = 1;\n' + f3 + '\nconst b = 2;\n' + f4 + '\nmore words ' + f3 + 'ls -la' + f3 + ' and the end');
      check('T-0748: "only the code" of a text gives what the Code tab\'s own pattern gave where the runs are three backticks, one on a line at most (' + nTab + ' messages); it keeps a block of four whole, with the line of three inside it, and reads a block on one line; a text with no block gives null',
        !differ.length && nTab > 5000 && four === 'const a = 1;\n' + f3 + '\nconst b = 2;\n\nls -la' && only('no block here') === null && only('') === null && only(null) === null, differ.length + ' differ, the first: ' + JSON.stringify(differ.slice(0, 3)) + ' ' + JSON.stringify(four)); }
    // T-0748 (3): a text without its code (a request's email). Where no run is longer than three backticks that is what the email's own pattern gave
    // until now; a block of four is left out whole, and a run that is never closed still takes the rest with it.
    { const without = typeof MD.withoutCode === 'function' ? MD.withoutCode : () => 'this renderer has no withoutCode';
      const mail = raw => raw.replace(new RegExp(f3 + '[\\s\\S]*?(' + f3 + '|$)', 'g'), '<>');   // the pattern that stood in server.js
      const differ = []; let nMail = 0;
      for (const s of msgs) if (!longer.test(s)) { nMail++; if (without(s, '<>') !== mail(s)) differ.push(s); }
      const four = without('Done.\n' + f4 + 'diff\n+ one\n' + f3 + '\n+ two\n' + f4 + '\nAfter it.', '<>'), open = without('Before ' + f4 + ' and the rest', '<>'), money = without('a ' + f3 + 'x' + f3 + ' b', '$&');
      check('T-0748: a text without its code gives what the email\'s own pattern gave where no run is longer than three backticks (' + nMail + ' messages); a block of four with a line of three inside is left out whole and the words after it stay; a run that is never closed takes the rest with it; the word put in is taken as it is',
        !differ.length && nMail > 7000 && four === 'Done.\n<>\nAfter it.' && open === 'Before <>' && money === 'a $& b', differ.length + ' differ, the first: ' + JSON.stringify(differ.slice(0, 3)) + ' ' + JSON.stringify([four, open, money])); }
  }
  check('language aliases normalise', MD.normLang('JavaScript') === 'js' && MD.normLang('yml') === 'yaml' && MD.normLang('patch') === 'diff');
  const guesses = { 'diff --git a/x b/x\n@@ -1 +1 @@': 'diff', '{"a": [1, 2]}': 'json', '<div class="x">hi</div>': 'html', '#!/bin/bash\necho hi': 'bash', 'SELECT a FROM b WHERE c = 1': 'sql', 'package main\nfunc main() {}': 'go', 'fn main() {\n let mut x = 1;\n}': 'rust', 'def f(x):\n    return x': 'python', 'const x = () => 1': 'js', 'a: 1\nb: two': 'yaml', '.x { color: red; }': 'css', 'just some words': 'text' };
  for (const [code, lang] of Object.entries(guesses)) check(`detectLang → ${lang}`, MD.detectLang(code) === lang, `got ${MD.detectLang(code)} for ${JSON.stringify(code)}`);
  check('tasks() lists the boxes', JSON.stringify(MD.tasks('- [ ] a\n- [x] b\ntext')) === '[{"index":0,"done":false},{"index":1,"done":true}]');
  check('toggleTask flips only the asked box', MD.toggleTask('- [ ] a\n- [x] b', 1) === '- [ ] a\n- [ ] b' && MD.toggleTask('- [ ] a\n- [x] b', 0) === '- [x] a\n- [x] b');
  console.log('secret guard (T-0068)');
  const kinds = s => MD.findSecrets(s).map(f => f.kind);
  check('AWS access key', kinds('key AKIAIOSFODNN7EXAMPLE here')[0] === 'AWS access key');
  check('Anthropic key', kinds('sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123')[0] === 'Anthropic API key');
  check('Stripe live key', kinds('sk_live_ABCDEFGHIJKLMNOPQRSTUVWX')[0] === 'Stripe key');
  check('GitHub token', kinds('ghp_abcdefghijklmnopqrstuvwxyz0123456789ABCD')[0] === 'GitHub token');
  check('private key block', kinds('-----BEGIN RSA PRIVATE KEY-----\nMIIE...\n-----END RSA PRIVATE KEY-----')[0] === 'private key');
  check('bearer token', kinds('curl -H "Authorization: Bearer abcdefghijklmnopqrstuvwxyz0123"')[0] === 'bearer token');
  check('JWT', kinds('eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dBjftJeZ4CVPmB92K27uhbUJU1p1r_wW1gFWFOEjXk')[0] === 'JWT');
  check('.env style secret line', kinds('STRIPE_SECRET_KEY=abc123def456ghi789\nOTHER=1')[0] === 'password or secret value' && MD.findSecrets('STRIPE_SECRET_KEY=abc123def456ghi789')[0].match === 'abc123def456ghi789');
  check('Chamber agent token', kinds('CHAMBER_TOKEN=chk_deadbeef_ABCDEFGHIJKLMNOPQRSTUVWXYZ012345').includes('Chamber agent token'));
  check('normal prose never fires', MD.findSecrets('Please rotate the AWS key and the Stripe secret before Friday. The password policy is 12 chars. Bearer of bad news: the token bucket is full. See T-0068 and commit 5e0ef8a.').length === 0, JSON.stringify(MD.findSecrets('Please rotate the AWS key and the Stripe secret before Friday.')));
  check('placeholders do not fire', MD.findSecrets('API_KEY=<your-key-here>\nSECRET_TOKEN=...\nPASSWORD=changeme123').length === 0);
  check('short values do not fire', MD.findSecrets('DB_PASSWORD=abc').length === 0);
  const found = MD.findSecrets('token sk_live_ABCDEFGHIJKLMNOPQRSTUVWX and AKIAIOSFODNN7EXAMPLE');
  check('redact replaces every match and keeps the rest', MD.redact('token sk_live_ABCDEFGHIJKLMNOPQRSTUVWX and AKIAIOSFODNN7EXAMPLE', found, { sk_live_ABCDEFGHIJKLMNOPQRSTUVWX: 'abcdef0123', AKIAIOSFODNN7EXAMPLE: '99999999ff' }) === 'token [redacted Stripe key …abcdef01] and [redacted AWS access key …99999999]');
  check('an already redacted line does not fire again', MD.findSecrets('STRIPE_KEY=[redacted Stripe key …abcdef01]').length === 0);
  check('a [text](link) keeps the & between its parameters', MD.render('[x](https://a.example/?a=1&b=2)').includes('href="https://a.example/?a=1&amp;b=2"'), MD.render('[x](https://a.example/?a=1&b=2)'));
  check('a link can never close its own quotes', !/href="[^"]*"[^>]*on\w+=/.test(MD.render('[x](https://a.example/"onmouseover="alert(1))')) && !MD.render("[x](https://a.example/'onmouseover='alert(1))").includes("'onmouseover"));
  return { pass, fail };
}
if (require.main === module) { const res = run(false); console.log(`\n${res.pass} passed, ${res.fail} failed`); process.exit(res.fail ? 1 : 0); }
module.exports = { run };
