#!/usr/bin/env node
// tools/snapshot.js — consistent copy of a Chamber data directory, and verification of one (T-0026).
//
//   node tools/snapshot.js <data-dir> <dest-dir>   copy accounts/workspace JSON files and take a transactional
//                                                  snapshot of every SQLite chat database (VACUUM INTO), then
//                                                  integrity-check each copy. Prints one JSON summary line.
//   node tools/snapshot.js <data-dir> <dest-dir> --no-files
//                                                  the same, but leaves out the bytes of uploaded files (ws/<id>/files/).
//                                                  chamber-backup v3 copies those to backup storage ONCE each instead of
//                                                  inside every nightly archive (T-0183); the summary counts what was left out.
//   node tools/snapshot.js --verify <dir>          integrity-check every chamber.db under <dir> and parse every
//                                                  JSON file; prints the same summary. Exit 1 on any problem.
//   A state file that a workspace's owner lock keeps sealed is not JSON and is not opened here (this tool has no key):
//   it is copied as it is and counted in sealed_files, see checkJson (T-0694).
//
// Why not tar the live directory: chamber.db plus its -wal file change while tar reads them, so a restore could
// get a database that never existed. VACUUM INTO writes a clean single-file copy inside one read transaction.
// Sessions are deliberately left out (they are short-lived and hold login tokens).
//
// SPDX-License-Identifier: FSL-1.1-ALv2  |  Copyright (C) 2026 GhostPort Technologies
'use strict';
const fs = require('fs');
const path = require('path');
const { DatabaseSync } = require('node:sqlite');
const wscrypt = require('../wscrypt');                                        // T-0694: what a sealed file looks like, from the code that writes it

const SKIP = new Set(['sessions.json', 'backup-status.json', 'restore-drill-status.json']);
const summary = { ok: true, workspaces: 0, databases: 0, messages: 0, json_files: 0, sealed_files: 0, bytes: 0, problems: [] };
const NO_FILES = process.argv[4] === '--no-files', IS_UPLOAD = rel => /^(ws\/[^/]+\/)?files\//.test(rel.split(path.sep).join('/'));   // T-0183

function walk(dir, fn, rel = '') {
  for (const e of fs.readdirSync(path.join(dir, rel), { withFileTypes: true })) {
    if (e.name.startsWith('.')) continue;                                      // dotfiles/dirs (.aws cli cache etc.) are not Chamber data
    const r = path.join(rel, e.name);
    if (e.isDirectory()) walk(dir, fn, r); else fn(r, e);
  }
}

function snapshotDb(src, dest) {
  fs.mkdirSync(path.dirname(dest), { recursive: true });
  const db = new DatabaseSync(src);
  try {
    db.exec('PRAGMA busy_timeout = 5000');
    try { db.exec('PRAGMA wal_checkpoint(TRUNCATE)'); } catch (e) { /* a writer was busy; VACUUM INTO is still consistent */ }
    db.prepare('VACUUM INTO ?').run(dest);
  } finally { db.close(); }
}

function checkDb(file) {
  const db = new DatabaseSync(file, { readOnly: true });
  try {
    const ic = db.prepare('PRAGMA integrity_check').all().map(r => Object.values(r)[0]).join(';');
    if (ic !== 'ok') { summary.ok = false; summary.problems.push(`${file}: integrity_check ${ic.slice(0, 120)}`); return; }
    summary.databases++;
    summary.messages += db.prepare('SELECT COUNT(*) AS n FROM messages').get().n;
  } catch (e) { summary.ok = false; summary.problems.push(`${file}: ${e.message}`); }
  finally { db.close(); }
}

// T-0694 (18 Dec 2026): while a workspace's owner lock is on, the app keeps that workspace's state files sealed with the
// workspace key (wsfiles.js; wscrypt.js encBytes: a marker, 12 bytes, the sealed bytes, 16 bytes). Such a file is not JSON, and
// this tool has no key and must never have one. Before this, the first locked workspace on a server stopped every backup of
// that server with "bad JSON". Now a sealed file is copied as it is, like every other file, and counted in sealed_files.
// What can be judged without a key is still judged, so real damage keeps failing the run:
//  - a sealed file belongs only in a workspace whose lock is on record: accounts.json in the same data folder,
//    workspaces.<id>.lock.state. The app writes that record before it seals the first file and removes it only after the last
//    file is plain again (accounts.js), so a sealed file without it is one that nothing can open;
//  - it cannot be shorter than nothing, sealed (SEAL_MIN, taken from wscrypt itself so the two cannot drift apart).
// A changed byte inside a sealed file shows only when its owner opens it: nobody without the key can tell, here or anywhere.
const SEAL_MIN = wscrypt.encBytes(wscrypt.newKey(), Buffer.alloc(0)).length;
const wsOf = rel => { const m = /^ws\/([^/]+)\//.exec(rel.split(path.sep).join('/')); return m ? m[1] : null; };
const lockSeen = new Set();
function hasLock(root, ws) {   // accounts.json is read again whenever the answer would be no: a lock may have been switched on since the last look
  if (lockSeen.has(ws)) return true;
  try {
    const a = JSON.parse(fs.readFileSync(path.join(root, 'accounts.json'), 'utf8'));
    for (const [id, w] of Object.entries((a && a.workspaces) || {})) if (w && w.lock && w.lock.state) lockSeen.add(id);
  } catch (e) { /* no accounts file (a server without accounts) or one that does not parse (said where that file itself is checked): no lock on record */ }
  return lockSeen.has(ws);
}

function checkJson(file, root, rel) {   // root: the data folder whose accounts.json says which workspaces have the lock; rel: the file's place in it
  try {
    const buf = fs.readFileSync(file);
    if (wscrypt.isEncBytes(buf)) {
      const ws = wsOf(rel);
      if (!ws || !hasLock(root, ws)) { summary.ok = false; summary.problems.push(`${file}: sealed, but ${ws ? 'its workspace has no owner lock on record' : 'it is not in a workspace'}`); }
      else if (buf.length < SEAL_MIN) { summary.ok = false; summary.problems.push(`${file}: sealed file cut short (${buf.length} bytes; the shortest there can be is ${SEAL_MIN})`); }
      else summary.sealed_files++;
      return;
    }
    JSON.parse(buf.toString('utf8')); summary.json_files++;
  }
  catch (e) { summary.ok = false; summary.problems.push(`${file}: bad JSON (${e.message})`); }
}

const [a, b] = process.argv.slice(2);
if (a === '--verify' && b) {
  walk(b, (rel) => {
    const f = path.join(b, rel);
    if (rel.endsWith('.db')) checkDb(f);
    else if (rel.endsWith('.json') && !SKIP.has(path.basename(rel))) checkJson(f, b, rel);   // the lock record of the folder being checked
    summary.bytes += fs.statSync(f).size;
  });
  summary.workspaces = fs.existsSync(path.join(b, 'ws')) ? fs.readdirSync(path.join(b, 'ws')).length : 0;
} else if (a && b && a !== '--verify') {
  const src = a, dest = b;
  fs.mkdirSync(dest, { recursive: true, mode: 0o700 });
  walk(src, (rel) => {
    const base = path.basename(rel);
    if (rel.split(path.sep).join('/').startsWith('deploy/browser-last/')) return;   // screenshots of the last release check: not customer data, megabytes every night
    if (NO_FILES && IS_UPLOAD(rel)) { if (!base.endsWith('.part')) { summary.files_left_out = (summary.files_left_out || 0) + 1; summary.file_bytes_left_out = (summary.file_bytes_left_out || 0) + fs.statSync(path.join(src, rel)).size; } return; }
    if (SKIP.has(base) || base.endsWith('.db-wal') || base.endsWith('.db-shm') || base.endsWith('.migrated') || /\.tmp\.\d+$/.test(base)) return;
    const from = path.join(src, rel), to = path.join(dest, rel);
    if (base.endsWith('.db')) { snapshotDb(from, to); checkDb(to); }
    else { fs.mkdirSync(path.dirname(to), { recursive: true }); fs.copyFileSync(from, to); if (base.endsWith('.json')) checkJson(to, src, rel); }   // the lock record as it is now, in the live folder (the copy of accounts.json may not be made yet)
    fs.chmodSync(to, 0o600);
    summary.bytes += fs.statSync(to).size;
  });
  summary.workspaces = fs.existsSync(path.join(dest, 'ws')) ? fs.readdirSync(path.join(dest, 'ws')).length : 0;
} else {
  console.error('usage: snapshot.js <data-dir> <dest-dir> | --verify <dir>'); process.exit(2);
}
console.log(JSON.stringify(summary));
process.exit(summary.ok ? 0 : 1);
