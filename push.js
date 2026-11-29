// push.js — Web Push for Chamber with VAPID, zero dependencies (T-0013).
// Sends content-free pushes ("something new for you"), so no message text is ever handed to Apple/Google/Mozilla push servers.
// Keys live in <data dir>/vapid.json and are created on first use.
// SPDX-License-Identifier: FSL-1.1-ALv2  |  Copyright (C) 2026 GhostPort Technologies
const crypto = require('crypto'); const fs = require('fs'); const path = require('path'); const https = require('https');
const DATA_DIR = path.dirname(process.env.CHAMBER_DATA || path.join(__dirname, 'chamber.json'));
const KEYFILE = path.join(DATA_DIR, 'vapid.json');
const SUBJECT = process.env.CHAMBER_PUSH_SUBJECT || 'mailto:support@ghostporttechnologies.com';
let keys = null;
function b64u(b) { return Buffer.from(b).toString('base64url'); }
function loadKeys() {
  if (keys) return keys;
  try { keys = JSON.parse(fs.readFileSync(KEYFILE, 'utf8')); return keys; } catch { /* make new */ }
  const { publicKey, privateKey } = crypto.generateKeyPairSync('ec', { namedCurve: 'prime256v1' });
  const pubRaw = publicKey.export({ format: 'jwk' }), privJwk = privateKey.export({ format: 'jwk' });
  keys = { publicKey: b64u(Buffer.concat([Buffer.from([4]), Buffer.from(pubRaw.x, 'base64url'), Buffer.from(pubRaw.y, 'base64url')])), jwk: privJwk };
  fs.mkdirSync(DATA_DIR, { recursive: true }); fs.writeFileSync(KEYFILE, JSON.stringify(keys), { mode: 0o600 });
  return keys;
}
function vapidHeader(endpoint) {
  const k = loadKeys(); const aud = new URL(endpoint).origin;
  const enc = o => b64u(JSON.stringify(o));
  const unsigned = `${enc({ typ: 'JWT', alg: 'ES256' })}.${enc({ aud, exp: Math.floor(Date.now() / 1000) + 12 * 3600, sub: SUBJECT })}`;
  const key = crypto.createPrivateKey({ key: k.jwk, format: 'jwk' });
  const sig = crypto.sign('sha256', Buffer.from(unsigned), { key, dsaEncoding: 'ieee-p1363' });
  return `vapid t=${unsigned}.${b64u(sig)}, k=${k.publicKey}`;
}
// T-0235 (pen test 2026-11-16): a push address must belong to a browser's push service (Chrome/Android and most others: Google FCM;
// Firefox: Mozilla; Safari: Apple; Edge: Microsoft WNS), https on the normal port, no user part. Anything else would let a user make
// this server send requests to an address of their choice. '.invalid' is a reserved name that never resolves (the test suite uses it).
const PUSH_HOST_RE = /^(fcm\.googleapis\.com|android\.googleapis\.com|([a-z0-9-]+\.)*push\.services\.mozilla\.com|([a-z0-9-]+\.)*push\.apple\.com|([a-z0-9-]+\.)*notify\.windows\.com|([a-z0-9-]+\.)+invalid)$/i;
function endpointOk(endpoint) {
  try { const u = new URL(String(endpoint)); return u.protocol === 'https:' && !u.port && !u.username && !u.password && PUSH_HOST_RE.test(u.hostname); } catch { return false; }
}
// T-0335: why a push did not go through, in words a person can act on.
function whyNot(status) {
  if (status === 404 || status === 410) return 'the browser no longer takes alerts for this device (reset, signed out, or notifications switched off)';
  if (status === 401 || status === 403) return `the push service refused Chamber's key (HTTP ${status})`;
  if (status === 429) return 'the push service asked Chamber to slow down (HTTP 429)';
  if (status >= 500) return `the push service had a problem (HTTP ${status})`;
  return `the push service turned it down (HTTP ${status})`;
}
// T-0355: alerts for the native Android app go through Firebase Cloud Messaging (HTTP v1), with Node only: no package.
// Off until CHAMBER_FCM_KEY_FILE points to a Firebase service-account key file (kept outside the data folder, so it is in no
// workspace export). The message is data-only ({kind:"wake"}), high priority, with no notification block: the app then asks
// Chamber what is waiting over its own signed-in session, so nothing about the message is handed to Google.
const FCM_KEYFILE = process.env.CHAMBER_FCM_KEY_FILE || '';
const FCM_TOKEN_RE = /^[A-Za-z0-9_:-]{20,4096}$/;
let fcmKeyAt = { mtime: 0, key: null }, fcmAccess = { token: null, exp: 0 };
function fcmKey() {                                                          // the key file is looked at each time, so installing or replacing it needs no restart
  if (!FCM_KEYFILE) return null;
  try {
    const mtime = fs.statSync(FCM_KEYFILE).mtimeMs;
    if (mtime === fcmKeyAt.mtime) return fcmKeyAt.key;
    const k = JSON.parse(fs.readFileSync(FCM_KEYFILE, 'utf8'));
    const ok = k && typeof k.project_id === 'string' && /^[a-z0-9-]{4,40}$/.test(k.project_id) && typeof k.client_email === 'string' && typeof k.private_key === 'string' && k.private_key.includes('PRIVATE KEY');
    fcmKeyAt = { mtime, key: ok ? { project_id: k.project_id, client_email: k.client_email, private_key: k.private_key } : null }; fcmAccess = { token: null, exp: 0 };
    return fcmKeyAt.key;
  } catch { fcmKeyAt = { mtime: 0, key: null }; return null; }
}
function fcmAssertion(key, nowSec) {                                         // the signed request for an access token (RS256), for the messaging scope only
  const enc = o => b64u(JSON.stringify(o));
  const unsigned = `${enc({ alg: 'RS256', typ: 'JWT' })}.${enc({ iss: key.client_email, scope: 'https://www.googleapis.com/auth/firebase.messaging', aud: 'https://oauth2.googleapis.com/token', iat: nowSec, exp: nowSec + 3600 })}`;
  return `${unsigned}.${b64u(crypto.sign('RSA-SHA256', Buffer.from(unsigned), key.private_key))}`;
}
const fcmMessage = token => ({ message: { token, data: { kind: 'wake' }, android: { priority: 'HIGH' } } });   // data only: no notification block, no text
function fcmWhyNot(status) {
  if (status === 404) return 'the Chamber app on this phone no longer takes alerts (app removed, its data cleared, or signed out)';
  if (status === 401 || status === 403) return `Google refused Chamber's Firebase key (HTTP ${status})`;
  if (status === 429) return 'Google asked Chamber to slow down (HTTP 429)';
  if (status >= 500) return `Google's push service had a problem (HTTP ${status})`;
  return `Google's push service turned it down (HTTP ${status})`;
}
function googlePost(hostname, pathName, headers, body) {                     // only ever called with the two Google hosts below; resolves { status, json }
  return new Promise((resolve, reject) => {
    const req = https.request({ hostname, path: pathName, method: 'POST', timeout: 10000, headers: { ...headers, 'Content-Length': Buffer.byteLength(body) } }, res => {
      let buf = ''; res.setEncoding('utf8'); res.on('data', c => { if (buf.length < 65536) buf += c; });
      res.on('end', () => { let j = null; try { j = JSON.parse(buf); } catch { /* not JSON */ } resolve({ status: res.statusCode, json: j }); });
    });
    req.on('timeout', () => req.destroy(new Error('did not answer within 10 seconds'))); req.on('error', reject); req.end(body);
  });
}
async function fcmAccessToken(key) {
  const now = Math.floor(Date.now() / 1000);
  if (fcmAccess.token && fcmAccess.exp - 60 > now) return fcmAccess.token;
  const r = await googlePost('oauth2.googleapis.com', '/token', { 'Content-Type': 'application/x-www-form-urlencoded' }, 'grant_type=' + encodeURIComponent('urn:ietf:params:oauth:grant-type:jwt-bearer') + '&assertion=' + fcmAssertion(key, now));
  if (r.status !== 200 || !r.json || typeof r.json.access_token !== 'string') { const e = new Error(`Google refused Chamber's Firebase key (HTTP ${r.status})`); e.keyRefused = true; throw e; }
  fcmAccess = { token: r.json.access_token, exp: now + (Number(r.json.expires_in) || 3600) };
  return fcmAccess.token;
}
async function fcmSendDetail(sub) {                                          // the same answer shape as a web push: { state, status, why }
  const token = String((sub && sub.endpoint) || '').slice(4);
  if (!FCM_TOKEN_RE.test(token)) return { state: 'gone', status: 0, why: 'not a token of the Chamber app' };
  const key = fcmKey();
  if (!key) return { state: 'error', status: 0, why: 'alerts for the Chamber app are not switched on for this Chamber yet' };
  if (process.env.CHAMBER_TEST_HOOKS === '1') {                               // tests only: never the network
    if (token.startsWith('ok-')) return { state: 'ok', status: 200, why: null };
    if (token.startsWith('gone-')) return { state: 'gone', status: 404, why: fcmWhyNot(404) };
    return { state: 'error', status: 0, why: 'test mode: no network' };
  }
  try {
    const access = await fcmAccessToken(key);
    const r = await googlePost('fcm.googleapis.com', `/v1/projects/${key.project_id}/messages:send`, { Authorization: 'Bearer ' + access, 'Content-Type': 'application/json' }, JSON.stringify(fcmMessage(token)));
    if (r.status === 200) return { state: 'ok', status: 200, why: null };
    if (r.status === 404) return { state: 'gone', status: 404, why: fcmWhyNot(404) };
    if (r.status === 401) fcmAccess = { token: null, exp: 0 };                // an access token that stopped working is asked for again next time
    return { state: 'error', status: r.status, why: fcmWhyNot(r.status) };
  } catch (e) { return { state: 'error', status: 0, why: e.keyRefused ? e.message : `Chamber could not reach Google's push service (${e.code || e.message})` }; }
}
// T-0335: one content-free push, with the push service's answer: { state: 'ok' | 'gone' | 'error', status, why }.
function sendDetail(sub) {
  if (sub && sub.provider === 'fcm') return fcmSendDetail(sub);              // T-0355: the native app's device
  return new Promise(resolve => {
    if (!endpointOk(sub && sub.endpoint)) return resolve({ state: 'gone', status: 0, why: 'not an address of a browser push service' });   // T-0235: an address stored before the rule is dropped, never called
    if (process.env.CHAMBER_TEST_HOOKS === '1') {                             // tests only: no network
      const h = new URL(sub.endpoint).hostname;
      if (h === 'ok.push.invalid') return resolve({ state: 'ok', status: 201, why: null });
      if (h === 'gone.push.invalid') return resolve({ state: 'gone', status: 410, why: whyNot(410) });
    }
    try {
      const u = new URL(sub.endpoint);
      const req = https.request({ hostname: u.hostname, path: u.pathname + u.search, method: 'POST', timeout: 10000,
        headers: { Authorization: vapidHeader(sub.endpoint), TTL: '86400', 'Content-Length': '0', Urgency: 'high' } }, res => {
        res.resume(); res.on('end', () => { const st = res.statusCode; resolve(st === 404 || st === 410 ? { state: 'gone', status: st, why: whyNot(st) } : st < 300 ? { state: 'ok', status: st, why: null } : { state: 'error', status: st, why: whyNot(st) }); });
      });
      req.on('timeout', () => req.destroy(new Error('the push service did not answer within 10 seconds')));
      req.on('error', e => resolve({ state: 'error', status: 0, why: /did not answer/.test(e.message) ? e.message : `Chamber could not reach the push service (${e.code || e.message})` }));
      req.end();
    } catch (e) { resolve({ state: 'error', status: 0, why: 'Chamber could not send it (' + e.message + ')' }); }
  });
}
// Send one content-free push. Resolves 'ok', 'gone' (subscription expired: caller should drop it) or 'error'.
function send(sub) { return sendDetail(sub).then(r => r.state); }
module.exports = { vapidHeader /* T-0388: uppush.js signs its wake-ups with the same key */, send, sendDetail, endpointOk, publicKey: () => loadKeys().publicKey, fcmOn: () => !!fcmKey(), fcmTokenOk: t => typeof t === 'string' && FCM_TOKEN_RE.test(t), fcmAssertion, fcmMessage };
