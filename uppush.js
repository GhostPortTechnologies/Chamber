// uppush.js: alerts for the native Android app without Google, through UnifiedPush (T-0388). Zero dependencies.
// A small "distributor" app on the phone (ntfy, for example) holds one connection to a push server and wakes the apps registered
// with it. The Chamber app hands Chamber the https address and the Web Push keys it was given; Chamber sends that address a
// wake-up that says nothing but {"kind":"wake"}, encrypted to the phone's keys (RFC 8291) and signed with Chamber's VAPID key.
// A signed-in person names the host, so this file is mostly about where Chamber refuses to go. Which hosts a workspace allows
// is its owner's setting and is asked in accounts.js; everything else is here.
// SPDX-License-Identifier: FSL-1.1-ALv2  |  Copyright (C) 2026 GhostPort Technologies
'use strict';
const crypto = require('crypto'); const https = require('https'); const net = require('net');
const netguard = require('./netguard');                                    // the name is looked up through it when the connection is made
const { vapidHeader } = require('./push');
function webPushEncrypt(plain, p256dh, auth, fixed) {
  const ua = Buffer.from(String(p256dh), 'base64url'), secret16 = Buffer.from(String(auth), 'base64url');
  if (ua.length !== 65 || ua[0] !== 4 || secret16.length !== 16) throw new Error('bad Web Push keys');
  const ecdh = crypto.createECDH('prime256v1');
  if (fixed && fixed.asPrivate) ecdh.setPrivateKey(Buffer.from(fixed.asPrivate, 'base64url')); else ecdh.generateKeys();
  const as = ecdh.getPublicKey(), shared = ecdh.computeSecret(ua);          // throws when the phone's key is not a point on the curve
  const mac = (key, data) => crypto.createHmac('sha256', key).update(data).digest();
  const ikm = mac(mac(secret16, shared), Buffer.concat([Buffer.from('WebPush: info\0'), ua, as, Buffer.from([1])]));
  const salt = fixed && fixed.salt ? Buffer.from(fixed.salt, 'base64url') : crypto.randomBytes(16), prk = mac(salt, ikm);
  const cek = mac(prk, Buffer.from('Content-Encoding: aes128gcm\0\x01')).subarray(0, 16), nonce = mac(prk, Buffer.from('Content-Encoding: nonce\0\x01')).subarray(0, 12);
  const c = crypto.createCipheriv('aes-128-gcm', cek, nonce);
  const sealed = Buffer.concat([c.update(Buffer.concat([Buffer.from(plain), Buffer.from([2])])), c.final(), c.getAuthTag()]);   // 0x02: the last (and only) record
  const head = Buffer.alloc(21); salt.copy(head, 0); head.writeUInt32BE(4096, 16); head[20] = 65;
  return Buffer.concat([head, as, sealed]);
}
const UP_WAKE = '{"kind":"wake"}';                                           // all a wake-up ever says, as for the Firebase one
const UP_PER_MINUTE = 30, UP_MAX_PER_ACCOUNT = 5, UP_DEFAULT_HOSTS = ['ntfy.sh'];
const UP_LIMITS = { totalMs: 10000 };                                         // the whole exchange with a push server, from the first byte sent to the last read (the tests shorten it)
// '' when the address may be used, else why not, in plain words. Which hosts are allowed is the workspace owner's setting (accounts.js).
function upEndpointProblem(endpoint) {
  if (typeof endpoint !== 'string' || !endpoint || endpoint.length > 1000) return 'the address is missing or longer than 1000 characters';
  let u; try { u = new URL(endpoint); } catch { return 'it is not a web address'; }
  if (u.protocol !== 'https:') return 'it must start with https://';
  if (u.port) return 'only the standard https port is allowed';
  if (u.username || u.password) return 'it must not carry a user name or a password';
  const h = u.hostname.replace(/^\[|\]$/g, '');
  if (net.isIP(h) || /^[0-9.]+$/.test(h) || /^0x/i.test(h)) return 'it must name a host, not a number address';
  if (!netguard.publicHost(h)) return 'that name can only be a machine on a private network';
  if (u.pathname.length < 2) return 'it names a host and nothing else';
  return '';
}
function upHost(endpoint) { try { return new URL(String(endpoint)).hostname.toLowerCase().replace(/\.$/, ''); } catch { return ''; } }
// A host name as an owner types it into the allowed list -> its exact ASCII form, or '' when it is not a plain public host name.
function upHostName(name) {
  const s = String(name || '').trim().toLowerCase();
  if (!s || s.length > 253 || /[\s/:@?#\[\]\\*]/.test(s)) return '';
  let h; try { h = new URL('https://' + s + '/x').hostname.replace(/\.$/, ''); } catch { return ''; }
  return h && !net.isIP(h) && !/^[0-9.]+$/.test(h) && netguard.publicHost(h) ? h : '';
}
function upKeysOk(keys) {
  if (!keys || typeof keys.p256dh !== 'string' || typeof keys.auth !== 'string' || !/^[A-Za-z0-9_-]{87}$/.test(keys.p256dh) || !/^[A-Za-z0-9_-]{22}$/.test(keys.auth)) return false;
  try { webPushEncrypt('x', keys.p256dh, keys.auth); return true; } catch { return false; }
}
// What goes over the wire for one wake-up: { hostname, path, headers, body }. Kept apart from the sending so the tests can open it.
function upRequest(sub) {
  const u = new URL(sub.endpoint), body = webPushEncrypt(UP_WAKE, sub.keys.p256dh, sub.keys.auth);
  return { hostname: u.hostname, path: u.pathname + u.search, body,
    headers: { Authorization: vapidHeader(sub.endpoint), TTL: '86400', Urgency: 'high', 'Content-Encoding': 'aes128gcm', 'Content-Type': 'application/octet-stream', 'Content-Length': String(body.length) } };
}
function upWhyNot(status) {
  if (status === 404 || status === 410) return 'the phone no longer takes alerts at that address (the app was removed, signed out, or registered again)';
  if (status >= 300 && status < 400) return 'the push server answered with a redirect, which Chamber does not follow';
  if (status === 401 || status === 403) return `the push server refused the wake-up (HTTP ${status})`;
  if (status === 413) return 'the push server found the wake-up too large (HTTP 413)';
  if (status === 429) return 'the push server asked Chamber to slow down (HTTP 429)';
  if (status >= 500) return `the push server had a problem (HTTP ${status})`;
  return `the push server turned it down (HTTP ${status})`;
}
const upSent = new Map();                                                    // a hash of the address -> when its last wake-ups went out
function upSendDetail(sub) {                                                 // the same answer shape as the others, plus state 'held' (too many in a minute: not sent, not a failure)
  const bad = upEndpointProblem(sub && sub.endpoint) || (upKeysOk(sub.keys) ? '' : 'its keys are missing or damaged');
  if (bad) return Promise.resolve({ state: 'gone', status: 0, why: 'not a usable UnifiedPush address: ' + bad });
  const now = Date.now(), k = crypto.createHash('sha256').update(sub.endpoint).digest('hex'), recent = (upSent.get(k) || []).filter(t => now - t < 60e3);
  if (recent.length >= UP_PER_MINUTE) return Promise.resolve({ state: 'held', status: 0, why: `more than ${UP_PER_MINUTE} wake-ups for this phone in one minute; the next one goes out when the minute is over` });
  recent.push(now); upSent.set(k, recent); if (upSent.size > 5000) for (const [key, v] of upSent) if (!v.some(t => now - t < 60e3)) upSent.delete(key);
  let rq; try { rq = upRequest(sub); } catch { return Promise.resolve({ state: 'gone', status: 0, why: 'not a usable UnifiedPush address: its keys are damaged' }); }   // never a thrown error out of a send
  if (process.env.CHAMBER_TEST_HOOKS === '1') {                               // tests only: never the network. The message is built for real above
    if (rq.hostname === 'ok.up.invalid') return Promise.resolve({ state: 'ok', status: 201, why: null });
    if (rq.hostname === 'gone.up.invalid') return Promise.resolve({ state: 'gone', status: 410, why: upWhyNot(410) });
    if (rq.hostname === 'moved.up.invalid') return Promise.resolve({ state: 'error', status: 302, why: upWhyNot(302) });
  }
  return new Promise(settle => {
    // One answer per send, whatever happens first: the end of the reply, an error on it, an error on the request, or the time limit.
    let timer = null, done = false, late = false; const resolve = v => { if (done) return; done = true; clearTimeout(timer); settle(v); };
    const lateWhy = () => `the push server did not finish its answer within ${Math.round(UP_LIMITS.totalMs / 1000)} seconds`;
    try {
      const req = https.request({ hostname: rq.hostname, port: 443, path: rq.path, method: 'POST', timeout: UP_LIMITS.totalMs /* T-0393: the same value as the whole-exchange limit */, headers: rq.headers, agent: false,
        lookup: (host, opts, cb) => netguard.safeLookup(host, { ...(typeof opts === 'object' && opts ? opts : {}), family: 4 }, cb) }, res => {
        let seen = 0, cut = false; res.on('data', c => { seen += c.length; if (seen > 65536 && !cut) { cut = true; req.destroy(); } });   // read and dropped: the answer's text is never used
        res.on('end', () => { const st = res.statusCode; resolve(st === 404 || st === 410 ? { state: 'gone', status: st, why: upWhyNot(st) } : st >= 200 && st < 300 ? { state: 'ok', status: st, why: null } : { state: 'error', status: st, why: upWhyNot(st) }); });
        const broken = () => resolve({ state: 'error', status: res.statusCode || 0, why: late ? lateWhy() : cut ? 'the push server sent more than Chamber reads' : 'the push server broke off its answer half way' });   // `late`: when the time limit ends a reply, Node may raise the reply's error before the request's
        res.on('error', broken);   // a reply that is cut off (by us at 64 KB, or by the server) raises an error on the reply itself. Today's Node keeps quiet about it when nobody listens; this code does not rely on that
        res.on('close', broken);   // only reached when the answer did not end properly
      });
      const tooLate = () => { late = true; req.destroy(Object.assign(new Error('timeout'), { code: 'ETIMEOUT10' })); };
      timer = setTimeout(tooLate, UP_LIMITS.totalMs);   // `timeout` below only counts silence; a server that drips a byte now and then would keep the connection for hours
      req.on('timeout', tooLate);
      req.on('error', e => resolve({ state: 'error', status: 0, why: e.code === 'EPRIVATE' ? 'the push server\'s name points to a private address, so Chamber does not call it' : e.code === 'ETIMEOUT10' ? lateWhy() : `Chamber could not reach the push server (${e.code || 'no connection'})` }));
      req.end(rq.body);
    } catch (e) { resolve({ state: 'error', status: 0, why: 'Chamber could not send it' }); }
  });
}

module.exports = { webPushEncrypt, upEndpointProblem, upHost, upHostName, upKeysOk, upRequest, sendDetail: upSendDetail, UP_LIMITS, UP_PER_MINUTE, UP_MAX_PER_ACCOUNT, UP_DEFAULT_HOSTS, UP_WAKE };
