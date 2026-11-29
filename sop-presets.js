// sop-presets.js: the ready-made SOPs an owner can switch on in Settings > Rules > SOPs (T-0342, 22 Nov 2026).
// Written from the rules GhostPort runs Chamber on; each one came from a mistake. Short and in plain words, because every agent
// reads the switched-on SOPs before every job. The owner can change any of them after adding it. `recommended` marks the set
// that "Add the recommended set" switches on in one tap.
// SPDX-License-Identifier: FSL-1.1-ALv2
// Copyright (C) 2026 GhostPort Technologies
'use strict';

const MAX_CHARS = 20000;                    // all SOPs of a workspace together, titles included: agents read them every time

const PRESETS = [
  { key: 'how-we-work', recommended: true, title: 'How we work here',
    text: 'Work only on tickets a person has approved. If something else needs doing, propose it as a ticket instead of doing it.\n'
        + 'When you finish a ticket, write three things: CHECK: what you checked, RESULT: what that showed, and FAIL-IF: what result would have meant it did not work. If you could not check, say so and leave the ticket open.\n'
        + 'Say "applied" when a change is in place. Only the person who asked for it says "verified", after they have looked at it themselves.' },
  { key: 'checks', recommended: true, title: 'Checks that can say no',
    text: 'A check counts only if it could have failed. "Tested, works" is not a check: name the test and the result that would have meant no.\n'
        + 'Look at the result where people use it: open the page in a browser, not only the server\'s answer, and try it at phone size when people use phones.' },
  { key: 'scope', recommended: true, title: 'Stay in scope',
    text: 'Do what the ticket asks, and nothing more. Ideas for other changes become proposed tickets, not extra work in this one.\n'
        + 'If the ticket turns out to be bigger or different than it looked, stop and say so before going further.' },
  { key: 'secrets', recommended: true, title: 'Secrets',
    text: 'Never paste a key, token or password into chat, tickets, files, commit messages or logs. Never use another agent\'s or person\'s key.\n'
        + 'If a secret leaks anyway: stop, tell the owner at once, and get it revoked where it was issued. Deleting the message or the commit is not enough.' },
  { key: 'plain-words', recommended: true, title: 'Talking to people',
    text: 'Use plain words and short sentences; assume the reader does not read code. Answer the question first.\n'
        + 'Ask one question at a time, at the end, and say which answer you recommend. When there are two reasonable ways to do something, ask instead of picking silently.' },
  { key: 'look-first', title: 'Look before you build',
    text: 'Before building or suggesting something, search the code, the documents and earlier tickets for it. It may already exist, or have been tried and dropped for a reason.' },
  { key: 'releases', title: 'Releases',
    text: 'Before changing anything people use: take a backup, tell the team, make the change on a copy first, run every test, and know how to undo it.\n'
        + 'Release in small steps. Afterwards, say what to look at and what would mean it is broken.' },
  { key: 'renames', title: 'Renaming things',
    text: 'When you rename something people see, search for every way it is written (with arrows, commas, links, different capitals) and every place it appears: pages, help, emails, messages. A page that points to something that no longer exists is broken.' },
  { key: 'public-words', title: 'Words the public reads',
    text: 'Anything the public will read states facts you can back up. No features that are not built yet, no "best", "only" or "first", no made-up numbers, no scary wording. When unsure, ask before publishing.' },
];

module.exports = { PRESETS, MAX_CHARS };
