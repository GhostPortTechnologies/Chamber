// cron.js — tiny 5-field cron matcher with IANA time zones, zero dependencies (T-0058).
//   due('30 7 * * 1-5', new Date(), 'America/Los_Angeles')  -> true when it is 07:30 on a weekday in LA
//   valid(spec) -> true/false        next(spec, tz, from) -> Date of the next due minute within 8 days, or null
//   canRun(spec) -> false for a line whose day exists in none of its months (31 February): such a schedule never fires
// Fields: minute hour day-of-month month day-of-week (0-6, 7=Sunday). Each field: * | n | a-b | a,b,c | */n | a-b/n.
// SPDX-License-Identifier: FSL-1.1-ALv2  |  Copyright (C) 2026 GhostPort Technologies
'use strict';
const RANGES = [[0, 59], [0, 23], [1, 31], [1, 12], [0, 7]];
const DOW = { sun: 0, mon: 1, tue: 2, wed: 3, thu: 4, fri: 5, sat: 6 };
const MON = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12 };

function parseField(expr, idx) {
  const [min, max] = RANGES[idx]; const set = new Set();
  const name = (t) => { const k = t.toLowerCase(); if (idx === 4 && k in DOW) return DOW[k]; if (idx === 3 && k in MON) return MON[k]; return Number(t); };
  for (const part of String(expr).split(',')) {
    const m = part.match(/^(\*|[A-Za-z0-9]+(?:-[A-Za-z0-9]+)?)(?:\/(\d+))?$/);
    if (!m) return null;
    const step = m[2] ? Number(m[2]) : 1; if (!(step >= 1)) return null;
    let a = min, b = max;
    if (m[1] !== '*') { const [x, y] = m[1].split('-'); a = name(x); b = y === undefined ? (m[2] ? max : a) : name(y); if (!Number.isInteger(a) || !Number.isInteger(b) || a < min || b > max || a > b) return null; }
    for (let v = a; v <= b; v += step) set.add(idx === 4 && v === 7 ? 0 : v);
  }
  return set;
}
function parse(spec) {
  const f = String(spec || '').trim().split(/\s+/); if (f.length !== 5) return null;
  const sets = f.map(parseField); return sets.every(Boolean) ? sets : null;
}
function valid(spec) { return !!parse(spec); }
const DAYS_IN = [0, 31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];             // the longest each month gets (February in a leap year)
function canRun(spec) {                                                      // T-0564: day 31 with only February, April, June, September or November never comes
  const s = parse(spec); if (!s) return false;
  const first = Math.min(...s[2]);
  return [...s[3]].some(mon => first <= DAYS_IN[mon]);
}
// T-0564: one formatter per time zone, built once and reused. Building one costs about as much as six uses of it
// (measured on the Chamber server: 153 against 25 microseconds), and due() used to build a new one on every call.
const FORMATTERS = new Map();
function formatterFor(tz) {
  const key = tz || 'UTC'; let fmt = FORMATTERS.get(key);
  if (!fmt) {
    fmt = new Intl.DateTimeFormat('en-US', { timeZone: key, hour12: false, minute: '2-digit', hour: '2-digit', day: '2-digit', month: '2-digit', weekday: 'short' });
    if (FORMATTERS.size >= 200) FORMATTERS.clear();                          // zone names come from people; never let the map grow without end
    FORMATTERS.set(key, fmt);
  }
  return fmt;
}
function partsIn(date, tz) {
  const p = Object.fromEntries(formatterFor(tz).formatToParts(date).map(x => [x.type, x.value]));
  return { minute: Number(p.minute), hour: Number(p.hour) % 24, day: Number(p.day), month: Number(p.month), dow: DOW[p.weekday.toLowerCase().slice(0, 3)] };
}
function validTz(tz) { try { new Intl.DateTimeFormat('en-US', { timeZone: tz }); return true; } catch { return false; } }
function due(spec, date = new Date(), tz = 'UTC') {
  const s = parse(spec); if (!s) return false;
  const t = partsIn(date, tz);
  return s[0].has(t.minute) && s[1].has(t.hour) && s[2].has(t.day) && s[3].has(t.month) && s[4].has(t.dow);
}
// T-0564. next() used to try every minute of the 8 days (11,520 of them), parsing the line and building a formatter each
// time: 2.4 to 2.9 s for a line that is not due soon, on a server that answers nobody meanwhile. Now it reads the clock in
// the zone, and when the day, the hour or the minute cannot match it jumps: to the end of that day, of that hour, or to the
// next wanted minute. A jump is only taken when the zone's clock ran straight through it: the time of day where it lands
// must be the time of day it left plus the jump. If not (the clocks changed in between), it tries a shorter jump, and at
// last one minute. So the answer is the same minute the old walk found. MAX_STEPS is a net that a real line stays far
// below: over 12,200 measured cases (10 lines, 10 zones, a start every third day of 2026) the most was 93 steps.
const MAX_STEPS = 4000;
function next(spec, tz = 'UTC', from = new Date(), maxMinutes = 8 * 24 * 60) {
  const s = parse(spec); if (!s) return null;
  const start = Math.floor(from.getTime() / 60000) * 60000 + 60000;            // the next whole minute after `from`
  const end = start + maxMinutes * 60000;
  const ofDay = (p) => p.hour * 60 + p.minute;
  let t = start;
  for (let steps = 0; t < end && steps < MAX_STEPS; steps++) {
    const p = partsIn(new Date(t), tz);
    let jump;
    if (!(s[2].has(p.day) && s[3].has(p.month) && s[4].has(p.dow))) jump = 1440 - ofDay(p);     // not this day: to its end
    else if (!s[1].has(p.hour)) jump = 60 - p.minute;                                            // not this hour: to its end
    else if (s[0].has(p.minute)) return new Date(t);
    else { let m = p.minute + 1; while (m < 60 && !s[0].has(m)) m++; jump = m - p.minute; }      // to the next wanted minute, or the hour's end
    while (jump > 1) {
      const q = partsIn(new Date(t + jump * 60000), tz);
      if ((ofDay(q) - ofDay(p) - jump) % 1440 === 0) break;                                      // the clock ran straight through the jump
      jump = jump > 60 - p.minute ? 60 - p.minute : 1;
    }
    t += jump * 60000;
  }
  return null;
}
const PRESETS = { hourly: '0 * * * *', every15: '*/15 * * * *', every5: '*/5 * * * *' };
function fromPreset(preset, time) {                                         // 'daily' / 'weekdays' + 'HH:MM'
  if (PRESETS[preset]) return PRESETS[preset];
  const m = String(time || '').match(/^(\d{1,2}):(\d{2})$/); if (!m) return null;
  const H = Number(m[1]), M = Number(m[2]); if (H > 23 || M > 59) return null;
  if (preset === 'daily') return `${M} ${H} * * *`;
  if (preset === 'weekdays') return `${M} ${H} * * 1-5`;
  return null;
}
module.exports = { parse, valid, canRun, due, next, validTz, fromPreset, PRESETS };
