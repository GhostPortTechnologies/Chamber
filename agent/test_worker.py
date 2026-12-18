#!/usr/bin/env python3
# SPDX-License-Identifier: FSL-1.1-ALv2  |  Copyright (C) 2026 GhostPort Technologies
"""Unit tests for chamber-worker's triage (T-0151). Stdlib only, Python 3.9+. Run: python3 agent/test_worker.py

Imports agent/chamber-worker.py as a module against a throwaway git repo, with no model available, so every
decision here comes from the rules and the parser; the model path is covered by the 'unsure' fallbacks.
"""
import importlib.util, os, subprocess, sys, tempfile
# T-0393: everything this run, and what it starts, puts in the temp folder goes into one folder of its own, removed at the end
# (only by this process: a forked child that exits must not remove its parent's folder)
import atexit as _atexit, shutil as _shutil
_RUN_TMP, _RUN_PID = tempfile.mkdtemp(prefix="chamber-testrun-"), os.getpid(); os.environ["TMPDIR"] = _RUN_TMP; tempfile.tempdir = _RUN_TMP
_atexit.register(lambda: os.getpid() == _RUN_PID and _shutil.rmtree(_RUN_TMP, True))

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp(prefix="chamber-worker-test-")
REPO = os.path.join(TMP, "repo"); os.makedirs(os.path.join(REPO, "docs")); os.makedirs(os.path.join(REPO, "scripts"))
for f in ("app.py", "watchdog.py", "docs/startup.md", "scripts/agent.sh", "mail.py"):
    open(os.path.join(REPO, f), "w").write("# test\n")
subprocess.run(["git", "init", "-q", REPO], check=True)
subprocess.run(["git", "-C", REPO, "add", "-A"], check=True)
subprocess.run(["git", "-C", REPO, "-c", "user.email=t@test", "-c", "user.name=t", "commit", "-qm", "init"], check=True)

os.environ.update({"CHAMBER_TOKEN": "test-token", "CHAMBER_URL": "https://chamber.invalid", "WORKER_REPO": REPO, "WORKER_SERVICE": "test-service", "WORKER_APPROVERS": "alice",
                   "WORKER_HOME": os.path.join(TMP, "home"), "WORKER_CLAUDE": os.path.join(TMP, "no-such-claude"),
                   "CHAMBER_AGENT_NAME": "chamber-worker", "WORKER_TRIAGE": "auto"})

# 1.14.0 (T-0515): a stand-in for the safe place. On a real machine systemd starts `chamber-worker.py --job` as another account for
# every connection to one of two sockets (sandbox_units()); here a thread does the same as this account, so the jobs' way in and out
# is tested, not the accounts (--sandbox-check shows those on a machine with the units installed).
import socket as _socket, threading as _threading
JOBS_T, SOCKS_T = tempfile.mkdtemp(prefix="chamber-jobs-"), tempfile.mkdtemp(prefix="chamber-doors-")
os.environ.update({"WORKER_JOBS": JOBS_T, "WORKER_SOCKETS": SOCKS_T, "WORKER_AI_ENV": "FAKE_ENV_OUT,FAKE_SLEEP,FAKE_ASKS,FAKE_ANSWERS,FAKE_TOOLS,FAKE_MEET"})
DOOR_RUNS = []
def _door(kind):
    s = _socket.socket(_socket.AF_UNIX, _socket.SOCK_STREAM); s.bind(os.path.join(SOCKS_T, kind + ".sock")); s.listen(16)
    def serve():
        while True:
            c, _ = s.accept(); DOOR_RUNS.append(kind)
            subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "chamber-worker.py"), "--job"], stdin=c, stdout=c, cwd=JOBS_T,
                             env={"PATH": os.environ["PATH"], "WORKER_JOBS": JOBS_T, "LANG": "C.UTF-8"}, start_new_session=True)
            c.close()
    _threading.Thread(target=serve, daemon=True).start()
for _k in ("ai", "test"): _door(_k)


def load():
    spec = importlib.util.spec_from_file_location("chamber_worker", os.path.join(HERE, "chamber-worker.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    m._job_gid_real, m._job_gid = m._job_gid, (lambda: -1)   # 1.14.1: the stand-in doors run as this account, also on a machine where the safe place is installed
    # (so no test here gives a job folder to the real group chamber-job; --sandbox-check does, on a machine with the units installed)
    return m


W = load()
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok: passed += 1; print("  ok   " + name)
    else: failed += 1; print("  FAIL " + name + (" " + str(detail) if detail else ""))


inv = W.repo_inventory()
check("inventory lists the repo's tracked files", set(inv) >= {"app.py", "docs/startup.md", "scripts/agent.sh"}, inv)

print("paths_in")
check("finds paths and code files, drops URLs and 'e.g.'", W.paths_in("Fix public/index.html and server.js, e.g. see https://x.test/a/b.py and /srv/myapp/mail.py")
      == ["public/index.html", "server.js", "srv/myapp/mail.py"], W.paths_in("Fix public/index.html and server.js, e.g. see https://x.test/a/b.py and /srv/myapp/mail.py"))
check("plain prose yields nothing", W.paths_in("Add a delete button to the Files tab, with a confirm on phones.") == [])
check("a version number is not a file", W.paths_in("bump to 3.15.2 and 1.0") == [])

print("triage_rules")
rules = lambda title, body="": W.triage_rules({"id": "T-0001", "title": title, "body": body}, inv)
check("names a file in this repo -> in", rules("[agent] rate-limit sign-in in app.py")[0] == "in", rules("[agent] rate-limit sign-in in app.py"))
check("absolute path under the live tree -> in", rules("[agent] rotate /srv/myapp/docs/startup.md")[0] == "in" or rules("[agent] rotate " + REPO + "/docs/startup.md")[0] == "in")
check("a directory this repo has -> in", rules("[agent] tidy docs/")[0] == "in")
check("two files this repo lacks -> out", rules("[agent] Files tab delete", "edit public/index.html and server.js")[0] == "out", rules("[agent] Files tab delete", "edit public/index.html and server.js"))
check("one unknown file alone is not enough -> undecided", rules("[agent] fix server.js")[0] is None)
check("prose only -> undecided", rules("[agent] Files tab delete + folders", "Add delete with confirm and per-workspace folders.")[0] is None)
check("[worker:other] in the title -> out", rules("[agent] [worker:shop-worker] fix the cart in app.py")[0] == "out")
check("[worker:me] in the title -> in even with foreign paths", rules("[agent] [worker:chamber-worker] do it", "public/index.html server.js")[0] == "in")

open(os.path.join(REPO, "docs", "untracked.md"), "w").write("# not committed\n")
r = rules("[agent] append a section to docs/untracked.md")
check("a file present on disk but not committed -> out, with the fix in the reason", r[0] == "out" and "not committed" in r[1] and "untracked.md" in r[1], r)
print("retry_key")
check("no notes -> @0", W.retry_key({"id": "T-0009"}) == "T-0009@0")
check("my own notes do not re-arm; a person's note does", W.retry_key({"id": "T-0009", "updates": [{"by": "chamber-worker", "note": "FAILED: x"}]}) == "T-0009@0" and W.retry_key({"id": "T-0009", "updates": [{"by": "chamber-worker", "note": "x"}, {"by": "alice", "note": "fixed, retry"}]}) == "T-0009@1")
roles = {"helper-bot": "ai", "alice": "human"}
check("another agent's note does not re-arm when roles are known; unknown names still count", W.retry_key({"id": "T-0009", "updates": [{"by": "helper-bot", "note": "applied"}, {"by": "alice", "note": "retry"}, {"by": "newbie", "note": "?"}]}, roles) == "T-0009@2")

print("parse_triage")
check("OUT line", W.parse_triage("OUT: the Chamber app repo on another box") == ("out", "the Chamber app repo on another box"))
check("bold IN line with a preamble", W.parse_triage("Sure.\n**IN**: app.py and mail.py")[0] == "in")
check("UNSURE line", W.parse_triage("UNSURE - the ticket names no files")[0] == "unsure")
check("garbage -> unsure", W.parse_triage("I think so, probably?")[0] == "unsure")
check("empty -> unsure", W.parse_triage("")[0] == "unsure")

print("triage end to end (no model available)")
t_prose = {"id": "T-0002", "title": "[agent] Files tab delete + folders", "body": "Add delete with confirm and folders to the Files tab."}
v, why = W.triage(t_prose)
check("auto: undecided + no model -> in (trying anyway), with the reason", v == "in" and "unsure" in why and "no model" in why, (v, why))
check("rules decide without a model: foreign files -> out", W.triage({"id": "T-0003", "title": "[agent] x", "body": "public/index.html and server.js"})[0] == "out")
os.environ["WORKER_TRIAGE"] = "strict"; WS = load()
check("strict: undecided + no model -> out", WS.triage(t_prose)[0] == "out")
del os.environ["WORKER_TRIAGE"]; WD = load()
check("1.5.0: with no setting the worker is strict: unsure means leave it alone", WD.TRIAGE == "strict" and WD.triage(t_prose)[0] == "out" and "leaving it alone" in WD.triage(t_prose)[1])
src = open(os.path.join(HERE, "chamber-worker.py"), encoding="utf-8").read()
check("1.5.0: no Starting message is posted to the room, and no advice to retag titles remains", 'say(f"Starting' not in src and "Retag the ticket [human]" not in src and "retag it [human]" not in src)
os.environ["WORKER_TRIAGE"] = "off"; WO = load()
check("off: everything is in", WO.triage({"id": "T-0004", "title": "[agent] x", "body": "public/index.html and server.js"}) == ("in", "triage off"))
os.environ["WORKER_TRIAGE"] = "auto"

print("tail_summary")
ts = W.tail_summary("lots of work\n\n- **What changed:** added a section\n- **Testing:** py_compile ok\n- **Watch:** nothing", 200)
check("keeps whole closing lines in order", ts.startswith("lots of work") and ts.endswith("- **Watch:** nothing"), ts)
check("drops the oldest lines first when over the limit", W.tail_summary("a" * 150 + "\nB line\nC line", 20) == "B line C line")
check("a single very long line is cut, never empty", len(W.tail_summary("x" * 1000, 50)) == 50 and W.tail_summary("", 50) == "")

print("ticket_for")
check("explicit field wins over the title", W.ticket_for({"for": "human", "title": "[agent] x"}) == "human" and W.ticket_for({"for": "agent", "title": "x"}) == "agent")
check("title tag is the fallback; nothing -> None", W.ticket_for({"title": "[agent] x"}) == "agent" and W.ticket_for({"title": "[human] x"}) == "human" and W.ticket_for({"title": "x"}) is None)

print("settings")
_env = {k: v for k, v in os.environ.items() if k != "WORKER_SERVICE"}
_r = subprocess.run([sys.executable, os.path.join(HERE, "chamber-worker.py")], env=_env, capture_output=True, text=True, timeout=30)
check("1.5.1: the worker refuses to start without WORKER_SERVICE: there are no built-in defaults", _r.returncode != 0 and "WORKER_SERVICE" in (_r.stderr + _r.stdout), (_r.returncode, (_r.stderr + _r.stdout)[-200:]))
os.environ["WORKER_DENY"] = "private/*, *.pfx"; WX = load(); del os.environ["WORKER_DENY"]
check("1.5.1: WORKER_DENY adds never-deploy patterns to the built-in ones", WX.denied("private/x.txt") and WX.denied("a.pfx") and WX.denied("auth.json") and WX.denied("data.db") and not WX.denied("app.py") and not W.denied("private/x.txt"))
check("1.5.1: nothing from our own servers is left in the worker (paths, file names, account names)", not any(s in src for s in ("/opt/ghost", "Ghost" + "Admin", "fleet" + ".db", "control-plane")))
print("cost reporting (1.6.0, T-0194)")
txt, use = W.parse_claude_json('{"type":"result","result":"Changed app.py.\\nTested.","total_cost_usd":0.0421,"duration_ms":5120,"usage":{"input_tokens":10,"cache_read_input_tokens":2000,"output_tokens":300}}')
check("the closing text and the cost come out of the JSON answer", txt.startswith("Changed app.py") and use == {"tokens_in": 2010, "tokens_out": 300, "ms": 5120, "cost_cents": 4.21}, (txt, use))
check("an older plain-text answer is kept as it is, with no cost", W.parse_claude_json("Changed it.\nCANNOT: not here") == ("Changed it.\nCANNOT: not here", None))
print("pull-request mode (1.7.0, T-0191 and T-0192)")
import http.server, json, re, threading, time
PRT = tempfile.mkdtemp(prefix="chamber-worker-pr-")
ORIGIN, CLONE, SEED = os.path.join(PRT, "origin.git"), os.path.join(PRT, "clone"), os.path.join(PRT, "seed")
subprocess.run(["git", "init", "-q", "--bare", "-b", "main", ORIGIN], check=True)
subprocess.run(["git", "init", "-q", "-b", "main", SEED], check=True); open(os.path.join(SEED, "app.py"), "w").write("x = 1\n")
subprocess.run(["git", "-C", SEED, "add", "-A"], check=True)
subprocess.run(["git", "-C", SEED, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"], check=True)
subprocess.run(["git", "-C", SEED, "push", "-q", ORIGIN, "main"], check=True)
subprocess.run(["git", "clone", "-q", ORIGIN, CLONE], check=True)
GH = {"posts": [], "state": {}}
class GHH(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, obj):
        b = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        GH["posts"].append((self.path, body, self.headers.get("Authorization"))); n = len(GH["posts"]); GH["state"][n] = {"state": "open", "merged": False}
        self._send(201, {"html_url": "https://github.com/o/r/pull/%d" % n, "number": n})
    def do_GET(self):
        m = re.match(r"^/repos/o/r/pulls/(\d+)$", self.path)
        if m and int(m.group(1)) in GH["state"]: self._send(200, dict(number=int(m.group(1)), **GH["state"][int(m.group(1))]))
        else: self._send(404, {})
ghs = http.server.ThreadingHTTPServer(("127.0.0.1", 0), GHH); threading.Thread(target=ghs.serve_forever, daemon=True).start()
fake = os.path.join(PRT, "fakeclaude")
open(fake, "w").write("#!/usr/bin/env python3\nimport json, os, time\ntime.sleep(float(os.environ.get('FAKE_SLEEP', '0')))\n"
                      # T-0543: with FAKE_MEET (a folder) each session marks its start, then waits until three have started (at most 45 s),
                      # and writes when it began, when it ended and how many had started by then
                      "m = os.environ.get('FAKE_MEET')\nif m:\n    t0 = time.time(); open(os.path.join(m, '%d.start' % os.getpid()), 'w').close()\n"
                      "    n = lambda: len([x for x in os.listdir(m) if x.endswith('.start')])\n"
                      "    while n() < 3 and time.time() - t0 < 45: time.sleep(0.05)\n"
                      "    open(os.path.join(m, '%d.span' % os.getpid()), 'w').write('%r %r %d' % (t0, time.time(), n()))\n"
                      "open(os.environ['FAKE_ENV_OUT'], 'w').write('\\n'.join(sorted(os.environ)))\n"
                      "import sys; open(os.environ['FAKE_ENV_OUT'] + '.args', 'w').write(' '.join(sys.argv[1:]))\n"
                      "open('app.py', 'w').write('x = 2\\n')\nprint(json.dumps({'type': 'result', 'result': 'Changed app.py.\\nTested.\\nLook at x.', 'total_cost_usd': 0.01}))\n")
os.chmod(fake, 0o755)
os.environ.update({"WORKER_MODE": "pr", "WORKER_GITHUB_TOKEN": "gh-test-key", "WORKER_GITHUB_API": "http://127.0.0.1:%d" % ghs.server_address[1], "WORKER_GITHUB_REPO": "o/r",
                   "WORKER_REPO": CLONE, "WORKER_CLAUDE": fake, "WORKER_HOME": os.path.join(PRT, "home"), "WORKER_PARALLEL": "9", "FAKE_ENV_OUT": os.path.join(PRT, "env.txt")})
os.environ.pop("WORKER_SERVICE", None)
WP = load(); calls = []
WP.api = lambda m, p, b=None: (calls.append((m, p, b)), {"version": 7, "sops": [{"title": "Pull request rule", "text": "Always explain the diff.", "active": True}]} if p == "/api/sops" else {})[1]
WP.ticket = lambda verb, tid, **kw: (calls.append(("ticket", verb, tid, kw)), True)[1]
WP.say = lambda text: calls.append(("say", text)); WP.presence = lambda *a, **k: None
check("pull-request mode starts without WORKER_SERVICE; parallel is capped at 5; live mode stays one at a time", WP.MODE == "pr" and WP.PARALLEL == 5 and W.PARALLEL == 1)
check("GitHub remotes are read as owner/name", WP.gh_slug("https://github.com/o/r.git") == "o/r" and WP.gh_slug("git@github.com:o/r.git") == "o/r" and WP.gh_slug("/srv/x.git") is None)
ok, msg, info = WP.work_pr({"id": "T-0042", "title": "Set x to 2", "body": "x should be 2", "approved_by": "alice"})
pushed = subprocess.run(["git", "-C", ORIGIN, "show", "chamber/T-0042:app.py"], capture_output=True, text=True).stdout
post = GH["posts"][0] if GH["posts"] else ("", {}, "")
check("an approved ticket becomes a pushed branch and a pull request into main, and the ticket records it", ok and pushed == "x = 2\n" and post[0] == "/repos/o/r/pulls" and post[1].get("head") == "chamber/T-0042" and post[1].get("base") == "main" and post[2] == "Bearer gh-test-key" and ("POST", "/api/tickets/T-0042/pr", info) in calls and info and info["state"] == "open", (ok, msg[:200], post[:2]))
check("nothing is deployed: the clone's own checkout is unchanged", open(os.path.join(CLONE, "app.py")).read() == "x = 1\n")
check("1.13.1: a pull-request job really hands the SOPs to the AI", "Always explain the diff." in open(os.environ["FAKE_ENV_OUT"] + ".args").read())
check("1.16.0: with no tests in the repository the result and the pull request say that none ran, never that tests passed",
      "no tests were found, so none ran" in msg and "tests passed" not in msg and "no tests were found, so none ran" in post[1].get("body", "") and "tests passed" not in post[1].get("body", ""), (msg[:200], post[1].get("body", "")[:300]))
check("the GitHub key never reaches the AI's environment", "WORKER_GITHUB_TOKEN" not in open(os.environ["FAKE_ENV_OUT"]).read().split("\n"))
st = {"done": {}, "prs": {"T-0042": info}}
WP.poll_prs(st); still = "T-0042" in st["prs"]
GH["state"][1] = {"state": "closed", "merged": True, "merged_at": "2026-11-13T00:00:00Z", "merged_by": {"login": "bob"}}
WP.poll_prs(st)
check("an open pull request is left alone; merging it closes the ticket with a note", still and "T-0042" not in st["prs"] and st["done"].get("T-0042") == "merged" and any(c[0] == "ticket" and c[1] == "close" and c[2] == "T-0042" and "bob" in c[3].get("note", "") for c in calls))
ok2, msg2, info2 = WP.work_pr({"id": "T-0043", "title": "Another", "body": "x", "approved_by": "alice"}); st["prs"]["T-0043"] = info2
GH["state"][info2["number"]] = {"state": "closed", "merged": False}; WP.poll_prs(st)
check("closing the pull request without merging hands the ticket back", ok2 and st["done"].get("T-0043") == "pr closed" and any(c[0] == "ticket" and c[1] == "release" and c[2] == "T-0043" for c in calls))
MEET = os.path.join(PRT, "meet"); os.makedirs(MEET); os.environ["FAKE_MEET"] = MEET   # T-0543: overlap, not speed. The old limit (took < 7.5 s)
                                                                       # failed on a busy phone with nothing wrong; now each AI session waits for the other two
ths = [threading.Thread(target=WP.run_one_pr, args=({"id": "T-005%d" % i, "title": "job %d" % i, "body": "x", "approved_by": "alice"}, "T-005%d@0" % i, st)) for i in range(3)]
for th in ths: th.start()
for th in ths: th.join()
os.environ.pop("FAKE_MEET")
spans = [tuple(float(x) for x in open(os.path.join(MEET, n)).read().split()) for n in sorted(os.listdir(MEET)) if n.endswith(".span")]
check("T-0543: three tickets run side by side (each AI session started before any of them ended, whatever the speed), each with its own branch and pull request",
      len(spans) == 3 and all(s[2] == 3 for s in spans) and max(s[0] for s in spans) < min(s[1] for s in spans)
      and all("T-005%d" % i in st["prs"] for i in range(3)) and len(set(st["prs"]["T-005%d" % i]["number"] for i in range(3))) == 3, (spans, list(st["prs"])))
print("standing approvals and refused claims (1.8.0, T-0200)")
os.environ["FAKE_SLEEP"] = "0"
import io, urllib.error
GH["posts"].clear(); del calls[:]
def api_refuse(m, p, b=None):
    calls.append((m, p, b))
    if p.endswith("/claim"): raise urllib.error.HTTPError("https://chamber.invalid" + p, 402, "Payment Required", {}, io.BytesIO(b'{"error":"The AI budget for November is used up"}'))
    return {}
WP.api = api_refuse; st2 = {"done": {}, "prs": {}}
WP.run_one_pr({"id": "T-0061", "title": "job", "body": "x", "approved_by": "alice"}, "T-0061@0", st2)
check("1.8.0: when Chamber refuses the claim (budget used up) nothing is worked or pushed, nothing is marked done, and it is looked at again later", not GH["posts"] and "T-0061@0" not in st2["done"] and st2.get("later", {}).get("T-0061", 0) > time.time() and not any(c[0] == "ticket" and c[1] == "release" for c in calls) and ("POST", "/api/tickets/T-0061/claim", {"by": "chamber-worker", "mode": "pr"}) in calls, (GH["posts"], st2))
sent = {}
def api_standing(verdict):
    def f(m, p, b=None):
        calls.append((m, p, b))
        if p.endswith("/standing-check"): sent["files"] = b.get("files"); return verdict
        return {}
    return f
SD = {"id": "S-1", "what": "fix failing tests", "agent": "chamber-worker", "by": "alice", "maxFiles": 5, "paths": ["tests/"]}
WP.api = api_standing({"ok": False, "why": "the change touches files outside tests/: app.py"}); del calls[:]
WP.run_one_pr({"id": "T-0062", "title": "Fix tests", "body": "x", "approved_by": "alice", "standing": SD}, "T-0062@0", st2)
nopush = subprocess.run(["git", "-C", ORIGIN, "rev-parse", "--verify", "-q", "refs/heads/chamber/T-0062"], capture_output=True).returncode != 0
check("1.8.0: a ticket started by a standing approval is checked by Chamber before anything is pushed; outside the limits nothing is pushed, the room is told, and it is not marked done", nopush and not GH["posts"] and sent.get("files") == ["app.py"] and not any("__pycache__" in f for f in sent.get("files")) and "T-0062@0" not in st2["done"] and any(c[0] == "say" and "went outside" in c[1] for c in calls), (nopush, sent, st2))
WP.api = api_standing({"ok": True}); GH["posts"].clear(); del calls[:]
ok3, msg3, info3 = WP.work_pr({"id": "T-0063", "title": "Fix tests", "body": "x", "approved_by": "alice", "standing": SD})
check("1.8.0: inside the limits the pull request opens and says which standing approval started it", ok3 and GH["posts"] and "standing approval S-1" in GH["posts"][0][1].get("body", ""), (ok3, msg3[:200]))
check("1.8.0: the worker tells Chamber its mode when it claims", any(c[0] == "POST" and c[1] == "/api/tickets/T-0063/claim" and (c[2] or {}).get("mode") == "pr" for c in calls))
check("1.8.0: the live-folder loop also stops on a refused claim and skips standing tickets meant for another agent", 'msg.startswith("claim refused")' in src and 'sd.get("agent", "")).lower() != ME.lower()' in src)
print("asking a person mid-job (1.9.0, T-0212)")
fake2 = os.path.join(PRT, "fakeclaude-ask")                              # stands in for Claude Code: asks through the real helper, then changes app.py
open(fake2, "w").write('''#!/usr/bin/env python3
import json, os, subprocess, sys
a = sys.argv; cfg = json.loads(a[a.index("--mcp-config") + 1])["mcpServers"]["chamber_ask"]
open(os.environ["FAKE_ENV_OUT"], "w").write("\\n".join(sorted(os.environ)) + "\\nARGS " + " ".join(a[3:]))
h = subprocess.Popen([cfg["command"], *cfg["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
def rpc(i, method, params):
    h.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}) + "\\n"); h.stdin.flush()
    return json.loads(h.stdout.readline())
rpc(1, "initialize", {"protocolVersion": "2025-11-25"})
ok = True
for n, q in enumerate(json.loads(os.environ["FAKE_ASKS"])):
    r = rpc(10 + n, "tools/call", {"name": "ask", "arguments": {"tool_name": q[0], "input": q[1], "tool_use_id": "tu%d" % n}})
    v = json.loads(r["result"]["content"][0]["text"])
    open(os.environ["FAKE_ANSWERS"], "a").write(v["behavior"] + "\\n")
    if v["behavior"] == "allow": print(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "tu%d" % n, "content": [{"type": "text", "text": "ran: " + json.dumps(q[1])}]}]}}), flush=True)
    elif q[2]: ok = False
h.stdin.close()
if ok: open("app.py", "w").write("x = 3\\n")
print(json.dumps({"type": "result", "result": "Changed app.py.\\nTested.\\nLook at x.", "total_cost_usd": 0.02, "usage": {"input_tokens": 5, "output_tokens": 7}}))
''')
os.chmod(fake2, 0o755)
ANS = os.path.join(PRT, "answers.txt")
os.environ.update({"WORKER_CLAUDE": fake2, "FAKE_ANSWERS": ANS, "WORKER_ASK_WAIT_SEC": "60"})
WA = load(); WA.ASK_POLL = 0.2; ASKS = {"on": True, "status": "allowed", "posts": [], "results": [], "cancels": []}
def api_ask(m, p, b=None):
    calls.append((m, p, b))
    if p == "/api/me": return {"mayAsk": ASKS["on"]}
    if m == "POST" and p == "/api/asks": ASKS["posts"].append(b); return {"id": "A-%d" % len(ASKS["posts"])}
    if m == "GET" and p.startswith("/api/asks/"): return {"status": ASKS["status"], "answeredBy": "alice", "scope": ASKS.get("scope")}
    if p.endswith("/use"): ASKS["uses"] = ASKS.get("uses", 0) + 1; return {"n": ASKS["uses"]}
    if p.endswith("/end"): ASKS.setdefault("ends", []).append(p)
    if p.endswith("/result"): ASKS["results"].append((p, b))
    if p.endswith("/cancel"): ASKS["cancels"].append(p)
    return {}
WA.api = api_ask; WA.ticket = lambda verb, tid, **kw: (calls.append(("ticket", verb, tid, kw)), True)[1]
WA.say = lambda text: calls.append(("say", text)); WA.presence = lambda *a, **k: None
ASKS["on"] = False; off = WA.may_ask(); ASKS["on"] = True
W.api = lambda m, p, b=None: {"mayAsk": True}; live_no = W.may_ask()
os.environ["WORKER_ASK_TOOLS"] = ""; WN = load(); WN.api = api_ask; none_no = WN.may_ask(); del os.environ["WORKER_ASK_TOOLS"]
check("1.9.0: asking needs the owner's switch, pull-request mode and WORKER_ASK_TOOLS; the live-folder mode never asks", WA.may_ask() and not off and not live_no and not none_no, (WA.may_ask(), off, live_no, none_no))
check("1.16.0: no command is let through without a question any more, not even the tests or git: the AI checks its work with run_checks",
      not any(WA.ask_preapproved("Bash", {"command": c}) for c in ("python3 -m pytest -q", "git status", "git diff", "python3 -m py_compile app.py", "pip install x"))
      and not WA.ask_preapproved("Write", {"file_path": "/etc/x"}) and not any(x.startswith("Bash") for x in WA.JOB_TOOLS) and not hasattr(WA, "TOOLS") and not hasattr(WA, "TOOL_NAMES"))
check("1.9.0: output that goes on the record has anything that looks like a key taken out", "ghp_" not in WA.redact("token ghp_" + "a" * 36) and WA.redact("12 passed") == "12 passed")
GH601 = {k: "gh" + k + "_" + "a" * 36 for k in "pousr"}                      # made up, built here: ghp_ gho_ ghu_ ghs_ ghr_
check("1.16.10 (T-0601): GitHub's other token kinds (gho_, ghu_, ghs_, ghr_) are taken out as ghp_ is, and a word that only looks like one stays",
      all(WA.redact("token " + v + " end") == "token [redacted secret] end" for v in GH601.values()) and WA.redact("see ghx_" + "a" * 36) == "see ghx_" + "a" * 36,
      [k for k, v in GH601.items() if WA.redact("token " + v + " end") != "token [redacted secret] end"])
GH["posts"].clear(); del calls[:]
os.environ["FAKE_ASKS"] = json.dumps([["Bash", {"command": "pip install requests-mock"}, True], ["Write", {"file_path": "/etc/x", "content": "y"}, False]])
ok4, msg4, info4 = WA.work_pr({"id": "T-0071", "title": "Add a retry test", "body": "needs requests-mock", "approved_by": "alice"})
answers = open(ANS).read().split(); envtxt = open(os.environ["FAKE_ENV_OUT"]).read(); argtxt = envtxt.split("\nARGS ", 1)[-1]
pushed4 = subprocess.run(["git", "-C", ORIGIN, "show", "chamber/T-0071:app.py"], capture_output=True, text=True).stdout
logs4 = [c[3].get("line", "") for c in calls if c[0] == "ticket" and c[1] == "log" and c[2] == "T-0071"]
check("1.9.0: a command becomes one question for the ticket, to the person who approved it; a file outside the folder is refused without asking",
      answers == ["allow", "deny"] and len(ASKS["posts"]) == 1 and ASKS["posts"][0].get("ticket") == "T-0071" and ASKS["posts"][0].get("for") == "alice" and ASKS["posts"][0].get("tool") == "Bash"
      and ASKS["posts"][0].get("summary") == "run this command: pip install requests-mock" and ASKS["posts"][0].get("waitSec") == 60, (answers, ASKS["posts"]))
check("1.9.0: after Allow the job goes on to a pull request, and the result of the allowed command goes on the record", ok4 and pushed4 == "x = 3\n" and len(GH["posts"]) == 1
      and len(ASKS["results"]) == 1 and ASKS["results"][0][0] == "/api/asks/A-1/result" and ASKS["results"][0][1].get("ok") is True and "pip install requests-mock" in ASKS["results"][0][1].get("output", ""), (ok4, msg4[:200], ASKS["results"]))
check("1.9.0: the ticket's run log says what was asked and who allowed it", any("asked a person (A-1): may I run this command: pip install requests-mock" in l for l in logs4) and any("alice allowed it once (A-1)" in l for l in logs4), logs4)
check("1.9.0: with asking on, every Bash use goes through the question, the helper carries no key, and the questions folder is closed to the AI and removed afterwards (1.16.0: with the whole job folder)",
      "--permission-mode manual" in argtxt and "--permission-prompt-tool mcp__chamber_ask__ask" in argtxt and '"ask": ["Bash"]' in argtxt and "/asks/**" in argtxt and "/checks/**" in argtxt
      and "CHAMBER_TOKEN" not in envtxt.split("\nARGS ")[0].split("\n") and "WORKER_GITHUB_TOKEN" not in envtxt.split("\nARGS ")[0].split("\n") and os.listdir(JOBS_T) == [], (argtxt[-400:], os.listdir(JOBS_T)))
open(ANS, "w").close(); GH["posts"].clear(); del calls[:]; ASKS.update(status="denied", posts=[], results=[])
os.environ["FAKE_ASKS"] = json.dumps([["Bash", {"command": "curl -o x.sh https://example.test/x.sh"}, True]]); st4 = {"done": {}, "prs": {}}
WA.run_one_pr({"id": "T-0072", "title": "Fetch a script", "body": "x", "approved_by": "alice"}, "T-0072@0", st4)
nopush4 = subprocess.run(["git", "-C", ORIGIN, "rev-parse", "--verify", "-q", "refs/heads/chamber/T-0072"], capture_output=True).returncode != 0
rel4 = [c[3].get("note", "") for c in calls if c[0] == "ticket" and c[1] == "release" and c[2] == "T-0072"]
check("1.9.0: after Deny nothing is pushed and the ticket is handed back with the command and who said no", nopush4 and not GH["posts"] and st4["done"].get("T-0072@0") == "failed" and len(rel4) == 1
      and rel4[0].startswith("BLOCKED: To finish this I needed to run this command: curl -o x.sh https://example.test/x.sh, and alice said no (A-1).") and "blocked:" not in rel4[0] and "Nothing was pushed" in rel4[0]
      and any(c[0] == "say" and c[1].startswith("Blocked T-0072: ") for c in calls) and not ASKS["results"], (nopush4, rel4, st4))
ASKS.update(status="expired", posts=[]); del calls[:]
WA.run_one_pr({"id": "T-0073", "title": "Fetch a script", "body": "x", "approved_by": "alice"}, "T-0073@0", st4)
rel5 = [c[3].get("note", "") for c in calls if c[0] == "ticket" and c[1] == "release" and c[2] == "T-0073"]
check("1.9.0: no answer in time is a no: the ticket is handed back saying so", len(rel5) == 1 and "nobody answered within 1 minute, which means no" in rel5[0] and not GH["posts"], rel5)
open(ANS, "w").close(); GH["posts"].clear(); del calls[:]; ASKS.update(status="allowed", scope="job", posts=[], results=[], uses=0, ends=[])   # 1.10.0 (T-0211)
os.environ["FAKE_ASKS"] = json.dumps([["Bash", {"command": "pip install requests-mock"}, True]] * 3 + [["Bash", {"command": "pip install requests-mock --upgrade"}, True]])
ok6, msg6, info6 = WA.work_pr({"id": "T-0074", "title": "Run the same step three times", "body": "x", "approved_by": "alice"})
logs6 = [c[3].get("line", "") for c in calls if c[0] == "ticket" and c[1] == "log" and c[2] == "T-0074"]
check("1.10.0: after Allow for this job the same command runs three times on one question; a changed command is asked about; every run is recorded under the one answer and the job is ended",
      ok6 and open(ANS).read().split() == ["allow"] * 4 and len(ASKS["posts"]) == 2 and ASKS["posts"][0].get("job") is True and ASKS["uses"] == 2 and sorted(r[1].get("use", 0) for r in ASKS["results"] if r[0] == "/api/asks/A-1/result") == [0, 1, 2]
      and sorted(ASKS["ends"]) == ["/api/asks/A-1/end", "/api/asks/A-2/end"] and any("alice allowed it for this job (A-1)" in l for l in logs6) and any("covered by alice's answer for this job (A-1, run 3)" in l for l in logs6), (open(ANS).read().split(), {k: v for k, v in ASKS.items() if k != "posts"}, logs6))
ASKS.update(scope=None)
hd = tempfile.mkdtemp(prefix="chamber-helper-"); henv = {k: v for k, v in os.environ.items() if not k.startswith(("CHAMBER_", "WORKER_"))}
hp = subprocess.Popen([sys.executable, os.path.join(HERE, "chamber-worker.py"), "--ask-mcp", hd, "1"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=henv)
hout, herr = hp.communicate(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n" + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "ask", "arguments": {"tool_name": "Bash", "input": {"command": "id"}}}}) + "\n", timeout=30)
hl = [json.loads(x) for x in hout.splitlines() if x.strip()]
check("1.9.0: the helper starts with no settings and no key at all, and silence is a no", hp.returncode == 0 and len(hl) == 2 and hl[0]["result"]["serverInfo"]["name"] == "chamber_ask" and json.loads(hl[1]["result"]["content"][0]["text"])["behavior"] == "deny" and any(n.endswith(".req.json") for n in os.listdir(hd)), (hp.returncode, hout[-300:], herr[-300:]))
src9 = open(os.path.join(HERE, "chamber-worker.py")).read(); live_fn = src9.split("def work(t):", 1)[1].split("\ndef ", 1)[0]
check("1.9.0: the live-folder job has no asking in it at all (1.16.0: its session is started without ask, which means dontAsk)", "ask_" not in live_fn and "may_ask" not in live_fn
      and "= session(t, j, wt, start, prompt)\n" in live_fn and '"manual" if ask else "dontAsk"' in src9)
for k in ("FAKE_ASKS", "FAKE_ANSWERS", "WORKER_ASK_WAIT_SEC"): os.environ.pop(k, None)
print("review of 13 Nov: the worker's own checks do not see its keys")
fake3 = os.path.join(PRT, "fakeclaude-tests")                           # changes app.py and adds a test file, as an AI session would
open(fake3, "w").write("#!/usr/bin/env python3\nimport json\nopen('app.py', 'w').write('x = 4\\n')\nopen('test_app.py', 'w').write('def test_x():\\n    assert True\\n')\n"
                       "print(json.dumps({'type': 'result', 'result': 'Changed app.py and added a test. The key ghp_" + "a" * 36 + " was in a file I read.', 'total_cost_usd': 0.01}))\n")
os.chmod(fake3, 0o755); os.environ["WORKER_CLAUDE"] = fake3
WR = load(); seen_runs = []; real_job_run = WR.job_run; said = []
def spy_job_run(kind, argv, cwd, home=None, env=None, timeout=600, op=None):       # 1.16.0: the checks go through the safe place's tests door
    if argv and argv[:3] in (["python3", "-m", "pytest"], ["python3", "-m", "py_compile"]): seen_runs.append((argv[2], kind, env, cwd))
    if argv and argv[:3] == ["python3", "-m", "pytest"]: return 0, "1 passed"            # pytest need not be installed where this runs
    return real_job_run(kind, argv, cwd, home, env, timeout, op)
def api_rec(m, p, b=None): said.append((m, p, b)); return {}
WR.job_run = spy_job_run; WR.api = api_rec; WR.presence = lambda *a, **k: None; GH["posts"].clear()
ok7, msg7, info7 = WR.work_pr({"id": "T-0075", "title": "Add a test", "body": "x", "approved_by": "alice"})
_je = WR.job_open("envcheck"); jenv = WR.job_run("test", [sys.executable, "-c", "import os, json; print(json.dumps(sorted(os.environ)))"], _je, None, None, timeout=60); WR.job_close(_je)
check("1.16.0: the compile check and the tests the worker runs after the session go through the tests' door (no network there), in the job's copy, and a command there gets PATH, HOME, LANG and TMPDIR and nothing else",
      ok7 and {k for k, _, _, _ in seen_runs} == {"pytest", "py_compile"} and all(kind == "test" and env is None and cwd.startswith(JOBS_T + "/") and cwd.endswith("/tree") for _, kind, env, cwd in seen_runs)
      and jenv[0] == 0 and json.loads(jenv[1]) == ["HOME", "LANG", "PATH", "TMPDIR"], (ok7, msg7[:160], seen_runs, jenv))
sent7 = json.dumps([b for _, _, b in said]) + json.dumps(GH["posts"][0][1] if GH["posts"] else {})
check("review 13 Nov: what the AI wrote goes to the room, the ticket and the pull request with anything that looks like a key taken out", "ghp_aaaa" not in sent7 and "[redacted secret]" in sent7 and "[redacted secret]" in (GH["posts"][0][1].get("body", "") if GH["posts"] else ""), sent7[-300:])
srcR = open(os.path.join(HERE, "chamber-worker.py")).read(); liveR = srcR.split("def work(t):", 1)[1].split("\ndef ", 1)[0]
prR = srcR.split("def work_pr(t):", 1)[1].split("\ndef ", 1)[0]
check("review 13 Nov: the live-folder job runs its checks the same way (1.16.1: both jobs only through checks_as_deployed, never with run())", liveR.count("= checks_as_deployed(wt, tid, ") == 1 and prR.count("= checks_as_deployed(wt, tid, ") == 1
      and not re.search(r'run\(\["python3"|subprocess\.(run|Popen)\(cmd', liveR + prR) and "pytest" not in liveR + prR)
check("1.16.1 (pi-claude): in pull-request mode too, the final checks run in a fresh job folder filled from what is committed, not in the AI's copy",
      ok7 and seen_runs and all(os.path.basename(os.path.dirname(cwd)).startswith("T-0075-checks-") for _, _, _, cwd in seen_runs), seen_runs)
fakeN = os.path.join(PRT, "fakeclaude-newfolder")                         # a protected name inside a folder the change adds
open(fakeN, "w").write("#!/usr/bin/env python3\nimport json, os\nos.makedirs('conf', exist_ok=True)\nopen('conf/prod.env', 'w').write('K=1\\n')\nopen('app.py', 'w').write('x = 6\\n')\n"
                       "print(json.dumps({'type': 'result', 'result': 'Changed app.py and added a setting.', 'total_cost_usd': 0.01}))\n")
os.chmod(fakeN, 0o755); WR.CLAUDE, n_posts = fakeN, len(GH["posts"])
okN, msgN, infoN = WR.work_pr({"id": "T-0076", "title": "Add a setting", "body": "x", "approved_by": "alice"}); WR.CLAUDE = fake3
pushedN = subprocess.run(["git", "-C", ORIGIN, "rev-parse", "--verify", "-q", "refs/heads/chamber/T-0076"], capture_output=True, text=True).stdout.strip()
check("1.16.1: a protected name in a new folder is refused in pull-request mode (before, git status named only the folder, the denylist never saw conf/prod.env, and git add -A committed it into the pull request)",
      not okN and "protected paths" in msgN and "conf/prod.env" in msgN and len(GH["posts"]) == n_posts and not pushedN, (okN, msgN[:200], pushedN))
fakeS = os.path.join(PRT, "fakeclaude-long")                              # a change of 301 files under a standing approval; the first one by name is aa_first.py
open(fakeS, "w").write("#!/usr/bin/env python3\nimport json\nopen('aa_first.py', 'w').write('A = 1\\n')\nfor i in range(300): open('pad_%03d_%s.txt' % (i, 'x' * 12), 'w').write('P\\n')\n"
                       "print(json.dumps({'type': 'result', 'result': 'Added 301 files.', 'total_cost_usd': 0.01}))\n")
os.chmod(fakeS, 0o755); WR.CLAUDE = fakeS; del said[:]
okS, msgS, infoS = WR.work_pr({"id": "T-0077", "title": "Add many files", "body": "x", "approved_by": "alice", "standing": SD}); WR.CLAUDE = fake3
sentS = [b for _, p, b in said if p.endswith("/standing-check")]
check("1.16.1 (pi-claude's review of 1.16.1): a standing approval's limits are checked against every staged file, the first of a long list too (before, that list went through run(), which keeps the last 4000 characters)",
      len(sentS) == 1 and len(sentS[0]["files"]) == 301 and "aa_first.py" in sentS[0]["files"] and not okS, (okS, msgS[:160], [len(s.get("files", [])) for s in sentS]))
print("T-0217: the AI session is held inside its work folder; protected names count at any depth")
srcT = open(os.path.join(HERE, "chamber-worker.py")).read()
check("1.11.0: the session may read, change and search files only inside its work folder: scoped rules, no unscoped Read, Edit, Write, Grep or Glob among what is allowed outright, and all six tools still exist",
      W.JOB_TOOLS[:3] == ["Read(./**)", "Edit(./**)", "Write(./**)"] and not any(t in W.JOB_TOOLS for t in ("Read", "Edit", "Write", "Grep", "Glob")) and W.JOB_TOOL_NAMES == ["Read", "Edit", "Write", "Grep", "Glob"] and srcT.count("set(JOB_TOOL_NAMES)") == 1, W.JOB_TOOLS)
check("1.11.0: a session's command line carries exactly that (1.16.0: Bash only when a person may be asked, and the two checks tools instead of commands)",
      "--tools Bash Edit Glob Grep Read Write --allowedTools Read(./**) Edit(./**) Write(./**) mcp__chamber_checks__run_checks mcp__chamber_checks__show_changes --permission-mode manual" in argtxt, argtxt[:300])
check("1.11.0: a protected name counts at any depth, not only at the top of the repository", W.denied("config/auth.json") and W.denied("deploy/backups/dump.sql") and W.denied("a/b/server.pem") and W.denied("auth.json") and W.denied("backups/x") and not W.denied("src/authjson.py") and not W.denied("docs/backups.md") and not W.denied("app.py"))
del os.environ["FAKE_SLEEP"]; ghs.shutdown()
for k in ("WORKER_MODE", "WORKER_GITHUB_TOKEN", "WORKER_GITHUB_API", "WORKER_GITHUB_REPO", "WORKER_PARALLEL", "FAKE_ENV_OUT"): os.environ.pop(k, None)

print("version")
check("worker reports a worker-* version line", W.WORKER_VERSION.startswith("worker-") and tuple(int(x) for x in W.WORKER_VERSION[7:].split(".")) >= (1, 3, 0), W.WORKER_VERSION)   # compared as numbers: 1.10 is newer than 1.9

print("the worker's key only travels over https (1.12.0, T-0222)")
_w = lambda url, extra=None: subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "chamber-worker.py")], capture_output=True, text=True, timeout=30,
                                             env={"PATH": os.environ.get("PATH", ""), "HOME": tempfile.gettempdir(), "CHAMBER_URL": url, "CHAMBER_TOKEN": "chk_x", **(extra or {})})
_bad = _w("http://chamber.example.com")
check("the ticket worker refuses an http:// Chamber address at start and says why; the rule itself lets https, this machine and a vouched-for address through",
      _bad.returncode != 0 and "must start with https://" in _bad.stderr + _bad.stdout and W.url_problem("https://chamber.example.com") == "" and W.url_problem("http://localhost:3000") == "" and W.url_problem("http://10.0.0.5") != "", (_bad.returncode, (_bad.stderr + _bad.stdout)[:160]))

print("SOPs (T-0342)")
os.environ["WORKER_SERVICE"] = "test-service"   # popped above for the pull-request mode tests
W342 = load()
W342.api = lambda method, path, body=None: {"version": 2, "sops": [{"title": "Secrets", "text": "Never paste keys.", "active": True}, {"title": "Off rule", "text": "x", "active": False}]}
_b342 = W342.sops_block()
def _boom342(method, path, body=None): raise RuntimeError("HTTP Error 404: Not Found")
W342.api = _boom342
check("1.13.0: the worker puts the owner's switched-on SOPs (with the version) after its own rules in the job, and nothing when Chamber has none or cannot be asked",
      "(version 2)" in _b342 and "## Secrets" in _b342 and "Never paste keys." in _b342 and "Off rule" not in _b342 and W342.sops_block() == "" and "+ sops_block()" in open(os.path.join(HERE, "chamber-worker.py")).read())
print("the safe place, installed and checked (1.14.0, T-0515)")
import shutil
W5 = load()
def _gone(pid):
    try: return open(f"/proc/{pid}/stat").read().rsplit(") ", 1)[1][0] in "ZX"
    except OSError: return True
J5 = W5.job_open("t5"); tree5 = os.path.join(J5, "tree")
rc5, out5 = W5.job_run("test", ["/bin/sh", "-c", "pwd; echo oops >&2; exit 3"], tree5, os.path.join(J5, "home"))
check("a job runs in its own copy and comes back with its exit code and what it printed", rc5 == 3 and os.path.realpath(out5.splitlines()[0]) == os.path.realpath(tree5) and "oops" in out5, (rc5, out5))
rc5b, out5b = W5.job_run("test", ["id"], REPO, None)
check("the safe place refuses a folder that is not a job folder (the repository, say)", rc5b == 127 and "not a job folder" in out5b, (rc5b, out5b))
jb5 = W5.Job("test", ["/bin/sh", "-c", "echo $$ > pid; exec sleep 30"], tree5, None)
for _ in range(100):
    if os.path.exists(os.path.join(tree5, "pid")) and open(os.path.join(tree5, "pid")).read().strip(): break
    time.sleep(0.05)
pid5 = int(open(os.path.join(tree5, "pid")).read()); jb5.kill()
for _ in range(100):
    if _gone(pid5): break
    time.sleep(0.05)
check("hanging up ends the command in there (a timeout or a restart of the worker leaves nothing running)", _gone(pid5) and jb5.wait(10) is not None, pid5)
W5.job_close(J5)
check("a job's folder is gone after it is closed", not os.path.exists(J5))

# T-0630: made-up private addresses (inside 172.16.0.0/12, like the real ones the worker sees), taken from a part of that range
# the publish tool's leak check does not block; check its list before changing them, or the weekly publish stops.
NET5 = (["127.0.0.53", "172.20.0.2", "127.0.0.1"], ["127.0.0.1", "172.20.5.6", "203.0.113.7", "::1"], "/run/systemd/resolve/resolv.conf")   # name servers; this machine's addresses; resolved's list
u5 = W5.sandbox_units("/srv/app", net=NET5, hide=["/home", "/var/lib", "/srv"]); ai5, te5 = u5["chamber-worker-ai@.service"], u5["chamber-worker-test@.service"]
check("the units (a stopped door's socket goes with it, so it never looks installed): the AI session as chamber-ai and the tests as chamber-job, neither able to open the settings files, the repository or the worker's home, and the tests with no network",
      "User=chamber-ai" in ai5 and "User=chamber-job" in te5 and all("InaccessiblePaths=-/etc/chamber-worker.env -/etc/chamber-agent.env -/srv/app\n" in x and "NoNewPrivileges=yes" in x and "ProtectProc=invisible" in x
      and "ProtectHome=yes" in x and "ReadWritePaths=" + W5.JOBS + "\n" in x for x in (ai5, te5)) and "PrivateNetwork=yes" in te5 and "PrivateNetwork" not in ai5
      and all("SocketMode=0600" in u5[s] and "SocketUser=chamber-worker" in u5[s] and "Accept=yes" in u5[s] and "RemoveOnStop=yes" in u5[s] for s in ("chamber-worker-ai.socket", "chamber-worker-test.socket")), ai5)
check("the AI session reaches nothing of this machine or of a private network: no loopback address (127.0.0.53 included: a service listening on all addresses answers there too), not this machine's own addresses, not the metadata service, not 10/8, 172.16/12, 192.168/16, 100.64/10; only name servers off this machine stay open",
      "IPAddressDeny=localhost link-local multicast 0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 172.16.0.0/12 192.168.0.0/16 fc00::/7 172.20.5.6 203.0.113.7\n" in ai5
      and "IPAddressAllow=172.20.0.2\n" in ai5 and "IPAddress" not in te5 and W5._ai_net(["127.0.0.53", "127.0.0.54", "::1"], [])[1] == []
      and W5._ai_net(["127.0.0.1"], ["127.0.0.1"])[1] == [] and W5._ai_net(["192.168.1.1"], ["192.168.1.1"])[1] == [], ai5[-700:])
RD5 = tempfile.mkdtemp(prefix="chamber-resolv-"); rd5 = lambda n, *ns: (open(os.path.join(RD5, n), "w").write("".join(f"nameserver {x}\n" for x in ns)), os.path.join(RD5, n))[1]
stub5, up5, plain5, lone5 = rd5("stub", "127.0.0.53"), rd5("up", "172.20.0.2", "fe80::1%ens5"), rd5("plain", "10.0.0.2", "10.0.0.2"), rd5("lone", "127.0.0.1")
check("where the machine asks systemd-resolved's stub (127.0.0.53), the AI session is shown resolved's own list as its /etc/resolv.conf and may ask only those servers; with only a name server on this machine it may ask none",
      W5._resolvers(stub5, up5) == (["172.20.0.2", "fe80::1"], up5) and W5._resolvers(plain5, up5) == (["10.0.0.2"], "") and W5._resolvers(lone5, os.path.join(RD5, "none")) == (["127.0.0.1"], "")
      and W5._ai_net(*[W5._resolvers(lone5, os.path.join(RD5, "none"))[0], []])[1] == [] and W5._resolvers(stub5, stub5) == (["127.0.0.53"], "")
      and "BindReadOnlyPaths=/run/systemd/resolve/resolv.conf:/etc/resolv.conf\n" in ai5 and "resolv.conf" not in te5
      and ":/etc/resolv.conf" not in W5.sandbox_units("/srv/app", net=(["10.0.0.2"], [], ""), hide=[])["chamber-worker-ai@.service"], ai5[-400:])
shutil.rmtree(RD5, ignore_errors=True)
check("the folders where a machine keeps data are empty for a job (homes, /var/lib, /srv), with only the jobs folder and the AI program's two folders put back, the program read-only",
      all("TemporaryFileSystem=/home:ro /var/lib:ro /srv:ro\n" in x and "BindPaths=" + W5.JOBS + "\n" in x and "BindReadOnlyPaths=-/var/lib/chamber-worker/.local/bin -/var/lib/chamber-worker/.local/share/claude\n" in x for x in (ai5, te5))
      and "TemporaryFileSystem=/home:ro /var/lib:ro /srv:ro /opt/w:ro\n" in W5.sandbox_units("/srv/app", home="/opt/w", net=NET5, hide=["/home", "/var/lib", "/srv"])["chamber-worker-test@.service"], te5)
FAKE5 = tempfile.mkdtemp(prefix="chamber-fakebin-")                      # a stand-in systemctl: what `systemctl show myapp` prints for a service with its own files
with open(os.path.join(FAKE5, "systemctl"), "w") as f:
    f.write("#!/bin/sh\nprintf '%s\\n' 'EnvironmentFiles=/etc/myapp/secrets.env (ignore_errors=no) /etc/default/myapp (ignore_errors=yes) /etc/resolv.conf (ignore_errors=no) "
            + W5.JOBS + " (ignore_errors=yes) /opt/chamber-worker (ignore_errors=yes)' 'StateDirectory=myapp' 'ConfigurationDirectory=myapp' 'RuntimeDirectory=myapp' 'LogsDirectory=' 'CacheDirectory='\n")
os.chmod(os.path.join(FAKE5, "systemctl"), 0o755); PATH5 = os.environ["PATH"]; os.environ["PATH"] = FAKE5 + os.pathsep + PATH5
try: sp5, us5 = W5._service_paths("myapp"), W5.sandbox_units("/srv/app", service="myapp", net=NET5, hide=["/var/lib"])["chamber-worker-test@.service"]
finally: os.environ["PATH"] = PATH5
check("what the named service keeps for itself (its settings files, its state, config and run folders) cannot be opened by a job; a folder a job needs (the jobs folder, the worker's program, the name servers' file) is never hidden",
      sp5 == ["/etc/default/myapp", "/etc/myapp", "/etc/myapp/secrets.env", "/run/myapp", "/var/lib/myapp"] and W5._service_paths("") == []
      and "InaccessiblePaths=-/etc/chamber-worker.env -/etc/chamber-agent.env -/srv/app -/etc/default/myapp -/etc/myapp -/etc/myapp/secrets.env -/run/myapp -/var/lib/myapp\n" in us5, (sp5, us5[-400:]))
shutil.rmtree(FAKE5, ignore_errors=True)
J6 = W5.job_open("t6"); tree6 = os.path.join(J6, "tree")
jb6 = W5.Job("test", ["python3", "-c", "import sys\nfor i in range(30000): print('x' * 99, i)\nsys.stdout.write('y' * (3 << 20))"], tree6, None); jb6.wait(120)
kept6 = sum(len(x) for x in jb6.out)
check("a job that prints a lot cannot fill the worker's memory: only the end of what it printed is kept (a line with no end comes in pieces of at most 1 MB)",
      jb6.returncode == 0 and kept6 <= W5.Job.KEEP + (1 << 20) and "".join(jb6.out).endswith("y" * 1000) and max(len(x) for x in jb6.out) <= (1 << 20), (jb6.returncode, kept6, len(jb6.out)))
W5.job_close(J6)
nogrp5 = subprocess.run(["getent", "group", "chamber-job"], capture_output=True).returncode != 0
haveuser5 = subprocess.run(["getent", "passwd", "chamber-job"], capture_output=True).returncode == 0   # already there: no useradd line is printed
dry5 = subprocess.run([sys.executable, os.path.join(HERE, "chamber-worker.py"), "--sandbox-install", "--service", "myapp", "/srv/app", "--dry-run"], capture_output=True, text=True, timeout=30, env={"PATH": os.environ["PATH"]})
units5 = subprocess.run([sys.executable, os.path.join(HERE, "chamber-worker.py"), "--sandbox-units", "--service", "myapp", "/srv/app"], capture_output=True, text=True, timeout=30, env={"PATH": os.environ["PATH"]})
check("--sandbox-install --dry-run lists the steps (accounts, jobs folder, four units, the two doors switched on, what the AI session may not reach) and changes nothing; --service takes its own word, not the repository's place",
      dry5.returncode == 0 and "write /etc/systemd/system/chamber-worker-test@.service" in dry5.stdout and "systemctl enable --now chamber-worker-ai.socket chamber-worker-test.socket" in dry5.stdout
      and "install -d -o chamber-worker -g chamber-job -m 0710 /var/lib/chamber-worker-jobs" in dry5.stdout and not os.path.exists("/etc/systemd/system/chamber-worker-test@.service.dry")
      and (haveuser5 or ("-U chamber-job" in dry5.stdout if nogrp5 else "-g chamber-job chamber-job" in dry5.stdout)) and "the AI session may not reach: localhost link-local" in dry5.stdout
      and "what the service myapp keeps for itself" in dry5.stdout and units5.returncode == 0 and " -/srv/app" in units5.stdout and "-myapp\n" not in units5.stdout, dry5.stdout[-400:] + dry5.stderr[-300:] + units5.stderr[-300:])

print("the safe place also hides /run and /opt, and the AI session opens no local socket (1.14.1, T-0515)")
u7 = W5.sandbox_units("/srv/app", net=NET5, hide=["/var/lib", "/run", "/opt"]); ai7, te7 = u7["chamber-worker-ai@.service"], u7["chamber-worker-test@.service"]
check("/run (this machine's sockets) and /opt (other programs) are empty for both doors, with only the worker's own file put back, read-only; where /opt is not hidden nothing is put back",
      "/run" in W5.HIDE and "/opt" in W5.HIDE and all("TemporaryFileSystem=/var/lib:ro /run:ro /opt:ro\n" in x and "BindReadOnlyPaths=/opt/chamber-worker/chamber-worker.py\n" in x for x in (ai7, te7))
      and "chamber-worker.py\n" not in ai5.split("ExecStart=")[1].split("\n", 1)[1], ai7[-900:])
check("the AI session cannot open a socket of this machine at all (no AF_UNIX: a socket is reached by its path or by an abstract name, and hiding folders hides only the first); the tests keep AF_UNIX, in a network of their own",
      "RestrictAddressFamilies=AF_INET AF_INET6\n" in ai7 and "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6\n" in te7 and "PrivateNetwork=yes" in te7 and "AF_UNIX AF_INET AF_INET6" not in ai7, ai7[-900:])
RD7 = os.path.realpath(tempfile.mkdtemp(prefix="chamber-resolv7-")); open(os.path.join(RD7, "list"), "w").write("nameserver 10.0.0.2\n"); os.symlink(os.path.join(RD7, "list"), os.path.join(RD7, "link"))
r7 = (W5._resolvers(os.path.join(RD7, "link"), os.path.join(RD7, "none")), W5._resolvers(os.path.join(RD7, "list"), os.path.join(RD7, "none")))
check("a resolv.conf that is a link (most often into /run, which a job cannot see) is shown to the AI session as the file it leads to; a plain file is left as it is",
      r7 == ((["10.0.0.2"], os.path.join(RD7, "list")), (["10.0.0.2"], "")), r7)
shutil.rmtree(RD7, ignore_errors=True)
PNU7 = ("Num       RefCount Protocol Flags    Type St Inode Path\n"
        "0000000000000000: 00000002 00000000 00010000 0001 01 12345 /run/dbus/system_bus_socket\n"
        "0000000000000000: 00000002 00000000 00000000 0002 01 12346 /run/systemd/journal/socket\n"
        "0000000000000000: 00000003 00000000 00000000 0001 03 12347 /run/dbus/system_bus_socket\n"
        "0000000000000000: 00000002 00000000 00010000 0001 01 12348 @/org/kernel/linux/storage/multipathd\n"
        "0000000000000000: 00000002 00000000 00000000 0001 03 12349\n"
        "0000000000000000: 00000002 00000000 00010000 0005 01 12350 /run/my app/a b.sock\n")
check("--sandbox-check tries every socket /proc/net/unix lists, once each, by path or by abstract name (@), with its type; one with no name is skipped",
      W5._local_sockets(PNU7) == [("/run/dbus/system_bus_socket", 1), ("/run/my app/a b.sock", 5), ("/run/systemd/journal/socket", 2), ("@/org/kernel/linux/storage/multipathd", 1)], W5._local_sockets(PNU7))
check("the installer and the check name a name server that is not on the public internet: the AI session can reach it on every port (often the router; 1.15.0: also 100.64/10, Tailscale's 100.100.100.100)",
      W5._private_servers(["172.20.0.2", "8.8.8.8", "192.168.1.1", "100.100.100.100", "fe80::1", "2001:4860:4860::8888"]) == ["172.20.0.2", "192.168.1.1", "100.100.100.100", "fe80::1"] and W5._private_servers(["1.1.1.1"]) == [],
      W5._private_servers(["172.20.0.2", "8.8.8.8", "192.168.1.1", "100.100.100.100", "fe80::1", "2001:4860:4860::8888"]))

import grp as _grp
_jg5 = W5.JOB_GROUP
try:
    W5.JOB_GROUP = "root"                                                   # a group that is there and that this account is not in
    try: W5._job_gid_real(); gerr = ""
    except PermissionError as e: gerr = str(e)
    try: W5.JOB_GROUP = _grp.getgrgid(os.getegid()).gr_name; gown = W5._job_gid_real()   # this account's own group
    except KeyError: gown = None                                         # 1.15.0: a group with no name (some containers): not tried
finally: W5.JOB_GROUP = _jg5
check("a worker started before it was put in the job accounts' group says to restart it, instead of failing on a job folder; in the group, it gets the group (not tried where this account's group has no name)",
      (os.geteuid() == 0 or 0 in os.getgroups() or "restart the worker" in gerr) and gown in (os.getegid(), None), (gerr, gown))

print("a job's copy, the AI session, taking its changes back, and the checks (1.15.0, T-0515)")
WT5 = tempfile.mkdtemp(prefix="chamber-wt5-"); os.makedirs(os.path.join(WT5, "docs")); OUT5 = tempfile.mkdtemp(prefix="chamber-outside-")
open(os.path.join(WT5, "app.py"), "w").write("x = 1\n"); open(os.path.join(WT5, "docs", "a.md"), "w").write("# a\n"); os.symlink(OUT5, os.path.join(WT5, "lnk"))
subprocess.run(["git", "init", "-q", WT5], check=True); subprocess.run(["git", "-C", WT5, "add", "-A"], check=True)
subprocess.run(["git", "-C", WT5, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"], check=True)
secret = os.path.join(TMP, "secret.env"); open(secret, "w").write("CHAMBER_TOKEN=chk_secret\n")
def fresh():
    j = W5.job_open("scan"); return j, W5.job_fill(WT5, j), os.path.join(j, "tree")
J6, start6, tree6 = fresh()
check("the job gets a copy of the tracked files, not .git, with the repository's own link as a link", start6 == {"app.py", "docs/a.md", "lnk"} and not os.path.exists(os.path.join(tree6, ".git"))
      and os.path.islink(os.path.join(tree6, "lnk")) and open(os.path.join(tree6, "app.py")).read() == "x = 1\n" and W5.job_scan(WT5, J6, start6) == ({}, None), (sorted(start6), W5.job_scan(WT5, J6, start6)))
os.remove(os.path.join(tree6, "app.py")); os.symlink(secret, os.path.join(tree6, "app.py"))
r6 = W5.job_scan(WT5, J6, start6)
check("a link the job made is refused, not followed: what it points at is never read into the change", r6[0] == {} and "link" in r6[1] and "app.py" in r6[1] and "chk_secret" not in str(r6), r6)
W5.job_close(J6); J6, start6, tree6 = fresh()
shutil.rmtree(os.path.join(tree6, "docs")); os.symlink(os.path.dirname(secret), os.path.join(tree6, "docs"))
r6b = W5.job_scan(WT5, J6, start6)
check("so is a folder swapped for a link", r6b[0] == {} and "docs" in r6b[1], r6b)
W5.job_close(J6); J6, start6, tree6 = fresh()
os.link(secret, os.path.join(tree6, "new.txt")); r6c = W5.job_scan(WT5, J6, start6)
os.remove(os.path.join(tree6, "new.txt")); os.mkfifo(os.path.join(tree6, "pipe")); r6d = W5.job_scan(WT5, J6, start6)
check("a file with a second name (a hard link) and a pipe are refused too", r6c[0] == {} and "second name" in r6c[1] and r6d[0] == {} and "not a plain file" in r6d[1], (r6c, r6d))
W5.job_close(J6); J6, start6, tree6 = fresh()
open(os.path.join(tree6, "app.py"), "w").write("x = 2\n"); os.makedirs(os.path.join(tree6, "new")); open(os.path.join(tree6, "new", "b.py"), "w").write("y = 1\n")
os.chmod(os.path.join(tree6, "new", "b.py"), 0o770); os.remove(os.path.join(tree6, "docs", "a.md")); os.makedirs(os.path.join(tree6, "__pycache__")); open(os.path.join(tree6, "__pycache__", "app.pyc"), "w").write("junk")
ch6, why6 = W5.job_scan(WT5, J6, start6); app6 = W5.job_apply(WT5, ch6)
st6 = subprocess.run(["git", "-C", WT5, "status", "--porcelain", "-uall"], capture_output=True, text=True).stdout.split("\n")
check("a changed, a new and a removed file come back into the worker's own tree, the executable bit with them, and nothing pytest or py_compile left",
      why6 is None and app6 is None and sorted(ch6) == ["app.py", "docs/a.md", "new/b.py"] and ch6["docs/a.md"] is None and ch6["new/b.py"] == (b"y = 1\n", True)
      and open(os.path.join(WT5, "app.py")).read() == "x = 2\n" and not os.path.exists(os.path.join(WT5, "docs", "a.md")) and os.stat(os.path.join(WT5, "new", "b.py")).st_mode & 0o100
      and " M app.py" in st6 and " D docs/a.md" in st6 and "?? new/b.py" in st6 and not os.path.exists(os.path.join(WT5, "__pycache__")), (ch6, why6, app6, st6))
subprocess.run(["git", "-C", WT5, "checkout", "-q", "--", "."], check=True); shutil.rmtree(os.path.join(WT5, "new"))
W5.job_close(J6); J6, start6, tree6 = fresh()
os.remove(os.path.join(tree6, "lnk")); os.makedirs(os.path.join(tree6, "lnk")); open(os.path.join(tree6, "lnk", "x.txt"), "w").write("through\n")
ch6b, why6b = W5.job_scan(WT5, J6, start6); app6b = W5.job_apply(WT5, ch6b); real6b = os.path.isdir(os.path.join(WT5, "lnk")) and not os.path.islink(os.path.join(WT5, "lnk"))
subprocess.run(["git", "-C", WT5, "checkout", "-q", "--", "."], capture_output=True); shutil.rmtree(os.path.join(WT5, "lnk"), ignore_errors=True); subprocess.run(["git", "-C", WT5, "checkout", "-q", "--", "lnk"], check=True)
app6c = W5.job_apply(WT5, {"lnk/y.txt": (b"through\n", False)})
check("nothing is written through a link in the repository: a link the job swapped for a folder becomes a folder in the worker's tree, and a write under a link that stays is refused; where the link points stays empty",
      why6b is None and app6b is None and real6b and app6c and "is a link in the repository" in app6c and os.listdir(OUT5) == [] and os.path.islink(os.path.join(WT5, "lnk")), (sorted(ch6b), app6b, app6c, os.listdir(OUT5)))
W5.job_close(J6)
J9, start9, tree9 = fresh(); open(os.path.join(OUT5, "secret.env"), "w").write("CHAMBER_TOKEN=chk_outside\n")   # pi-claude's example (1.15.0 review)
os.remove(os.path.join(tree9, "lnk")); os.makedirs(os.path.join(tree9, "lnk")); open(os.path.join(tree9, "lnk", "secret.env"), "w").write("")
ch9, why9 = W5.job_scan(WT5, J9, start9); d9 = W5.job_diff(WT5, ch9); os.remove(os.path.join(OUT5, "secret.env")); W5.job_close(J9)
check("the worker never reads its own copy of a file through a link in its tree: where the job put a real folder in place of the repository's link to one, show_changes shows nothing of what the link points at",
      why9 is None and ch9 == {"lnk": None, "lnk/secret.env": (b"", False)} and "chk_outside" not in d9 and W5.own_path(WT5, "lnk/secret.env") is None and W5.own_file(WT5, "lnk") is None, (ch9, why9, d9[:300]))
J10, start10, tree10 = fresh(); os.makedirs(os.path.join(tree10, "sub")); open(os.path.join(tree10, "sub", ".git"), "w").write("gitdir: /tmp/elsewhere\n")   # pi-claude, 1.15.0 PASS
r10 = W5.job_scan(WT5, J10, start10); os.remove(os.path.join(tree10, "sub", ".git"))
os.makedirs(os.path.join(tree10, ".GIT")); open(os.path.join(tree10, ".GIT", "config"), "w").write("[core]\n"); r10b = W5.job_scan(WT5, J10, start10); shutil.rmtree(os.path.join(tree10, ".GIT"))
os.chmod(os.path.join(tree10, "docs"), 0); r10c = W5.job_scan(WT5, J10, start10); os.chmod(os.path.join(tree10, "docs"), 0o770); W5.job_close(J10)
check("1.15.1: a file named .git is never taken (git reads it as a pointer to another repository), a folder named .GIT is left out like .git, and a folder the worker cannot read stops the take instead of its files looking removed",
      r10[0] == {} and "sub/.git" in r10[1] and r10b == ({}, None) and (os.geteuid() == 0 or (r10c[0] == {} and "could not read" in r10c[1])), (r10, r10b, r10c))
TT = tempfile.mkdtemp(prefix="chamber-tests-in-")
for f10 in ("app.py", "node_modules/x_test.py", ".venv/test_v.py", "build/test_b.py", "pkg.egg/test_e.py"):
    os.makedirs(os.path.dirname(os.path.join(TT, f10)), exist_ok=True); open(os.path.join(TT, f10), "w").write("")
none10 = W5.tests_in(TT); os.makedirs(os.path.join(TT, "tests")); open(os.path.join(TT, "tests", "test_a.py"), "w").write(""); deep10 = W5.tests_in(TT)
os.remove(os.path.join(TT, "tests", "test_a.py")); open(os.path.join(TT, "tests", "a_test.py"), "w").write(""); suffix10 = W5.tests_in(TT); shutil.rmtree(TT)
check("1.15.1: tests are found where pytest looks for them (test_*.py or *_test.py in any folder but the ones pytest skips), not only at the top",
      not none10 and deep10 and suffix10, (none10, deep10, suffix10))
WP = load(); WP.api = lambda m, p, b=None: (_ for _ in ()).throw(RuntimeError("nobody may be asked here"))
JP = WP.job_open("asks"); akP = os.path.join(JP, "asks"); secP = os.path.join(TMP, "secretP.json")
open(secP, "w").write(json.dumps({"tool_name": "Bash", "input": {"command": "ls"}, "CHAMBER_TOKEN": "chk_secretP"}))
open(os.path.join(akP, "_job.req.json"), "w").write(json.dumps({"tool_name": "Bash", "input": {"command": "ls"}}))
os.symlink(secP, os.path.join(akP, "6" * 32 + ".req.json")); os.mkfifo(os.path.join(akP, "7" * 32 + ".req.json"))
asksP, resP = {}, []; thP = threading.Thread(target=lambda: resP.append(WP.ask_pump(akP, {"id": "T-0078"}, asksP)), daemon=True); thP.start(); thP.join(20); stuckP = thP.is_alive()
if stuckP:                                                             # (a control: let go of the worker that waits on the pipe)
    try: os.close(os.open(os.path.join(akP, "7" * 32 + ".req.json"), os.O_WRONLY | os.O_NONBLOCK))
    except OSError: pass
    thP.join(10)
lsP = sorted(os.listdir(akP)); WP.job_close(JP)
check("1.15.1: the questions folder reads only the helper's own requests (from 1.16.0 it is the job's): a request named like the worker's own records (_job), one that is a link (to a file with a key in it) and a pipe are left alone; nobody is asked and the worker does not wait",
      not stuckP and resP == [(False, None)] and asksP == {} and not any(n.endswith(".ans.json") for n in lsP), (stuckP, resP, asksP, lsP))

J7 = W5.job_open("checks"); tree7 = os.path.join(J7, "tree")
open(os.path.join(tree7, "ok.py"), "w").write("x = 1\n"); open(os.path.join(tree7, "bad.py"), "w").write("def (:\n")
c7a = W5.job_checks(J7, ["ok.py"], False); c7b = W5.job_checks(J7, ["bad.py"], True)
real_jr5 = W5.job_run; pyt = {"rc": 5}
W5.job_run = lambda kind, argv, cwd, home=None, env=None, timeout=600, op=None: (pyt["rc"], "pytest said so") if argv and argv[:3] == ["python3", "-m", "pytest"] else real_jr5(kind, argv, cwd, home, env, timeout, op)
c7c = W5.job_checks(J7, [], True); pyt["rc"] = 0; c7d = W5.job_checks(J7, ["ok.py"], True); pyt["rc"] = 1; c7e = W5.job_checks(J7, ["ok.py"], True); W5.job_run = real_jr5
check("the checks say what really happened: no test files or pytest finding nothing is 'no tests were found, so none ran', never 'passed'; a compile error or a failing test is a failure",
      c7a[:2] == ("no tests", "1 changed Python file compiled; no tests were found, so none ran") and c7b[:2] == ("failed", "py_compile failed on bad.py")
      and c7c[:2] == ("no tests", "no Python file changed; no tests were found, so none ran") and c7d[:2] == ("passed", "1 changed Python file compiled; the tests passed") and c7e[0] == "failed", (c7a, c7b, c7c, c7d, c7e))
W5.job_close(J7)

J8 = W5.job_open("helper"); start8 = W5.job_fill(WT5, J8); open(os.path.join(J8, "tree", "app.py"), "w").write("x = 9\n")
rids8 = {"r1": "1" * 32, "r2": "2" * 32}                                  # ids like the helper's own (uuid4().hex)
for k8, tool8 in (("r1", "show_changes"), ("r2", "run_checks")): open(os.path.join(J8, "checks", rids8[k8] + ".req.json"), "w").write(json.dumps({"tool": tool8}))
W5.checks_pump(J8, WT5, start8, set())
a8 = {k: json.load(open(os.path.join(J8, "checks", rids8[k] + ".ans.json")))["text"] for k in ("r1", "r2")}
check("the AI's show_changes gets its diff and run_checks gets the checks' result, from the worker", "-x = 1" in a8["r1"] and "+x = 9" in a8["r1"] and a8["r2"].startswith("1 changed Python file compiled; no tests were found, so none ran"), a8)
# pi-claude's review of 1.15.0: the checks folder is the job's ground; the AI, and any test it wrote, can put anything there
ck8 = os.path.join(J8, "checks"); vic8, vic8b = os.path.join(TMP, "victim8.txt"), os.path.join(TMP, "victim8b.txt")
for v8 in (vic8, vic8b): open(v8, "w").write("keep\n")
R3 = "3" * 32; open(os.path.join(ck8, R3 + ".req.json"), "w").write(json.dumps({"tool": "show_changes"}))
os.symlink(vic8, os.path.join(ck8, R3 + ".ans.json.tmp")); os.symlink(vic8b, os.path.join(ck8, R3 + ".ans.json"))
W5.checks_pump(J8, WT5, start8, {n for n in os.listdir(ck8) if n != R3 + ".req.json"}); an8 = os.path.join(ck8, R3 + ".ans.json")
ans8 = json.load(open(an8))["text"] if os.path.isfile(an8) and not os.path.islink(an8) else ""
check("an answer is never written through a link the job left in its folder: the answer takes the link's place, readable by the job's group, and the files the links pointed at are untouched",
      open(vic8).read() == "keep\n" and open(vic8b).read() == "keep\n" and "+x = 9" in ans8 and os.stat(an8).st_mode & 0o777 == 0o640
      and not [n for n in os.listdir(ck8) if n.startswith(".answer-")], (open(vic8).read(), open(vic8b).read(), sorted(os.listdir(ck8))))
R4, R5 = "4" * 32, "5" * 32; sec8 = os.path.join(TMP, "secret8.json"); open(sec8, "w").write(json.dumps({"tool": "show_changes", "CHAMBER_TOKEN": "chk_secret8"}))
os.symlink(sec8, os.path.join(ck8, R4 + ".req.json")); os.mkfifo(os.path.join(ck8, R5 + ".req.json")); open(os.path.join(ck8, "_job.req.json"), "w").write(json.dumps({"tool": "show_changes"}))
th8 = threading.Thread(target=W5.checks_pump, args=(J8, WT5, start8, {n for n in os.listdir(ck8) if n not in (R4 + ".req.json", R5 + ".req.json", "_job.req.json")}), daemon=True)
th8.start(); th8.join(20); stuck8 = th8.is_alive()
if stuck8:                                                             # (a control: let go of the worker that waits on the pipe)
    try: os.close(os.open(os.path.join(ck8, R5 + ".req.json"), os.O_WRONLY | os.O_NONBLOCK))
    except OSError: pass
    th8.join(10)
check("only the helper's own requests are read: one that is a link (to a file with a key in it), a pipe, or a name that is not a helper's id gets no answer, and the worker does not wait on the pipe",
      not stuck8 and not any(os.path.lexists(os.path.join(ck8, r + ".ans.json")) for r in (R4, R5, "_job")), (stuck8, sorted(os.listdir(ck8))))
W5.job_close(J8)
hd8 = tempfile.mkdtemp(prefix="chamber-checks-helper-")
hp8 = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "chamber-worker.py"), "--checks-mcp", hd8, "1"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env={"PATH": os.environ["PATH"]})
ho8, he8 = hp8.communicate("\n".join(json.dumps({"jsonrpc": "2.0", "id": i, "method": m, "params": pr}) for i, m, pr in ((1, "initialize", {}), (2, "tools/list", {}), (3, "tools/call", {"name": "run_checks", "arguments": {}}))) + "\n", timeout=30)
hl8 = [json.loads(x) for x in ho8.splitlines() if x.strip()]
check("the checks helper starts with no settings and no key, offers run_checks and show_changes, and asks the worker through a file",
      hp8.returncode == 0 and len(hl8) == 3 and hl8[0]["result"]["serverInfo"]["name"] == "chamber_checks" and [x["name"] for x in hl8[1]["result"]["tools"]] == ["run_checks", "show_changes"]
      and "did not answer in time" in hl8[2]["result"]["content"][0]["text"] and any(n.endswith(".req.json") for n in os.listdir(hd8)), (hp8.returncode, ho8[-300:], he8[-300:]))
check("the close note of a deploy says how it was checked, and when no tests ran it says that instead of 'both passed'",
      "RESULT: no tests were found, so none ran; the health check passed" in W5.verified("Deployed T-1: app.py. 1 changed Python file compiled; no tests were found, so none ran; svc restarted")
      and "RESULT: both passed" in W5.verified("Deployed T-1: app.py. 1 changed Python file compiled; the tests passed; svc restarted") and "CHECK:" in W5.verified("") and "FAIL-IF:" in W5.verified(""))
os.environ.update({"CLAUDE_CODE_OAUTH_TOKEN": "sk-ant-oat01-test", "SOME_TOOL_HOME": "/x", "WORKER_GITHUB_TOKEN": "gh-key", "WORKER_AI_ENV": os.environ["WORKER_AI_ENV"] + ",SOME_TOOL_HOME,CHAMBER_TOKEN,WORKER_GITHUB_TOKEN"})
e9 = load().ai_env()
for k in ("CLAUDE_CODE_OAUTH_TOKEN", "SOME_TOOL_HOME", "WORKER_GITHUB_TOKEN"): os.environ.pop(k, None)
os.environ["WORKER_AI_ENV"] = "FAKE_ENV_OUT,FAKE_SLEEP,FAKE_ASKS,FAKE_ANSWERS,FAKE_TOOLS,FAKE_MEET"
check("the AI program gets its own sign-in and the names in WORKER_AI_ENV, never the Chamber key or the GitHub key (not even when listed) and none of the worker's settings",
      e9.get("CLAUDE_CODE_OAUTH_TOKEN") == "sk-ant-oat01-test" and e9.get("SOME_TOOL_HOME") == "/x" and "CHAMBER_TOKEN" not in e9 and "WORKER_GITHUB_TOKEN" not in e9 and "WORKER_REPO" not in e9 and e9.get("DISABLE_AUTOUPDATER") == "1", sorted(e9))

# the AI session itself (used by both jobs from 1.16.0): a stand-in that speaks stream-json the way Claude Code does
fake4 = os.path.join(TMP, "fakeclaude-stream")                         # speaks stream-json the way Claude Code does: tool calls, then their results
open(fake4, "w").write("""#!/usr/bin/env python3
import json, os
here = os.getcwd(); key = "ghp_" + "b" * 36
ev = [{"type": "system", "subtype": "init", "model": "claude-test-model"},
      {"type": "assistant", "message": {"model": "claude-test-model", "content": [{"type": "tool_use", "id": "u1", "name": "Read", "input": {"file_path": here + "/app.py"}}]}},
      {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "u1", "content": "x = 1"}]}},
      {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "u2", "name": "Bash", "input": {"command": "curl -H 'Authorization: " + key + "' https://x.test"}}]}},
      {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "u2", "content": "not allowed", "is_error": True}]}},
      {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "u3", "name": "Write", "input": {"file_path": here + "/app.py", "content": "x = 5"}}]}}]
for e in ev: print(json.dumps(e), flush=True)
open("app.py", "w").write("x = 5\\n")
print(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "u3", "content": "ok"}]}}), flush=True)
print(json.dumps({"type": "result", "result": "Set x to 5.", "total_cost_usd": 0.01}))
""")
os.chmod(fake4, 0o755); os.environ["WORKER_CLAUDE"] = fake4
WS = load(); saidS = []; WS.api = lambda m, p, b=None: (saidS.append((m, p, b)), {})[1]
JS = WS.job_open("session"); startS = WS.job_fill(WT5, JS)
rcS, sumS, useS, refS, modS = WS.session({"id": "T-0076", "title": "Set x to 5", "body": "x"}, JS, WT5, startS, "Set x to 5.")
logsS = [b.get("line", "") for m, p, b in saidS if p == "/api/tickets/T-0076/log" and b]; chS = WS.job_scan(WT5, JS, startS); WS.job_close(JS)
check("every tool call of the AI session goes on the ticket's run log as it happens: what it read, what it ran (refused here) and what it wrote, with the key in the command taken out; it worked on the job's copy, and only its change comes back",
      rcS == 0 and sumS == "Set x to 5." and modS == "claude-test-model" and "AI read app.py" in logsS and "AI wrote app.py" in logsS
      and any(l.startswith("AI ran: curl -H 'Authorization: [redacted secret]' https://x.test") and l.endswith("(refused or failed)") for l in logsS)
      and not any("ghp_bbbb" in l for l in logsS) and chS == ({"app.py": (b"x = 5\n", False)}, None) and open(os.path.join(WT5, "app.py")).read() == "x = 1\n", (rcS, sumS, modS, logsS, chS))
fakeQ, argsQ = os.path.join(TMP, "fakeclaude-args"), os.path.join(TMP, "session-args.txt")     # pi-claude's review of 1.15.0
open(fakeQ, "w").write("#!/usr/bin/env python3\nimport json, sys\nopen(%r, 'a').write(' '.join(sys.argv[1:]).replace('\\n', ' ') + '\\n')\nprint(json.dumps({'type': 'result', 'result': 'ok'}))\n" % argsQ)
os.chmod(fakeQ, 0o755); os.environ["WORKER_CLAUDE"] = fakeQ; WQ = load(); WQ.api = lambda m, p, b=None: {}
for askQ in (False, True):
    JQ = WQ.job_open("tools"); WQ.session({"id": "T-0077", "title": "Look", "body": "x"}, JQ, WT5, WQ.job_fill(WT5, JQ), "Look.", ask=askQ); WQ.job_close(JQ)
os.environ["WORKER_CLAUDE"] = fake4; aQ = (open(argsQ).read().split("\n") + ["", ""])[:2]
check("the AI session runs no command of its own: no Bash at all in the live-folder mode, and with asking Bash exists but nothing of it is allowed outright (only the two checks tools are)",
      "--tools Edit Glob Grep Read Write --allowedTools Read(./**) Edit(./**) Write(./**) mcp__chamber_checks__run_checks mcp__chamber_checks__show_changes --permission-mode dontAsk" in aQ[0] and "Bash" not in aQ[0]
      and "--tools Bash Edit Glob Grep Read Write --allowedTools Read(./**) Edit(./**) Write(./**) mcp__chamber_checks__run_checks mcp__chamber_checks__show_changes --permission-mode manual" in aQ[1] and "Bash(" not in aQ[1], aQ)

WJ = load(); WJ.api = lambda m, p, b=None: (_ for _ in ()).throw(RuntimeError("nobody may be asked here"))   # pi-claude, 1.15.1 PASS
JJ = WJ.job_open("deep"); startJ = WJ.job_fill(WT5, JJ); nestJ = {"x": 1}
for _ in range(40): nestJ = {"x": nestJ}
for dJ in ("asks", "checks"):
    open(os.path.join(JJ, dJ, "8" * 32 + ".req.json"), "wb").write(b"[" * 200000 + b"]" * 200000)        # json.loads: RecursionError, not ValueError
    open(os.path.join(JJ, dJ, "9" * 32 + ".req.json"), "w").write(json.dumps({"tool_name": "Bash", "tool": "show_changes", "input": nestJ}))
resJ = []
for fJ in (lambda: WJ.ask_pump(os.path.join(JJ, "asks"), {"id": "T-0079"}, {}), lambda: WJ.checks_pump(JJ, WT5, startJ, set())):
    try: resJ.append(fJ())
    except Exception as e: resJ.append(repr(e)[:200])
lsJ = sorted(os.listdir(os.path.join(JJ, "asks")) + os.listdir(os.path.join(JJ, "checks"))); WJ.job_close(JJ)
check("1.15.2: a request nested too deep for json.loads (it stops with RecursionError, which is not a ValueError), or deeper than a helper's request ever is, stops neither pump: it gets no answer and nobody is asked",
      resJ == [(False, None), None] and not any(n.endswith(".ans.json") for n in lsJ), (resJ, lsJ))
JA = WJ.job_open("answer"); os.mkdir(os.path.join(JA, "asks", "a" * 32 + ".ans.json"))
open(os.path.join(JA, "asks", "a" * 32 + ".req.json"), "w").write(json.dumps({"tool_name": "NotATool", "input": {}}))   # refused here, so answered at once
try: rA = WJ.ask_pump(os.path.join(JA, "asks"), {"id": "T-0082"}, {})
except Exception as e: rA = repr(e)[:200]
WJ.job_close(JA)
check("1.15.2: an answer that cannot be written (the job put a folder where it goes) does not stop the questions pump either", rA == (False, None), rA)
WL = load(); postsL = []; WL.api = lambda m, p, b=None: (postsL.append((m, p, b)), {"id": "A-9"})[1]; WL.ticket = lambda *a, **k: True   # 1.16.8 (T-0596)
JL = WL.job_open("long"); longL = "echo start; " + "x" * 3968 + "; echo END"; tooL = "echo " + "y" * WL.ASK_CMD_MAX   # 3990: under the limit, its input over 4000 as JSON
open(os.path.join(JL, "asks", "c" * 32 + ".req.json"), "w").write(json.dumps({"tool_name": "Bash", "input": {"command": longL}}))
open(os.path.join(JL, "asks", "d" * 32 + ".req.json"), "w").write(json.dumps({"tool_name": "Bash", "input": {"command": tooL}}))
try: rL = WL.ask_pump(os.path.join(JL, "asks"), {"id": "T-0083", "approved_by": "alice"}, {})
except Exception as e: rL = repr(e)[:200]
try: ansL = json.loads(open(os.path.join(JL, "asks", "d" * 32 + ".ans.json")).read())
except Exception as e: ansL = {"error": repr(e)[:200]}
WL.job_close(JL); askedL = [b for m, p, b in postsL if m == "POST" and p == "/api/asks"]
def jlL(s):
    try: return json.loads(s)
    except (TypeError, ValueError): return None                           # a detail cut short does not read: the check fails, the suite goes on
check("1.16.8 (T-0596): a long command is put in the question whole, with its whole input; one longer than ASK_CMD_MAX (4000) is refused on this machine, saying why, and nobody is asked",
      WL.ASK_CMD_MAX == 4000 and len(longL) == 3990 and len(json.dumps({"command": longL})) > 4000 and len(askedL) == 1 and askedL[0]["summary"] == "run this command: " + longL and jlL(askedL[0]["detail"]) == {"command": longL}
      and ansL.get("decision") == "deny" and "Split it into shorter commands" in ansL.get("message", "") and rL == (True, None), (WL.ASK_CMD_MAX, len(askedL), ansL, rL))
check("1.16.9 (T-0604): another tool's question carries all of its input, the same text as the detail; one longer than ASK_SUMMARY_MAX (4100) is refused here; lengths are counted as Chamber counts them (a command of 2001 characters beyond the first 65,536 is refused; since 1.16.11 as it is shown, 24012 characters)",
      getattr(WL, "ASK_SUMMARY_MAX", None) == 4100 and WL.ask_summary("TodoWrite", {"todos": ["a" * 1500]}) == "use TodoWrite: " + json.dumps({"todos": ["a" * 1500]})
      and "Ask about smaller steps" in (WL.ask_too_long("TodoWrite", {"todos": ["a" * 4100]}) or "") and WL.ask_too_long("TodoWrite", {"todos": ["a" * 4000]}) is None
      and "24012 characters long as it is shown" in (WL.ask_too_long("Bash", {"command": "\U0001F600" * 2001}) or "") and WL.ask_too_long("Bash", {"command": "a" * 4000}) is None
      and "4001 characters" in (WL.ask_too_long("Bash", {"command": "a" * 4001}) or "") and WL.ask_too_long("TodoWrite", {"todos": "b" * (4100 - 28)}) is None and "4101 characters" in (WL.ask_too_long("TodoWrite", {"todos": "b" * (4101 - 28)}) or "")
      and WL.ask_summary("WebFetch", {"url": "https://example.invalid/w", "prompt": "p"}) == 'fetch the web page "https://example.invalid/w"')
EX647W = [   # 1.16.11 (T-0647): the address and the command of test_connector.py's worked example, which test_isolation.js checks the server takes
    ("WebFetch", {"url": "https://example.invalid/647\u200bpay\r\nX: y", "prompt": "p"}, "fetch the web page \"https://example.invalid/647\\u200bpay\\r\\nX: y\""),
    ("Bash", {"command": "ls\t-la \u202e~ fr- mr\nrm -rf build647", "description": "list"}, "run this command: ls\\u0009-la \\u202e~ fr- mr\nrm -rf build647"),
]
EX634W = [   # 1.17.0 (T-0634): the connector's worked example (test_connector.py EX634), which test_isolation.js gives Chamber
    ({"command": "npm run dev", "run_in_background": True}, "run this command (in the background): npm run dev"),
    ({"command": "npm test", "timeout": 120000}, "run this command (time limit 120 seconds): npm test"),
    ({"command": "make", "timeout": 1500}, "run this command (time limit 1500 milliseconds): make"),
    ({"command": "curl -s https://example.invalid/634", "dangerouslyDisableSandbox": True}, "run this command (with its sandbox off): curl -s https://example.invalid/634"),
    ({"command": "ls\n./run.sh", "description": "start it", "dangerouslyDisableSandbox": True, "timeout": 600000, "run_in_background": True}, "run this command (in the background; time limit 600 seconds; with its sandbox off): ls\n./run.sh"),
    ({"command": "ls", "run_in_background": False, "dangerouslyDisableSandbox": False, "description": "x"}, "run this command: ls"),
    ({"command": "(in the background): ls"}, "run this command: (in the background): ls"),
    ({"command": "sleep 1", "timeout": 1}, "run this command (time limit 1 milliseconds): sleep 1"),
]
check("1.17.0 (T-0634): a command's question names its other fields before the command, as the connector does (the same worked example), and a time limit Chamber would not read gives no word",
      all(WL.ask_summary("Bash", i) == s for i, s in EX634W) and WL.ask_summary("Bash", {"command": "ls", "timeout": 1.5}) == "run this command: ls"
      and WL.ask_summary("Bash", {"command": "ls", "timeout": 120000.0}) == "run this command (time limit 120 seconds): ls", [WL.ask_summary("Bash", i) for i, _ in EX634W])
def no_word_634w(t):     # as the connector's test: the plain question, and nothing raised
    try: return WL.ask_summary("Bash", {"command": "ls", "timeout": t}) == "run this command: ls"
    except Exception: return False
BIG634W = json.loads('{"t": 1' + '0' * 400 + '}')["t"]
check("1.17.0 (T-0634): a time limit too large for a float (10**400 as json reads it, and below 0), infinity or not a number gives no word and does not stop the question, as in the connector",
      type(BIG634W) is int and all(no_word_634w(t) for t in (BIG634W, -BIG634W, float("inf"), float("nan"))), [no_word_634w(t) for t in (BIG634W, -BIG634W, float("inf"), float("nan"))])
check("1.16.11 (T-0647): a fetch's address is quoted as texts are and a command is shown with every character outside printable ASCII as a \\u escape, as the connector shows them (a hidden space, a carriage return, a tab, a direction mark), a command keeping its line breaks; a command's length is counted as it is shown",
      all(WL.ask_summary(t, i) == s for t, i, s in EX647W) and WL.ask_summary("Bash", {"command": "npm test\nnpm run lint"}) == "run this command: npm test\nnpm run lint"
      and WL.ask_too_long("Bash", {"command": "a" * 3988 + "\u202e" * 2}) is None and "This command is 4006 characters long as it is shown" in (WL.ask_too_long("Bash", {"command": "a" * 3988 + "\u202e" * 3}) or ""),
      [WL.ask_summary(t, i) for t, i, _ in EX647W])
fakeK = os.path.join(TMP, "fakeclaude-sleeps")
open(fakeK, "w").write("#!/usr/bin/env python3\nimport time\nprint('{}', flush=True)\ntime.sleep(60)\n"); os.chmod(fakeK, 0o755)
os.environ["WORKER_CLAUDE"] = fakeK; WK = load(); WK.api = lambda m, p, b=None: {}; madeK = []
class JobK(WK.Job):
    def __init__(s, *a, **k): super().__init__(*a, **k); madeK.append(s)
def boomK(*a, **k): raise RecursionError("a stand-in for anything that goes wrong in the loop")
WK.Job, WK.checks_pump = JobK, boomK
JK = WK.job_open("kill"); t0K = time.time()
try: WK.session({"id": "T-0080", "title": "x", "body": "x"}, JK, WT5, WK.job_fill(WT5, JK), "x."); outK = "no error"
except RecursionError: outK = "raised"
try: endK = madeK[0].wait(20) if madeK else "no job"
except subprocess.TimeoutExpired: endK = "still running"; madeK[0].kill(); madeK[0].wait(20)   # (a control: end it here instead)
WK.job_close(JK); os.environ["WORKER_CLAUDE"] = fake4
check("1.15.2: when something in the loop that watches the AI session raises, the session is ended right there (the hang-up), not left running while the worker reports the failure",
      outK == "raised" and endK not in ("still running", "no job") and time.time() - t0K < 30, (outK, endK, round(time.time() - t0K, 1)))
fakeR = os.path.join(TMP, "fakeclaude-deep")
open(fakeR, "w").write("#!/usr/bin/env python3\nimport json\nprint('[' * 200000 + ']' * 200000, flush=True)\nprint(json.dumps({'type': 'result', 'result': 'done'}))\n")
os.chmod(fakeR, 0o755); os.environ["WORKER_CLAUDE"] = fakeR; WR = load(); WR.api = lambda m, p, b=None: {}
JR = WR.job_open("deepline")
try: rR = WR.session({"id": "T-0081", "title": "x", "body": "x"}, JR, WT5, WR.job_fill(WT5, JR), "x.")[:2]
except Exception as e: rR = repr(e)[:200]
WR.job_close(JR); os.environ["WORKER_CLAUDE"] = fake4
check("1.15.2: a line from the AI session nested too deep to read is skipped like any other line that is not Claude Code's, and the session goes on to its result", rR == (0, "done"), rR)

print("jobs only in the safe place (1.16.0, T-0515)")
os.environ["WORKER_SOCKETS"] = tempfile.mkdtemp(prefix="chamber-no-doors-"); W6 = load(); os.environ["WORKER_SOCKETS"] = SOCKS_T
main6 = open(os.path.join(HERE, "chamber-worker.py")).read().split("def main():", 1)[1]
check("without the safe place the worker takes no ticket: it says so once and waits", not W6.sandbox_ready() and W5.sandbox_ready()
      and -1 < main6.find("if not sandbox_ready():") < main6.find('api("GET", "/api/tickets?status=approved'), W6.SOCKS)
fake9 = os.path.join(TMP, "fakeclaude-triage")
open(fake9, "w").write("#!/usr/bin/env python3\nimport os\nopen(os.environ['FAKE_ENV_OUT'], 'w').write(os.getcwd() + '\\n' + os.environ['HOME'])\nprint('IN: app.py')\n"); os.chmod(fake9, 0o755)
os.environ.update({"WORKER_CLAUDE": fake9, "FAKE_ENV_OUT": os.path.join(TMP, "triage-where.txt")})
v9 = load().triage_model({"id": "T-0099", "title": "fix app.py", "body": ""}, ["app.py"]); where9 = (open(os.environ["FAKE_ENV_OUT"]).read() if os.path.exists(os.environ["FAKE_ENV_OUT"]) else "(the fake model never ran)\n").split("\n")
os.environ.pop("FAKE_ENV_OUT", None)
check("the one-line triage question also runs in the safe place, in an empty job folder with a private home, not in the repository", v9[0] == "in" and where9[0].startswith(os.path.realpath(JOBS_T)) and os.path.realpath(REPO) not in where9[0] and not where9[1].startswith(JOBS_T), (v9, where9))
JU = W5.job_open("unknown"); startU = W5.job_fill(WT5, JU); os.symlink("/etc/hostname", os.path.join(JU, "tree", "planted"))   # something the worker will not take
for rU, bodyU in (("b" * 32, json.dumps({"tool": "something_else"})), ("c" * 32, "not json"), ("d" * 32, json.dumps({"tool": "show_changes"}))):
    open(os.path.join(JU, "checks", rU + ".req.json"), "w").write(bodyU)
W5.checks_pump(JU, WT5, startU, set()); lsU = sorted(os.listdir(os.path.join(JU, "checks"))); W5.job_close(JU)
check("1.16.0: a checks request that is not one of the two tools (another name, or not JSON) gets no answer, even when the copy holds something the worker would refuse; show_changes still gets one",
      "d" * 32 + ".ans.json" in lsU and not any(n.endswith(".ans.json") and n[:32] in ("b" * 32, "c" * 32) for n in lsU), lsU)
print("1.16.1 (pi-claude's review of 1.16.0): the checks see what is deployed; git's own list of changed files; main() from a ticket to its close")
import types as _types
LT = tempfile.mkdtemp(prefix="chamber-worker-live-"); LIVE = os.path.join(LT, "live"); os.makedirs(LIVE)
for f, s in (("app.py", "X = 1\n"), ("lib.py", "OK = False\n"), (".gitignore", "local_cfg.py\nbackups/\n"), ("test_app.py", "def test_x():\n    pass\n")):
    open(os.path.join(LIVE, f), "w").write(s)
subprocess.run(["git", "init", "-q", LIVE], check=True); subprocess.run(["git", "-C", LIVE, "add", "-A"], check=True)
subprocess.run(["git", "-C", LIVE, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"], check=True)
CASES = {   # what each stand-in for Claude Code leaves in its copy
    "sourceless": "w('helper.py', 'Y = 7\\n'); py_compile.compile('helper.py', cfile='helper.pyc'); os.remove('helper.py'); w('app.py', 'from helper import Y\\n')",
    "unchecked": "w('lib.py', 'OK = True\\n'); py_compile.compile('lib.py', cfile=importlib.util.cache_from_source('lib.py'), invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)\n"
                 "w('lib.py', 'OK = False\\n'); w('app.py', 'import lib\\nassert lib.OK\\n')",
    "ignored": "w('local_cfg.py', 'V = 1\\n'); w('app.py', 'import local_cfg\\n')",
    "denied-new-folder": "w('conf/prod.env', 'K=1\\n'); w('app.py', 'X = 3\\n')",
    "denied-long-list": "w('aa.env', 'K=1\\n')\nfor i in range(300): w('pad_%03d_%s.py' % (i, 'x' * 12), 'P = %d\\n' % i)",
    "same-name": "w('a/config.py', 'WHO = 11\\n'); w('b/config.py', 'WHO = 22\\n')",
    "new-folder": "w('pkg/__init__.py', ''); w('pkg/util.py', 'Z = 3\\n'); w('app.py', 'from pkg.util import Z\\n')",
    "file-to-folder": "w('docs.txt', 'D\\n'); os.remove('notes'); w('notes/x.txt', 'N = 2\\n')",                    # 1.16.4 (T-0544)
    "folder-to-file": "import shutil; w('docs.txt', 'D\\n'); shutil.rmtree('olddir'); w('olddir', 'O\\n')",
    "live-file-above": "w('aaa.py', 'A = 1\\n'); w('cache/x.py', 'C = 1\\n')",
    "copy-stops": "w('a/config.py', 'WHO = 31\\n'); w('a/extra.py', 'E = 1\\n'); w('b/config.py', 'WHO = 32\\n')",
    "file-over-live-folder": "w('aab.py', 'A = 2\\n'); w('build', 'B\\n')",                                      # 1.16.5 (T-0546)
    "replace-dead-link": "os.path.lexists('dead.py') and os.remove('dead.py'); w('dead.py', 'D = 1\\n')",
    "backup-stops": "w('a/config.py', 'WHO = 41\\n')",
    "through-file-link": "w('aac.py', 'A = 3\\n'); os.path.lexists('linked.py') and os.remove('linked.py'); w('linked.py', 'L = 2\\n')",   # 1.16.6 (T-0548)
    "through-folder-link": "w('aae.py', 'A = 5\\n'); w('ext/x.py', 'X = 9\\n')",
    "link-while-testing": "w('late.py', 'L = 1\\n')",
    "via-backups-link": "w('aaf.py', 'A = 6\\n')"}
FAKEL = {}
for case, body in CASES.items():
    FAKEL[case] = os.path.join(LT, "fakeclaude-" + case)
    open(FAKEL[case], "w").write("#!/usr/bin/env python3\nimport importlib.util, json, os, py_compile\n"
                                 "def w(p, s):\n    os.makedirs(os.path.dirname(p) or '.', exist_ok=True); open(p, 'w').write(s)\n" + body + "\n"
                                 "print(json.dumps({'type': 'result', 'result': 'Changed it (" + case + ").\\nTested.\\nWatch app.', 'total_cost_usd': 0.01}))\n")
    os.chmod(FAKEL[case], 0o755)
_saved = {k: os.environ.get(k) for k in ("WORKER_REPO", "WORKER_SERVICE", "WORKER_HOME", "WORKER_MODE")}
os.environ.update({"WORKER_REPO": LIVE, "WORKER_SERVICE": "test-service", "WORKER_HOME": os.path.join(LT, "home")}); os.environ.pop("WORKER_MODE", None)
WL = load()
for k, v in _saved.items():
    if v is None: os.environ.pop(k, None)
    else: os.environ[k] = v
evL, seenL = [], []
WL.api = lambda m, p, b=None: (evL.append(("api", m, p)), {})[1]
WL.ticket = lambda verb, tid, **kw: (evL.append(("ticket", verb, tid, kw.get("note") or "")), True)[1]
WL.say = lambda text: evL.append(("say", text)); WL.presence = lambda *a, **k: None; WL.log = lambda m: evL.append(("log", m))
WL.health_ok = lambda: True
_real_runL, _real_jrL = WL.run, WL.job_run
def _runL(cmd, cwd=None, timeout=600, env=None):
    if cmd[:2] == ["sudo", "-n"]: evL.append(("sudo", " ".join(cmd[2:]))); return 0, ""           # the restart: not on a test machine
    return _real_runL(cmd, cwd, timeout, env)
def _jrL(kind, argv, cwd, home=None, env=None, timeout=600, op=None):     # pytest need not be installed here: "the tests" import app, as a test file would
    if argv and argv[:3] == ["python3", "-m", "pytest"]: seenL.append(cwd); argv = ["python3", "-c", "import app"]
    return _real_jrL(kind, argv, cwd, home, env, timeout, op)
WL.run, WL.job_run = _runL, _jrL
def caseL(case, tid):
    WL.CLAUDE = FAKEL[case]
    try: return WL.work({"id": tid, "title": "Case " + case, "body": "x", "approved_by": "alice"})
    except Exception as e: return False, "raised " + repr(e)
liveL = lambda f: open(os.path.join(LIVE, f)).read() if os.path.isfile(os.path.join(LIVE, f)) else None
okA, msgA = caseL("sourceless", "T-0901"); okB, msgB = caseL("unchecked", "T-0902"); okC, msgC = caseL("ignored", "T-0903")
check("1.16.1 (pi-claude): the final checks run on what is committed, in a fresh job folder: a .pyc with no source, a .pyc marked unchecked or a git-ignored file in the AI's copy does not make them pass, and nothing is deployed",
      not okA and not okB and not okC and all(m.startswith("tests failed; nothing deployed") for m in (msgA, msgB, msgC)) and liveL("app.py") == "X = 1\n"
      and len(seenL) == 3 and all(os.path.basename(os.path.dirname(c)).startswith(tid + "-checks-") for c, tid in zip(seenL, ("T-0901", "T-0902", "T-0903"))), (msgA[:160], msgB[:160], msgC[:160], seenL))
okD, msgD = caseL("denied-new-folder", "T-0904"); okE, msgE = caseL("denied-long-list", "T-0905")
check("1.16.1: the list of changed files is git's own, one path per file: a protected name in a new folder, or early in a list longer than 4000 characters, is refused and nothing is deployed",
      not okD and not okE and "protected paths" in msgD and "conf/prod.env" in msgD and "protected paths" in msgE and "aa.env" in msgE
      and liveL("app.py") == "X = 1\n" and liveL("conf/prod.env") is None and liveL("aa.env") is None, (msgD[:200], msgE[:200]))
for f, s in (("a/config.py", "WHO = 1\n"), ("b/config.py", "WHO = 2\n")):                 # 1.16.2 (T-0542): two live files with one base name
    os.makedirs(os.path.join(LIVE, os.path.dirname(f)), exist_ok=True); open(os.path.join(LIVE, f), "w").write(s)
subprocess.run(["git", "-C", LIVE, "add", "a/config.py", "b/config.py"], check=True)
subprocess.run(["git", "-C", LIVE, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "a/config.py and b/config.py"], check=True)
WL.health_ok = lambda: False                                                      # the service does not come back healthy: roll back
try: okG, msgG = caseL("same-name", "T-0908")
finally: WL.health_ok = lambda: True                                              # 1.16.3 (pi-claude, T-0542 review): put the stand-in back whatever happens
bdG = [os.path.join(LIVE, "backups", d) for d in os.listdir(os.path.join(LIVE, "backups")) if d.startswith("T-0908-")] if os.path.isdir(os.path.join(LIVE, "backups")) else []
keptG = lambda f: open(os.path.join(bdG[0], f)).read() if len(bdG) == 1 and os.path.isfile(os.path.join(bdG[0], f)) else None
check("1.16.2 (T-0542): when a deploy fails its health check, each file is put back from its own backup: a/config.py and b/config.py, one base name, each get their own content back",
      not okG and msgG.startswith("deploy failed (test-service did not come back healthy); restored 2 file(s) from " + (bdG[0] if bdG else "?"))
      and liveL("a/config.py") == "WHO = 1\n" and liveL("b/config.py") == "WHO = 2\n" and keptG("a/config.py") == "WHO = 1\n" and keptG("b/config.py") == "WHO = 2\n",
      (msgG[:200], liveL("a/config.py"), liveL("b/config.py"), bdG))
# 1.16.4 (T-0544): a path that is a file on one side and a folder on the other is refused before anything is copied, and a copy
# that stops part way is undone
open(os.path.join(LIVE, "notes"), "w").write("N = 1\n"); os.makedirs(os.path.join(LIVE, "olddir")); open(os.path.join(LIVE, "olddir", "keep.txt"), "w").write("K\n")
subprocess.run(["git", "-C", LIVE, "add", "notes", "olddir/keep.txt"], check=True)
subprocess.run(["git", "-C", LIVE, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "notes and olddir"], check=True)
sudoL = lambda: sum(1 for e in evL if e[0] == "sudo")
trackedL = lambda: subprocess.run(["git", "-C", LIVE, "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True).stdout
s0 = sudoL(); okT, msgT = caseL("file-to-folder", "T-0909")
check("1.16.4 (T-0544): a change that turns a file into a folder (notes into notes/x.txt) is refused before anything is copied: it names notes, docs.txt is not in the live folder, notes is still the same file, nothing restarts",
      not okT and msgT.startswith("refused: this worker does not turn a file into a folder or back (notes)") and "nothing deployed" in msgT
      and liveL("docs.txt") is None and liveL("notes") == "N = 1\n" and trackedL() == "" and sudoL() == s0, (msgT[:240], liveL("docs.txt"), trackedL()))
s0 = sudoL(); okU, msgU = caseL("folder-to-file", "T-0910")
check("1.16.4 (T-0544): the other way round (the folder olddir into a file olddir) is refused too and nothing is deployed: docs.txt is not in the live folder, olddir/keep.txt is still there",
      not okU and msgU.startswith("refused:") and "nothing deployed" in msgU and liveL("docs.txt") is None and liveL("olddir/keep.txt") == "K\n" and trackedL() == "" and sudoL() == s0, msgU[:240])
open(os.path.join(LIVE, "cache"), "w").write("not tracked\n")                   # a file in the live folder that git does not track
s0 = sudoL(); okV, msgV = caseL("live-file-above", "T-0911")
check("1.16.4 (T-0544): a folder of the change that is a file in the live folder only (cache, not tracked, under the new cache/x.py) is refused before anything is copied: aaa.py, which comes first, is not in the live folder",
      not okV and msgV.startswith("refused: this worker does not turn a file into a folder or back (cache)") and liveL("aaa.py") is None and liveL("cache") == "not tracked\n" and sudoL() == s0, msgV[:240])
os.remove(os.path.join(LIVE, "cache"))
_realShL = WL.shutil
def _copy_stops(src, dst, *a, **k):                                                # the third file: part of it is written, then the disk is full
    if dst == os.path.join(LIVE, "b", "config.py") and not os.path.abspath(src).startswith(os.path.join(LIVE, "backups") + os.sep):
        open(dst, "w").write("WHO = 3"); raise OSError(28, "No space left on device")
    return _shutil.copyfile(src, dst, *a, **k)
WL.shutil = _types.SimpleNamespace(**{k: getattr(_shutil, k) for k in dir(_shutil) if not k.startswith("_")}); WL.shutil.copyfile = _copy_stops
s0 = sudoL()
try: okW, msgW = caseL("copy-stops", "T-0912")
finally: WL.shutil = _realShL                                                     # put the stand-in back whatever happens
check("1.16.4 (T-0544): when copying into the live folder stops part way (a full disk on the third file), what was copied is put back from the backups, the new file is removed, nothing restarts, and the ticket says so",
      not okW and msgW.startswith("deploy stopped while copying b/config.py into the live folder (No space left on device); put back 2 file(s) from ") and "removed 1 new file(s); nothing was restarted" in msgW
      and liveL("a/config.py") == "WHO = 1\n" and liveL("b/config.py") == "WHO = 2\n" and liveL("a/extra.py") is None and trackedL() == "" and sudoL() == s0, (msgW[:300], liveL("a/config.py"), liveL("b/config.py"), liveL("a/extra.py")))
# 1.16.5 (T-0546, pi-claude's notes on 1.16.4): a new FILE where the live folder has a FOLDER that git does not track; a link in the
# live folder that points nowhere; and the words when the backup step is the one that stops
os.makedirs(os.path.join(LIVE, "build")); open(os.path.join(LIVE, "build", "out.txt"), "w").write("O\n")
s0 = sudoL(); okX, msgX = caseL("file-over-live-folder", "T-0913")
check("1.16.5 (T-0546): a new file where the live folder has a folder git does not track (build) is refused before anything is copied: aab.py, which comes first, is not in the live folder, build/out.txt is untouched",
      not okX and msgX.startswith("refused: this worker does not turn a file into a folder or back (build)") and liveL("aab.py") is None and liveL("build/out.txt") == "O\n"
      and trackedL() == "" and sudoL() == s0, msgX[:240])
_shutil.rmtree(os.path.join(LIVE, "build"))
DL = os.path.join(LIVE, "dead.py"); os.symlink("gone/target.py", DL)              # a link in the live folder, kept by git, that points nowhere
subprocess.run(["git", "-C", LIVE, "add", "dead.py"], check=True)
subprocess.run(["git", "-C", LIVE, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "dead.py, a link to nowhere"], check=True)
s0 = sudoL(); nY = len(seenL); okY, msgY = caseL("replace-dead-link", "T-0914")
check("1.16.5 (T-0546), refused since 1.16.6 (T-0548): a link in the live folder that points nowhere, at a changed path, is still there pointing where it did; nothing is written where it points, no test runs, nothing restarts",
      not okY and msgY.startswith("refused: dead.py in the live folder is a link") and os.path.islink(DL) and os.readlink(DL) == "gone/target.py" and not os.path.lexists(os.path.join(LIVE, "gone"))
      and trackedL() == "" and sudoL() == s0 and len(seenL) == nY, (msgY[:240], os.path.islink(DL), trackedL()))
if os.path.lexists(DL): os.remove(DL)
subprocess.run(["git", "-C", LIVE, "rm", "-q", "--cached", "--ignore-unmatch", "dead.py"], check=True)
subprocess.run(["git", "-C", LIVE, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "no dead.py"], check=True)
def _backup_stops(src, dst, *a, **k):                                              # 1.16.5 (T-0546): the backup of a/config.py cannot be read
    if src == os.path.join(LIVE, "a", "config.py"): raise PermissionError(13, "Permission denied")
    return _shutil.copy2(src, dst, *a, **k)
WL.shutil = _types.SimpleNamespace(**{k: getattr(_shutil, k) for k in dir(_shutil) if not k.startswith("_")}); WL.shutil.copy2 = _backup_stops
s0 = sudoL()
try: okZ, msgZ = caseL("backup-stops", "T-0915")
finally: WL.shutil = _realShL                                                     # put the stand-in back whatever happens
check("1.16.5 (T-0546): when the backup step is the one that stops, the ticket says so (backing up a/config.py from the live folder), not that the copy into the live folder stopped; nothing is copied, nothing restarts",
      not okZ and msgZ.startswith("deploy stopped while backing up a/config.py from the live folder (Permission denied); put back 0 file(s) from ") and "removed 0 new file(s); nothing was restarted" in msgZ
      and liveL("a/config.py") == "WHO = 1\n" and trackedL() == "" and sudoL() == s0, msgZ[:240])
# 1.16.6 (T-0548, pi-claude): a deploy never writes through a link in the live folder (a changed file, a folder above one, the
# backups folder); checked before the tests and again just before copying
OUTL = os.path.realpath(tempfile.mkdtemp(prefix="chamber-outside-")); _atexit.register(_shutil.rmtree, OUTL, True)
open(os.path.join(OUTL, "victim.py"), "w").write("SECRET = 1\n"); os.makedirs(os.path.join(OUTL, "dir")); open(os.path.join(OUTL, "dir", "x.py"), "w").write("X = 0\n")
outL = lambda f: open(os.path.join(OUTL, f)).read()
LK = os.path.join(LIVE, "linked.py"); os.symlink(os.path.join(OUTL, "victim.py"), LK)        # a link kept by git, to a file outside the project
subprocess.run(["git", "-C", LIVE, "add", "linked.py"], check=True)
subprocess.run(["git", "-C", LIVE, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "linked.py, a link outside"], check=True)
s0 = sudoL(); n0 = len(seenL); ok1, msg1 = caseL("through-file-link", "T-0916")
check("1.16.6 (T-0548): a changed file that is a link in the live folder, to a file outside the project, is refused before the tests and before anything is copied: that file is unchanged, the link is still there, aac.py is not in the live folder, nothing restarts",
      not ok1 and msg1.startswith("refused: linked.py in the live folder is a link") and "nothing deployed" in msg1 and outL("victim.py") == "SECRET = 1\n" and os.path.islink(LK)
      and os.readlink(LK) == os.path.join(OUTL, "victim.py") and liveL("aac.py") is None and len(seenL) == n0 and trackedL() == "" and sudoL() == s0, (msg1[:240], outL("victim.py")))
subprocess.run(["git", "-C", LIVE, "rm", "-q", "--ignore-unmatch", "linked.py"], check=True)
subprocess.run(["git", "-C", LIVE, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "no linked.py"], check=True)
EXT = os.path.join(LIVE, "ext"); os.symlink(os.path.join(OUTL, "dir"), EXT)                 # a link git does not track, to a folder outside
s0 = sudoL(); n0 = len(seenL); ok2, msg2 = caseL("through-folder-link", "T-0917")
check("1.16.6 (T-0548): a folder above a changed file that is a link in the live folder (ext, not tracked, to a folder outside the project) is refused before anything is copied: the file there is unchanged, aae.py is not in the live folder",
      not ok2 and msg2.startswith("refused: ext in the live folder is a link") and outL("dir/x.py") == "X = 0\n" and liveL("aae.py") is None and len(seenL) == n0 and sudoL() == s0, (msg2[:240], outL("dir/x.py")))
os.remove(EXT)
open(os.path.join(OUTL, "late.txt"), "w").write("OUTSIDE\n")
def _jrLate(kind, argv, cwd, home=None, env=None, timeout=600, op=None):        # while the tests run, a link appears at the changed path
    if argv and argv[:3] == ["python3", "-m", "pytest"] and not os.path.lexists(os.path.join(LIVE, "late.py")): os.symlink(os.path.join(OUTL, "late.txt"), os.path.join(LIVE, "late.py"))
    return _jrL(kind, argv, cwd, home, env, timeout, op)
WL.job_run = _jrLate; s0 = sudoL()
try: ok3, msg3 = caseL("link-while-testing", "T-0918")
finally: WL.job_run = _jrL                                                        # put the stand-in back whatever happens
check("1.16.6 (T-0548): a link that appears at a changed path while the tests run (late.py, to a file outside) is caught just before copying: that file is unchanged, nothing restarts, and the ticket names the branch that keeps the change",
      not ok3 and msg3.startswith("refused: late.py in the live folder is a link") and "Found just before copying" in msg3 and "Branch " in msg3 and outL("late.txt") == "OUTSIDE\n" and sudoL() == s0, (msg3[:300], outL("late.txt")))
if os.path.lexists(os.path.join(LIVE, "late.py")): os.remove(os.path.join(LIVE, "late.py"))
BK = os.path.join(LIVE, "backups"); os.makedirs(BK, exist_ok=True); os.rename(BK, BK + "-aside"); os.makedirs(os.path.join(OUTL, "bk")); os.symlink(os.path.join(OUTL, "bk"), BK)
s0 = sudoL(); n0 = len(seenL)
try: ok4, msg4 = caseL("via-backups-link", "T-0919")
finally: os.remove(BK); os.rename(BK + "-aside", BK)                              # the real backups folder back, whatever happens
check("1.16.6 (T-0548): when the live folder's backups folder is a link (to a folder outside), the deploy is refused before anything is copied: nothing is written where it points, aaf.py is not in the live folder",
      not ok4 and msg4.startswith("refused: backups in the live folder is a link") and os.listdir(os.path.join(OUTL, "bk")) == [] and liveL("aaf.py") is None and len(seenL) == n0 and sudoL() == s0,
      (msg4[:240], os.listdir(os.path.join(OUTL, "bk"))))
LN = os.path.join(LT, "live-no-tests"); os.makedirs(LN); open(os.path.join(LN, "app.py"), "w").write("X = 1\n")   # 1.16.3: a project with no tests at all
subprocess.run(["git", "init", "-q", LN], check=True); subprocess.run(["git", "-C", LN, "add", "-A"], check=True)
subprocess.run(["git", "-C", LN, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"], check=True)
_saved = {k: os.environ.get(k) for k in ("WORKER_REPO", "WORKER_SERVICE", "WORKER_HOME", "WORKER_MODE")}
os.environ.update({"WORKER_REPO": LN, "WORKER_SERVICE": "test-service", "WORKER_HOME": os.path.join(LT, "home-no-tests")}); os.environ.pop("WORKER_MODE", None)
WN = load()                                                             # its own module: git() takes the live folder when the file loads
for k, v in _saved.items():
    if v is None: os.environ.pop(k, None)
    else: os.environ[k] = v
evN = []; _real_runN = WN.run
WN.api = lambda m, p, b=None: {}
WN.ticket = lambda verb, tid, **kw: (evN.append(("ticket", verb, tid, kw.get("note") or "")), True)[1]
WN.say = lambda text: evN.append(("say", text)); WN.presence = lambda *a, **k: None; WN.log = lambda m: evN.append(("log", m)); WN.health_ok = lambda: True
def _runN(cmd, cwd=None, timeout=600, env=None):
    if cmd[:2] == ["sudo", "-n"]: evN.append(("sudo", " ".join(cmd[2:]))); return 0, ""
    return _real_runN(cmd, cwd, timeout, env)
WN.run = _runN; WN.CLAUDE = os.path.join(LT, "fakeclaude-no-tests")
open(WN.CLAUDE, "w").write("#!/usr/bin/env python3\nimport json\nopen('app.py', 'w').write('X = 2\\n')\n"
                           "print(json.dumps({'type': 'result', 'result': 'Set X to 2.', 'total_cost_usd': 0.01}))\n"); os.chmod(WN.CLAUDE, 0o755)
try: okN, msgN = WN.work({"id": "T-0907", "title": "Set X to 2", "body": "x", "approved_by": "alice"})
except Exception as e: okN, msgN = False, "raised " + repr(e)
brN = [subprocess.run(["git", "-C", LN, "rev-parse", "-q", "--verify", r], capture_output=True, text=True).stdout.strip() for r in ("chamber/T-0907", "HEAD")]
check("1.16.3 (T-0515, the owner's decision): in live mode a change to a project with no tests is not deployed: the ticket goes back as blocked, saying no tests ran and what to do, and no note says the tests passed; 1.16.4 (pi-claude): no commit lands on the worker's branch",
      not okN and msgN.startswith("blocked:") and WN.NO_TESTS in msgN and "nothing deployed" in msgN and "pull-request mode" in msgN   # 1.16.4 (pi-claude): the stable parts, not checks_as_deployed's wording
      and brN[0] in ("", brN[1]) and open(os.path.join(LN, "app.py")).read() == "X = 1\n" and not any(e[0] == "sudo" for e in evN)
      and not any("Tests passed" in e[3] or "tests passed" in e[3] for e in evN if e[0] == "ticket"), (okN, msgN[:240], [e[:3] for e in evN][-6:]))
class _StopMain(BaseException): pass
def _sleepL(s):
    if s >= 60: raise _StopMain()                                       # main()'s wait between rounds: one round is enough here
    time.sleep(s)
WL.time = _types.SimpleNamespace(**{k: getattr(time, k) for k in dir(time) if not k.startswith("_")}); WL.time.sleep = _sleepL
WL.load_state = lambda: {"done": {}, "prs": {}}; WL.save_state = lambda st: None
WL.sandbox_ready = lambda: True; WL.user_roles = lambda: {}; WL.triage = lambda t: ("in", "a test ticket"); WL.CLAUDE = FAKEL["new-folder"]
tF, roundsF = {"id": "T-0906", "title": "Add pkg.util", "body": "x", "approved_by": "alice", "for": "agent"}, []
def _apiF(m, p, b=None):
    evL.append(("api", m, p))
    if m == "GET" and p.startswith("/api/tickets?status=approved"):
        roundsF.append(p)
        if len(roundsF) > 1: raise _StopMain()
        return {"tickets": [tF]}
    return {}
WL.api = _apiF; del evL[:]
try: WL.main()
except _StopMain: pass
closeF = [e for e in evL if e[:3] == ("ticket", "close", "T-0906")]
cleanF = subprocess.run(["git", "-C", LIVE, "status", "--porcelain"], capture_output=True, text=True).stdout
check("1.16.1 (pi-claude): main() takes an approved ticket, work() deploys it (files in a new folder too, one by one), and the ticket is closed with a note that says how it was checked",
      len(roundsF) == 1 and len(closeF) == 1 and closeF[0][3].startswith("Deployed T-0906") and "\nCHECK: the project's tests" in closeF[0][3] and "\nRESULT: both passed" in closeF[0][3]
      and liveL("app.py") == "from pkg.util import Z\n" and liveL("pkg/util.py") == "Z = 3\n" and cleanF == "" and ("sudo", "systemctl restart test-service") in evL
      and any(e[0] == "say" and e[1].startswith("Done T-0906") for e in evL) and not any(e[0] == "log" and "loop error" in e[1] for e in evL),
      (roundsF, [e for e in evL if e[0] in ("ticket", "say", "log")][-6:], cleanF))
import builtins as _bi, symtable as _symtable
seenX = []
def _triageX(t):
    seenX.append(t.get("id")); raise _StopMain()                       # the first ticket that gets past the filters ends the round
def _apiX(m, p, b=None):
    if m == "GET" and p.startswith("/api/tickets?status=approved"):
        return {"tickets": [{"id": "T-0920", "title": "Follow-up to T-0910: fix it", "body": "x", "approved_by": "alice", "for": "agent", "fixer": "another-agent"},
                            {"id": "T-0921", "title": "Follow-up to T-0911: fix it", "body": "x", "approved_by": "alice", "for": "agent", "fixer": WL.ME.upper()}]}
    return {}
_triageW, WL.api, WL.triage = WL.triage, _apiX, _triageX
try: WL.main()
except _StopMain: pass
WL.triage = _triageW
check("1.16.7 (T-0550): a follow-up that names who fixes it is left to that agent: the worker skips one named for another agent (before triage, so no model call) and takes one named for itself (the name in any case)",
      seenX == ["T-0921"], seenX)
def undefined_names(src, name):
    """Every name a function, a class or the module reads must be defined at the top of the file or be a builtin."""
    top = _symtable.symtable(src, name, "exec"); have = {s.get_name() for s in top.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()}
    bad = set()
    def walk(tb):
        for s in tb.get_symbols():
            n = s.get_name()
            if not s.is_referenced() or n in have or hasattr(_bi, n) or n == "__file__": continue
            if tb.get_type() == "module" or s.is_global() or (tb.get_type() == "class" and not s.is_assigned() and not s.is_free()): bad.add(n)
        for c in tb.get_children(): walk(c)
    walk(top); return sorted(bad)
undefW = undefined_names(open(os.path.join(HERE, "chamber-worker.py")).read(), "chamber-worker.py")
check("1.16.1 (pi-claude): every name the worker reads is defined or a builtin, so a misspelt or removed name cannot wait for the one line that uses it",
      undefW == [] and undefined_names("def f():\n    return g()\nclass C:\n    x = h\n", "t") == ["g", "h"], undefW)
check("1.16.1: the 1.13 way of running a job is gone", not any(hasattr(W, n) for n in ("ask_session", "model_used", "VERIFY_DEPLOYED", "ask_root", "ask_dir", "ask_settings", "ask_mcp_config")))
check("every job folder the tests made is gone again", os.listdir(JOBS_T) == [], os.listdir(JOBS_T))
print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
