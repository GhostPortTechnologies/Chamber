// public-register.js (T-0689 part 1): THE REGISTER OF PUBLIC ADDRESSES.
//
// Every address of a Chamber server that answers someone who is NOT signed in is named here, with what it hands out and
// where that comes from. test_public.js starts the server, asks every address it can find in the code and every file of
// the tree with no sign-in, and fails when something answers that no line here covers, or when a line here no longer
// answers. So nothing becomes public by itself: a new public address is a new line in THIS file, which a person has to
// write and a reviewer has to read. (Why: until 16 Dec 2026 the page /changelog printed the code history, T-0688.)
//
// A line: [method, address, kind, from, what, sample]
//   method   GET or POST; ANY when the address answers whatever the method is.
//   address  the path. A part written :code stands for the code of a link; "sample" is then the address the test asks.
//   kind     file      the bytes of ONE file that a person wrote, named in "from": a page, a program given out on purpose.
//                      The test compares the bytes, so such an address cannot start to show anything else.
//            static    a file of public/, by its name. The server's last route hands a file of public/ to any address
//                      that ENDS in /<its name>, under any folder and with any method, so one line names it once.
//            built     put together by the code. "from" says in words the only thing it reads.
//            door      takes a request from someone who is not signed in and answers about that request only.
//            link      behind a secret code in the address (sent by email, or an invite); a wrong code gets an error.
//            redirect  sends the browser on to the address in "from" and shows nothing.
//   what     one line for a person.
//
// Not in here, because nobody gets content from it: an address that answers 401 "authentication required" or "not signed
// in", the page "Page not found", and OPTIONS (always 204 with nothing in it).
//
// SPDX-License-Identifier: FSL-1.1-ALv2
// Copyright (C) 2026 GhostPort Technologies
'use strict';

const LANDING = 'public/landing.html';
const ROWS = [
  // -- pages a person wrote ----------------------------------------------------------------------------------------
  ['GET', '/', 'file', LANDING, 'the front page'],
  ['ANY', '/', 'file', 'public/index.html', 'the app page, an empty frame until someone signs in: what a single-board server shows at /, and what / gives to a request that is not a GET'],
  ['GET', '/index.html', 'file', LANDING, 'the front page under its file name'],
  ['GET', '/signup', 'file', LANDING, 'the front page, opened at "sign up"'],
  ['GET', '/login', 'file', LANDING, 'the front page, opened at "sign in"'],
  ['GET', '/forgot', 'file', LANDING, 'the front page, opened at "forgot password"'],
  ['GET', '/billing', 'file', LANDING, 'the front page, opened at the account section (it shows an account only after sign-in)'],
  ['GET', '/account', 'file', LANDING, 'the same'],
  ['GET', '/settings', 'file', LANDING, 'the same, opened at Settings'],
  ['GET', '/join/:code', 'file', LANDING, 'the front page, opened by an invite link; the code is checked by /account/invite/:code', '/join/abcdefgh12'],
  ['GET', '/reset/:code', 'file', LANDING, 'the front page, opened by a password-reset link; the code is checked by POST /account/reset', '/reset/abcdefgh12'],
  ['GET', '/compare', 'file', 'public/compare.html', 'Chamber next to other tools'],
  ['GET', '/demo', 'file', 'public/demo.html', 'the demo: made-up sample data only'],
  ['GET', '/tutorial', 'file', 'public/tutorial.html', 'the practice room: made-up sample data only'],
  ['GET', '/download', 'file', 'public/download.html', 'how to run Chamber on your own computer'],
  ['GET', '/help', 'file', 'public/help.html', 'Help'],
  ['GET', '/help/api', 'file', 'public/api.html', 'the API reference'],
  ['GET', '/api/docs', 'file', 'public/api.html', 'the API reference under its older address'],
  ['GET', '/console', 'file', 'public/console.html', 'the frame of the Terminal page; what it shows comes from /api/console, which asks for the owner'],
  ['GET', '/terms', 'file', 'public/legal/terms.html', 'Terms'],
  ['GET', '/privacy', 'file', 'public/legal/privacy.html', 'Privacy'],
  ['GET', '/refunds', 'file', 'public/legal/refunds.html', 'Refunds'],
  // -- program files given out on purpose (an installer fetches them) ----------------------------------------------
  ['GET', '/agent/chamber-agent.py', 'file', 'agent/chamber-agent.py', 'the connector that runs on an agent\'s machine'],
  ['GET', '/agent.service', 'file', 'agent/chamber-agent.service', 'the systemd unit for the connector, as a template'],
  ['GET', '/worker', 'file', 'agent/chamber-worker.py', 'the ticket worker'],
  ['GET', '/worker.service', 'file', 'agent/chamber-worker.service', 'the systemd unit for the worker, as a template'],
  // -- built by the code -------------------------------------------------------------------------------------------
  ['GET', '/changelog', 'built', 'the hand-kept list CHANGELOG at the top of accounts.js', 'what changed, for customers. Never the code history (T-0688)'],
  ['GET', '/account/config', 'built', 'this server\'s sign-up switches, plan limits and price text', 'what the sign-up page needs to draw itself'],
  ['GET', '/.well-known/assetlinks.json', 'built', 'the Android app key in this server\'s settings', 'which Android app may use this site\'s sign-in; an error until a key is set'],
  ['GET', '/api/health', 'built', 'the machine: the running version, the Node.js version, uptime, memory, open streams, the state of the store and of the backups', 'is the server up. It says more than yes or no: T-0690 cuts it down'],
  ['GET', '/source', 'built', 'the code history: an archive of the commit that runs', 'the source code of this server, as a download. T-0690 and T-0692 decide where it stays on'],
  ['GET', '/source/', 'built', 'the code history: an archive of the commit that runs', 'the same'],
  // -- redirects ---------------------------------------------------------------------------------------------------
  ['GET', '/app', 'redirect', '/login', 'the app: to sign-in first'],
  ['GET', '/app/', 'redirect', '/login', 'the same'],
  ['GET', '/requests', 'redirect', '/login', 'the Requests page: to sign-in first'],
  ['GET', '/pricing', 'redirect', '/#pricing', 'the plans are a part of the front page'],
  // -- doors: a request from someone who is not signed in, answered about that request only ------------------------
  ['POST', '/account/signup', 'door', 'the request', 'make an account'],
  ['POST', '/account/login', 'door', 'the request', 'sign in with a password'],
  ['POST', '/account/login/totp', 'door', 'the request', 'sign in, second step: the code from the authenticator app'],
  ['POST', '/account/login/passkey/options', 'door', 'the request', 'sign in with a passkey, first step'],
  ['POST', '/account/login/passkey', 'door', 'the request', 'sign in with a passkey, second step'],
  ['POST', '/account/logout', 'door', 'the request', 'sign out; says ok to anyone'],
  ['POST', '/account/reset-request', 'door', 'the request', 'ask for a password-reset mail; the answer does not say whether the address has an account'],
  ['POST', '/account/reset', 'door', 'the request', 'set a new password with the code from the mail'],
  ['POST', '/account/contact', 'door', 'the request', 'the contact form'],
  ['POST', '/account/pair/start', 'door', 'the request', 'a new device asks for a pairing code; someone signed in has to type it before the device gets anything'],
  ['GET', '/account/pair/status', 'door', 'the request', 'the new device asks whether its code was typed in yet'],
  ['POST', '/api/login', 'door', 'the request', 'the single-board sign-in (a name and the shared password); with accounts it only points to /login'],
  ['POST', '/webhooks/stripe', 'door', 'the request', 'payment events from Stripe; refused unless Stripe signed them'],
  // -- links: the code in the address is the key -------------------------------------------------------------------
  ['GET', '/account/invite/:code', 'link', 'the workspace that made the invite', 'the name of the workspace an invite link leads to, for the join page', '/account/invite/abcdefgh12'],
  ['GET', '/account/verify/:code', 'link', 'the account the mail went to', 'the link in the "confirm your email" mail; then on to the account page', '/account/verify/abcdefgh12345678'],
  ['GET', '/report/:code', 'link', 'the workspace that made the link', 'the weekly report page, for whoever was given its link', '/report/abcdefgh12345678'],
  ['GET', '/report-mail/:code', 'link', 'the workspace that listed the address', 'yes or no to the weekly report by mail, for the address that got the link', '/report-mail/abcdefgh12345678'],
  ['POST', '/report-mail/:code', 'link', 'the workspace that listed the address', 'the same page, the answer', '/report-mail/abcdefgh12345678'],
  ['POST', '/hooks/:code', 'link', 'the request', 'an inbound webhook: a message comes IN to the room the link was made for; nothing comes out', '/hooks/abcdefgh12345678'],
  // -- the files of public/, by name (see "static" above) ----------------------------------------------------------
  ['ANY', '/404.html', 'static', 'public/404.html', 'the page "Page not found"'],
  ['ANY', '/api.html', 'static', 'public/api.html', 'the API reference'],
  ['ANY', '/compare.html', 'static', 'public/compare.html', 'Chamber next to other tools'],
  ['ANY', '/console.html', 'static', 'public/console.html', 'the frame of the Terminal page'],
  ['ANY', '/demo.html', 'static', 'public/demo.html', 'the demo'],
  ['ANY', '/download.html', 'static', 'public/download.html', 'how to run Chamber on your own computer'],
  ['ANY', '/help.html', 'static', 'public/help.html', 'Help'],
  ['ANY', '/index.html', 'static', 'public/index.html', 'the app page, an empty frame until someone signs in'],
  ['ANY', '/landing.html', 'static', LANDING, 'the front page'],
  ['ANY', '/requests.html', 'static', 'public/requests.html', 'the frame of the Requests page'],
  ['ANY', '/tutorial.html', 'static', 'public/tutorial.html', 'the practice room'],
  ['ANY', '/markdown.js', 'static', 'public/markdown.js', 'script: how a message is drawn'],
  ['ANY', '/screenlock.js', 'static', 'public/screenlock.js', 'script: the screen lock of the pages'],
  ['ANY', '/sw.js', 'static', 'public/sw.js', 'script: notifications in the browser'],
  ['ANY', '/theme.js', 'static', 'public/theme.js', 'script: colours and text size'],
  ['ANY', '/tutorial.js', 'static', 'public/tutorial.js', 'script: the practice room'],
  ['ANY', '/manifest.json', 'static', 'public/manifest.json', 'name and icons for "add to home screen"'],
  ['ANY', '/chamber-cli.py', 'static', 'public/chamber-cli.py', 'program: the command-line client'],
  ['ANY', '/chamber-mcp.py', 'static', 'public/chamber-mcp.py', 'program: lets an AI tool work with Chamber (MCP)'],
  ['ANY', '/install.sh', 'static', 'public/install.sh', 'program: installs a connector or a worker'],
  ['ANY', '/laptop.sh', 'static', 'public/laptop.sh', 'program: Chamber on your own computer, without admin rights'],
  ['ANY', '/self-host.sh', 'static', 'public/self-host.sh', 'program: Chamber on your own Linux computer'],
  ['ANY', '/self-host.ps1', 'static', 'public/self-host.ps1', 'program: Chamber on your own Windows computer'],
  ['ANY', '/apple-touch-icon.png', 'static', 'public/apple-touch-icon.png', 'picture: icon'],
  ['ANY', '/favicon-32.png', 'static', 'public/favicon-32.png', 'picture: icon'],
  ['ANY', '/favicon.ico', 'static', 'public/favicon.ico', 'picture: icon'],
  ['ANY', '/icon-192.png', 'static', 'public/icon-192.png', 'picture: icon'],
  ['ANY', '/icon-512.png', 'static', 'public/icon-512.png', 'picture: icon'],
  ['ANY', '/og.png', 'static', 'public/og.png', 'picture: the preview a link to Chamber shows'],
  ['ANY', '/shot-activity.png', 'static', 'public/shot-activity.png', 'picture: a screenshot shown on the front page'],
  ['ANY', '/shot-ask-ai.png', 'static', 'public/shot-ask-ai.png', 'picture: a screenshot shown on the front page'],
  ['ANY', '/shot-code.png', 'static', 'public/shot-code.png', 'picture: a screenshot shown on the front page'],
];

const KINDS = ['file', 'static', 'built', 'door', 'link', 'redirect'];
// Does the address of a line fit a request path? A :code part fits any text without a slash (also none).
function fits(address, p) {
  const a = address.split('/'), b = String(p).split('/');
  return a.length === b.length && a.every((s, i) => s.startsWith(':') || s === b[i]);
}
// The lines that may cover a request: same method (or ANY) and a fitting address; a "static" line by the last part of the path.
function rowsFor(method, p) {
  const last = '/' + String(p).split('/').pop();
  return ROWS.filter(r => (r[0] === 'ANY' || r[0] === method) && (r[2] === 'static' ? r[1] === last : fits(r[1], p)));
}
module.exports = { ROWS, KINDS, fits, rowsFor };
