// netguard.js (T-0235, pen test 2026-11-16): keep server-side requests that a user can aim (room mirrors) away from
// private addresses. The address is checked when the connection is made, after the name is looked up, so a public-looking
// name that points at 127.0.0.1, 10.x, 169.254.169.254 (cloud metadata) or similar is refused, also if it changes later.
// SPDX-License-Identifier: FSL-1.1-ALv2  |  Copyright (C) 2026 GhostPort Technologies
'use strict';
const dns = require('dns');
const net = require('net');

// True for any address that is not on the public internet: loopback, private networks, link-local (metadata), carrier NAT,
// multicast and reserved ranges, IPv6 loopback / unique-local / link-local, and IPv4 written as IPv6 in any of its forms (T-0567).
function privateAddr(ip) {
  const s = String(ip || '').replace(/^\[|\]$/g, '').toLowerCase();
  if (net.isIPv4(s)) {
    const [a, b] = s.split('.').map(Number);
    return a === 0 || a === 10 || a === 127 || (a === 169 && b === 254) || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168)
        || (a === 100 && b >= 64 && b <= 127) || (a === 198 && (b === 18 || b === 19)) || a >= 224;
  }
  const g = v6parts(s);
  if (g) {                                                                     // T-0567: judged by its numbers, not by how it is written
    const zero = n => g.slice(0, n).every(x => x === 0), v4 = () => [g[6] >> 8, g[6] & 255, g[7] >> 8, g[7] & 255].join('.');
    if (zero(8) || (zero(7) && g[7] === 1)) return true;                       // :: and ::1
    if (zero(5) && g[5] === 0xffff) return privateAddr(v4());                  // ::ffff:a.b.c.d, also written ::ffff:7f00:1 (IPv4 written as IPv6)
    if (zero(4) && g[4] === 0xffff && g[5] === 0) return privateAddr(v4());    // ::ffff:0:a.b.c.d
    if (zero(6)) return privateAddr(v4());                                     // ::a.b.c.d (the old "compatible" form)
    if (g[0] === 0x64 && g[1] === 0xff9b && g.slice(2, 6).every(x => x === 0)) return privateAddr(v4());   // 64:ff9b::a.b.c.d (NAT64)
    if (g[0] === 0x2002) return privateAddr([g[1] >> 8, g[1] & 255, g[2] >> 8, g[2] & 255].join('.'));   // 6to4 carries an IPv4 address too
    if (g[0] === 0x2001 && g[1] === 0) return true;                            // Teredo: an IPv4 address in disguise
    return (g[0] & 0xe000) !== 0x2000;                                         // only 2000::/3 is the public IPv6 internet: the rest is local, private, multicast or reserved
  }
  return true;                                                                 // not an address at all: treat as unsafe
}

// T-0567 (red-team finding 45): an IPv6 address as its eight 16-bit numbers, or null. Takes every way of writing one: "::"
// anywhere, a dotted IPv4 ending, a zone (%eth0), upper case. A URL writes [::ffff:127.0.0.1] as [::ffff:7f00:1], so the text
// alone cannot be trusted to show an IPv4 address inside.
function v6parts(text) {
  let s = String(text || '').split('%')[0].toLowerCase();
  if (!net.isIPv6(s)) return null;
  const d = s.match(/^(.*:)(\d+)\.(\d+)\.(\d+)\.(\d+)$/);
  if (d) s = d[1] + ((+d[2] << 8) | +d[3]).toString(16) + ':' + ((+d[4] << 8) | +d[5]).toString(16);
  const [head, rest] = s.split('::'), h = head ? head.split(':') : [], t = rest ? rest.split(':') : [];
  const all = [...h, ...Array(rest === undefined ? 0 : 8 - h.length - t.length).fill('0'), ...t].map(x => parseInt(x, 16));
  return all.length === 8 && all.every(n => Number.isInteger(n) && n >= 0 && n <= 0xffff) ? all : null;
}

// A dns.lookup stand-in for http(s).request({ lookup }): looks the name up, refuses if ANY answer is private.
function safeLookup(host, opts, cb) {
  if (typeof opts === 'function') { cb = opts; opts = {}; }
  dns.lookup(host, opts, (err, addr, fam) => {
    if (err) return cb(err);
    const list = Array.isArray(addr) ? addr : [{ address: addr, family: fam }];
    if (!list.length || list.some(a => privateAddr(a.address))) return cb(Object.assign(new Error(`refused: ${host} points to a private address`), { code: 'EPRIVATE' }));
    return Array.isArray(addr) ? cb(null, addr) : cb(null, addr, fam);
  });
}

// For a URL the user typed: false when its host is a private address written out, any IPv6 address written out (T-0567), or a
// name that can only be local.
function publicHost(hostname) {
  const h = String(hostname || '').replace(/^\[|\]$/g, '').toLowerCase().replace(/\.$/, '');
  if (!h) return false;
  if (h.includes(':')) return false;                                           // T-0567: no IPv6 address written out (a name never has a colon)
  if (net.isIP(h)) return !privateAddr(h);
  return !(h === 'localhost' || h.endsWith('.localhost') || h.endsWith('.local') || h.endsWith('.internal') || !h.includes('.'));
}

module.exports = { privateAddr, safeLookup, publicHost };
