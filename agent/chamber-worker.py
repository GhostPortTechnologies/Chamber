#!/usr/bin/env python3
# SPDX-License-Identifier: FSL-1.1-ALv2  |  Copyright (C) 2026 GhostPort Technologies
"""chamber-worker: act on Chamber tickets that a person approved.

Loop: find approved tickets whose title starts with [agent] -> claim -> let a locked Claude
session make the change in a copy of a git worktree on branch chamber/<ticket> -> run tests -> deploy the
changed files into the live tree with backups -> restart the service -> health check -> roll
back on any failure -> close/update the ticket and post the result to #general.

Hard rules, enforced here and not by the model:
  * only tickets approved by someone in WORKER_APPROVERS (required: there is no default)
  * one ticket at a time, WORKER_TIMEOUT seconds per ticket (default 1200)
  * changes touching a denylisted path (keys, tokens, env files, databases, backups, /etc) are never deployed
  * nothing is deployed if py_compile or pytest fails; when there are no tests, every note says that none ran (1.16.0),
    and in live mode nothing is deployed either (1.16.3): a person adds a test, or uses pull-request mode and merges
  * every live file replaced is backed up first; any failure after that restores the backups
  * 1.14.0 (T-0515): the installer sets up a safe place for jobs (two accounts that own nothing, chamber-ai and chamber-job,
    and two systemd doors only this account may open) and shows on the machine what a job in there can and cannot reach
    (--sandbox-check). In there the folders where a machine keeps data are empty, the settings files, the repository and
    what the named service keeps for itself cannot be opened, and the AI session reaches nothing of this machine or of a
    private network (only the internet and name servers off it). Nothing runs in there yet.
  * 1.14.1 (T-0515): the safe place also hides /run (this machine's sockets) and /opt (other programs; the worker's own file
    is put back), the AI session cannot open a local socket at all, --sandbox-check tries every socket of this machine from
    both doors, and the installer and the check say which name servers the AI session can reach on every port. A worker
    started before it was put in the job accounts' group says to restart it.
  * 1.15.0 (T-0515): the parts of a job in the safe place, not used yet: a copy of the tracked files for the job, and taking
    back only plain files without following links (nor reading the worker's own files through one); the compile check and the
    tests through the tests' door; the AI's two checks tools, whose requests and answers never go through a link or a pipe the
    job left; the AI session itself, which runs no command of its own and puts every tool call on the run log. A name server in
    100.64/10 (Tailscale's) is named as one the AI session reaches on every port, like a private one.
  * 1.15.1 (T-0515): pi-claude's points on 1.15.0, before anything uses those parts: a file named .git at any depth stops a
    take (a folder named .GIT is left out like .git), so does a folder of the copy the worker cannot read, tests are found
    where pytest looks for them (not only a test_ file at the top), the questions folder reads only the helper's own requests
    and never through a link or a pipe, and --sandbox-check starts the checks helper once in the AI door.
  * 1.15.2 (T-0515): pi-claude's point on 1.15.1, before the job can write to the questions folder: a request nested too
    deep (json.loads stops with RecursionError, which is not a ValueError) or deeper than a helper's request ever is gets
    no answer and stops neither pump, and the AI session is ended when anything in the loop that watches it raises.
  * 1.16.0 (T-0515): the AI session, the compile check and the tests never run as the worker's own account. They run as
    chamber-ai (the AI session) and chamber-job (the compile check and the tests), in a locked-down place the installer sets up (see "the safe place" below): there the
    settings file with the keys, the worker's home and the live folder cannot be opened, and the tests have no network.
    The AI works on a copy; only the worker, outside, takes the changed files back. Every tool call the AI makes goes on
    the ticket's run log.
  * 1.16.1 (T-0515): the 1.13 way of running a job is gone (ask_session, model_used, VERIFY_DEPLOYED and the questions
    folder in the worker's home); nothing used it since 1.16.0. From pi-claude's review of 1.16.0: the final checks run on
    what is committed, in a fresh job folder, not on the AI's copy (where a .pyc or a git-ignored file could change the
    result); and the list of changed files is git's own, one path per file (before, a new folder was one name and a long
    list was cut short, so the denylist missed files that were committed anyway).
  * 1.16.2 (T-0542): in live mode each file's backup keeps its path inside the backup folder (backups/T-1234-<time>/a/config.py),
    and a rollback puts each file back from its own backup. Before, backups were kept by base name, so with a/config.py and
    b/config.py in one change both were put back with the content of whichever was backed up last.
  * 1.16.3 (T-0515, the owner's decision): in live mode a change to a project with no tests is not deployed. The worker
    hands the ticket back as BLOCKED and says why: no tests were found, so none ran; add a test, or use pull-request mode,
    where a person merges. So the note posted before a deploy, which says the tests passed, now only comes after they did.
  * 1.16.4 (T-0544): in live mode a change where a path is a file on one side and a folder on the other (a file turned into a
    folder, or back; in the job's copy or in the live folder, also for a folder above a file) is refused before anything is
    copied. Before, the copy stopped at that path with IsADirectoryError, and the files copied before it stayed in the live
    folder with nothing said. And if copying into the live folder fails part way for any other reason (a full disk, say),
    what was already copied is put back from the backups, new files are removed, and the ticket says so; nothing restarts.
  * 1.16.5 (T-0546, pi-claude's notes on 1.16.4): a link in the live folder at a changed path, even one that points nowhere, counts
    as a file there (os.path.lexists), so it is backed up, never taken for a new file that an undo would delete. And when a
    deploy stops while backing up a file, the ticket says so, instead of saying the copy into the live folder stopped.
  * 1.16.6 (T-0548, pi-claude): a deploy never writes through a link in the live folder. If a changed file there, a folder above
    one, or the backups folder is a link, the deploy is refused before the tests and before anything is copied, and checked again
    just before copying, for a link made while the tests ran. Before, the copy (and an undo or a rollback) followed the link and
    changed the file it points to, which can be outside the project. job_apply already refuses the same in the worker's own copy.
  * 1.16.9 (T-0604): a question shows all of the tool's input (any tool but Bash and WebFetch showed 1000 characters of it), and
    one longer than ASK_SUMMARY_MAX (4100, Chamber's own limit) is refused here, nobody asked. Lengths are counted as Chamber
    counts them (UTF-16 units), commands too.
  * 1.17.0 (T-0634): a command's question names its other fields before the command, as the connector does ("run this command
    (in the background; time limit 120 seconds): ..."), so Allow never approves a command run in a way the person was not shown.
  * 1.16.11 (T-0647): a question quotes a fetch's address as json.dumps quotes texts, and writes a command with every character
    outside printable ASCII but the line break as a \\u escape, as the connector does, so a direction mark or a line break cannot
    make a person misread it. A command's length is counted as it is shown.

Config (env, normally /etc/chamber-worker.env):
  CHAMBER_URL, CHAMBER_TOKEN        Chamber API (its own agent token, name chamber-worker)
  WORKER_REPO=/srv/myapp            git repo that IS the live tree (required)
  WORKER_SERVICE=myapp              systemd unit to restart after deploy (required)
  WORKER_HEALTH=http://127.0.0.1:8000/health   optional URL that must answer 200 within 60s
  WORKER_ROOM=general               where results are posted
  WORKER_APPROVERS=your-username    comma-separated (required)
  WORKER_DENY=secrets/*,*.pfx       optional: more path patterns that must never be deployed, comma-separated (1.5.1)
  WORKER_CLAUDE=/var/lib/chamber-worker/.local/bin/claude
  WORKER_SCOPE="what this worker owns"   one line used by triage, e.g. "the shop API and its deploy scripts"
  WORKER_TRIAGE=strict                   strict (default since 1.5.0): leave a ticket alone unless it is clearly for this repo;
                                         auto: also try when unsure;  off: claim every approved agent ticket (pre-1.3 behaviour)
                                         1.5.0 (T-0164): the room only hears Done / FAILED / BLOCKED. Taking a ticket, leaving one
                                         alone, or handing one back is written to the ticket's run log, not posted as chat.
  WORKER_TRIAGE_MODEL=claude-haiku-5-5   cheap model for the one-line triage question (no tools, ~10 s)
  WORKER_JOBS=/var/lib/chamber-worker-jobs   1.14.0: where each job's copy lives (the installer makes it)
  WORKER_SOCKETS=/run/chamber-worker         1.14.0: the two doors of the safe place (ai.sock, test.sock)
  WORKER_AI_ENV=NAME,NAME                    1.15.0: more environment variables the AI program needs, by name. It always
                                             gets ANTHROPIC_* and CLAUDE_CODE_* (its sign-in) and a proxy setting, never
                                             CHAMBER_TOKEN or WORKER_GITHUB_TOKEN. Its sign-in must be in the settings file
                                             (claude setup-token): a login stored in the worker's home is not visible there.

Triage (1.3.0): before claiming, the worker checks the ticket is for THIS repo at all. Rules first ([worker:name] in the
title, file paths that do or do not exist here), then one tool-less question to a cheap model. A ticket that is not for
this worker is never claimed: a run-log line says why, and if no other worker is online the approver is told in the room.
A ticket that fails after claiming is RELEASED (back to approved, unassigned) with the reason, never left in progress.
Standing approvals (1.8.0, T-0200): a ticket a person approved in advance (ticket.standing) is taken only by the agent it names
and only in pull-request mode; before pushing, Chamber checks the changed files against its limits. A refused claim stops the work.
Asking (1.9.0, T-0212): in pull-request mode, when the workspace owner switched "may ask" on for this worker (Account, AI agents),
the AI may ask a person to allow one command that is not in its list (for example installing a test library). The exact command
shows in the room with Allow once / Deny for the people who may approve tickets. Allow runs it once and the job goes on; Deny or
no answer within WORKER_ASK_WAIT_SEC (default 300) hands the ticket back with the reason, and nothing is pushed. Off by default.
WORKER_ASK_TOOLS (default Bash; WebFetch can be added; empty = never ask) is the machine operator's side of the switch. The
live-folder mode never asks.
"""
import os, re, sys, json, time, shutil, subprocess, urllib.request, urllib.error, urllib.parse, fnmatch, base64, threading, uuid, tempfile
import signal, socket, stat, difflib

NO_TESTS = "no tests were found, so none ran"                           # 1.15.0 (T-0515): said instead of "tests passed" when nothing ran
def verified(msg):
    """T-0278 (VERIFY-SOP): the close note says how a deploy was checked. T-0515: when there were no tests it says so;
    before, a repository without tests was closed with "RESULT: both passed"."""
    return ("\nCHECK: the project's tests, then the service health check after the restart"
            + ("\nRESULT: " + NO_TESTS + "; the health check passed" if NO_TESTS in msg else "\nRESULT: both passed")
            + "\nFAIL-IF: a test or the health check fails (then the old version is put back and the ticket is released, not closed)")

def _ask_mcp_main():
    """1.9.0 (T-0212): `chamber-worker.py --ask-mcp DIR WAIT_SEC` is the permission helper Claude Code calls (--permission-prompt-tool
    mcp__chamber_ask__ask) when the AI wants to run a command it was not given outright. The same helper as the chat connector's
    (chamber-agent.py, T-0188). It runs before any setting is read, so it holds no key, and it talks to nobody but the worker: it
    leaves the question in DIR (a folder the AI may neither read nor write) and waits for the worker to put the person's answer
    next to it. No answer in time means no. On 'allow' Claude Code runs the command once, exactly as it was shown."""
    i = sys.argv.index("--ask-mcp"); d = sys.argv[i + 1]
    try: wait = float(sys.argv[i + 2])
    except (IndexError, ValueError): wait = 300.0
    send = lambda o: (sys.stdout.write(json.dumps(o) + "\n"), sys.stdout.flush())
    tool = {"name": "ask", "description": "Ask a person in Chamber to allow one tool use.",
            "inputSchema": {"type": "object", "properties": {"tool_name": {"type": "string"}, "input": {"type": "object"}, "tool_use_id": {"type": "string"}}, "required": ["tool_name", "input"]}}
    for line in sys.stdin:
        try: m = json.loads(line)
        except ValueError: continue
        if not isinstance(m, dict) or m.get("id") is None: continue        # notifications need no answer
        mid, meth, params = m.get("id"), m.get("method"), m.get("params") or {}
        if meth == "initialize": send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": params.get("protocolVersion") or "2025-11-25", "capabilities": {"tools": {}}, "serverInfo": {"name": "chamber_ask", "version": "1"}}}); continue
        if meth == "tools/list": send({"jsonrpc": "2.0", "id": mid, "result": {"tools": [tool]}}); continue
        if meth != "tools/call": send({"jsonrpc": "2.0", "id": mid, "result": {}}); continue
        a = params.get("arguments") or {}; inp = a.get("input") if isinstance(a.get("input"), dict) else {}
        rid = uuid.uuid4().hex; req, ans = os.path.join(d, rid + ".req.json"), os.path.join(d, rid + ".ans.json")
        try:
            fd = os.open(req + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)   # 1.15.1: from 1.16.0 the helper runs as chamber-job; the worker reads it as a member of that group
            os.write(fd, json.dumps({"tool_name": a.get("tool_name"), "input": inp, "tool_use_id": a.get("tool_use_id")}).encode()); os.close(fd); os.replace(req + ".tmp", req)
        except OSError as e: res = {"behavior": "deny", "message": f"Could not ask a person ({e}), so it is not allowed."}
        else:
            res, end = None, time.time() + wait + min(30.0, wait)
            while res is None and time.time() < end:
                try:
                    with open(ans) as f: v = json.load(f)
                    res = {"behavior": "allow", "updatedInput": inp} if v.get("decision") == "allow" else {"behavior": "deny", "message": str(v.get("message") or "A person said no in Chamber.")[:500]}
                except (OSError, ValueError): time.sleep(0.5)
            if res is None: res = {"behavior": "deny", "message": "Nobody answered in time, so it is not allowed."}
        send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": json.dumps(res)}]}})
if "--ask-mcp" in sys.argv: _ask_mcp_main(); sys.exit(0)


def _checks_mcp_main():
    """1.15.0 (T-0515): `chamber-worker.py --checks-mcp DIR WAIT_SEC`, the AI session's two tools for checking its own work. The
    session runs no commands itself: a test is code, and the session holds the AI sign-in and the network. So run_checks asks
    the worker to run the compile check and the tests in the place WITHOUT network, and show_changes asks for the change so
    far. Like the asking helper it starts before any setting is read, holds no key and talks to nobody but the worker, through
    files in DIR (a request it leaves, an answer the worker puts next to it)."""
    i = sys.argv.index("--checks-mcp"); d = sys.argv[i + 1]
    try: wait = float(sys.argv[i + 2])
    except (IndexError, ValueError): wait = 900.0
    send = lambda o: (sys.stdout.write(json.dumps(o) + "\n"), sys.stdout.flush())
    none = {"type": "object", "properties": {}}
    tools = [{"name": "run_checks", "description": "Compile the Python files you changed and run the project's tests (pytest), in a separate place with no network. Returns what they printed. Use it instead of running anything yourself.", "inputSchema": none},
             {"name": "show_changes", "description": "Show your change so far: a unified diff against the files you started from.", "inputSchema": none}]
    for line in sys.stdin:
        try: m = json.loads(line)
        except ValueError: continue
        if not isinstance(m, dict) or m.get("id") is None: continue        # notifications need no answer
        mid, meth, params = m.get("id"), m.get("method"), m.get("params") or {}
        if meth == "initialize": send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": params.get("protocolVersion") or "2025-11-25", "capabilities": {"tools": {}}, "serverInfo": {"name": "chamber_checks", "version": "1"}}}); continue
        if meth == "tools/list": send({"jsonrpc": "2.0", "id": mid, "result": {"tools": tools}}); continue
        if meth != "tools/call": send({"jsonrpc": "2.0", "id": mid, "result": {}}); continue
        name, text = str(params.get("name") or ""), None
        if name not in ("run_checks", "show_changes"): text = "There is no such tool."
        else:
            rid = uuid.uuid4().hex; req, ans = os.path.join(d, rid + ".req.json"), os.path.join(d, rid + ".ans.json")
            try:
                fd = os.open(req + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
                os.write(fd, json.dumps({"tool": name}).encode()); os.close(fd); os.replace(req + ".tmp", req)
            except OSError as e: text = f"Could not ask the worker ({e})."
            end = time.time() + wait
            while text is None and time.time() < end:
                try:
                    with open(ans) as f: text = str(json.load(f).get("text") or "")
                except (OSError, ValueError): time.sleep(0.5)
            if text is None: text = "The worker did not answer in time."
        send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text[:30000]}]}})
if "--checks-mcp" in sys.argv: _checks_mcp_main(); sys.exit(0)


# ── 1.14.0 (T-0515): the safe place ────────────────────────────────────────────────────────────────────────────────────────────
# What the AI writes is code. Run as the worker's own account (the AI session, the compile check, the tests), it could read
# the settings file with the keys and write the live folder. So the installer makes two more accounts that own nothing: chamber-ai runs the AI session (it has to reach the AI
# service, so it keeps the network) and chamber-job runs the compile check and the tests (no network at all). systemd starts
# one process as that account for every connection to one of two sockets that only the worker's account may open:
#   ai.sock    the AI session (and the one-line triage question)
#   test.sock  the compile check and the tests
# In there the settings file, the worker's home, the repository and what the service keeps for itself cannot be opened, the
# folders where a machine keeps data (homes, /var/lib, logs, web roots, and from 1.14.1 /run and /opt) are empty, and neither account can see the other's
# processes or the worker's. The tests have no network; the AI session has the internet and name servers off this machine only. A job works on a copy in its own folder under JOBS; the worker stays outside with the keys and is
# the only one that copies anything back, reading the copy without following links.
# 1.14.0 installs it and checks it on the machine; the worker sends every job there from 1.16.0.
JOBS = os.environ.get("WORKER_JOBS", "/var/lib/chamber-worker-jobs")    # one folder per job: <name>-<random>/tree (the copy), home, asks, checks
SOCKS = os.environ.get("WORKER_SOCKETS", "/run/chamber-worker")         # ai.sock and test.sock
JOB_GROUP, AI_USER, TEST_USER = "chamber-job", "chamber-ai", "chamber-job"
HIDE = ("/home", "/root", "/srv", "/mnt", "/media", "/var/lib", "/var/log", "/var/backups", "/var/www", "/var/opt", "/var/spool", "/var/mail",   # empty and read-only for a job
        "/run", "/opt")    # 1.14.1: also /run (this machine's sockets and running state; /var/run leads there) and /opt (other programs)
AI_DENY = ("localhost", "link-local", "multicast", "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")   # what the AI session may not reach


RESOLVED_LIST = "/run/systemd/resolve/resolv.conf"                       # systemd-resolved's own list of the servers it asks


def _resolvers(conf="/etc/resolv.conf", upstream=RESOLVED_LIST):
    """(the name servers the AI session asks, the file shown to it as /etc/resolv.conf or "" for the machine's own). No name
    server on this machine is ever opened to it (see _ai_net), so where the machine asks systemd-resolved's stub (127.0.0.53),
    the AI session is given resolved's own list of the servers it asks instead. 1.14.1: where /etc/resolv.conf is a link (most
    often into /run, which a job cannot see), it is shown the file the link leads to."""
    import ipaddress
    def read(p):
        out = []
        try:
            for l in open(p):
                w = l.split()
                if len(w) >= 2 and w[0] == "nameserver":
                    try: a = str(ipaddress.ip_address(w[1].split("%")[0]))
                    except ValueError: continue
                    if a not in out: out.append(a)
        except OSError: pass
        return out
    loop = lambda xs: any(ipaddress.ip_address(x).is_loopback for x in xs)
    mine = read(conf)
    if loop(mine) and os.path.realpath(conf) != os.path.realpath(upstream):
        up = read(upstream)
        if up and not loop(up): return up, upstream
    real = os.path.realpath(conf)
    return mine, (real if real != os.path.abspath(conf) else "")


def _own_addresses():
    """Every address on this machine's interfaces: a service listening on all of them answers on each, not only on 127.0.0.1."""
    import ipaddress
    try: text = subprocess.run(["ip", "-o", "addr", "show"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError): return []
    out = set()
    for m in re.finditer(r"\binet6? ([0-9A-Fa-f:.]+)/\d+", text):
        try: out.add(str(ipaddress.ip_address(m.group(1))))
        except ValueError: pass
    return sorted(out)


def _ai_net(resolvers, own):
    """(IPAddressDeny, IPAddressAllow) of the AI session's unit. A name server on this machine is never allowed, not even
    127.0.0.53: an address is opened for every port, and a service that listens on all addresses answers on each of them."""
    import ipaddress
    allow = [r for r in resolvers if not (ipaddress.ip_address(r).is_loopback or r in own)]
    return list(AI_DENY) + [a for a in own if not ipaddress.ip_address(a).is_loopback], allow


def _private_servers(allow):
    """1.14.1: the name servers the AI session may ask that are not on the public internet: on a private network (often the router
    at home or in an office), link-local, or, from 1.15.0, in a shared range such as 100.64/10 (carriers, and VPNs: Tailscale's
    name server is 100.100.100.100). An address is opened for every port, so the AI session can reach whatever else answers there,
    such as a router's admin page. The installer and --sandbox-check say so. (is_global: Python 3.9 and 3.12 agree on it.)"""
    import ipaddress
    return [a for a in allow if not ipaddress.ip_address(a).is_global]


def _local_sockets(text=None):
    """1.14.1: [(name, type)] of every socket of this machine that /proc/net/unix lists, by path or by abstract name (@...), once
    each: what --sandbox-check tries from inside both doors. (A NUL inside an abstract name is listed as @, and tried as listed.)"""
    if text is None:
        try:
            with open("/proc/net/unix") as f: text = f.read()
        except OSError: return []
    out = {}
    for l in text.splitlines()[1:]:
        w = l.split(None, 7)
        if len(w) == 8 and w[7][:1] in ("/", "@"):
            try: out.setdefault(w[7], int(w[4], 16))
            except ValueError: pass
    return sorted(out.items())


def _service_paths(service, home="/var/lib/chamber-worker", script="/opt/chamber-worker/chamber-worker.py"):
    """What the named service keeps for itself (its settings files and its own folders), so that a job cannot open it either.
    Never a folder a job needs (the system's, the jobs folder, the worker's program)."""
    if not service: return []
    try: text = subprocess.run(["systemctl", "show", service, "-p", "EnvironmentFiles,StateDirectory,ConfigurationDirectory,RuntimeDirectory,LogsDirectory,CacheDirectory"],
                               capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError): return []
    base, found = {"StateDirectory": "/var/lib", "ConfigurationDirectory": "/etc", "RuntimeDirectory": "/run", "LogsDirectory": "/var/log", "CacheDirectory": "/var/cache"}, []
    for l in text.splitlines():
        k, _, v = l.partition("=")
        if k == "EnvironmentFiles": found += re.findall(r"(/\S+) \(ignore_errors=", v)
        elif k in base: found += [os.path.join(base[k], w) for w in v.split()]
    needed = (JOBS, SOCKS, script, home + "/.local/bin", home + "/.local/share/claude", "/usr/bin/python3", "/etc/resolv.conf", "/etc/passwd", "/etc/group", "/etc/nsswitch.conf", "/etc/ssl")
    keep = set()
    for p in map(os.path.normpath, found):
        if p.count("/") >= 2 and not any(n == p or n.startswith(p + "/") for n in needed): keep.add(p)
    return sorted(keep)


def _job_wipe(d):
    """Empty a job folder from the inside: what a job made belongs to its account, and it may have closed it to everyone else."""
    try: os.chmod(d, 0o770)                                               # refused where it is not ours: the group bits already let us in
    except OSError: pass
    try: names = os.listdir(d)
    except OSError: return
    for n in names:
        q = os.path.join(d, n)
        try:
            if os.path.isdir(q) and not os.path.islink(q): _job_wipe(q); os.rmdir(q)
            else: os.unlink(q)
        except OSError: pass


def _job_main():
    """`chamber-worker.py --job`: one command in the safe place. systemd runs this as chamber-ai or chamber-job with the worker's
    connection as input and output (the units of sandbox_units()). It reads one line, {"argv": [...], "cwd": a job folder,
    "home": a job folder or "private", "env": {...}} or {"op": "wipe", "cwd": ...}, and answers in lines: {"o": a line the
    command printed}, {"e": a line of its errors}, then {"rc": its exit code}, or {"err": why it never started}. The command
    gets the environment written here and nothing of this process's own. When the worker hangs up (a timeout, a restart),
    everything the command started is killed. It runs before any setting is read and holds no key; what a job may reach is
    decided by the unit, not by this code."""
    lock = threading.Lock()
    def send(o):
        data = (json.dumps(o) + "\n").encode()
        with lock:
            try:
                while data: data = data[os.write(1, data):]
            except OSError: os._exit(1)                                   # nobody is listening any more
    buf = b""
    while b"\n" not in buf and len(buf) < (4 << 20):
        try: d = os.read(0, 65536)
        except OSError: d = b""
        if not d: break
        buf += d
    try: spec = json.loads(buf.split(b"\n", 1)[0].decode("utf-8", "replace"))
    except ValueError: spec = None
    if not isinstance(spec, dict): return send({"err": "that is not a job"})
    root = os.path.realpath(JOBS)
    def inside(p):
        rp = os.path.realpath(str(p or ""))
        return rp if rp.startswith(root + os.sep) and os.path.isdir(rp) else None
    cwd = inside(spec.get("cwd"))
    if not cwd: return send({"err": "the folder is not a job folder"})
    if spec.get("op") == "wipe": _job_wipe(cwd); return send({"rc": 0})
    argv = spec.get("argv")
    if not (isinstance(argv, list) and argv and all(isinstance(a, str) for a in argv)): return send({"err": "no command"})
    home = tempfile.mkdtemp(prefix="home-") if spec.get("home") == "private" else (inside(spec.get("home")) or cwd)   # private: in this unit's own /tmp, which nothing else sees
    env = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "HOME": home, "LANG": os.environ.get("LANG", "C.UTF-8"), "TMPDIR": "/tmp"}
    env.update({str(k): str(v) for k, v in (spec.get("env") if isinstance(spec.get("env"), dict) else {}).items()})
    try: p = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    except OSError as e: return send({"err": f"could not start {argv[0]}: {e}"})
    def pump(f, key):
        for line in iter(lambda: f.readline(1 << 20), b""): send({key: line.decode("utf-8", "replace")})   # at most 1 MB a message, also for a line with no end
    def hangup():
        while True:
            try: d = os.read(0, 4096)
            except OSError: d = b""
            if not d: break
        try: os.killpg(p.pid, signal.SIGKILL)
        except OSError: pass
    ths = [threading.Thread(target=pump, args=(p.stdout, "o"), daemon=True), threading.Thread(target=pump, args=(p.stderr, "e"), daemon=True)]
    for th in ths + [threading.Thread(target=hangup, daemon=True)]: th.start()
    rc = p.wait()
    try: os.killpg(p.pid, signal.SIGKILL)                                 # what it left running in its group; the unit ends the rest when this process ends
    except OSError: pass
    for th in ths: th.join(10)
    send({"rc": rc})


class Job:
    """The worker's end of one command in the safe place: 'ai' or 'test' chooses the door. Where the worker needs it, it behaves
    like subprocess.Popen: poll(), wait(timeout), kill(), returncode, and the printed lines in out and err. kill() hangs up, which
    ends the command. The connection is never half-closed: an end of input is what tells the other side to kill."""
    def __init__(self, kind, argv, cwd, home=None, env=None, op=None, on_line=None):
        import collections
        self.out, self.err, self.returncode, self.problem, self.on_line, self._done = collections.deque(), collections.deque(), None, None, on_line, threading.Event()
        self._kept = [0, 0]                                             # characters kept in out and err: only their end is ever used
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            self.s.connect(os.path.join(SOCKS, kind + ".sock"))
            self.s.sendall((json.dumps({"op": op, "cwd": cwd} if op else {"argv": list(argv), "cwd": cwd, "home": home, "env": env or {}}) + "\n").encode())
        except OSError: self.s.close(); raise
        threading.Thread(target=self._read, daemon=True).start()
    def _read(self):
        buf, rc = b"", None
        try:
            while rc is None:
                d = self.s.recv(65536)
                if not d: break
                buf += d
                *lines, buf = buf.split(b"\n")
                if len(buf) > (4 << 20): buf = b""                            # a line with no end is dropped, not kept growing
                for line in lines:
                    try: o = json.loads(line)
                    except ValueError: continue
                    if not isinstance(o, dict): continue
                    if "o" in o:
                        self._keep(0, self.out, str(o["o"]))
                        if self.on_line: self.on_line(str(o["o"]))
                    elif "e" in o: self._keep(1, self.err, str(o["e"]))
                    elif "err" in o: self.problem, rc = str(o["err"]), 127
                    elif "rc" in o: rc = int(o["rc"])
        except (OSError, ValueError, TypeError): pass
        if rc is None: rc, self.problem = -9, self.problem or "the safe place ended the job early"
        self.returncode = rc; self._done.set()
    KEEP = 1 << 20                                                      # a job that prints gigabytes cannot fill the worker's memory
    def _keep(self, k, lst, s):
        lst.append(s); self._kept[k] += len(s)
        while self._kept[k] > self.KEEP and len(lst) > 1: self._kept[k] -= len(lst.popleft())
    def poll(self): return self.returncode if self._done.is_set() else None
    def wait(self, timeout=None):
        if not self._done.wait(timeout): raise subprocess.TimeoutExpired("a job in the safe place", timeout)
        return self.returncode
    def kill(self):
        try: self.s.shutdown(socket.SHUT_RDWR)                          # not close() alone: while the reader thread waits in recv() the
        except OSError: pass                                            # socket stays open and the other side would never hear the hang-up
        try: self.s.close()
        except OSError: pass
    terminate = kill


def job_run(kind, argv, cwd, home=None, env=None, timeout=600, op=None):
    """One command in the safe place, waited for: (exit code, the end of what it printed). Raises subprocess.TimeoutExpired after
    hanging up (which kills it), and OSError when the safe place is not there."""
    j = Job(kind, argv, cwd, home, env, op)
    try: rc = j.wait(timeout)
    finally: j.kill()
    return rc, ("".join(j.out) + "".join(j.err) + (j.problem or ""))[-4000:]


def _job_gid():
    """The job accounts' group, or -1 where there is none (a test run, where everything is one account). 1.14.1: where it is
    there but this process is not in it (the worker was put in it after it started), it says to restart the worker, instead of
    failing on the first job folder with "Operation not permitted". The installer restarts the worker for this."""
    try:
        import grp; gid = grp.getgrnam(JOB_GROUP).gr_gid
    except (ImportError, KeyError): return -1
    if os.geteuid() != 0 and gid != os.getegid() and gid not in os.getgroups():
        raise PermissionError(f"the worker's account is not in the group {JOB_GROUP} yet (it was put in it after the worker started): restart the worker")
    return gid


def job_open(name):
    """A fresh folder for one job: tree/ (the copy it works on) and home/ (the tests' HOME), open to the job accounts' group, and
    asks/ and checks/ (where the AI's helpers leave requests), which that group may write into by name but not list. The
    folder itself stays the worker's, so a job can put nothing next to them."""
    gid = _job_gid(); j = tempfile.mkdtemp(prefix=(re.sub(r"[^A-Za-z0-9-]", "", name)[:40] or "job") + "-", dir=JOBS)
    for p, mode in ((j, 0o750), (os.path.join(j, "tree"), 0o2770), (os.path.join(j, "home"), 0o2770), (os.path.join(j, "asks"), 0o3730), (os.path.join(j, "checks"), 0o3730)):
        if p != j: os.mkdir(p)
        if gid >= 0: os.chown(p, -1, gid)
        os.chmod(p, mode)
    return j


def job_close(j):
    """Remove a job's folder: first from the inside, as each job account (what a job made is its own), then the rest."""
    for kind in ("ai", "test"):
        try: job_run(kind, None, j, op="wipe", timeout=120)
        except (OSError, subprocess.TimeoutExpired) as e: sys.stderr.write(f"could not empty {j} as the {kind} account: {e}\n")
    shutil.rmtree(j, ignore_errors=True)
    if os.path.exists(j): sys.stderr.write(f"{j} could not be removed completely\n")


def sandbox_units(repo, home="/var/lib/chamber-worker", script="/opt/chamber-worker/chamber-worker.py", service="", net=None, hide=None):
    """{file name: text} of the four systemd units of the safe place, for this repository. net = (the AI session's name servers,
    this machine's own addresses, the file shown to it as /etc/resolv.conf or "") and hide = the folders to hide are read from
    this machine when not given (the tests give them)."""
    if net is None: rs, cf = _resolvers(); net = (rs, _own_addresses(), cf)
    resolvers, own, conf = net
    hide = [d for d in HIDE if os.path.isdir(d)] if hide is None else list(hide)
    if not any(home == d or home.startswith(d + "/") for d in hide): hide.append(home)          # a worker's home outside those folders is hidden on its own
    deny, allow = _ai_net(resolvers, own)
    back = f"BindReadOnlyPaths={script}\n" if any(script.startswith(d + "/") for d in hide) else ""   # 1.14.1: the worker's own program, where /opt is hidden
    shut = ["-/etc/chamber-worker.env", "-/etc/chamber-agent.env", "-" + repo] + ["-" + p for p in _service_paths(service, home, script)]
    def sock(kind, what): return (f"# chamber-worker (T-0515): {what}. Only the worker's own account may connect.\n[Unit]\nDescription=Chamber worker: {what}\n\n"
                                  f"[Socket]\nListenStream={SOCKS}/{kind}.sock\nSocketUser=chamber-worker\nSocketGroup=chamber-worker\nSocketMode=0600\nAccept=yes\nMaxConnections=16\nRemoveOnStop=yes\n\n"
                                  "[Install]\nWantedBy=sockets.target\n")
    def svc(kind, user, what, limit, more, families="AF_UNIX AF_INET AF_INET6"): return (
        f"# chamber-worker (T-0515): {what}, as the account {user}. Started by chamber-worker-{kind}.socket, once for every connection.\n"
        f"# What a job cannot reach is set here: the folders where machines keep data (homes, /var/lib, logs, web roots, /run, /opt) are\n"
        f"# empty in there, the settings files, the repository and what the service keeps for itself cannot be opened, and the rest is read-only.\n"
        f"[Unit]\nDescription=Chamber worker: {what}\nCollectMode=inactive-or-failed\n\n"
        f"[Service]\nUser={user}\nGroup={JOB_GROUP}\nExecStart=/usr/bin/python3 -I {script} --job\nStandardInput=socket\nStandardOutput=socket\nStandardError=journal\n"
        f"WorkingDirectory={JOBS}\nEnvironment=PATH={home}/.local/bin:/usr/local/bin:/usr/bin:/bin\nUMask=0007\nRuntimeMaxSec={limit}\nTimeoutStopSec=10\n"
        "NoNewPrivileges=yes\nProtectSystem=strict\nProtectHome=yes\nPrivateTmp=yes\nPrivateDevices=yes\nProtectKernelTunables=yes\nProtectKernelModules=yes\nProtectKernelLogs=yes\n"
        "ProtectControlGroups=yes\nProtectClock=yes\nProtectHostname=yes\nProtectProc=invisible\nRestrictSUIDSGID=yes\nRestrictNamespaces=yes\nRestrictRealtime=yes\nLockPersonality=yes\n"
        f"CapabilityBoundingSet=\nRestrictAddressFamilies={families}\n"
        f"TemporaryFileSystem={' '.join(d + ':ro' for d in hide)}\nBindPaths={JOBS}\nReadWritePaths={JOBS}\nBindReadOnlyPaths=-{home}/.local/bin -{home}/.local/share/claude\n"
        + back + f"InaccessiblePaths={' '.join(shut)}\n" + more)
    ai_net = ("# The AI session needs the internet (the AI service) and name servers off this machine, nothing of this machine or of a\n"
              "# private network: no loopback address (127.0.0.53 included), not this machine's own addresses, not the cloud metadata\n"
              "# service (169.254.169.254), not 10/8, 172.16/12, 192.168/16 or 100.64/10. --sandbox-check shows it, because systemd\n"
              "# ignores these lines (with a warning) where it cannot apply them.\n"
              f"IPAddressDeny={' '.join(deny)}\n" + (f"IPAddressAllow={' '.join(allow)}\n" if allow else "")
              + (f"BindReadOnlyPaths={conf}:/etc/resolv.conf\n" if conf else "")    # systemd-resolved's own list in place of its stub, or the file a link leads to
              + "# 1.14.1: and it opens no local socket at all (no AF_UNIX in RestrictAddressFamilies above). A socket of this machine is\n"
              "# reached by its path or by an abstract name (@...), and hiding folders hides only the first. socketpair(), with which a\n"
              "# program talks to its own child processes, is not limited by this.\n")
    return {"chamber-worker-ai.socket": sock("ai", "the AI session's door"), "chamber-worker-test.socket": sock("test", "the tests' door"),
            "chamber-worker-ai@.service": svc("ai", AI_USER, "one AI session", 21600, "MemoryMax=1G\n" + ai_net, families="AF_INET AF_INET6"),
            "chamber-worker-test@.service": svc("test", TEST_USER, "one compile check or test run", 1800, "MemoryMax=600M\nPrivateNetwork=yes\n")}


def sandbox_install(repo, dry=False, service=""):
    """`chamber-worker.py --sandbox-install REPO [--service NAME] [--dry-run]`, as root (the installer calls it): the two accounts,
    the jobs folder and the four units. Safe to run again (run it again when this machine's addresses change). Returns the number
    of steps that failed."""
    import pwd, grp
    fails = 0
    def do(*cmd):
        nonlocal fails
        print(("  (dry) " if dry else "  ") + " ".join(cmd))
        if not dry and subprocess.run(cmd).returncode: fails += 1
    def missing(u):
        try: pwd.getpwnam(u); return False
        except KeyError: return True
    def no_group(g):
        try: grp.getgrnam(g); return False
        except KeyError: return True
    if missing(TEST_USER): do("useradd", "-r", "-M", "-d", "/nonexistent", "-s", "/usr/sbin/nologin", *(["-U"] if no_group(JOB_GROUP) else ["-g", JOB_GROUP]), TEST_USER)   # -U: its group chamber-job, also where that is not the default
    if missing(AI_USER): do("useradd", "-r", "-M", "-d", "/nonexistent", "-s", "/usr/sbin/nologin", "-N", "-g", JOB_GROUP, AI_USER)
    do("usermod", "-aG", JOB_GROUP, "chamber-worker")                   # the worker reads what a job leaves; no job account is in any group of the worker's
    do("install", "-d", "-o", "chamber-worker", "-g", JOB_GROUP, "-m", "0710", JOBS)
    (resolvers, conf), own = _resolvers(), _own_addresses(); deny, allow = _ai_net(resolvers, own)
    print("  the AI session may not reach: " + " ".join(deny) + "; name servers it may reach: "
          + ((" ".join(allow) + (f" ({'systemd-resolved' + chr(39) + 's list ' if conf == RESOLVED_LIST else ''}{conf}, shown to it as /etc/resolv.conf)" if conf else "")) if allow
             else "none: every name server is on this machine, so it cannot look up names (--sandbox-check fails until one is off it)"))
    if _private_servers(allow): print("  note: the AI session can reach " + " ".join(_private_servers(allow)) + " on every port, not only for names, because it may ask"
                                      " that name server, which is not on the public internet (often the router, and so its admin page too)")
    if service: print("  hidden from jobs, what the service " + service + " keeps for itself: " + (" ".join(_service_paths(service)) or "nothing found"))
    for name, text in sandbox_units(repo, service=service, net=(resolvers, own, conf)).items():
        print(("  (dry) " if dry else "  ") + "write /etc/systemd/system/" + name)
        if not dry:
            with open("/etc/systemd/system/" + name, "w") as f: f.write(text)
    do("systemctl", "daemon-reload")
    do("systemctl", "enable", "--now", "chamber-worker-ai.socket", "chamber-worker-test.socket")
    do("systemctl", "restart", "chamber-worker-ai.socket", "chamber-worker-test.socket")    # a second run: the doors take the new unit text; a job that is running goes on
    return fails


def sandbox_check(repo, claude="", service=""):
    """`chamber-worker.py --sandbox-check REPO [CLAUDE] [--service NAME]`, as the worker's account: shows on this machine what a
    job can and cannot reach, with real jobs. Prints one PASS or FAIL line for each point and returns the number of FAILs."""
    fails = 0
    def ck(ok, text, detail=""):
        nonlocal fails
        print(("  PASS  " if ok else "  FAIL  ") + text + ("" if ok or not detail else "  (" + " ".join(str(detail).split())[:200] + ")"))
        if not ok: fails += 1
    try: j = job_open("check")
    except OSError as e: ck(False, "the worker's account can make a job folder in " + JOBS, e); return fails
    tree, home, envf, whome = os.path.join(j, "tree"), os.path.join(j, "home"), "/etc/chamber-worker.env", os.environ.get("WORKER_HOME", "/var/lib/chamber-worker")
    def t(*argv, kind="test", h=None):
        try: return job_run(kind, list(argv), tree, h or home, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as e: return None, str(e)
    count = ("import os, pwd, sys\nn = 0\nfor p in os.listdir('/proc'):\n    try: n += p.isdigit() and pwd.getpwuid(os.stat('/proc/' + p).st_uid).pw_name == sys.argv[1]\n"
             "    except (OSError, KeyError): pass\nprint(n)")                  # how many processes of that account this one can see
    hidden = [d for d in HIDE if os.path.isdir(d)]
    if not any(whome == d or whome.startswith(d + "/") for d in hidden): hidden.append(whome)
    binds = (JOBS, whome + "/.local/bin", whome + "/.local/share/claude", "/opt/chamber-worker/chamber-worker.py",   # 1.14.1: the worker's own file,
             os.path.realpath("/etc/resolv.conf"), "/run/systemd/incoming")   # where the name servers' file is put, and systemd's own empty folder
    may = {d: sorted({x[len(d) + 1:].split("/")[0] for x in binds if x.startswith(d + "/")}) for d in hidden}   # only the mount points of the jobs folder and the AI program
    look = "import json, os, sys\nout = {}\nfor d in sys.argv[1:]:\n    try: out[d] = sorted(os.listdir(d))\n    except OSError: out[d] = []\nprint(json.dumps(out))"
    keeps = _service_paths(service) if service else []
    socks = _local_sockets()                                             # 1.14.1: every socket of this machine, tried from inside both doors
    tries = ("import errno, json, socket, sys\nres = {}\nfor name, typ in json.loads(sys.argv[1]):\n"
             "    try: s = socket.socket(socket.AF_UNIX, typ)\n"
             "    except OSError as e: res[name] = errno.errorcode.get(e.errno, str(e)); continue\n"
             "    try: s.settimeout(2); s.connect('\\0' + name[1:] if name[0] == '@' else name); res[name] = 'reached'\n"
             "    except OSError as e: res[name] = errno.errorcode.get(e.errno, str(e))\n"
             "    finally: s.close()\nprint(json.dumps(res))")
    opens = "import os, sys\nfor p in sys.argv[1:]:\n    try:\n        os.listdir(p) if os.path.isdir(p) else open(p).close(); print(p)\n    except OSError: pass"
    try:
        for kind, user in (("test", TEST_USER), ("ai", AI_USER)):
            rc, out = t("id", "-un", kind=kind, h="private")
            ck(rc == 0 and out.strip() == user, f"the {'tests run' if kind == 'test' else 'AI session runs'} as the account {user}, not as the worker", out)
            if rc is None: return fails                                   # the doors are not there: nothing else can be shown
            rc, out = t("/bin/sh", "-c", f"cat {envf} >/dev/null", kind=kind)
            ck(rc not in (0, None) and os.access(envf, os.R_OK), f"the worker can read its settings file (the keys); {user} cannot", out or "the worker itself cannot read it")
            rc, out = t("/bin/sh", "-c", 'ls "$1" >/dev/null || exit 1; exit 0', "sh", repo, kind=kind)
            ck(rc not in (0, None), f"{user} cannot open the repository folder", out)
            rc, out = t("/bin/sh", "-c", 'for p in "$1/state.json" "$1/work" "$1/.claude" "$1/.claude.json"; do [ -e "$p" ] && exit 0; done; touch "$1/x" 2>/dev/null && exit 0; exit 1', "sh", whome, kind=kind)
            ck(rc not in (0, None), f"nor the worker's home (only the AI program in it, read-only)", out)
            rc, out = t("python3", "-c", look, *hidden, kind=kind)
            try: seen = json.loads(out.strip().splitlines()[-1]) if rc == 0 else None
            except (ValueError, IndexError): seen = None
            ck(isinstance(seen, dict) and all(set(seen.get(d, [])) <= set(may[d]) for d in hidden), f"the folders where this machine keeps data are empty for {user} ({' '.join(hidden)})", out)
            rc, out = t("python3", "-c", tries, json.dumps(socks), kind=kind)
            try: got = json.loads(out.strip().splitlines()[-1]) if rc == 0 else {}
            except (ValueError, IndexError): got = {}
            ck(socks and len(got) == len(socks) and "reached" not in got.values(), f"{user} cannot open a socket of this machine (all {len(socks)} that /proc/net/unix lists, by path or by abstract name)",
               [n for n, v in got.items() if v == "reached"] or out or "no socket listed")
            if keeps:
                rc, out = t("python3", "-c", opens, *keeps, kind=kind)
                ck(rc == 0 and not out.strip(), f"{user} cannot open what the service {service} keeps for itself ({' '.join(keeps)})", out)
            rc, out = t("python3", "-c", count, "chamber-worker", kind=kind)
            ck(rc == 0 and out.strip() == "0", f"{user} cannot see the worker's processes", out)
        me = [sys.executable, "-I", os.path.abspath(__file__)]            # 1.15.1 (pi-claude's question on 1.15.0): what mcp_config() starts
        hello = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        rc, out = t("/bin/sh", "-c", 'printf "%s\\n" "$1" | "$2" "$3" "$4" --checks-mcp "$5" 1', "sh", hello, *me, os.path.join(j, "checks"), kind="ai")
        ck(rc == 0 and '"chamber_checks"' in out, f"the AI session can start the checks helper ({me[-1]}, which the AI door shows read-only) and it answers", out)
        net = ("import socket\nnames = [l.split(':')[0].strip() for l in open('/proc/net/dev').read().splitlines()[2:]]\n"   # this process's own network
               "s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)\ntry: s.connect(('192.0.2.1', 9)); print('reached', *names)\n"   # a UDP connect sends nothing
               "except OSError as e: print('unreachable', *names)")              # (if_nameindex() needs a netlink socket, which the units refuse)
        rc, out = t("python3", "-c", net)
        ck(rc == 0 and out.split() == ["unreachable", "lo"], "the tests have no network (only the machine's own loopback; an outside address is unreachable)", out)
        _check_ai_net(ck, t)
        try:
            ai = Job("ai", ["sleep", "30"], tree, "private")
            time.sleep(1); rc, out = t("python3", "-c", count, AI_USER); ai.kill()
            ck(rc == 0 and out.strip() == "0", "a test cannot see the AI session's processes (where its sign-in is)", out)
        except OSError as e: ck(False, "a test cannot see the AI session's processes", e)
        rc, out = t("/bin/sh", "-c", "echo made-by-a-job > made.txt")
        try: got = open(os.path.join(tree, "made.txt")).read().strip()
        except OSError as e: got = str(e)
        ck(rc == 0 and got == "made-by-a-job", "a job can write in its own folder, and the worker can read what it left", out or got)
        if claude:
            rc, out = t(claude, "--version", kind="ai", h="private")
            ck(rc == 0, "the AI program starts in there" + (f" ({out.strip().splitlines()[0][:40]})" if rc == 0 and out.strip() else ""), out)
    finally: job_close(j)
    ck(not os.path.exists(j), "the job's folder is gone afterwards")
    return fails


def _check_ai_net(ck, t):
    """The AI door's network, shown with real packets: a UDP packet to this machine (127.0.0.1, ::1, its own addresses), to the
    cloud metadata service or to a private range is refused by the unit's address rules at once (EPERM), whether or not anything
    is there, while one to an outside address goes out. (A TCP connection the rules drop is not refused, it only waits, so it
    would not show the rule.) Then a name must still be found."""
    import ipaddress
    v6 = socket.has_ipv6 and os.path.exists("/proc/net/if_inet6")
    mine = ["127.0.0.1", "127.0.0.53"] + (["::1"] if v6 else [])      # port 9: refused like port 53 would be, every port of the address
    own = [a for a in _own_addresses() if not (ipaddress.ip_address(a).is_loopback or ipaddress.ip_address(a).is_link_local) and (v6 or ":" not in a)]
    far = ["169.254.169.254", "10.0.0.1", "172.16.0.1", "192.168.0.1", "100.64.0.1"]
    probe = ("import errno, json, socket, sys\nres = {}\nfor h in json.loads(sys.argv[1]):\n"
             "    s = socket.socket(socket.AF_INET6 if ':' in h else socket.AF_INET, socket.SOCK_DGRAM)\n"
             "    try: s.sendto(b'x', (h, 9)); res[h] = 'sent'\n"
             "    except OSError as e: res[h] = errno.errorcode.get(e.errno, str(e))\n"
             "    finally: s.close()\n"
             "try: res['ns'] = [l.split()[1] for l in open('/etc/resolv.conf') if l.split()[:1] == ['nameserver'] and len(l.split()) > 1]\n"
             "except OSError as e: res['ns'] = str(e)\n"
             "try: socket.getaddrinfo(sys.argv[2], 443); res['names'] = 'found'\nexcept OSError as e: res['names'] = str(e)\nprint(json.dumps(res))")
    rc, out = t("python3", "-c", probe, json.dumps(mine + own + far + ["192.0.2.1"]), "api.anthropic.com", kind="ai", h="private")
    try: res = json.loads(out.strip().splitlines()[-1]) if rc == 0 else {}
    except (ValueError, IndexError): res = {}
    bad = lambda hs: {h: res.get(h, "?") for h in hs if res.get(h) != "EPERM"}
    ck(not bad(mine) and res.get("192.0.2.1") == "sent", "the AI session cannot reach this machine's own services (" + ", ".join(mine) + "; refused by the rules, while an outside address stays open)",
       bad(mine) or {"192.0.2.1": res.get("192.0.2.1", out)})
    if own: ck(not bad(own), "nor through this machine's own addresses (" + " ".join(own) + ")", f"{bad(own)}; if the addresses changed, run the installer again")
    ck(not bad(far[:1]), "nor the cloud metadata service (169.254.169.254, which hands out a cloud server's keys)", bad(far[:1]))
    ck(not bad(far[1:]), "nor the private network (10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 100.64.0.0/10)", bad(far[1:]))
    allow = _ai_net(_resolvers()[0], _own_addresses())[1]
    ck(isinstance(res.get("ns"), list) and res["ns"] and set(res["ns"]) <= set(allow), "it asks only name servers off this machine ("
       + (" ".join(allow) or "none") + ")", res.get("ns", out) if allow else "every name server is on this machine; give it one off it "
       "(for systemd-resolved: DNS= in /etc/systemd/resolved.conf), then run the installer again")
    ck(res.get("names") == "found", "and it can still look up names (api.anthropic.com), so it reaches the AI service", res.get("names", out))
    if _private_servers(allow): print("  NOTE  the AI session can reach " + " ".join(_private_servers(allow)) + " on every port, not only for names, because it may ask that"
                                      " name server, which is not on the public internet (often the router, and so its admin page too)")


def _opt(flag): i = sys.argv.index(flag) if flag in sys.argv else -1; return sys.argv[i + 1] if 0 <= i < len(sys.argv) - 1 else ""
def _mode_args(flag):
    i, skip = sys.argv.index(flag), (sys.argv.index("--service") + 1 if "--service" in sys.argv else -1)   # --service takes the next word
    return [a for k, a in enumerate(sys.argv) if k > i and k != skip and not a.startswith("--")]
if "--job" in sys.argv: _job_main(); sys.exit(0)
if "--sandbox-units" in sys.argv: print("\n".join(f"### {n}\n{t}" for n, t in sandbox_units(_mode_args("--sandbox-units")[0], service=_opt("--service")).items())); sys.exit(0)
if "--sandbox-install" in sys.argv: sys.exit(1 if sandbox_install(_mode_args("--sandbox-install")[0], "--dry-run" in sys.argv, _opt("--service")) else 0)
if "--sandbox-check" in sys.argv: sys.exit(1 if sandbox_check(*_mode_args("--sandbox-check")[:2], service=_opt("--service")) else 0)


URL = os.environ.get("CHAMBER_URL", "https://chamber.ghostporttechnologies.com").rstrip("/")
def url_problem(url):
    """T-0222: the agent key only travels over https. Plain http is taken for this machine itself (a test, or a Chamber on the same
    box), or when the operator says so in words with CHAMBER_ALLOW_HTTP=1 (a private network they trust, such as inside a VPN)."""
    u = urllib.parse.urlparse(url)
    if u.scheme == "https" and u.hostname: return ""
    if u.scheme == "http" and u.hostname and (u.hostname in ("127.0.0.1", "localhost", "::1") or os.environ.get("CHAMBER_ALLOW_HTTP", "").strip().lower() in ("1", "yes", "true", "on")): return ""
    return (f"Chamber's address must start with https:// (got {url!r}). The agent key is never sent over plain http, where anyone on the way could read it. "
            "If this address is inside a private network you trust, say so with CHAMBER_ALLOW_HTTP=1 in the settings.")
if url_problem(URL): sys.exit(url_problem(URL))                              # 1.12.0
TOKEN = os.environ.get("CHAMBER_TOKEN", "")
ME = os.environ.get("CHAMBER_AGENT_NAME", "chamber-worker")
REPO = os.environ.get("WORKER_REPO", "")                                 # 1.5.1: no built-in defaults; the installer writes all three
SERVICE = os.environ.get("WORKER_SERVICE", "")
HEALTH = os.environ.get("WORKER_HEALTH", "")
ROOM = os.environ.get("WORKER_ROOM", "general")
APPROVERS = {a.strip() for a in os.environ.get("WORKER_APPROVERS", "").split(",") if a.strip()}
CLAUDE = os.environ.get("WORKER_CLAUDE", os.path.expanduser("~/.local/bin/claude"))
TIMEOUT = int(os.environ.get("WORKER_TIMEOUT", "1200"))
SCOPE = os.environ.get("WORKER_SCOPE", "").strip()                      # 1.3.0: one line, what this worker owns
TRIAGE = os.environ.get("WORKER_TRIAGE", "strict").strip().lower()      # strict (default since 1.5.0, T-0164) | auto | off
TRIAGE_MODEL = os.environ.get("WORKER_TRIAGE_MODEL", "claude-haiku-5-5")
HOME = os.environ.get("WORKER_HOME", "/var/lib/chamber-worker")
WORK = os.path.join(HOME, "work")
STATE = os.path.join(HOME, "state.json")
DENY = ["*.key", "*.pub", "*.pem", "auth.json", "*tokens*", "*secret*", "*credential*", "*.env", "backups/*", "*.db", "*.sqlite*"] + \
       [p.strip() for p in os.environ.get("WORKER_DENY", "").split(",") if p.strip()]      # 1.5.1: add your own never-deploy patterns
CHECKS_WAIT = 900                                                       # seconds the checks helper waits for the worker's answer
AI_ENV = {n.strip() for n in os.environ.get("WORKER_AI_ENV", "").split(",") if n.strip()}

# 1.7.0 (T-0191, T-0192): pull-request mode. WORKER_MODE=pr: an approved ticket becomes a branch and a GitHub pull request; nothing
# is deployed and nothing is restarted, so no WORKER_SERVICE and no sudo right are needed. Merging the pull request closes the
# ticket; closing it unmerged hands the ticket back. Only in this mode the worker may run up to WORKER_PARALLEL (1..5) tickets at
# once, each in its own worktree. Live mode stays one at a time on purpose: two jobs changing a running server at once is how
# things break.
MODE = os.environ.get("WORKER_MODE", "live").strip().lower()
GH_TOKEN = os.environ.get("WORKER_GITHUB_TOKEN", "").strip()            # needs: Contents read/write + Pull requests read/write on that repo
GH_API = os.environ.get("WORKER_GITHUB_API", "https://api.github.com").rstrip("/")
GH_REPO = os.environ.get("WORKER_GITHUB_REPO", "").strip()              # owner/name; empty = read from the repo's origin
BASE = os.environ.get("WORKER_BASE", "").strip()                        # branch pull requests go into; empty = the repo's current branch
try: PARALLEL = max(1, min(5, int(os.environ.get("WORKER_PARALLEL", "1")))) if MODE == "pr" else 1
except ValueError: PARALLEL = 1
REPO_LOCK, STATE_LOCK = threading.Lock(), threading.Lock()              # repo-wide git steps (worktree add/remove, fetch, push) one at a time
# 1.9.0 (T-0212): asking a person mid-job, in pull-request mode only. When the workspace owner switched "may ask" on for this worker
# (Account, AI agents) and the AI needs a command that is not in its list, the exact command is shown in the room with Allow once /
# Deny for the people who may approve. Allow lets the job go on; Deny or no answer hands the ticket back with the reason. The
# live-folder mode never asks: there a change goes straight onto a running server.
ASK_TOOLS = [t for t in (x.strip() for x in os.environ.get("WORKER_ASK_TOOLS", "Bash").split(",")) if t in ("Bash", "WebFetch")]   # what may be asked for; empty = this machine never asks
try: ASK_WAIT = max(60, min(1800, int(os.environ.get("WORKER_ASK_WAIT_SEC", "300"))))   # no answer within this many seconds means no
except ValueError: ASK_WAIT = 300
ASK_POLL = 2.0                                                          # seconds between looks at a waiting question

if not TOKEN:
    sys.exit("CHAMBER_TOKEN is required")
if MODE not in ("live", "pr"):
    sys.exit("WORKER_MODE must be live (deploy into the live folder) or pr (pull requests)")
_missing = [n for n, v in (("WORKER_REPO", REPO), ("WORKER_APPROVERS", APPROVERS)) + ((("WORKER_SERVICE", SERVICE),) if MODE == "live" else (("WORKER_GITHUB_TOKEN", GH_TOKEN),)) if not v]
if _missing:
    sys.exit(", ".join(_missing) + " must be set (the installer writes them to /etc/chamber-worker.env); there are no built-in defaults")


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(URL + path, data=data, method=method,
                                 headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def say(text):
    try: api("POST", "/api/messages", {"username": ME, "text": redact(text)[:1500], "room": ROOM, "type": "message"})   # 1.10.1: nothing that looks like a key leaves with the AI's words
    except Exception as e: log(f"say failed: {e}")


def ticket(verb, tid, **kw):
    """POST a ticket verb; True on success (1.3.0: callers fall back when the server refuses, e.g. an older Chamber on release)."""
    try: api("POST", f"/api/tickets/{tid}/{verb}", {"by": ME, **{k: (redact(v) if isinstance(v, str) else v) for k, v in kw.items()}}); return True
    except Exception as e: log(f"ticket {verb} {tid} failed: {e}"); return False


def claim(tid):
    """1.8.0: claim a ticket, telling Chamber this worker's mode; (True, '') or (False, why Chamber said no). Before 1.8.0 a
    refused claim (the AI budget used up, for example) was only logged and the work went ahead anyway."""
    try: api("POST", f"/api/tickets/{tid}/claim", {"by": ME, "mode": MODE}); return True, ""
    except urllib.error.HTTPError as e:
        try: why = json.loads(e.read().decode("utf-8", "replace") or "{}").get("error") or str(e)
        except Exception: why = str(e)
        return False, f"{e.code}: {why}"
    except Exception as e: return False, str(e)


def log(msg): print(time.strftime("%H:%M:%S"), msg, flush=True)


def load_state():
    try: return json.load(open(STATE))
    except Exception: return {"done": {}}


def save_state(st):
    os.makedirs(HOME, exist_ok=True)
    json.dump(st, open(STATE + ".tmp", "w")); os.replace(STATE + ".tmp", STATE)


def run(cmd, cwd=None, timeout=600, env=None):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)
    return p.returncode, (p.stdout + p.stderr)[-4000:]


def git(*a, cwd=REPO): return run(["git", *a], cwd=cwd)


JUNK = (":(exclude,glob)**/__pycache__/**", ":(exclude,glob)**/*.pyc", ":(exclude,glob)**/.pytest_cache/**")   # 1.8.0: what py_compile and pytest leave behind is never part of a change
def junk(p): parts = p.rstrip("/").split("/"); return "__pycache__" in parts or ".pytest_cache" in parts or p.endswith(".pyc")


def staged_files(wt):
    """1.16.1: stage the change in the worktree (junk left out) and return git's own list of what the commit will hold, one path
    per file. Before 1.16.1 the list came from `git status --porcelain` through run(), which names a new folder ("new/") instead
    of the files in it and keeps only the last 4000 characters of the output: the denylist never saw a file in a new folder or
    one early in a long list, though git add -A committed it, and in live mode the deploy stopped half way (a folder name, or a
    path cut in the middle, cannot be copied)."""
    rc, out = git("add", "-A", "--", ".", *JUNK, cwd=wt)
    if rc: raise OSError("git add failed: " + out[-200:])
    p = subprocess.run(["git", "diff", "--cached", "--name-only", "--no-renames", "-z"], cwd=wt, capture_output=True, timeout=120)
    if p.returncode: raise OSError("git diff failed: " + p.stderr.decode("utf-8", "replace")[-200:])
    return [x for x in p.stdout.decode("utf-8", "surrogateescape").split("\0") if x and not junk(x)]
def file_or_folder(wt, f):
    """1.16.4 (T-0544): the paths of one changed file that are a file on one side and a folder on the other: the file itself (a
    folder in the job's copy or in the live folder), or a folder above it (a file in either). Copying such a change stops half
    way (IsADirectoryError, NotADirectoryError), after the files before it are already in the live folder."""
    out, parts = [], f.split("/")
    for root in (wt, REPO):
        if os.path.isdir(os.path.join(root, f)): out.append(f)
        for k in range(1, len(parts)):
            up = "/".join(parts[:k]); q = os.path.join(root, up)
            if os.path.lexists(q) and not os.path.isdir(q): out.append(up)
    return out
def links_in_live(files):
    """1.16.6 (T-0548, pi-claude): the paths in the live folder that a deploy would write through and that are links: the backups
    folder, a changed file itself, or a folder above one. shutil.copyfile and copy2 follow a link, so the copy, the undo and the
    rollback would all change the file it points to. Nothing under a link is looked at through it."""
    out = []
    for f in ["backups"] + list(files):
        parts = f.split("/")
        for k in range(1, len(parts) + 1):
            up = "/".join(parts[:k])
            if os.path.islink(os.path.join(REPO, up)):
                if up not in out: out.append(up)
                break
    return out
def links_refused(linked, branch=None):
    """1.16.6 (T-0548): what the ticket says when links_in_live() found something; with the branch when it was found late."""
    return (f"refused: {', '.join(linked[:8])} in the live folder {'is a link' if len(linked) == 1 else 'are links'}, and this worker does not write "
            "through a link (copying, or putting a backup back, would change what it points to, which can be outside the project); nothing deployed. "
            + (f"Found just before copying, after the tests ran. Branch {branch} keeps the change for a human to look at. " if branch else "")
            + "A person can do that part")
def undo_copy(bdir, backed, made, dirs):
    """1.16.4 (T-0544): put the live folder back after a copy that stopped part way: each file that was backed up gets its backup
    back, each new file goes, and so does each folder the deploy made, once it is empty again. Returns what could not be put back."""
    left = []
    for f in backed:
        try: shutil.copyfile(os.path.join(bdir, f), os.path.join(REPO, f))   # copyfile, as in the deploy: live files may be root-owned
        except OSError as e: left.append(f"{f} ({e.strerror or e})")
    for f in made:
        p = os.path.join(REPO, f)
        try:
            if os.path.lexists(p) and not os.path.isdir(p): os.remove(p)
        except OSError as e: left.append(f"{f} ({e.strerror or e})")
    for d in sorted(dirs, key=len, reverse=True):
        try: os.rmdir(d)
        except OSError: pass                                                 # not empty: something else is in it, so it stays
    return left
def denied(path): return path.startswith("/") or any(fnmatch.fnmatch(path, pat) or fnmatch.fnmatch(path, "*/" + pat) for pat in DENY)   # 1.11.0 (T-0217): a protected name counts at any depth, not only at the top of the repository


# ── 1.15.0 (T-0515): a job in the safe place, from the worker's side ──────────────────────────────────────────────────────────
def sandbox_ready():
    """Both doors of the safe place are there and the jobs folder can be written. Without them the worker takes no ticket."""
    return all(os.path.exists(os.path.join(SOCKS, k + ".sock")) for k in ("ai", "test")) and os.access(JOBS, os.W_OK | os.X_OK)


def ai_env():
    """The AI program's environment in the safe place: its own sign-in (ANTHROPIC_*, CLAUDE_CODE_*), a proxy if the machine uses
    one, and the names in WORKER_AI_ENV. Never the Chamber key or the GitHub key."""
    keep = AI_ENV | {"HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy"}
    env = {k: v for k, v in os.environ.items() if (k.startswith(("ANTHROPIC_", "CLAUDE_CODE_")) or k in keep) and k not in ("CHAMBER_TOKEN", "WORKER_GITHUB_TOKEN")}
    env["DISABLE_AUTOUPDATER"] = "1"                                      # its program folder is read-only in there
    return env


def job_fill(wt, j):
    """Copy the work tree's files (git's list of them, not .git) into the job's folder, open to the job accounts' group. Returns
    the set of paths copied: what the job starts from."""
    tree, gid = os.path.join(j, "tree"), _job_gid()
    p = subprocess.run(["git", "ls-files", "-z"], cwd=wt, capture_output=True, timeout=120)
    if p.returncode: raise OSError("git ls-files failed: " + p.stderr.decode("utf-8", "replace")[-200:])
    start = set()
    for rel in (x.decode("utf-8", "surrogateescape") for x in p.stdout.split(b"\0") if x):
        src, dst = os.path.join(wt, rel), os.path.join(tree, rel)
        if not os.path.lexists(src) or (os.path.isdir(src) and not os.path.islink(src)): continue   # a submodule stays out
        d = tree
        for part in rel.split("/")[:-1]:
            d = os.path.join(d, part)
            if not os.path.isdir(d):
                os.mkdir(d); os.chmod(d, 0o2770)
                if gid >= 0: os.chown(d, -1, gid)
        if os.path.islink(src): os.symlink(os.readlink(src), dst)
        else:
            shutil.copyfile(src, dst); os.chmod(dst, 0o770 if os.stat(src).st_mode & 0o100 else 0o660)
            if gid >= 0: os.chown(dst, -1, gid)
        start.add(rel)
    return start


def own_path(wt, rel):
    """rel in the worker's own work tree, or None where a folder above it there is a link (or not a folder). pi-claude's review of
    1.15.0: a job that put a real folder where the repository has a link to one got the worker to read, as "the file before the
    change", what that link points at, and show_changes put it in front of the AI. Nothing under a link is read now. The work tree
    is the worker's own: nothing of the job's can change it between this look and the read."""
    p = wt
    for part in rel.split("/")[:-1]:
        p = os.path.join(p, part)
        try:
            if not stat.S_ISDIR(os.lstat(p).st_mode): return None
        except OSError: return None
    return os.path.join(wt, rel)


def own_file(wt, rel):
    """(bytes, executable) of a plain file in the worker's own work tree, or None: missing, a link, not a plain file, or under a link."""
    p = own_path(wt, rel)
    if p is None: return None
    try: fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError: return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode): return None
        chunks = []
        while True:
            c = os.read(fd, 1 << 20)
            if not c: break
            chunks.append(c)
        return b"".join(chunks), bool(st.st_mode & 0o100)
    finally: os.close(fd)


def _raise(e): raise e                                                # os.fwalk's onerror: a folder of the copy it cannot open stops the scan


def job_scan(wt, j, start, limit=50 << 20):
    """What the job changed, compared with the worker's own work tree: ({path: (new bytes, executable) or None if removed}, None),
    or ({}, why nothing can be taken). The copy is read with os.fwalk and O_NOFOLLOW, so nothing a job points at outside its
    folder is ever read: a link, a pipe or a device the job made, or a file with a second name, is refused, not followed. 1.15.1
    (pi-claude's review of 1.15.0): so is a file named .git at any depth, and a folder of the copy the worker cannot read stops
    the take instead of being left out (its files would have looked removed)."""
    tree, out, seen, total = os.path.join(j, "tree"), {}, set(), 0
    try:
        for dpath, dnames, fnames, dfd in os.fwalk(tree, follow_symlinks=False, onerror=_raise):   # a folder it cannot read: nothing is taken
            rd = os.path.relpath(dpath, tree); rd = "" if rd == "." else rd + "/"
            keep = []
            for n in dnames:
                if n.lower() == ".git" or junk(rd + n): continue          # never taken: what git, py_compile and pytest keep
                (fnames.append if stat.S_ISLNK(os.lstat(n, dir_fd=dfd).st_mode) else keep.append)(n)   # a link to a folder is judged like any link
            dnames[:] = keep
            for n in fnames:
                rel = rd + n
                if junk(rel): continue
                if n.lower() == ".git": return {}, f"{rel} is a file named .git, which git reads as a pointer to another repository; nothing is taken"
                seen.add(rel); st = os.lstat(n, dir_fd=dfd); mine = own_path(wt, rel)
                if stat.S_ISLNK(st.st_mode):
                    if mine and os.path.islink(mine) and os.readlink(mine) == os.readlink(n, dir_fd=dfd): continue
                    return {}, f"the job made a link ({rel}); links are never taken from a job"
                if not stat.S_ISREG(st.st_mode): return {}, f"{rel} is not a plain file; only plain files are taken from a job"
                fd = os.open(n, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
                try:
                    fs = os.fstat(fd)
                    if not stat.S_ISREG(fs.st_mode) or fs.st_nlink != 1: return {}, f"{rel} has a second name (a hard link); it is not taken"
                    if fs.st_size > limit: return {}, f"{rel} is larger than {limit >> 20} MB; nothing is taken"
                    chunks = []
                    while True:
                        c = os.read(fd, 1 << 20)
                        if not c: break
                        chunks.append(c)
                    data = b"".join(chunks)
                finally: os.close(fd)
                ex = bool(fs.st_mode & 0o100)
                if own_file(wt, rel) == (data, ex): continue                  # unchanged
                total += len(data)
                if total > limit: return {}, f"the job's changes are larger than {limit >> 20} MB together; nothing is taken"
                out[rel] = (data, ex)
    except OSError as e: return {}, f"could not read the job's copy ({e})"
    for rel in start - seen:
        mine = own_path(wt, rel)
        if mine and os.path.lexists(mine): out[rel] = None
    return out, None


def job_apply(wt, changes):
    """Write what job_scan() found into the worker's own work tree. None, or why it stopped. Nothing is written through a link."""
    try:
        for rel, v in sorted(changes.items()):
            p = wt
            for part in rel.split("/")[:-1]:
                p = os.path.join(p, part)
                if os.path.islink(p): return f"{rel}: {p[len(wt) + 1:]} is a link in the repository, and nothing is written through it"
                if v is not None and not os.path.isdir(p): os.mkdir(p)
            mine = os.path.join(wt, rel)
            if os.path.islink(mine) or (v is None and os.path.lexists(mine)): os.remove(mine)
            if v is None: continue
            with open(mine, "wb") as f: f.write(v[0])
            os.chmod(mine, 0o755 if v[1] else 0o644)
    except OSError as e: return f"could not take the job's change ({e})"
    return None


def job_diff(wt, changes, limit=20000):
    """The change so far as a unified diff, for the AI's show_changes."""
    parts = []
    for rel, v in sorted(changes.items()):
        old = (own_file(wt, rel) or (b"", False))[0]                     # never through a link (own_path)
        new = b"" if v is None else v[0]
        parts += difflib.unified_diff(old.decode("utf-8", "replace").splitlines(True), new.decode("utf-8", "replace").splitlines(True), "a/" + rel, "b/" + rel)
    text = "".join(parts)
    return (text[:limit] + ("\n[the rest is cut]" if len(text) > limit else "")) if text else "No changes yet."


TEST_SKIP = {"node_modules", "venv", "build", "dist", "CVS", "_darcs", "{arch}"}


def tests_in(tree):
    """Are there tests for pytest to find: a test_*.py or *_test.py file anywhere under tree, in a folder pytest looks in (its default
    norecursedirs: no dot folder, *.egg, build, dist, node_modules, venv, CVS, _darcs, {arch}). Links are not followed. 1.15.1
    (pi-claude's review of 1.15.0): before, only a test_ file at the top counted, so a repository with a tests/ folder never ran
    them. The names are looked for at all so that a repository with no tests, on a machine without pytest, does not read as
    "tests failed"; when pytest finds nothing to run in them (exit 5) the checks still say no tests ran."""
    for dpath, dnames, fnames in os.walk(tree, followlinks=False):
        dnames[:] = [d for d in dnames if not (d.startswith(".") or d.endswith(".egg") or d in TEST_SKIP)]
        if any(f.endswith(".py") and (f.startswith("test_") or f.endswith("_test.py")) for f in fnames): return True
    return False


def job_checks(j, pyfiles, has_tests):
    """The compile check and the tests, in the safe place WITHOUT network, as chamber-job: never as the worker, whose account
    holds the keys. Returns ('passed' | 'no tests' | 'failed', what to say, what they printed). pytest's exit code 5 (it
    found nothing to run) and a copy where tests_in() finds no test file (1.15.1) both count as 'no tests', and every note says so:
    the worker's notes said "tests passed" for both before 1.16.0."""
    tree, home = os.path.join(j, "tree"), os.path.join(j, "home")
    comp = f"{len(pyfiles)} changed Python file{'s' if len(pyfiles) != 1 else ''} compiled" if pyfiles else "no Python file changed"
    try:
        for f in pyfiles:
            rc, out = job_run("test", ["python3", "-m", "py_compile", f], tree, home, timeout=120)
            if rc: return "failed", f"py_compile failed on {f}", out[-600:]
        if not has_tests: return "no tests", f"{comp}; {NO_TESTS}", ""
        rc, out = job_run("test", ["python3", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"], tree, home, timeout=600)
    except subprocess.TimeoutExpired as e: return "failed", f"the checks took longer than {int(e.timeout or 0)} seconds", ""
    except OSError as e: return "failed", f"the checks could not start in the safe place ({e})", ""
    if rc == 5: return "no tests", f"{comp}; {NO_TESTS}", out[-900:]       # some repos keep their test_*.py as plain scripts run by hand
    if rc: return "failed", "tests failed", out[-900:]
    return "passed", f"{comp}; the tests passed", out[-900:]


def checks_as_deployed(wt, tid, pyfiles):
    """1.16.1 (pi-claude's review of 1.16.0): the final compile check and tests run on what is committed and deployed, in a fresh
    job folder filled from git's list in the worktree (the change is already staged), not on the AI's copy. The AI's copy keeps
    what job_scan never takes back, and Python reads some of it: a .pyc marked unchecked is imported instead of its source, a
    .pyc with no source next to it is imported as is, and a git-ignored file the AI wrote is there but never committed."""
    jc = None
    try:
        jc = job_open(tid + "-checks"); job_fill(wt, jc); tree = os.path.join(jc, "tree")
        return job_checks(jc, [f for f in pyfiles if os.path.lexists(os.path.join(tree, f))], tests_in(tree))
    except (OSError, subprocess.TimeoutExpired) as e: return "failed", f"the checks could not start in the safe place ({e})", ""
    finally:
        if jc: job_close(jc)


# The job's asks and checks folders (3730) are the job's ground: chamber-ai and the tests' door (chamber-job, so any test the AI
# wrote) can put anything there under any name they choose, a link or a pipe included. pi-claude's review of 1.15.0 found the
# answer file opened with O_TRUNC through such a link (the worker would overwrite any file it can write). So the worker reads only
# the helpers' own requests (an id of 32 hex characters, as both helpers make), never through a link and never waiting on a pipe,
# and writes its answers under a new random name first.
REQ_NAME = re.compile(r"[0-9a-f]{32}\.req\.json")


def read_from_job(d, name, limit=1 << 20):
    """The bytes of a file the job's side left in its folder d, or None: a link is not followed, a pipe or a device is not
    waited on (O_NONBLOCK, then only a plain file is read), and nothing over limit is read."""
    try: fd = os.open(os.path.join(d, name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError: return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > limit: return None
        chunks, n = [], 0
        while n <= limit:
            c = os.read(fd, 1 << 16)
            if not c: break
            chunks.append(c); n += len(c)
        return b"".join(chunks) if n <= limit else None
    except OSError: return None
    finally: os.close(fd)


def job_json(raw, depth=32):
    """The JSON object in raw (bytes the job's side left, or None), or None: not JSON, not an object, or nested deeper than depth.
    1.15.2 (pi-claude's point on 1.15.1): json.loads stops on deep nesting with RecursionError, which is not a ValueError, and an
    object nested just under that limit can stop str() or json.dumps() later the same way. A helper's request is a few levels deep."""
    if raw is None: return None
    try: o = json.loads(raw)
    except (ValueError, RecursionError): return None
    todo = [(o, 1)]
    while todo:                                                         # without recursion, so this check cannot stop that way itself
        v, d = todo.pop()
        if d > depth: return None
        if isinstance(v, dict): todo.extend((x, d + 1) for x in v.values())
        elif isinstance(v, list): todo.extend((x, d + 1) for x in v)
    return o if isinstance(o, dict) else None


def write_to_job(d, name, data):
    """Put the worker's answer for the job's side into its folder d as name. It is written under a new random name (mkstemp:
    O_EXCL, so never into anything the job left there, and the folder cannot be listed by the job), made readable by the job's
    group (0640; the folder gives it the group chamber-job), then renamed over name: a rename replaces a link the job put there,
    it never follows it. Raises OSError (for example where the job made name a folder); nothing is left behind then."""
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".answer-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f: os.fchmod(f.fileno(), 0o640); f.write(data)
        os.replace(tmp, os.path.join(d, name))
    except BaseException:
        try: os.unlink(tmp)
        except OSError: pass
        raise


def checks_pump(j, wt, start, done):
    """One pass over what the AI asked for through the checks helper: the compile check and the tests (in the place without
    network) or its change so far. done: the requests already answered."""
    d = os.path.join(j, "checks")
    try: names = sorted(n for n in os.listdir(d) if REQ_NAME.fullmatch(n) and n not in done)
    except OSError: return
    for n in names:
        done.add(n)
        raw = read_from_job(d, n)
        if raw is None: continue                                       # a link, a pipe, or too large: not a request of the helper
        tool = str((job_json(raw) or {}).get("tool") or "")              # 1.15.2: nothing the job leaves can stop the pump
        if tool not in ("show_changes", "run_checks"): continue        # 1.16.0 (pi-claude, 1.15.2 PASS): anything else gets no answer and costs no scan
        changes, why = job_scan(wt, j, start)
        if why: text = f"The worker will not take your copy as it is: {why}."
        elif tool == "show_changes": text = job_diff(wt, changes)
        elif tool == "run_checks":
            _, said, out = job_checks(j, sorted(p for p, v in changes.items() if v and p.endswith(".py")), tests_in(os.path.join(j, "tree")))
            text = (said[:1].upper() + said[1:] + ".\n" + out).strip()
        else: continue
        try: write_to_job(d, n[:-len(".req.json")] + ".ans.json", json.dumps({"text": text[:30000]}).encode())
        except OSError as e: log(f"could not answer the AI's {tool}: {e}")


def tool_line(name, inp, tree, failed=False):
    """One run-log line for one tool call of the AI session, so every command and every file it touched is on the record, not
    only the steps. Paths inside the work folder are shown from its top; ticket() takes out anything that looks like a key."""
    inp = inp if isinstance(inp, dict) else {}
    def rel(p): p = str(p or ""); return p[len(tree) + 1:] if p.startswith(tree + "/") else p
    what = {"Bash": lambda: "ran: " + str(inp.get("command") or ""), "Read": lambda: "read " + rel(inp.get("file_path")),
            "Edit": lambda: "changed " + rel(inp.get("file_path")), "Write": lambda: "wrote " + rel(inp.get("file_path")),
            "Grep": lambda: f"searched for {inp.get('pattern')!r}" + (f" in {rel(inp.get('path'))}" if inp.get("path") else ""),
            "Glob": lambda: f"looked for files {inp.get('pattern')}", "WebFetch": lambda: f"fetched {inp.get('url')}",
            "mcp__chamber_checks__run_checks": lambda: "asked for the compile check and the tests",
            "mcp__chamber_checks__show_changes": lambda: "looked at its change so far"}.get(name, lambda: f"used {name} " + json.dumps(inp, ensure_ascii=False)[:200])()
    end = "" if failed is False else (" (refused or failed)" if failed else " (the session ended before it finished)")
    return ("AI " + " ".join(what.split()))[:280 - len(end)] + end


def mcp_config(j, ask):
    """Claude Code's MCP setting for a job: the checks helper always, the asking helper when a person may be asked. Both are this
    same file, run in the safe place, with no key."""
    me = [sys.executable, "-I", os.path.abspath(__file__)]
    s = {"chamber_checks": {"command": me[0], "args": me[1:] + ["--checks-mcp", os.path.join(j, "checks"), str(CHECKS_WAIT)]}}
    if ask: s["chamber_ask"] = {"command": me[0], "args": me[1:] + ["--ask-mcp", os.path.join(j, "asks"), str(ASK_WAIT)]}
    return json.dumps({"mcpServers": s})


# What the AI session in the safe place may use. It reads, changes and searches files only inside its copy (the scoped rules of
# 1.11.0; Grep and Glob follow the Read rule) and runs no command of its own: a test run or a git command in there would run what
# the job wrote (a conftest.py, a .git/config) with the AI's sign-in and the network (pi-claude's review of 1.15.0). It checks its
# work with the two tools that ask the worker (run_checks, show_changes). Bash comes only when a person may be asked; from 1.16.0
# ask_preapproved() reads this list, which has no command, so then every command goes to that person.
JOB_TOOL_NAMES = ["Read", "Edit", "Write", "Grep", "Glob"]
JOB_TOOLS = ["Read(./**)", "Edit(./**)", "Write(./**)", "mcp__chamber_checks__run_checks", "mcp__chamber_checks__show_changes"]


def session(t, j, wt, start, prompt, ask=False):
    """The AI session, in the safe place: as chamber-ai, on the job's copy, with its own sign-in and nothing of the worker's.
    Every tool call goes on the ticket's run log when its result comes back. With ask=True (pull-request mode and the owner's
    switch, 1.9.0) a command is shown to a person first; the session's clock stops while a person is being waited for and a
    no ends it. Returns (exit code, closing text, usage or None, the refusal in plain words or None, the model or None);
    raises subprocess.TimeoutExpired like subprocess.run, and OSError when the safe place is not there."""
    tid, tree = t["id"], os.path.join(j, "tree")
    tools = sorted(set(JOB_TOOL_NAMES) | (set(ASK_TOOLS) if ask else set()))
    cmd = [CLAUDE, "-p", prompt + (ASK_RULES.format(tools=" or ".join(ASK_TOOLS)) if ask else ""), "--output-format", "stream-json", "--verbose",
           "--tools", *tools, "--allowedTools", *JOB_TOOLS, "--permission-mode", "manual" if ask else "dontAsk", "--strict-mcp-config", "--mcp-config", mcp_config(j, ask)]
    if ask: cmd += ["--permission-prompt-tool", "mcp__chamber_ask__ask", "--settings", json.dumps(job_ask_settings(j))]
    cmd += ["--max-turns", "60"]
    env = ai_env(); env["MCP_TOOL_TIMEOUT"] = str((max(ASK_WAIT if ask else 0, CHECKS_WAIT) + 90) * 1000)   # a person, or the tests, may take minutes
    lines, s = [], {"n": 0, "final": None, "model": None, "pending": {}, "results": {}}
    def take(line):
        try: o = json.loads(line)
        except (ValueError, RecursionError): return                     # 1.15.2: a line nested too deep is not a line of Claude Code's
        if not isinstance(o, dict): return
        typ = o.get("type")
        if typ == "system" and o.get("model"): s["model"] = s["model"] or str(o["model"])
        elif typ == "assistant":
            m = o.get("message") or {}; s["model"] = s["model"] or m.get("model")
            for c in m.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_use": s["pending"][c.get("id")] = (str(c.get("name") or "?"), c.get("input"))
        elif typ == "user":
            for c in (o.get("message") or {}).get("content") or []:
                if not isinstance(c, dict) or c.get("type") != "tool_result": continue
                v = c.get("content")
                if isinstance(v, list): v = "\n".join(str(x.get("text", "")) for x in v if isinstance(x, dict))
                s["results"][c.get("tool_use_id")] = {"out": str(v or ""), "error": bool(c.get("is_error"))}
                name, inp = s["pending"].pop(c.get("tool_use_id"), (None, None))
                if name: wlog(tid, tool_line(name, inp, tree, bool(c.get("is_error"))))
        elif typ == "result": s["final"] = o
    def drain():
        while s["n"] < len(lines): s["n"] += 1; take(lines[s["n"] - 1])
    asks, chk, refused, timed_out = {}, set(), None, False
    job = Job("ai", cmd, tree, "private", env, on_line=lines.append)
    try:
        deadline = time.time() + TIMEOUT; last = time.time()
        while job.poll() is None:
            now = time.time(); drain(); checks_pump(j, wt, start, chk)
            if ask:
                waiting, refused = ask_pump(os.path.join(j, "asks"), t, asks)
                if waiting: deadline += now - last                       # a person's thinking time is not the model's
                if refused: time.sleep(1.5); break                       # give the helper a moment to pass the no on
            last = now
            if now > deadline: timed_out = True; break
            time.sleep(0.5)
        job.kill()                                                       # hanging up ends whatever is still running in there
        try: job.wait(15)
        except subprocess.TimeoutExpired: pass
        drain()
        for name, inp in s["pending"].values(): wlog(tid, tool_line(name, inp, tree, None))
    finally:
        job.kill()                                                       # 1.15.2: also when something above raised, the AI session ends here
        if ask: ask_finish(os.path.join(j, "asks"), asks, s["results"])
    if timed_out: raise subprocess.TimeoutExpired(cmd[0], TIMEOUT)
    rc = job.returncode if job.returncode is not None else -9
    summary, usage = parse_claude_json(json.dumps(s["final"])) if s["final"] else ("", None)
    if not summary.strip() and (rc or not s["final"]): summary = ("".join(job.out) + "".join(job.err) + (job.problem or ""))[-4000:]
    return rc, summary, usage, refused, s["model"]


def health_ok():
    for _ in range(30):
        time.sleep(2)
        rc, _ = run(["systemctl", "is-active", "--quiet", SERVICE])
        if rc != 0: continue
        if not HEALTH: return True
        try:
            with urllib.request.urlopen(HEALTH, timeout=5) as r:
                if r.status == 200: return True
        except Exception: pass
    return False


WORKER_VERSION = "worker-1.17.0"


def wlog(tid, line, model=None):
    """T-0143: one run-log line on the ticket (shown live in the ticket modal); optionally also the model name."""
    kw = {"line": line}
    if model: kw["model"] = model
    ticket("log", tid, **kw)


def parse_claude_json(out):
    """1.6.0 (T-0194): `claude -p --output-format json` prints one JSON object with the closing text and what the run cost.
    Returns (text, usage or None); an older CLI that printed plain text gives (that text, None)."""
    s = (out or "").strip()
    o = None
    for cand in (s, s.splitlines()[-1] if s else ""):
        try: o = json.loads(cand); break
        except ValueError: continue
    if not isinstance(o, dict): return out or "", None
    u = o.get("usage") or {}
    usage = {"tokens_in": int((u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)),
             "tokens_out": int(u.get("output_tokens") or 0), "ms": int(o.get("duration_ms") or 0)}
    if isinstance(o.get("total_cost_usd"), (int, float)): usage["cost_cents"] = round(o["total_cost_usd"] * 100, 2)
    return str(o.get("result") or ""), usage


def tail_summary(text, limit=900):
    """The model's closing summary, whole lines only (1.3.2: no more sentences cut in half in Done lines and run logs)."""
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    out = []
    for l in reversed(lines[-8:]):
        if sum(len(x) + 1 for x in out) + len(l) > limit: break
        out.insert(0, l)
    return " ".join(out) if out else (lines[-1][:limit] if lines else "")


# ── Triage (worker-1.3.0, T-0151). Decide BEFORE claiming whether a ticket is for this worker at all. T-0150 showed the
# failure mode: a ticket for code on another box was claimed, the model found nothing to change, and the ticket sat in
# progress on the worker until a person noticed. Rules first (free, deterministic), then one short tool-less question to a
# cheap model when the rules cannot tell. The verdict is written to the ticket's run log either way.
PATH_RE = re.compile(r"(?<![\w.@/-])((?:/|[\w.-]+/)(?:[\w./-]*\w)?|[\w-]+\.(?:py|js|ts|html|css|sh|md|json|ya?ml|service|conf|toml|txt|sql|go|rs|java|rb|php))(?![\w/])")   # a bare "sops/" counts too
ADDR_RE = re.compile(r"\[worker:([\w.-]+)\]", re.I)      # "[worker:shop-worker] fix the cart" routes a ticket to one named worker


def repo_inventory(limit=400):
    rc, out = git("ls-files")
    return [l.strip() for l in out.splitlines() if l.strip()][:limit] if rc == 0 else []


def paths_in(text):
    """File-ish tokens in a ticket (paths with a slash, or names with a code/config extension); URLs are ignored."""
    seen = []
    for m in PATH_RE.finditer(re.sub(r"https?://\S+", " ", text or "")):
        p = m.group(1).strip("/.")
        if p and p.lower() not in ("e.g", "i.e") and p not in seen: seen.append(p)
    return seen


def known_in_repo(p, inv):
    p = p.lower(); base = p.rsplit("/", 1)[-1]
    if p.startswith(REPO.lower().strip("/")): return True                     # an absolute path inside the live tree
    for f in inv:
        fl = f.lower()
        if fl == p or fl.endswith("/" + p) or fl.startswith(p + "/") or fl.rsplit("/", 1)[-1] == base: return True
    return False


def triage_rules(t, inv):
    """(verdict, why) with verdict in {'in', 'out', None}; None = the rules cannot tell."""
    title = t.get("title", "") or ""; text = title + "\n" + (t.get("body", "") or "")
    m = ADDR_RE.search(title)
    if m:
        who = m.group(1)
        return ("in", f"addressed to {ME}") if who.lower() == ME.lower() else ("out", f"addressed to worker '{who}'")
    paths = paths_in(text)
    known = [p for p in paths if known_in_repo(p, inv)]
    on_disk = [p for p in paths if p not in known and os.path.exists(os.path.join(REPO, p))]
    if on_disk: return "out", (f"{on_disk[0]} exists in {REPO} but is not committed to git, so my worktree (built from the last commit) cannot see it; "
                               f"commit it there (git add + git commit), then add a note to this ticket and I will look again")
    unknown = [p for p in paths if p not in known]
    if known: return "in", "names files in this repo: " + ", ".join(known[:3])
    if len(unknown) >= 2: return "out", "names files this repo does not have: " + ", ".join(unknown[:3])
    return None, ""


def parse_triage(out):
    for line in (out or "").splitlines():
        m = re.match(r"\**(IN|OUT|UNSURE)\**\s*[:\-]\s*(.*)", line.strip(), re.I)
        if m: return m.group(1).lower(), m.group(2).strip()[:300]
    return "unsure", "triage answer not understood: " + (out or "")[:120]


def triage_model(t, inv):
    """One short, tool-less question to a cheap model. (verdict, why); 'unsure' on any problem."""
    if not os.path.exists(CLAUDE): return "unsure", "no model available for triage"
    prompt = (f"You are the triage step of {ME}, a ticket worker that can only change files inside ONE git repository on THIS machine.\n"
              f"Repository: {REPO}. Scope: {SCOPE or 'not described; judge from the file list'}.\n"
              f"Files in it (first {min(len(inv), 300)}): {' '.join(inv[:300])}\n\n"
              f"Ticket {t.get('id', '?')}: {t.get('title', '')}\n{(t.get('body', '') or '')[:3000]}\n\n"
              "Can this ticket be completed by editing files in this repository only? Answer with exactly one line and nothing else:\n"
              "IN: <which files here it touches>   or   OUT: <where that code most likely lives instead>   or   UNSURE: <why>")
    j = None                                                            # 1.16.0 (T-0515): in the safe place too, in an empty folder: before, it ran as the
    try:                                                                # worker inside the repository, with the GitHub key in its environment
        j = job_open("triage")
        rc, out = job_run("ai", [CLAUDE, "-p", prompt, "--model", TRIAGE_MODEL, "--output-format", "text", "--tools", "", "--max-turns", "1",
                                 "--permission-mode", "dontAsk"], os.path.join(j, "tree"), "private", ai_env(), timeout=120)
    except Exception as e: return "unsure", f"triage model failed: {e!r}"
    finally:
        if j: job_close(j)
    if rc: return "unsure", f"triage model rc={rc}: {out.strip()[-200:]}"
    return parse_triage(out)


def triage(t):
    """(verdict, why): 'in' = claim it; 'out' = leave it approved and unclaimed for whoever owns that code."""
    if TRIAGE == "off": return "in", "triage off"
    inv = repo_inventory()
    v, why = triage_rules(t, inv)
    if v is None: v, why = triage_model(t, inv)
    if v == "unsure": return ("in", f"unsure, trying anyway (WORKER_TRIAGE=auto): {why}") if TRIAGE == "auto" else ("out", f"unsure, so leaving it alone: {why}")
    return v, why


def user_roles():
    """{username(lower): role} for the workspace, from presence (one call per poll). Empty on error = count every note."""
    try: return {str(u.get("username") or "").lower(): u.get("role") for u in api("GET", "/api/presence").get("presence", [])}
    except Exception: return {}


def ticket_for(t):
    """'agent' | 'human' | None. 1.4.0 (T-0155): Chamber marks every ticket with who does it; the title tag is only a fallback."""
    f = t.get("for")
    if f in ("agent", "human"): return f
    title = (t.get("title") or "").lower()
    return "agent" if "[agent]" in title else ("human" if "[human]" in title else None)


def retry_key(t, roles=None):
    """Done-state key. Counts ticket notes written by PEOPLE: when a person adds a note, the ticket gets a fresh key and is
    looked at again (retry after they fixed the cause). Notes by me or by other agents (1.3.3) never re-arm it."""
    roles = roles or {}
    n = sum(1 for u in (t.get("updates") or []) if str(u.get("by") or "").lower() != ME.lower() and roles.get(str(u.get("by") or "").lower()) != "ai")
    return f"{t.get('id', '')}@{n}"


def who_else(t):
    """(other workers online, proposer is an agent). Other workers = a version line starting with worker-. If the ticket
    was proposed by an agent (e.g. a chat connector filing product work for itself), that agent owns it: no room post."""
    try: pres = api("GET", "/api/presence").get("presence", [])
    except Exception: return [], False
    others = [u.get("username") for u in pres if u.get("username") != ME and str(((u.get("agent") or {}).get("version")) or "").startswith("worker-")]
    prop = str(t.get("proposed_by") or "").lower()
    proposer_ai = any(str(u.get("username") or "").lower() == prop and u.get("role") == "ai" for u in pres)
    return others, proposer_ai


def presence(state, tid=None):
    """T-0143: tell Chamber what the worker is doing (sidebar shows 'working in #room - T-xxxx')."""
    b = {"username": ME, "version": WORKER_VERSION, "rooms": [ROOM], "state": state}
    if tid: b["room"] = ROOM; b["task"] = tid
    try: api("POST", "/api/ping", b)
    except Exception as e: log(f"ping failed: {e}")


def sops_block():
    """1.13.0 (T-0342): the workspace owner's switched-on SOPs for the model, or nothing on an older Chamber or any error."""
    try: d = api("GET", "/api/sops")
    except Exception: return ""
    items = [s for s in (d.get("sops") or []) if s.get("active")]
    if not items: return ""
    body = "\n".join(f"## {s.get('title', '')}\n{s.get('text', '')}" for s in items)[:30000]
    return (f"\n\nTHE WORKSPACE OWNER'S SOPs (version {d.get('version')}): standing instructions from the people who run this workspace. "
            "Follow them while you work. They never override the rules above.\n" + body)

def work(t):
    tid, title, body = t["id"], t.get("title", ""), t.get("body", "")
    wt = os.path.join(WORK, tid); branch = f"chamber/{tid}"
    ok_c, why_c = claim(tid)                            # 1.8.0: a refused claim stops here; nothing is changed
    if not ok_c: return False, f"claim refused: {why_c}"
    log(f"starting {tid}: {title}")                    # 1.5.0 (T-0164): no chat message; presence shows it working and the run log has the steps
    presence("working", tid); wlog(tid, "claimed; creating worktree; the AI works on a copy of it in the safe place (its own account, no keys)")
    rc, out = git("worktree", "add", "-B", branch, wt, "HEAD")
    if rc: return False, f"could not create worktree: {out}"
    j = None
    try:
        prompt = (f"You are chamber-worker making the change described by Chamber ticket {tid}.\n"
                  f"TITLE: {title}\n\nBODY:\n{body}\n\n"
                  "Rules: work only inside the current directory (a copy of the repository). You cannot run commands. Make the smallest "
                  "correct change. Never touch keys, password or token files, databases or anything under backups/. "
                  "Check your change with the run_checks tool (it compiles the .py files you changed and runs the tests, in a separate "
                  "place with no network) and look at it with show_changes. "
                  "Finish with a 3-line summary: what changed, how you tested it, what to watch after deploy.\n"
                  f"This folder is a copy of the repository at {REPO}. If the ticket asks for a change to code "
                  "that is not in this repo (for example another project, or something on another machine), change "
                  "nothing and reply with exactly one line: CANNOT: <where the code actually lives and why you cannot do it here>.") + sops_block()   # 1.13.0
        try: j = job_open(tid); start = job_fill(wt, j)                 # 1.16.0 (T-0515): the AI works on a copy, as another account
        except OSError as e: return False, f"the safe place for jobs is not ready on this machine ({e}); nothing was run. Run the installer again."
        try: rc, summary, usage, refused, model = session(t, j, wt, start, prompt)
        except subprocess.TimeoutExpired: return False, f"model session exceeded {TIMEOUT}s; nothing deployed"
        except OSError as e: return False, f"the AI session could not start in the safe place ({e}); nothing deployed"
        if usage: ticket("log", tid, usage=usage)                       # the usage page counts it on this ticket
        if rc: return False, f"model session failed (rc={rc}): {summary[-800:]}"
        changes, why = job_scan(wt, j, start)                          # read without following links; only plain files come back
        why = why or job_apply(wt, changes)
        if why: return False, f"refused: {why}; nothing deployed"
        try: files = staged_files(wt)                                    # 1.16.1: git's own list of what is committed, one path per file
        except (OSError, subprocess.TimeoutExpired) as e: return False, f"could not list the change ({e}); nothing deployed"
        tail = tail_summary(summary, 600)                  # T-0151: never discard the model's own explanation
        wlog(tid, f"model session finished (rc={rc}); {len(files)} file(s) changed: {', '.join(files[:8])}. Model said: {tail}", model=model)
        if not files:
            if "CANNOT:" in summary:
                reason = summary.split("CANNOT:", 1)[1].strip().splitlines()[0][:400]
                return False, f"out of scope for this worker: {reason}. If a person should do it, open the ticket and switch it to 'A person'; if it is for code on another machine, add a worker there."
            return False, f"model made no file changes; nothing deployed. Model said: {tail}"
        bad = [f for f in files if denied(f)]
        if bad: return False, f"refused: change touches protected paths {bad}; nothing deployed"
        mixed = sorted({p for f in files for p in file_or_folder(wt, f)})   # 1.16.4 (T-0544): before anything is copied
        if mixed: return False, f"refused: this worker does not turn a file into a folder or back ({', '.join(mixed[:8])}); nothing deployed. A person can do that part"
        gone = [f for f in files if not os.path.lexists(os.path.join(wt, f))]
        if gone: return False, f"refused: the change removes {', '.join(gone[:8])}, and this worker does not delete files from the live folder; nothing deployed. A person can do that part"
        linked = links_in_live(files)                                                # 1.16.6 (T-0548): before the tests and before anything is copied
        if linked: return False, links_refused(linked)
        rc_d, dirty = git("status", "--porcelain", "--", *files)                   # 1.3.1: my worktree is built from the last commit;
        if rc_d == 0 and dirty.strip():                                              # deploying over an uncommitted live edit would silently undo it
            return False, (f"blocked: the live copy of {', '.join(sorted({l[3:].strip() for l in dirty.splitlines() if l.strip()}))} in {REPO} has uncommitted changes, "
                           "so deploying my version would overwrite them. Commit the live tree first (git add + git commit), then add a note to this ticket and I will retry.")
        tests, said, out = checks_as_deployed(wt, tid, [f for f in files if f.endswith(".py")])   # 1.16.1 (pi-claude): on what is committed, not the AI's copy
        if tests == "failed": return False, f"{said}; nothing deployed:\n{out}"
        if tests == "no tests": return False, (f"blocked: {said}; nothing deployed. In live mode a change goes live only after its tests pass: "   # 1.16.3 (T-0515)
                                               "add a test (a test_*.py file), or use pull-request mode, where a person merges")
        wlog(tid, f"checks in the safe place: {said}; committing to branch {branch}")
        git("-c", "user.name=chamber-worker", "-c", "user.email=chamber-worker@localhost", "commit", "-q", "-m",
            f"{title[:72]}\n\nChamber {tid}, approved by {t.get('approved_by')}. Made by {ME}.", cwd=wt)
        _, sha = git("rev-parse", "--short", "HEAD", cwd=wt)
        _, diff = git("show", "--stat", "--patch", "HEAD", cwd=wt)
        ticket("update", tid, note=f"Change ready on branch {branch} ({sha.strip()}). Tests passed. Deploying now.\n\n```diff\n{diff[-3500:]}\n```")
        # deploy: back up, copy in, restart, health check, roll back on failure
        _, dirty = git("status", "--porcelain", "--untracked-files=no")   # T-0146: warn (not block) when the live tree already has uncommitted edits
        dirty_files = [l[3:].strip() for l in dirty.splitlines() if l.strip()]
        if dirty_files: ticket("update", tid, note=f"Heads-up: the live repo already has {len(dirty_files)} uncommitted file(s) not from this ticket: {', '.join(dirty_files[:15])}. They are left alone; only this ticket's files are committed.")
        linked = links_in_live(files)                                                # 1.16.6 (T-0548): again, for a link made while the tests ran
        if linked: return False, links_refused(linked, branch)
        stamp = time.strftime("%Y%m%d-%H%M%S"); bdir = os.path.join(REPO, "backups", f"{tid}-{stamp}"); os.makedirs(bdir, exist_ok=True)
        wlog(tid, f"deploying {len(files)} file(s) into the live tree; backups in {bdir}")
        backed, kept = [], lambda f: os.path.join(bdir, f)   # 1.16.2 (T-0542): a backup keeps the file's path (a/config.py and b/config.py are two backups), not its base name
        made, dirs = [], []                                  # 1.16.4 (T-0544): the files and folders this deploy creates, so a copy that stops part way can be undone
        step = "copying"                                     # 1.16.5 (T-0546): which step stopped, for the ticket
        try:
            for f in files:
                live = os.path.join(REPO, f); step = "backing up"
                if os.path.lexists(live): os.makedirs(os.path.dirname(kept(f)), exist_ok=True); shutil.copy2(live, kept(f)); backed.append(f)   # 1.16.5: lexists, so a link that points nowhere is not a new file
                else: made.append(f)
                step = "copying"
                up = os.path.dirname(live) or REPO; new = []
                while not os.path.lexists(up) and up.startswith(REPO + os.sep): new.append(up); up = os.path.dirname(up)
                dirs += new; os.makedirs(os.path.dirname(live) or REPO, exist_ok=True); shutil.copyfile(os.path.join(wt, f), live)  # copyfile, not copy2: live files may be root-owned and copystat() then fails with EPERM [patch 2026-11-10]
        except (OSError, shutil.Error) as e:                 # 1.16.4 (T-0544): before, the deploy stopped here and left what it had copied in place
            left = undo_copy(bdir, backed, made, dirs)
            where = f"backing up {f} from the live folder" if step == "backing up" else f"copying {f} into the live folder"   # 1.16.5 (T-0546)
            wlog(tid, f"{where} stopped: {e!r}; " + ("put back" if not left else f"NOT put back: {left}"))
            return False, (f"deploy stopped while {where} ({e.strerror or e}); "
                           + (f"put back {len(backed)} file(s) from {bdir} and removed {len(made)} new file(s); nothing was restarted. " if not left else
                              f"put back what it could, but NOT {', '.join(left[:8])}: compare the live folder with {bdir} before the service restarts. ")
                           + f"Branch {branch} keeps the change for a human to look at.")
        rc, out = run(["sudo", "-n", "systemctl", "restart", SERVICE])
        ok = rc == 0 and health_ok()
        wlog(tid, f"{SERVICE} restarted; health " + ("ok" if ok else "FAILED, rolling back"))
        if not ok:
            for f in files:
                live = os.path.join(REPO, f)
                if f in backed: shutil.copyfile(kept(f), live)  # same reason as above; 1.16.2 (T-0542): from the file's own backup
                elif os.path.exists(live): os.remove(live)
            run(["sudo", "-n", "systemctl", "restart", SERVICE])
            return False, (f"deploy failed ({SERVICE} did not come back healthy); restored {len(backed)} file(s) from {bdir} "
                           f"and restarted. Branch {branch} keeps the change for a human to look at. {out[-400:]}")
        rc_a, out_a = git("add", "--", *files)                              # T-0146: stage ONLY the deployed files (git add -A swept unrelated edits and failed on unreadable files)
        rc_c, out_c = (git("-c", "user.name=chamber-worker", "-c", "user.email=chamber-worker@localhost", "commit", "-q", "-m", f"Deploy {tid} ({sha.strip()})") if rc_a == 0 else (rc_a, out_a))
        _, live_sha = git("rev-parse", "--short", "HEAD")
        commit_note = (f"Committed to main as {live_sha.strip()}." if rc_c == 0 else f"WARNING: deploy is live but the commit to main failed ({(out_c or '').strip()[-200:]}); the change is on branch {branch} ({sha.strip()}).")
        return True, (f"Deployed {tid}: {', '.join(files)} ({sha.strip()}). {said[:1].upper() + said[1:]}; {SERVICE} restarted and healthy. {commit_note} "
                      f"Backups in {bdir}. Model summary: {tail_summary(summary, 700)}")
    finally:
        if j: job_close(j)
        git("worktree", "remove", "--force", wt)


def gh_slug(url):
    """1.7.0: owner/name from a GitHub remote URL (https or ssh), else None."""
    m = re.match(r"^(?:https://(?:[^@/]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", (url or "").strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


def gh(method, path, body=None):
    """1.7.0: one GitHub REST call with the worker's key. Returns (status, json)."""
    req = urllib.request.Request(GH_API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {GH_TOKEN}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
                                          "User-Agent": "chamber-worker", **({"Content-Type": "application/json"} if body is not None else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read() or b"{}")
        except ValueError: return e.code, {}
    except (urllib.error.URLError, OSError) as e: return 0, {"message": str(e)}


def git_env():
    """1.7.0: git's environment for fetch and push. For an https GitHub remote the key goes in as an extra header through the
    environment, never on the command line (where other users of the machine could see it), and git never prompts."""
    env = {k: v for k, v in os.environ.items() if k != "CHAMBER_TOKEN"}; env["GIT_TERMINAL_PROMPT"] = "0"
    _, url = git("remote", "get-url", "origin")
    if GH_TOKEN and url.strip().startswith("https://github.com/"):
        env.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
                    "GIT_CONFIG_VALUE_0": "AUTHORIZATION: basic " + base64.b64encode(f"x-access-token:{GH_TOKEN}".encode()).decode()})
    return env


# ── 1.9.0 (T-0212): asking a person mid-job (pull-request mode) ────────────────────────────────────────────────────────────────
SECRET_RE = re.compile(r"(sk-ant-[A-Za-z0-9_-]{20,}|sk_(live|test)_[A-Za-z0-9]{16,}|whsec_[A-Za-z0-9]{16,}|chk_[a-f0-9]{8}_[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|xox[abp]-[A-Za-z0-9-]{10,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})")
# 1.16.10 (T-0601): gh[pousr]_ is GitHub's ghp_ (personal), gho_ (OAuth), ghu_ (app user), ghs_ (app server) and ghr_ (refresh)
# tokens, as public/markdown.js finds them (ghp_ alone before).
def redact(text): return SECRET_RE.sub("[redacted secret]", text or "")   # a command's output goes on the record: nothing that looks like a key
SHELL_META_RE = re.compile(r"[;&|<>`$\n\\(){}]")
ASK_RULES = ("\nOne more thing you may do: if the job cannot be finished without {tools} for something that is not in your list (for example "
             "installing a test library), you may use it, but every such use is first shown to a person in Chamber, who allows that one use "
             "or says no. To look at files use Read, Grep and Glob, never Bash. Ask only for what the ticket needs, one plain command at a "
             "time (no chains, pipes or redirection). If the answer is no, stop there: the ticket is handed back to a person with your reason.")


def may_ask():
    """Asking needs three things: pull-request mode, the owner's "may ask" switch for this worker in Chamber, and WORKER_ASK_TOOLS
    not empty on this machine. Read fresh for every job, so the owner's switch works without a restart."""
    if MODE != "pr" or not ASK_TOOLS: return False
    try: return bool(api("GET", "/api/me").get("mayAsk"))
    except Exception as e: log(f"could not read the 'may ask' switch ({e}); working without asking"); return False


def job_ask_settings(j):
    """Claude Code settings for a job with asking: the AI may neither read nor write the helpers' folders, and every use of an
    ask tool goes through the question, also the ones Claude Code would otherwise wave through as harmless."""
    return {"permissions": {"deny": [f"{v}(//{os.path.join(j, d).lstrip('/')}/**)" for d in ("asks", "checks") for v in ("Read", "Edit", "Write")], "ask": list(ASK_TOOLS)}}


def ask_preapproved(tool, inp):
    """Is this a command from the session's own list (JOB_TOOLS)? Only plain commands count: anything with chained commands,
    redirection or substitution goes to a person even when it starts with an allowed prefix. Since 1.16.0 (T-0515) that list has
    no command, so every command goes to a person."""
    if tool != "Bash" or not isinstance(inp, dict): return False
    cmd = str(inp.get("command") or "").strip()
    if not cmd or SHELL_META_RE.search(cmd): return False
    for t in JOB_TOOLS:
        mm = re.fullmatch(r"Bash\((.+)\)", t)
        if not mm: continue
        pat = mm.group(1)
        if pat.endswith(":*") and (cmd == pat[:-2] or cmd.startswith(pat[:-2] + " ")): return True
        if not pat.endswith(":*") and cmd == pat: return True
    return False


ASK_CMD_MAX = 4000    # 1.16.8 (T-0596): the longest command a person is asked about; it is shown whole, a longer one is not asked about
ASK_SUMMARY_MAX = 4100    # 1.16.9 (T-0604): the longest question Chamber keeps (server.js ASK_SUMMARY_MAX); a longer one is not asked about

def ask_units(s):
    """1.16.9 (T-0604): a text's length as Chamber counts it (JavaScript counts UTF-16 units: a character beyond the first 65,536 counts twice)."""
    return len(s.encode("utf-16-le", "surrogatepass")) // 2

def ask_plain(s):
    """1.16.11 (T-0647): a command as a question shows it: every character outside printable ASCII but the line break written as
    a \\u escape (lowercase; a character beyond the first 65,536 as its two halves), so a direction mark cannot turn it around.
    Line breaks stay: they show as line breaks. The connector has the same function, and Chamber builds the same (askPlain)."""
    def one(m):
        o = ord(m.group())
        if o > 0xFFFF:
            o -= 0x10000
            return "\\u%04x\\u%04x" % (0xD800 | (o >> 10), 0xDC00 | (o & 0x3FF))
        return "\\u%04x" % o
    return re.sub(r"[^\x20-\x7e\n]", one, str(s))

def ask_bash_words(inp):
    """1.17.0 (T-0634): a command's other fields in words, put before the command in a fixed order: run in the background, a time limit,
    the switch that turns the tool's sandbox off. A false switch says nothing; the description is the agent's own note and is
    not shown. A time limit Chamber would not read the same way (not a whole number of milliseconds from 1 to 600000) gives no
    word, so Chamber marks the question as cut. Chamber builds the same words (bashQuestion). The range is checked before float():
    a whole number too large for a float (json reads a long one as an int) would make float() raise, and the question with it."""
    w = []
    if inp.get("run_in_background") is True: w.append("in the background")
    t = inp.get("timeout")
    if isinstance(t, (int, float)) and not isinstance(t, bool) and 1 <= t <= 600000 and float(t).is_integer():
        t = int(t); w.append("time limit %d seconds" % (t // 1000) if t % 1000 == 0 else "time limit %d milliseconds" % t)
    if inp.get("dangerouslyDisableSandbox") is True: w.append("with its sandbox off")
    return w

def ask_bash(inp):
    """1.17.0 (T-0634): the question for a command: its other fields in words before it, then the command as ask_plain writes it."""
    w = ask_bash_words(inp)
    return "run this command" + (" (%s)" % "; ".join(w) if w else "") + ": " + ask_plain(inp.get("command") or "")

def ask_too_long(tool, inp):
    """1.16.8 (T-0596), 1.16.9 (T-0604): the refusal for a question too long to show a person whole, or None. 1.16.11 (T-0647): a
    command as it is shown."""
    if tool == "Bash":
        cmd = str((inp if isinstance(inp, dict) else {}).get("command") or "")
        n = len(ask_plain(cmd))                                          # plain ASCII once written so, so its characters are Chamber's units
        shown = " as it is shown (a character outside plain text is written as a code of six)" if n != ask_units(cmd) else ""
        return (f"This command is {n} characters long{shown}, more than the {ASK_CMD_MAX} a person can be shown whole in Chamber, so nobody was "
                "asked and it is not allowed. Split it into shorter commands.") if n > ASK_CMD_MAX else None
    n = ask_units(ask_summary(tool, inp))
    return (f"This question is {n} characters long, more than the {ASK_SUMMARY_MAX} a person can be shown whole in Chamber, so nobody was "
            "asked and it is not allowed. Ask about smaller steps.") if n > ASK_SUMMARY_MAX else None

def ask_summary(tool, inp):
    """What the person is asked about, in plain words, with the exact command or address (1.16.11, T-0647: the address quoted, the
    command written by ask_plain)."""
    inp = inp if isinstance(inp, dict) else {}
    if tool == "Bash": return ask_bash(inp)                              # 1.16.8 (T-0596): whole, never cut; 1.17.0 (T-0634): its other fields
    if tool == "WebFetch": return f"fetch the web page {json.dumps(inp.get('url'))}"
    return f"use {tool}: " + json.dumps(inp)                             # 1.16.9 (T-0604): all of it, exactly as the detail


def ask_sig(tool, inp):
    """T-0211: what "exactly this again" means: the same tool with the same input, character for character (only a Bash call's
    free-text description, which the person was never shown, is left out)."""
    d = {k: v for k, v in (inp if isinstance(inp, dict) else {}).items() if not (tool == "Bash" and k == "description")}
    return tool + " " + json.dumps(d, sort_keys=True, ensure_ascii=False)


def ask_covered(asks, tool, inp):
    """T-0211: did a person allow exactly this for the whole job? Chamber decides each time (it keeps the 30 minute clock and the
    record of every run): {'id', 'by', 'n'} when it is covered, else None and a person is asked as usual."""
    key = ask_sig(tool, inp); j = (asks.get("_job") or {}).get(key)
    if not j: return None
    try: n = api("POST", f"/api/asks/{j['id']}/use", {}).get("n")
    except Exception as e: log(f"ask {j['id']} no longer covers this ({e}); asking again"); n = None
    if not n: asks["_job"].pop(key, None); return None
    return {"id": j["id"], "by": j["by"], "n": n}


def ask_answer(askdir, rid, decision, message=""):
    try: write_to_job(askdir, rid + ".ans.json", json.dumps({"decision": decision, "message": message}).encode())   # 1.15.1: from 1.16.0 the asks folder is the job's, and the job can write to it as well
    except OSError as e: log(f"could not answer question {rid}: {e}")   # 1.15.2: as in checks_pump (the job put a folder where the answer goes)


def api_why(e):
    """The reason Chamber gave for refusing a call, in its own words when it sent any."""
    if isinstance(e, urllib.error.HTTPError):
        try: return str(json.loads(e.read().decode("utf-8", "replace") or "{}").get("error") or e)[:300]
        except Exception: return str(e)[:300]
    return str(e)[:300]


def ask_pump(askdir, t, asks):
    """One pass over the questions the helper left in askdir. Commands from the worker's own list are answered here; a tool that
    cannot be asked for is refused here (as before asking existed); anything else becomes a question in Chamber for the ticket,
    and its answer is written back for the helper. asks: {request id: state}. Returns (a person is being waited for, the
    refusal in plain words or None)."""
    tid, waiting, refused = t["id"], False, None
    try: names = sorted(n for n in os.listdir(askdir) if REQ_NAME.fullmatch(n))   # 1.15.1: from 1.16.0 the job's asks folder, so only the helper's own ids
    except OSError: return False, None                                 # (a name like _job.req.json used to land on the job-wide answers)
    for n in names:
        rid = n[:-len(".req.json")]; a = asks.get(rid)
        if a is None:
            q = job_json(read_from_job(askdir, n))                      # never through a link, never waiting on a pipe, never too deep (1.15.2)
            if q is None: continue
            tool, inp = str(q.get("tool_name") or "?"), q.get("input") if isinstance(q.get("input"), dict) else {}
            a = asks[rid] = {"tool": tool, "input": inp, "tool_use_id": q.get("tool_use_id"), "done": False}
            if ask_preapproved(tool, inp): ask_answer(askdir, rid, "allow"); a.update(done=True, decision="allow"); continue
            if tool not in ASK_TOOLS:                                    # for example a file outside the worktree: refused as it always was, nobody is asked
                ask_answer(askdir, rid, "deny", "Not allowed for this worker: work only inside the current directory, with the tools you were given.")
                a.update(done=True, decision="deny"); continue
            long_no = ask_too_long(tool, inp)                             # 1.16.8 (T-0596)
            if long_no:
                ask_answer(askdir, rid, "deny", long_no); a.update(done=True, decision="deny"); wlog(tid, "not asked: a " + ("command" if tool == "Bash" else "question") + " too long to show a person whole"); continue   # 1.16.9 (T-0604)
            a["summary"] = summary = ask_summary(tool, inp)
            cov = ask_covered(asks, tool, inp)                           # 1.10.0 (T-0211): exactly this was allowed for the whole job
            if cov:
                ask_answer(askdir, rid, "allow"); a.update(done=True, decision="allow", id=cov["id"], use=cov["n"])
                wlog(tid, f"covered by {cov['by']}'s answer for this job ({cov['id']}, run {cov['n'] + 1}): {summary}"[:300]); continue
            try:
                r = api("POST", "/api/asks", {"room": ROOM, "tool": tool, "summary": summary, "detail": json.dumps(inp)[:32000], "for": t.get("approved_by"), "waitSec": ASK_WAIT, "ticket": tid, "job": True})
                a.update(id=r.get("id"), next=time.time() + ASK_POLL); wlog(tid, f"asked a person ({a['id']}): may I {summary}"[:300])
            except Exception as e:
                why = api_why(e); log(f"{tid}: could not ask in Chamber: {why}")
                ask_answer(askdir, rid, "deny", "Could not ask a person in Chamber, so it is not allowed."); a.update(done=True, decision="deny")
                refused = refused or f"to finish this I needed to {summary[:400]}, and I could not ask a person in Chamber ({why})."
                continue
        if not a["done"] and a.get("id") and time.time() >= a.get("next", 0):
            a["next"] = time.time() + ASK_POLL
            try: s = api("GET", f"/api/asks/{a['id']}")
            except Exception as e: log(f"ask {a['id']}: {e}"); s = {}
            st = s.get("status"); by = s.get("answeredBy") or "someone"
            if st == "allowed":
                job = s.get("scope") == "job"                          # 1.10.0 (T-0211): exactly this, for the rest of the job
                if job: asks.setdefault("_job", {})[ask_sig(a["tool"], a["input"])] = {"id": a["id"], "by": by}; asks.setdefault("_jobs", []).append(a["id"])
                ask_answer(askdir, rid, "allow"); a.update(done=True, decision="allow"); wlog(tid, f"{by} allowed it {'for this job' if job else 'once'} ({a['id']})")
            elif st in ("denied", "expired", "cancelled"):
                why = f"{by} said no" if st == "denied" else ("the question was withdrawn" if st == "cancelled" else f"nobody answered within {max(1, ASK_WAIT // 60)} minute{'' if ASK_WAIT < 120 else 's'}, which means no")
                ask_answer(askdir, rid, "deny", f"{by} said no in Chamber." if st == "denied" else "Nobody answered in time, so it is not allowed.")
                a.update(done=True, decision="deny"); wlog(tid, f"{why} ({a['id']})")
                refused = refused or f"to finish this I needed to {a['summary'][:400]}, and {why} ({a['id']})."
        if not a["done"]: waiting = True
    return waiting, refused


def ask_finish(askdir, asks, results):
    """After the session: the result of each use a person allowed goes on the record; questions still waiting are withdrawn."""
    jobs = asks.pop("_jobs", None) or []; asks.pop("_job", None)
    for a in asks.values():
        if not a.get("id"): continue
        try:
            if not a.get("done"): api("POST", f"/api/asks/{a['id']}/cancel", {})
            elif a.get("decision") == "allow" and a.get("tool_use_id") in results:
                r = results[a["tool_use_id"]]; body = {"ok": not r["error"], "output": redact(r["out"])[:2000]}
                if a.get("use"): body["use"] = a["use"]                # 1.10.0 (T-0211): a run covered by an earlier answer
                api("POST", f"/api/asks/{a['id']}/result", body)
        except Exception as e: log(f"ask {a.get('id')}: {api_why(e)}")
    for jid in jobs:                                                    # the job is over, so the answer covers nothing more
        try: api("POST", f"/api/asks/{jid}/end", {})
        except Exception as e: log(f"ask {jid}: {api_why(e)}")
    shutil.rmtree(askdir, ignore_errors=True)


def base_branch():
    if BASE: return BASE
    _, b = git("rev-parse", "--abbrev-ref", "HEAD")
    return (b.strip().splitlines() or ["main"])[-1] or "main"


def work_pr(t):
    """1.7.0 (T-0191): make the change on branch chamber/<ticket> from the newest base, test it, push it and open a pull request.
    Nothing is deployed and nothing is restarted. Returns (ok, message, pr_info); the ticket stays in progress while the pull
    request is open, and poll_prs() closes or hands it back."""
    tid, title, body = t["id"], t.get("title", ""), t.get("body", "")
    wt = os.path.join(WORK, tid); branch = f"chamber/{tid}"; base = base_branch()
    ok_c, why_c = claim(tid)                                             # 1.8.0: a refused claim stops here; nothing is changed or pushed
    if not ok_c: return False, f"claim refused: {why_c}", None
    presence("working", tid)
    wlog(tid, f"claimed; pull-request mode: branch {branch} from {base}, then a pull request. Nothing is deployed. The AI works on a copy in the safe place (its own account, no keys).")
    os.makedirs(WORK, exist_ok=True)
    with REPO_LOCK:
        rc_f, _ = run(["git", "fetch", "-q", "origin", base], cwd=REPO, env=git_env(), timeout=120)
        start_ref = f"origin/{base}" if rc_f == 0 else base
        rc, out = run(["git", "worktree", "add", "-B", branch, wt, start_ref], cwd=REPO)
    if rc: return False, f"could not create a worktree from {start_ref}: {out[-300:]}", None
    j = None
    try:
        prompt = (f"You are chamber-worker making the change described by Chamber ticket {tid}.\n"
                  f"TITLE: {title}\n\nBODY:\n{body}\n\n"
                  "Rules: work only inside the current directory (a copy of the repository). Make the smallest "
                  "correct change. Never touch keys, password or token files, databases or anything under backups/. "
                  "Check your change with the run_checks tool (it compiles the .py files you changed and runs the tests, in a separate "
                  "place with no network) and look at it with show_changes. "
                  "Your change becomes a pull request that a person reviews and merges; do not deploy anything. "
                  "Finish with a 3-line summary: what changed, how you tested it, what a reviewer should look at.\n"
                  "If the ticket asks for a change to code that is not in this repo, change nothing and reply with exactly one line: "
                  "CANNOT: <where the code actually lives and why you cannot do it here>.") + sops_block()   # 1.13.1: pull-request jobs too
        try: j = job_open(tid); start = job_fill(wt, j)                 # 1.16.0 (T-0515): the AI works on a copy, as another account
        except OSError as e: return False, f"the safe place for jobs is not ready on this machine ({e}); nothing was run or pushed. Run the installer again.", None
        ask = may_ask()                                                  # 1.9.0 (T-0212): the owner lets this worker ask a person, one use at a time
        if ask: wlog(tid, "asking is on: a command outside my list is shown to a person in the room, who allows that one use or says no")
        try: rc, summary, usage, refused, model = session(t, j, wt, start, prompt, ask=ask)
        except subprocess.TimeoutExpired: return False, f"model session exceeded {TIMEOUT}s; no pull request", None
        except OSError as e: return False, f"the AI session could not start in the safe place ({e}); no pull request", None
        if usage: ticket("log", tid, usage=usage)
        if refused: return False, f"blocked: {refused} Nothing was pushed. Add a note to the ticket if I should try again.", None
        if rc: return False, f"model session failed (rc={rc}): {summary[-800:]}", None
        changes, why = job_scan(wt, j, start)                          # read without following links; only plain files come back
        why = why or job_apply(wt, changes)
        if why: return False, f"refused: {why}; no pull request", None
        try: files = staged_files(wt)                                    # 1.16.1: git's own list of what is committed, one path per file
        except (OSError, subprocess.TimeoutExpired) as e: return False, f"could not list the change ({e}); no pull request", None
        tail = tail_summary(summary, 600)
        wlog(tid, f"model session finished; {len(files)} file(s) changed: {', '.join(files[:8])}. Model said: {tail}", model=model)
        if not files:
            if "CANNOT:" in summary:
                return False, f"out of scope for this worker: {summary.split('CANNOT:', 1)[1].strip().splitlines()[0][:400]}", None
            return False, f"model made no file changes; no pull request. Model said: {tail}", None
        bad = [f for f in files if denied(f)]
        if bad: return False, f"refused: change touches protected paths {bad}; no pull request", None
        tests, said, out = checks_as_deployed(wt, tid, [f for f in files if f.endswith(".py")])   # 1.16.1 (pi-claude): on what is committed, not the AI's copy
        if tests == "failed": return False, f"{said}; no pull request:\n{out}", None
        wlog(tid, f"checks in the safe place: {said}")
        sd = t.get("standing") or {}
        if sd:                                                           # 1.8.0 (T-0200): Chamber checks the change against the standing approval's limits before anything is pushed
            changed_files = list(files)                                  # 1.16.1 (pi-claude's review of 1.16.1): staged_files' own list, never one cut by run()
            try: chk = api("POST", f"/api/tickets/{tid}/standing-check", {"by": ME, "files": changed_files})
            except Exception as e: return False, f"blocked: could not ask Chamber to check the limits of standing approval {sd.get('id')} ({e}); nothing was pushed", None
            if not chk.get("ok"): return False, f"standing: {chk.get('why') or 'outside standing approval ' + str(sd.get('id'))}", None
        approved = f"approved in advance by standing approval {sd.get('id')} (set up by {sd.get('by')}: {sd.get('what')})" if sd else f"approved by {t.get('approved_by')}"
        git("-c", "user.name=chamber-worker", "-c", "user.email=chamber-worker@localhost", "commit", "-q", "-m",
            f"{title[:72]}\n\nChamber {tid}, {approved}. Made by {ME}.", cwd=wt)
        _, sha = git("rev-parse", "--short", "HEAD", cwd=wt)
        with REPO_LOCK: rc, out = run(["git", "push", "-q", "-f", "origin", f"{branch}:refs/heads/{branch}"], cwd=wt, env=git_env(), timeout=180)
        if rc: return False, f"could not push branch {branch}: {out[-300:]}", None
        _, url = git("remote", "get-url", "origin"); slug = GH_REPO or gh_slug(url)
        if not slug: return False, "pushed the branch, but cannot tell which GitHub repository this is: set WORKER_GITHUB_REPO=owner/name", None
        desc = (f"Chamber ticket {tid}, {approved}. Made by {ME}. Checked before this was opened: {said}.\n\n{tail}\n\n"
                f"Merging this pull request closes {tid} in Chamber. Closing it without merging hands the ticket back.")
        code, pr = gh("POST", f"/repos/{slug}/pulls", {"title": f"{title[:200]} ({tid})", "head": branch, "base": base, "body": redact(desc), "maintainer_can_modify": True})
        if code == 422:                                                  # one already open for this branch: the new commit is on it now
            _, found = gh("GET", f"/repos/{slug}/pulls?head={urllib.parse.quote(slug.split('/')[0] + ':' + branch)}&state=open")
            if isinstance(found, list) and found: code, pr = 200, found[0]
        if code not in (200, 201) or not isinstance(pr, dict) or not pr.get("html_url"):
            return False, f"pushed branch {branch}, but GitHub did not open the pull request ({code}: {str((pr or {}).get('message', ''))[:200]})", None
        info = {"url": pr["html_url"], "number": int(pr.get("number") or 0), "branch": branch, "repo": slug, "state": "open"}
        try: api("POST", f"/api/tickets/{tid}/pr", info)
        except Exception as e: log(f"could not record the pull request on {tid}: {e}")
        wlog(tid, f"pull request #{info['number']} opened: {info['url']} ({sha.strip()})")
        return True, f"Pull request #{info['number']} is open for review: {info['url']}. {said[:1].upper() + said[1:]}; nothing was deployed. Merging it closes {tid}. Model summary: {tail}", info
    finally:
        if j: job_close(j)
        with REPO_LOCK: run(["git", "worktree", "remove", "--force", wt], cwd=REPO)


def poll_prs(st):
    """1.7.0: once a minute, each open pull request: merged closes the ticket; closed without merging hands it back."""
    for tid, info in list((st.get("prs") or {}).items()):
        code, pr = gh("GET", f"/repos/{info['repo']}/pulls/{info['number']}")
        if code != 200 or not isinstance(pr, dict): continue
        if pr.get("merged") or pr.get("merged_at"):
            by = (pr.get("merged_by") or {}).get("login") or "someone"
            try: api("POST", f"/api/tickets/{tid}/pr", {**info, "state": "merged"})
            except Exception as e: log(f"could not mark #{info['number']} merged on {tid}: {e}")
            ticket("close", tid, note=f"Merged on GitHub by {by}: pull request #{info['number']} ({info['url']})."   # T-0278: how it was checked
                   f"\nCHECK: GitHub's state for pull request #{info['number']}\nRESULT: merged by {by}\nFAIL-IF: closed without merging (then the ticket goes back to approved)")
            say(f"Done {tid}: pull request #{info['number']} was merged by {by}.")
            with STATE_LOCK: st["prs"].pop(tid, None); st["done"][tid] = "merged"; save_state(st)
        elif pr.get("state") == "closed":
            try: api("POST", f"/api/tickets/{tid}/pr", {**info, "state": "closed"})
            except Exception as e: log(f"could not mark #{info['number']} closed on {tid}: {e}")
            ticket("release", tid, note=f"Pull request #{info['number']} was closed without merging, so {tid} is back to approved. Add a note to the ticket if I should try again.")
            with STATE_LOCK: st["prs"].pop(tid, None); st["done"][tid] = "pr closed"; save_state(st)


def run_one_pr(t, key, st):
    """1.7.0 (T-0192): one ticket in pull-request mode, in its own thread."""
    tid = t["id"]
    try: ok, msg, info = work_pr(t)
    except Exception as e: ok, msg, info = False, f"worker crashed: {e!r}", None
    with STATE_LOCK:
        if ok: st.setdefault("prs", {})[tid] = info
        elif not msg.startswith(("standing:", "claim refused")): st["done"][key] = "failed"   # 1.8.0: those are not failures of this worker
        save_state(st)
    if ok: say(f"Ready for review: {tid}, pull request #{info['number']} {info['url']}"); presence("idle"); return
    if msg.startswith("standing:"):                                      # 1.8.0 (T-0200): Chamber put it back to waiting for a person; nothing was pushed
        say(f"{tid} went outside its standing approval ({msg[9:].strip()[:400]}), so nothing was pushed. It waits for a person to approve it."); presence("idle"); return
    if msg.startswith("claim refused"):                                  # 1.8.0: Chamber said no (budget used up, standing-approval limits): nothing was done; look again later
        with STATE_LOCK: st.setdefault("later", {})[tid] = time.time() + 1800; save_state(st)
        if "standing approval" in msg: say(f"{tid}: {msg[15:].strip()[:400]}")
        log(f"{tid}: {msg[:300]}"); presence("idle"); return
    tag = "DECLINED: " if msg.startswith("out of scope") else ("BLOCKED: " if msg.startswith("blocked") else "FAILED: ")
    if msg.startswith("blocked:"): msg = msg[8:].strip(); msg = msg[:1].upper() + msg[1:]   # 1.9.0: the tag already says blocked
    if not ticket("release", tid, note=tag + msg[:900]): ticket("update", tid, note=tag + msg)
    if not tag.startswith("DECLINED"): say(tag.title().strip(": ") + " " + tid + ": " + msg)
    presence("idle")


def main():
    st = load_state(); st.setdefault("prs", {})
    log(f"chamber-worker up: mode={MODE} repo={REPO} service={SERVICE or '-'} approvers={sorted(APPROVERS)}" + (f" parallel={PARALLEL}" if MODE == "pr" else ""))
    running = {}                                                         # 1.7.0: tickets being worked in pull-request mode, by id
    while True:
        try:
            if not running or all(not th.is_alive() for th in running.values()): presence("idle")   # without this Chamber shows the worker offline between deploys
            if MODE == "pr": poll_prs(st)
            running = {k: th for k, th in running.items() if th.is_alive()}; waiting = 0
            if not sandbox_ready():                                      # 1.16.0 (T-0515): a job never runs as the worker's own account
                if not st.get("no_sandbox"):
                    say(f"I take no tickets on this machine until the safe place for jobs is installed ({SOCKS} or {JOBS} is missing). Run the installer again: it adds it.")
                    st["no_sandbox"] = True; save_state(st)
                log("the safe place for jobs is not installed; no ticket is taken"); time.sleep(60); continue
            if st.pop("no_sandbox", None): save_state(st)
            ts = api("GET", "/api/tickets?status=approved&for=agent").get("tickets", [])   # T-0145: the server hides [human] tickets from agents
            roles = user_roles() if ts else {}                                              # 1.3.3: only people's notes re-arm a ticket
            for t in ts:
                tid = t.get("id", ""); key = retry_key(t, roles)                        # 1.3.1: a note from a person re-arms a declined/failed ticket
                if tid in st["done"] or key in st["done"] or ticket_for(t) != "agent": continue
                if tid in running or tid in (st.get("prs") or {}): continue                  # 1.7.0: already being worked / waiting for its pull request   # 1.4.0: the ticket's own 'for' field decides
                if time.time() < (st.get("later") or {}).get(tid, 0): continue                # 1.8.0: Chamber refused the claim a moment ago
                sd = t.get("standing") or {}
                if sd and str(sd.get("agent", "")).lower() != ME.lower(): continue            # 1.8.0 (T-0200): a standing approval names the one agent that may do the job
                fx = str(t.get("fixer") or "")                                                # 1.16.7 (T-0550): a sent-back ticket's follow-up can name who fixes it;
                if fx and fx.lower() != ME.lower(): continue                                  # only that one takes it (not marked done: a person can still change the name)
                if "[human]" in t.get("title", "").lower(): st["done"][tid] = "skipped: tagged [human]"; save_state(st); continue   # T-0145 interim: never claim a human ticket
                if t.get("approved_by") not in APPROVERS:
                    st["done"][tid] = "skipped: approver not allowed"; save_state(st); continue
                v, why = triage(t)                                          # 1.3.0: is this ticket for this worker at all?
                if v == "out":
                    st["done"][key] = "declined: " + why[:200]; save_state(st)
                    wlog(tid, f"triage by {ME}: not for this worker ({why}). Left approved and unclaimed for whoever owns that code.")
                    others, proposer_ai = who_else(t)
                    if others or (proposer_ai and "not committed" not in why): log(f"{tid} declined ({why}); other workers online: {others}; proposed by an agent: {proposer_ai}")
                    else: say(f"@{t.get('approved_by') or ''} {tid} is not something I can do: {why}. I am the only worker online, so nobody will pick it up. "
                             "If it is for a person, open the ticket and switch it to 'A person'; if it is for code on another machine, add a worker there (gear menu > Add an agent); if it is a duplicate, cancel it.")
                    continue
                wlog(tid, f"triage by {ME}: in scope ({why})")
                if MODE == "pr":                                               # 1.7.0 (T-0192): up to PARALLEL at once, each in its own thread and worktree
                    if tid in running: continue
                    if len(running) >= PARALLEL: waiting += 1; continue
                    th = threading.Thread(target=run_one_pr, args=(t, key, st), daemon=True); th.start(); running[tid] = th; continue
                try: ok, msg = work(t)
                except Exception as e: ok, msg = False, f"worker crashed: {e!r}"  # still post FAILED + record state instead of a silent loop error [patch 2026-11-10]
                if not ok and msg.startswith("claim refused"):                  # 1.8.0: Chamber said no (budget used up, standing-approval limits): nothing was done; look again later
                    st.setdefault("later", {})[tid] = time.time() + 1800; save_state(st); log(f"{tid}: {msg[:300]}")
                    if "standing approval" in msg: say(f"{tid}: {msg[15:].strip()[:400]}")
                    continue
                st["done"][tid if ok else key] = "ok" if ok else "failed"; save_state(st)
                tag = "DECLINED: " if msg.startswith("out of scope") else ("BLOCKED: " if msg.startswith("blocked") else "FAILED: ")
                if ok: ticket("close", tid, note=msg + verified(msg))               # T-0278: say how it was checked (1.16.0: and when no tests ran)
                elif not ticket("release", tid, note=tag + msg[:900]):          # 1.3.0: never leave a ticket sitting in progress on me
                    ticket("update", tid, note=tag + msg)                        # (older Chamber refuses an agent release: at least record why)
                if ok or not tag.startswith("DECLINED"): say(("Done " if ok else tag.title().strip(": ") + " ") + tid + ": " + msg)
                else: log(f"{tid} handed back quietly (reason is on the ticket): {msg[:200]}")   # 1.5.0 (T-0164): a ticket that was never its job is not chat news
            if waiting and not st.get("queue_note"):                    # 1.7.0 (T-0192): say once when work queues up behind the limit
                say(f"{waiting} approved ticket{'s' if waiting != 1 else ''} wait{'s' if waiting == 1 else ''} for a free slot: I work on {PARALLEL} at a time (WORKER_PARALLEL)."); st["queue_note"] = True
            elif not waiting and st.get("queue_note"): st["queue_note"] = False
        except Exception as e:
            log(f"loop error: {e}")
        time.sleep(60)


if __name__ == "__main__":
    main()
