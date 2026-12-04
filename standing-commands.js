// standing-commands.js: which commands a standing OK may cover (T-0461).
//
// An agent that may ask a person ("May I run this command?") waits for a tap each time, also for a look that changes
// nothing. Someone who may approve can say once, in advance: this agent may run this command without a question.
// The server then decides, each time, whether a command is covered. This file is that decision: plain functions,
// no files, no network, so every rule can be tested by itself (test_isolation.js, the T-0461 block).
//
// What Chamber can check, and what it cannot. It cannot know what a program does. It checks the TEXT of the command:
//   1. Shape. A covered command is one program followed by plain words: letters, digits and _ - . / : = , @ + % ~ only.
//      Anything a shell treats specially (quotes, | ; & < > $ ` ( ) { } [ ] * ? ! # \ or a line break) is never
//      covered, so there is no second command, no redirect into a file and no substitution to reason about.
//   2. Programs that change things, run other programs or code, or send data away are refused by name (DENY), also
//      under a name with a version or a variant on its end (perl5.36, vim.tiny, nc.openbsd).
//   3. Programs with many commands (git, systemctl, docker, ...) are covered only for the commands listed here as
//      reading (TABLE). A program of that kind with no list here is refused.
//   4. "Starts with": the fixed start has to say which command it is (two words, unless the program is a known
//      reader such as ls), and what follows may only be plain words that are not options (no leading - or +), so
//      nobody can add --output or -delete to a command a person allowed.
//      Two kinds of program are covered only as an EXACT command, because with a start the agent would pick the
//      argument: programs that print what is inside files (cat, head, tail, grep, sort, git diff ...), which would
//      then read any file their user can read, far beyond what was attached to the agent; and programs that reach
//      the network (curl, dig, ping, gh, npm view ...), which would then carry any text to an outside server.
//      The list of such programs cannot be complete. So for a tool this file does not know (not a script of the
//      owner's), the words after a fixed start may not be a path either: a file printer nobody listed can then
//      be pointed only at a name in the folder it runs in, not at any file on the machine.
//   5. A word that names a file which usually holds keys or passwords is never covered (NEVER).
// Everything else (the owner's own script, a tool this file has never heard of) is covered only because a person
// ticked "I have checked that this only reads". When a check is unsure the answer is no, and the question goes to a
// person as before. A no here never blocks the agent: it only means a person is asked.
//
// Not checked, and said so in the app: what the program itself does, and whether the agent can change the script or a
// file the command reads. The OK is for the text of the command.
//
// SPDX-License-Identifier: FSL-1.1-ALv2
// Copyright (C) 2026 GhostPort Technologies
'use strict';

const MAX_LEN = 300, MAX_WORDS = 40;
const WORD_RE = /^[A-Za-z0-9_.\/:=,@+%~-]+$/;
const set = s => new Set(s.split(/\s+/).filter(Boolean));

// ── refused by name, with the reason a person reads ─────────────────────────────────────────────────────────────────
const DENY = [
  ['changes or removes files, settings or running programs', set(`rm rmdir mv cp ln install mkdir mkfifo mknod touch truncate
    shred dd tee chmod chown chgrp chattr setfacl kill killall pkill skill reboot shutdown halt poweroff init telinit mount umount
    swapon swapoff mkswap fdisk sfdisk parted wipefs losetup crontab at batch useradd userdel usermod adduser deluser groupadd
    groupdel groupmod passwd chpasswd chsh chfn gpasswd visudo iptables ip6tables iptables-restore ip6tables-restore nft ufw
    firewall-cmd wg wg-quick sysctl modprobe insmod rmmod depmod update-grub grub-install tar zip unzip gzip gunzip bzip2
    bunzip2 xz unxz zstd unzstd 7z 7za rar unrar cpio patch sed ed ex vi vim nvim nano emacs pico joe split csplit uniq xxd
    sponge rename fallocate logrotate ssh-add ssh-keygen ssh-copy-id del erase rd ren copy xcopy robocopy move format reg sc net
    taskkill schtasks diskutil defaults launchctl gcc g++ cc clang rustc javac logger hwclock ntpdate setcap setfattr chcon
    ldconfig tune2fs e2fsck mke2fs resize2fs hdparm cryptsetup mdadm efibootmgr kexec lz4 lzma lzop compress uncompress pigz
    renice ifup ifdown convert mogrify ffmpeg`)],
  ['changes where or how later commands run', set(`cd pushd popd chdir umask ulimit alias unalias unset trap shopt bind hash enable
    wait fg bg jobs disown exit logout return`)],
  ['runs other programs or code', set(`sudo su doas pkexec runuser chroot unshare nsenter env xargs nohup time timeout watch nice
    ionice stdbuf setsid strace ltrace gdb lldb valgrind perf script expect parallel flock eval exec source command builtin .
    zsh dash ksh fish csh tcsh pypy pypy3 perl ruby deno bun php lua tclsh wish r rscript julia java scala groovy awk gawk
    mawk nawk osascript powershell pwsh cmd wsl start busybox toybox make cmake ninja bazel tox pytest jest mocha vitest phpunit
    rspec claude codex gemini qwen aider cursor-agent ash rbash mksh ksh93 yash elvish nu xonsh chrt taskset numactl setpriv
    capsh fakeroot firejail bwrap systemd-inhibit dbus-run-session xvfb-run unbuffer entr gosu su-exec sg newgrp ssh-agent
    setarch prlimit uvx ldd m4 dc pandoc tcpdump tshark gnuplot octave ghci erl elixir iex ocaml swift dart kotlin clojure
    racket guile sbcl luajit php-cgi php-fpm bash-static`)],
  ['sends or fetches data over the network', set(`ssh scp sftp rsync nc ncat netcat socat telnet ftp tftp wget aria2c lftp
    rclone s3cmd mail mailx sendmail mutt msmtp swaks nmap masscan http https xh curlie mosh autossh sshpass plink smbclient
    iperf iperf3 xmllint xmlstarlet xsltproc`)],
  ['opens a program that a person steers', set(`less more most man info top htop btop atop iotop screen tmux byobu mc ranger
    lynx w3m links elinks view vimdiff rvim gvim micro hx kak emacsclient open xdg-open`)],
  ['talks to a database or a key store', set(`sqlite3 psql mysql mysqldump mariadb redis-cli mongo mongosh mongodump pg_dump
    pg_restore cqlsh influx etcdctl consul vault gpg age pass gopass secret-tool keyctl security op bw`)],
  ['prints the environment, where keys and passwords live', set(`printenv set export declare typeset compgen history`)],
  ['reads or sets the clipboard, where passwords pass through', set(`pbpaste pbcopy xclip xsel wl-paste wl-copy`)],
  ['has many commands, and Chamber has no list of the ones that only read', set(`apt-get apt-mark apt-key aptitude dnf yum zypper
    pacman apk brew port snap flatpak nix nix-env gem bundle bundler rake composer cargo rustup go gradle gradlew mvn mvnw ant
    sbt dotnet nuget yarn pnpm npx bunx pipx poetry conda mamba uv helm terraform tofu pulumi ansible ansible-playbook salt chef
    puppet vagrant packer aws gcloud gsutil az doctl flyctl fly heroku vercel netlify wrangler firebase supabase railway render
    service systemd-run loginctl hostnamectl timedatectl localectl networkctl resolvectl nmcli pm2 supervisorctl virsh lxc
    podman nerdctl ctr crictl kubeadm minikube kind k3s certbot hub glab svn hg openssl zfs zpool btrfs lvm dmsetup ipset
    conntrack tc bridge ifconfig route arp iw iwconfig ethtool smartctl chronyc tailscale openvpn mlr xsv`)],
];
const DENY_PREFIX = ['mkfs.', 'fsck.', 'mkfs', 'fsck'];

// ── programs that only read: one fixed word is enough for "starts with" ─────────────────────────────────────────────
const READERS = set(`wc ls stat file du df md5sum sha1sum sha256sum sha512sum b2sum cksum realpath readlink basename dirname
  tree find ps pgrep pidof free uptime uname whoami id groups nproc arch lsblk lscpu lsusb lspci lsmod lsof ss netstat w
  which whereis pwd echo true seq cal journalctl`);
// The only ps commands in which a word may hold e: ps -auxe and ps -ef -x are read the BSD way, where e prints the environment.
const PS_E = /^-(e|ef|eF|el|elf|eLf|ely|eo [\w,%:=]+)$/;
// Covered only as an exact command (rule 4): they print what is inside the files they are given ...
const CONTENT = set(`cat head tail grep egrep fgrep rg diff sort cut nl tac strings od hexdump column fold rev`);
// ... or they reach the network with whatever name they are given.
const NET = set(`dig host nslookup ping ping6 traceroute tracepath whois mtr`);
// More programs that reach the network: exact only as well, and with no option at all, because this file cannot vouch for their options.
const NET_PLAIN = set(`traceroute6 tracert drill kdig delv fping arping ssh-keyscan snmpget snmpwalk finger speedtest systemd-resolve`);
// More programs that print what is inside files: exact only too, and their words stay checked as for an unknown program.
const PRINTS = set(`cmp zcat bzcat xzcat zgrep base64 base32 jq yq paste join comm fmt pr iconv bat
  gzcat lzcat lzmacat zstdcat lz4cat zegrep zfgrep bzgrep xzgrep zstdgrep gojq jaq batcat who`);
// What an exact command of a listed printer may hold besides plain words: only the options on its own short list here. A program
// with no list takes no option at all (the unpackers: zstdcat -o writes a file). For these programs a list of REFUSED options is
// never complete (jaq -i rewrites its input, sdiff --diff-program runs a program), so the list says what is allowed.
const GREP_O = /^-[A-Za-z0-9]+$/, BAT_O = /^(-(p+|n|A|s|u|P)|--(plain|number|show-all|squeeze-blank|paging=never|style=[\w,-]+|color=\w+|decorations=\w+|wrap=\w+|tabs=\d+|language=[\w+#.-]+|line-range=[\d:]+))$/,
  JQ_O = /^(-[nrjaceCMSsR]+|--(raw-output|join-output|compact-output|slurp|null-input|raw-input|sort-keys|tab|indent|arg|argjson|args|jsonargs|exit-status|ascii-output|color-output|monochrome-output|stream|seq))$/,
  B64_O = /^(-(d|i|w\d*)|--(decode|ignore-garbage|wrap=\d+))$/;
const PRINT_OPTS = {
  cmp: /^(-[slbni]+|--(silent|quiet|print-bytes|verbose|bytes=\d+|ignore-initial=[\d:]+))$/,
  zgrep: GREP_O, zegrep: GREP_O, zfgrep: GREP_O, bzgrep: GREP_O, xzgrep: GREP_O, zstdgrep: GREP_O, base64: B64_O, base32: B64_O, jq: JQ_O, gojq: JQ_O, jaq: JQ_O,
  yq: /^(-[PrenNMCjyY]+|-[opI]=?\w*|--(output-format|input-format|indent|prettyPrint|null-input|no-doc|no-colors|unwrapScalar|exit-status|yaml-output)(=\w+)?)$/,
  paste: /^(-[sz]+|-d.{0,4}|--(serial|zero-terminated))$/, join: /^(-[aeijotvz12][\w.,:]*|--(check-order|nocheck-order|header|zero-terminated))$/,
  comm: /^(-[123z]+|--(check-order|nocheck-order|total|zero-terminated))$/, fmt: /^-(\d+|[cstu]+|[wgp][\w.]*)$/, pr: /^-[A-Za-z0-9][\w.,:]*$/,
  iconv: /^(-(c|s|l|cs|sc|[ft][\w.:\/-]*)|--(list|silent|(from|to)-code=[\w.:\/-]+))$/, bat: BAT_O, batcat: BAT_O,
  who: /^(-[abdHlmpqrstTu]+|--(all|boot|count|dead|heading|ips|login|process|runlevel|short|time|message|writable|mesg|users))$/,
};

// Options that make one of the programs above (or a listed command of a TABLE program) write, run something or show keys.
//   exact: the word itself · prefix: the word starts with it · cluster: a -abc group holding one of these letters ·
//   long: a --option that is one of these, starts with one, or is a shortened form of one (GNU and git accept --outp).
const APT_O = { cluster: 'oc', long: ['--option', '--config-file'] };
const OPT_DENY = {
  sort: { cluster: 'o', long: ['--output', '--compress-program', '--files0-from'] },
  tree: { cluster: 'oR', long: ['--fromfile', '--fromtabfile', '--hintro', '--houtro', '--infofile'] },   // -ao out and -R -H write files; the long ones print one
  find: { exact: ['-delete', '-exec', '-execdir', '-ok', '-okdir', '-fprint', '-fprint0', '-fprintf', '-fls', '-files0-from'] },
  wc: { long: ['--files0-from'] }, du: { long: ['--files0-from'] },          // they print the lines of that file as names they cannot find
  pip: { cluster: 'ri', long: ['--log', '--cache-dir', '--python', '--requirement', '--index-url', '--extra-index-url', '--proxy'] }, apt: APT_O, 'apt-cache': APT_O,   // pip --log x writes x, --python x runs x, freeze -r x prints x, -i sends the list of packages where it says; apt -o can move the files apt writes
  rg: { long: ['--pre', '--hostname-bin'] },
  file: { cluster: 'Cfm', long: ['--compile', '--files-from', '--magic-file'] },   // -f prints every line of that file
  ss: { cluster: 'KDF', long: ['--kill', '--diag', '--filter'] },   lspci: { cluster: 'qQ' },   // lspci -q asks a server and keeps the answers in a file
  dig: { cluster: 'f' }, mtr: { cluster: 'F', long: ['--filename'] },   // each line of that file is looked up: it leaves the machine
  systemctl: { cluster: 'HM', long: ['--host', '--machine'] },   // -H opens ssh, also after the command
  npm: { long: ['--logs-dir', '--cache'] },   // npm writes its log files there
  journalctl: { ok: ['--cursor'], long: ['--vacuum-size', '--vacuum-time', '--vacuum-files', '--rotate', '--flush', '--sync', '--relinquish-var',
    '--smart-relinquish-var', '--setup-keys', '--update-catalog', '--cursor-file'] },
  git: { exact: ['-c'], prefix: ['-O'], cluster: 'O', long: ['--output', '--open-files-in-pager', '--upload-pack', '--receive-pack', '--exec', '--config-env', '--contents', '--no-index', '--ext-diff'] },
  docker: { cluster: 'o', long: ['--output'] },
  kubectl: { cluster: 's', long: ['--output-directory', '--raw', '--server', '--proxy-url', '--cache-dir', '--log-file', '--log-dir', '--profile', '--kubeconfig'] },   // -s sends the cluster login where the command says
  gh: { cluster: 'tw', long: ['--show-token', '--web'] },   // -at is a group; --web opens a browser
};
const NO_SHORT = set('kubectl docker gh');                                   // these take no shortened long options: --output is not --output-directory
function optDenied(prog, w) {
  const d = OPT_DENY[prog]; if (!d || w[0] !== '-' || w === '--' || (d.ok || []).includes(w.split('=')[0])) return false;   // a lone -- only ends the options; ok: a full option that begins like a refused one
  if ((d.exact || []).includes(w) || (d.prefix || []).some(p => w.startsWith(p))) return true;
  if (w.startsWith('--')) { const base = w.split('=')[0]; return (d.long || []).some(l => base.startsWith(l) || (!NO_SHORT.has(prog) && l.startsWith(base))); }
  return !!d.cluster && [...d.cluster].some(ch => w.slice(1).includes(ch));
}
// A plain word that turns one of these readers into something else.
const WORD_DENY = [
  [set('jq gojq jaq yq gh'), /(^|[^.\w])\w*env/i, 'env in its program is the environment, where keys and passwords live'],   // env, env.HOME, strenv, envsubst; .environment is a field
  [set('bat batcat'), /^cache$/, 'cache builds or clears files of its own'],
];

// ── programs with many commands: only the listed ones read ──────────────────────────────────────────────────────────
//   pre / preArg: options allowed before the command (preArg takes the next word as its value)
//   verbs: commands that read whatever plain words follow · pairs: command + the word that must follow it
//   exact: whole commands (after the program and its pre options) allowed only as an exact standing OK
//   plainAfterPair: after a pair only plain words, no options (git: "git tag -l" lists, "git tag -l -d x" must not pass)
//   bare: the program with no command at all reads (exact only)
//   exactVerbs: commands that read, but only as an exact command (rule 4); exactOnly: the whole program (it reaches the network)
const IP_OBJ = 'a addr address l link r route ru rule n neigh neighbor neighbour maddr maddress mroute tunnel tuntap'.split(' ');
const TABLE = {
  git: { pre: [/^--no-pager$/], preArg: ['-C'], plainAfterPair: true, optEnd: true,   // optEnd: a start may end in an option (git log --oneline)
    // startOpts: the only options a start may hold after the command; none of them prints what is inside a file (git log -p does, git status -v does)
    startOpts: /^(--oneline|--graph|--all|--decorate|--stat|--shortstat|--name-only|--name-status|--no-merges|--merges|--first-parent|--abbrev-commit|--reverse|--tags|--branches|--remotes|--short|--porcelain|--long|--branch|--list|--cached|--others|--modified|--deleted|--stage|--full-name|--always|--dirty|--abbrev-ref|--show-toplevel|--count|-[0-9]+|-[nsbrltdz]|--(since|until|after|before|author|committer|grep|format|pretty|date|sort|max-count|skip|abbrev|contains|merged|no-merged|points-at)=[\w.,:@%\/+~-]*)$/,
    verbs: set('status log show diff blame ls-files ls-tree rev-parse describe shortlog cat-file show-ref for-each-ref merge-base rev-list grep count-objects whatchanged name-rev'),
    exactVerbs: set('diff show cat-file grep blame'),   // they print committed files: with a start the agent could read anything ever committed (git ls-tree gives a file's hash, git show <hash> prints it); git diff a b prints any two files
    pairs: { branch: ['--list'], tag: ['-l', '--list'], stash: ['list', 'show'], worktree: ['list'], reflog: ['show'], submodule: ['status'] },
    exact: ['branch', 'branch -a', 'branch -r', 'branch -v', 'branch -vv', 'branch -av', 'branch -avv', 'branch --all', 'branch --remotes', 'branch --show-current', 'tag', 'remote', 'reflog', 'submodule'] },
  systemctl: { pre: [/^--(user|system|no-pager|plain|no-legend|failed|all|full|quiet)$/, /^--(type|state|lines|output)=[\w.,@:-]+$/, /^-[alq]$/], preArg: ['-n', '-t', '-o'], bare: true,
    verbs: set('status is-active is-enabled is-failed is-system-running list-units list-unit-files list-timers list-sockets list-dependencies list-jobs get-default') },
  docker: { verbs: set('ps images logs version info port diff history stats events'),
    pairs: { container: ['ls', 'list', 'ps', 'logs', 'port', 'diff', 'stats'], image: ['ls', 'list', 'history'], network: ['ls', 'list'], volume: ['ls', 'list'],
      system: ['df', 'info', 'events'], compose: ['ps', 'logs', 'images', 'version', 'ls', 'port'], context: ['ls', 'show'] } },
  kubectl: { pre: [/^--(context|namespace|cluster)=[\w.:\/@-]+$/], preArg: ['-n', '--namespace', '--context'],
    verbs: set('get describe logs top version api-resources api-versions explain cluster-info events'),
    pairs: { config: ['current-context', 'get-contexts', 'get-clusters'], auth: ['can-i', 'whoami'], rollout: ['status', 'history'] },
    never: /^secrets?([\/.]|$)/i },
  'docker-compose': { verbs: set('ps logs images version ls port') },         // the older spelling of docker compose: up and down are not on it
  npm: { verbs: set('ls list ll la view info show outdated root prefix bin'), exactVerbs: set('view info show outdated'), pairs: { config: ['list', 'ls'] } },   // those four ask the registry
  pip: { verbs: set('list show freeze check') },
  apt: { verbs: set('list show policy search depends rdepends') },
  'apt-cache': { verbs: set('policy show search depends rdepends madison showpkg pkgnames stats showsrc') },
  ip: { pre: [/^-(4|6|br|brief|s|stats|statistics|d|details|j|json|p|pretty|o|oneline|c|color|h|human|r|resolve)$/],
    pairs: Object.assign(Object.fromEntries(IP_OBJ.map(o => [o, ['r', 'route'].includes(o) ? ['show', 'list', 'ls', 'get'] : ['show', 'list', 'ls']])), { netns: ['list'] }),
    exact: IP_OBJ.concat('netns') },
  getent: { verbs: set('group services protocols hosts ahosts ahostsv4 ahostsv6 networks'), exactVerbs: set('hosts ahosts ahostsv4 ahostsv6 networks') },   // those five ask DNS for any name; shadow and passwd are not on the list
  gh: { exactOnly: true, verbs: set('status'),                               // every gh command talks to GitHub
    pairs: { pr: ['list', 'view', 'status', 'checks', 'diff'], issue: ['list', 'view', 'status'], repo: ['view', 'list'], run: ['list', 'view'], workflow: ['list', 'view'],
      release: ['list', 'view'], auth: ['status'], label: ['list'], cache: ['list'] } },
};
// Programs whose command is an option (dpkg -l): every option must be one of these, and the first word after the program is one.
const OPT_VERB = {
  dpkg: /^(-l|-s|-L|-S|-C|--list|--status|--listfiles|--search|--audit|--get-selections|--print-architecture|--version)$/,
  'dpkg-query': /^(-W|-l|-s|-L|-S|--show|--list|--status|--listfiles|--search|--version)$/,
  rpm: /^(-q[ailfRcd]{0,4}|--last|--changelog|--version)$/,
};
// Programs covered only as an exact command, each with its own short list of what may follow.
const SOLO = {
  curl(rest) {                                                               // one address, fetched and shown: nothing sent, nothing saved
    let urls = 0;
    for (let i = 0; i < rest.length; i++) {
      const w = rest[i], nx = rest[i + 1] || '';
      if (w[0] !== '-') { if (!/^https?:\/\/[A-Za-z0-9.-]+(:\d{1,5})?(\/[A-Za-z0-9_.\/~%+,=:-]*)?$/.test(w)) return `"${w}" is not a plain http(s) address`; urls++; continue; }
      if (/^-[sSfLIikv46]+$/.test(w) || /^--(silent|show-error|fail|fail-with-body|location|head|include|insecure|verbose|compressed|ipv4|ipv6|no-progress-meter)$/.test(w)) continue;
      if (['-m', '--max-time', '--connect-timeout', '--retry'].includes(w) && /^\d{1,4}$/.test(nx)) { i++; continue; }
      if (w === '--resolve' && /^[\w.-]+:\d{1,5}:[\w.:]+$/.test(nx)) { i++; continue; }
      if (['-o', '--output'].includes(w) && nx === '/dev/null') { i++; continue; }
      if (['-X', '--request'].includes(w) && ['GET', 'HEAD'].includes(nx)) { i++; continue; }
      if (['-A', '--user-agent'].includes(w) && nx && nx[0] !== '-') { i++; continue; }
      return `curl ${w} is not on the short list of curl options that only fetch and show`;
    }
    return urls === 1 ? '' : 'a covered curl command names exactly one address';
  },
  date(rest) { return rest.every(w => /^(-u|--utc|--universal|-R|--rfc-email|-I[a-z]*|--iso-8601(=[a-z]+)?|--rfc-3339=[a-z]+|\+[A-Za-z0-9%:_.,\/=+-]*)$/.test(w)) ? '' : 'date with anything but a format can set the clock'; },
  hostname(rest) { return rest.length <= 1 && rest.every(w => /^(-f|-i|-I|-s|-A|-d|--fqdn|--all-ip-addresses|--short|--domain|--ip-address|--all-fqdns)$/.test(w)) ? '' : 'hostname with a name after it sets the name'; },
};
for (const t of [OPT_DENY, TABLE, OPT_VERB, SOLO, PRINT_OPTS]) Object.setPrototypeOf(t, null);   // a program called __proto__ or constructor finds nothing here
// python3 x.py, node x.js, bash x.sh: the script is the program. No options to the interpreter itself, and never -c or -e code.
const INTERP = /^(python[0-9.]*|node|nodejs|bash|sh)$/, SCRIPT = /^[A-Za-z0-9_.\/~][A-Za-z0-9_.\/~+-]*\.(py|js|mjs|cjs|sh)$/;   // never a leading - or +: python3 -mdeploy.x.py is an option

// ── for a program this file does not know: words that usually mean "change something" or "run something" ───────────
const CHANGE_WORDS = set(`delete del remove rm drop purge destroy kill restart stop start reload reboot shutdown install uninstall
  upgrade update apply deploy push pull commit merge rebase reset revert write set unset add create new edit modify move mv rename
  cp copy truncate wipe format clean clear close approve reject send post put patch exec execute run enable disable mount umount
  unmount chmod chown sudo sync migrate rollback restore import save fix init build make compile shell console repl eval dbshell`);
// As an argument of an unknown program these read like a change too; a name is not asked (check-up.sh).
const CHANGE_ARGS = set(`up down halt poweroff flush erase unlink rotate vacuum prune expire ban unban revoke grant suspend resume pause
  unpause login logout register unregister attach detach upload download fetch clone checkout publish encrypt decrypt generate touch
  append insert replace overwrite unload flash trigger invoke spawn launch terminate abort cancel drain cordon uncordon promote demote
  failover resize rebuild reindex repair recover renew reconfigure configure setup bootstrap provision teardown submit withdraw toggle`);
const CHANGE_OPTS = set(`force in-place inplace output out outfile output-file overwrite prune yes assume-yes no-dry-run`);

// ── names that usually hold keys or passwords: never covered, whatever the program ──────────────────────────────────
// A pattern that names a FILE ends the same way: the name, or the name and then any character that is not a letter or a
// digit, and what follows up to the next /: a backup copy however it was made (.bak, ~, -old, _bak, #). Written as "not a
// letter, digit or /", not as the characters a word may hold today (WORD_RE): it must hold when that list grows.
// The same holds for what may stand BEFORE a name and inside it: no pattern here holds a list of characters, only "not a
// letter or digit" and "not a /" (a test enforces it). Three times a list left a gap: .bak~, old-wg0.conf, wg0~old.conf.
const NEVER = [/\.env(rc)?([^A-Za-z0-9\/][^\/]*)?$/i, /\.(key|pem|pfx|p12|kdbx|jks|keystore|ppk|ovpn)([^A-Za-z0-9\/][^\/]*)?$/i, /(^|[^A-Za-z0-9])id_(rsa|dsa|ecdsa|ed25519)/i,
  /(^|[^A-Za-z0-9])\.(ssh|aws|gnupg|kube|docker|azure)(\/|$)/i, /\.(netrc|npmrc|pypirc|pgpass|git-credentials|htpasswd|my\.cnf)([^A-Za-z0-9\/][^\/]*)?$/i,
  /(^|[^A-Za-z0-9])etc\/(shadow|gshadow|sudoers|wireguard|ssl\/private|letsencrypt|hostapd|wpa_supplicant)/i, /secret|credential|passw|token|api[^A-Za-z0-9\/]?key|private[^A-Za-z0-9\/]?key|extraheader/i,
  /auth\.json([^A-Za-z0-9\/][^\/]*)?$/i, /(^|[^A-Za-z0-9])environ$/, /_history([^A-Za-z0-9\/][^\/]*)?$/i, /(^|[^A-Za-z0-9])wg\d*([^A-Za-z0-9\/][^\/]*)?\.conf([^A-Za-z0-9\/][^\/]*)?$/i,   // wg0.conf, wg-home.conf, and a copy tagged before .conf: wg0-old.conf, wg0~old.conf
  /(^|[^A-Za-z0-9])ssh_host_\w*key(?!\.pub$)([^A-Za-z0-9\/][^\/]*)?$/i, /(^|[^A-Za-z0-9])\.config\/(gh|gcloud)(\/|$)/i, /tfstate|\.keytab([^A-Za-z0-9\/][^\/]*)?$|system-connections/i,   // the host's own SSH keys; the tokens of gh and gcloud; Terraform state; Kerberos keys; NetworkManager's saved Wi-Fi passwords
  /(wpa_supplicant|hostapd)[^\/]*\.(conf|wpa_psk|psk)([^A-Za-z0-9\/][^\/]*)?$/i];   // the files that hold a Wi-Fi password, and their backup copies; the names of the two services themselves are not refused (systemctl status hostapd)


// The names a program answers to: as written; without a version on its end (perl5.36, pip3); without a variant after a
// dot (vim.tiny, nc.openbsd). A script keeps its own name (ticket.py).
const SCRIPT_EXT = /\.(py|js|mjs|cjs|sh|bash|rb|pl|php|ps1|lua|tcl)$/;
function namesOf(w0) {
  const p = w0.split('/').pop().toLowerCase().replace(/\.(exe|cmd|bat|com)$/, ''), ver = s => s.replace(/[-_.]?\d[\d.]*$/, ''), out = [p, ver(p)];
  if (!SCRIPT_EXT.test(p) && p.includes('.')) { const head = p.slice(0, p.indexOf('.')); out.push(head, ver(head)); }
  return [...new Set(out.filter(Boolean))];
}
// The one name the lists are asked about: a refused one first; then one with rules of its own (so a version cannot dodge
// them); else the name as written. READERS is asked only about the name as written: ls2 is not ls.
// A path without its detours, as text: /etc//shadow, /etc/./shadow and /etc/ssl/../shadow are all /etc/shadow.
function tidy(w) {
  const out = [];
  for (const s of w.split('/')) { if (s === '.' || (s === '' && out.length)) continue; if (s === '..' && out.length && !['', '..'].includes(out[out.length - 1])) out.pop(); else out.push(s); }
  return out.join('/');
}
function progOf(w0) {
  const names = namesOf(w0);
  return names.find(n => DENY.some(([, s]) => s.has(n))) || names.find(n => INTERP.test(n) || [SOLO, OPT_VERB, TABLE].some(t => Object.hasOwn(t, n)) || CONTENT.has(n) || PRINTS.has(n) || NET.has(n) || NET_PLAIN.has(n)) || names[0] || '';
}

// One command, split into its words: { ok, words } or { ok: false, why }.
function shape(cmd) {
  if (typeof cmd !== 'string' || !cmd.trim()) return { ok: false, why: 'there is no command' };
  if (cmd.length > MAX_LEN) return { ok: false, why: `it is longer than ${MAX_LEN} characters` };
  if (!/^[\x20-\x7e]+$/.test(cmd)) return { ok: false, why: 'it has a line break, a tab or a letter outside plain English text' };
  const words = cmd.split(' ').filter(Boolean);
  if (words.length > MAX_WORDS) return { ok: false, why: `it has more than ${MAX_WORDS} words` };
  for (const w of words) if (!WORD_RE.test(w)) {
    const bad = (w.match(/[^A-Za-z0-9_.\/:=,@+%~-]/) || ['?'])[0];
    return { ok: false, why: `it contains ${bad === '"' || bad === "'" ? 'a quote' : bad}: only one program with plain words is covered (letters, digits and _ - . / : = , @ + % ~), so quotes, pipes, redirects, ; & $ * and brackets always go to a person` };
  }
  if (/^[A-Za-z0-9_.\/~][A-Za-z0-9_.\/~+-]*$/.test(words[0]) && !progOf(words[0])) return { ok: false, why: 'it does not name a program' };
  if (!/^[A-Za-z0-9_.\/~][A-Za-z0-9_.\/~+-]*$/.test(words[0])) return { ok: false, why: `it does not start with the name of a program (${words[0].includes('=') ? 'a setting such as NAME=value in front of a command is not covered' : 'it starts with ' + words[0][0]})` };
  return { ok: true, words };
}

// Why these words are not covered, or ''. kind: 'exact' | 'start'; fixed: how many words the standing OK itself fixes.
function inspect(words, kind, fixed) {
  const prog = progOf(words[0]), rest = words.slice(1), start = kind === 'start';
  const variant = prog !== words[0].split('/').pop();   // listed under another name than the one written: cat.foo, dig9, LS
  const hit = words.find(w => NEVER.some(re => re.test(w) || re.test(tidy(w))));
  if (hit) return `"${hit}" looks like the name of something that holds keys or passwords`;
  for (const [why, names] of DENY) if (names.has(prog)) return `${prog} ${why}`;
  if (DENY_PREFIX.some(p => prog.startsWith(p))) return `${prog} changes or removes files, settings or running programs`;
  if (start) { const extra = words.slice(fixed).find(w => w[0] === '-' || w[0] === '+'); if (extra) return `"${extra}" is an option added after the fixed start: what follows the start may only be plain words such as names, numbers and paths`; }
  const bad = words.find(w => optDenied(prog, w));
  if (bad) return `${prog} ${bad} can write a file, run a program, print or send a file it is pointed at, reach another machine or show a key`;
  const wd = WORD_DENY.find(([names, re]) => names.has(prog) && rest.some(w => re.test(w)));
  if (wd) return `${prog}: ${wd[2]}`;

  if (INTERP.test(prog)) {
    if (!rest[0] || !SCRIPT.test(rest[0])) return `${prog} is covered only as "${prog} script${prog.startsWith('py') ? '.py' : prog.startsWith('node') ? '.js' : '.sh'} ...": no options to ${prog} itself, and never code given on the command line`;
    if (start && fixed < 3) return `say which command of ${rest[0]} it is (for example "${words[0]} ${rest[0]} show"): a start that is only the script would cover everything the script can do`;
    return unknownName(rest[0]) || unknownWords(rest.slice(1));
  }
  if (SOLO[prog]) return start ? `${prog} is covered only as an exact command` : SOLO[prog](rest);
  if (OPT_VERB[prog]) {
    if (!rest[0] || rest[0][0] !== '-' || (start && fixed < 2)) return `say which ${prog} query it is (for example "${prog} ${prog === 'rpm' ? '-q' : '-l'}")`;
    const o = rest.find(w => w[0] === '-' && !OPT_VERB[prog].test(w));
    return o ? `${prog} ${o} is not on Chamber's list of ${prog} options that only read` : '';
  }
  if (TABLE[prog]) return tableWhy(prog, TABLE[prog], rest, start, fixed - 1);
  if (CONTENT.has(prog) || PRINTS.has(prog)) return start ? `${prog} prints what is inside files, so a start would let the agent read any file its user can read: give the exact command, with the file` : (PRINTS.has(prog) && notListed(prog, rest)) || (PRINTS.has(prog) || variant ? unknownWords(rest) : '');
  if (NET.has(prog) || NET_PLAIN.has(prog)) return start ? `${prog} reaches the network, so a start would let the agent send any name it likes to an outside server: give the exact command` : (NET_PLAIN.has(prog) && notListed(prog, rest)) || (variant || NET_PLAIN.has(prog) ? unknownWords(rest) : '');
  if (READERS.has(prog) && !variant) {   // asked about the name exactly as written: LS is not ls
    if (prog === 'ps' && start) return 'ps options need no dash, so the words after a start could be options: give the exact command';
    if (prog === 'ps' && (rest.some(w => /environ/i.test(w)) || (!PS_E.test(rest.join(' ')) && rest.some(w => !w.startsWith('--') && /^-?[A-Za-z]*e/i.test(w))))) return 'ps with e or environ shows the environment of running programs, where keys and passwords live';
    return '';
  }
  if (start && fixed < 2) return `say which command of ${prog} it is (for example "${words[0]} show"): Chamber does not know ${prog}, and a start that is only its name would cover everything it can do`;
  if (start && !SCRIPT_EXT.test(prog)) { const p = words.slice(fixed).find(w => w.includes('/') || w[0] === '~' || w === '..'); if (p) return `"${p}" is a path added after the fixed start, and Chamber does not know ${prog}: it could print any file it is pointed at, so a path goes to a person`; }
  return unknownName(words[0]) || unknownWords(rest);
}
function notListed(prog, rest) {                                              // an option of a listed printer that is not on its short list
  const o = rest.find(w => (w[0] === '-' || (w[0] === '+' && NET_PLAIN.has(prog))) && !(PRINT_OPTS[prog] && PRINT_OPTS[prog].test(w)));   // kdig and delv take options that begin with +
  return o ? `${prog} ${o} is not on Chamber's short list of ${prog} options that only read` : '';
}
function unknownName(w) {                                                     // restart-all, deploy.sh, rm-old-logs.sh: the name itself says it changes something
  const part = w.split('/').pop().toLowerCase().split(/[^a-z]+/).find(x => CHANGE_WORDS.has(x));
  return part ? `the name "${w.split('/').pop()}" reads like something that changes or runs things ("${part}"), and Chamber cannot tell, so it goes to a person` : '';
}
function unknownWords(rest) {                                                 // a program this file does not know: refuse what reads like a change
  for (const w of rest) {
    const o = w.replace(/^-+/, '').split('=')[0].toLowerCase();
    if (w[0] === '-' ? CHANGE_OPTS.has(o) || CHANGE_WORDS.has(o) || CHANGE_ARGS.has(o) : CHANGE_WORDS.has(w.toLowerCase()) || CHANGE_ARGS.has(w.toLowerCase())) return `"${w}" reads like something that changes or runs things, and Chamber cannot tell, so it goes to a person`;
  }
  return '';
}
function tableWhy(prog, t, rest, start, fixedRest) {
  let i = 0;
  while (i < rest.length && rest[i][0] === '-') {
    if ((t.pre || []).some(re => re.test(rest[i]))) i++;
    else if ((t.preArg || []).includes(rest[i]) && rest[i + 1] && rest[i + 1][0] !== '-') i += 2;
    else return `${prog} ${rest[i]} before the command is not an option Chamber knows as harmless`;
  }
  if (t.never && rest.some(w => t.never.test(w))) return `${prog} with "${rest.find(w => t.never.test(w))}" can show keys or passwords`;
  const tail = rest.slice(i), verb = tail[0], list = `Chamber's list of ${prog} commands that only read`;
  if (!verb) return t.bare && !start ? '' : `say which ${prog} command it is (for example "${prog} ${[...(t.verbs || [])][0] || Object.keys(t.pairs)[0] + ' ' + Object.values(t.pairs)[0][0]}")`;
  let end;                                                                    // how many of `rest` it takes to say which command this is
  if (start && (t.exactOnly || (t.exactVerbs && t.exactVerbs.has(verb)))) return `"${prog}${t.exactOnly ? '' : ' ' + verb}" is covered only as an exact command: with a start the agent would pick ${prog === 'git' ? 'the files it prints' : 'what is sent to an outside server'}`;
  if (t.verbs && t.verbs.has(verb)) end = i + 1;
  else if (t.pairs && Object.hasOwn(t.pairs, verb) && t.pairs[verb].includes(tail[1])) {
    end = i + 2;
    if (t.plainAfterPair && tail.slice(2).some(w => w[0] === '-')) return `after "${prog} ${verb} ${tail[1]}" only plain words are covered, no further options`;
  } else if ((t.exact || []).includes(tail.join(' '))) {
    if (start) return `"${prog} ${tail.join(' ')}" is covered only as an exact command, not as a start`;
    end = rest.length;
  } else return `"${prog} ${tail.slice(0, 2).join(' ')}" is not on ${list}`;
  if (start && t.startOpts) { const o = rest.slice(end, fixedRest).find(w => w[0] === '-' && !t.startOpts.test(w)); if (o) return `${o} is not on the short list of options a ${prog} start may hold: give the exact command`; }
  if (start && !t.optEnd && fixedRest > end && rest[fixedRest - 1][0] === '-') return `the fixed start ends with the option ${rest[fixedRest - 1]}: the next word would be its value, and the agent would pick it (a file, an address)`;
  if (start && end > fixedRest) return `the fixed start has to include the command itself ("${prog} ${rest.slice(0, end).join(' ')}"): otherwise the words after it could pick another command`;
  return '';
}

// May this be saved as a standing OK? { ok, text (tidied), words } or { ok: false, why }.
function checkRule(kind, text) {
  if (kind !== 'exact' && kind !== 'start') return { ok: false, why: 'pick "exactly this command" or "commands that start with"' };
  const s = shape(String(text == null ? '' : text));
  if (!s.ok) return { ok: false, why: s.why };
  const why = inspect(s.words, kind, s.words.length);
  return why ? { ok: false, why } : { ok: true, text: s.words.join(' '), words: s.words };
}

// Does the standing OK `rule` ({ kind, text }) cover `cmd`?
//   { hit: 'yes' }           covered
//   { hit: 'no' }            another command altogether
//   { hit: 'refused', why }  it begins like the standing OK, but this command is not one Chamber lets run without a person
function covers(rule, cmd) {
  const fixedWords = String(rule && rule.text || '').split(' ').filter(Boolean), n = fixedWords.length;
  if (!n || (rule.kind !== 'exact' && rule.kind !== 'start') || typeof cmd !== 'string') return { hit: 'no' };
  const s = shape(cmd);
  if (!s.ok) {                                                                // not one plain command: say so only when it begins like this standing OK
    const t = fixedWords.join(' '), c = cmd.trim();
    return c === t || (c.startsWith(t) && !WORD_RE.test(c[t.length])) ? { hit: 'refused', why: s.why } : { hit: 'no' };
  }
  const w = s.words;
  if (w.length < n || fixedWords.some((f, i) => w[i] !== f)) return { hit: 'no' };
  if (rule.kind === 'exact' && w.length !== n) return { hit: 'no' };
  const why = inspect(w, rule.kind, n);
  return why ? { hit: 'refused', why } : { hit: 'yes' };
}

// For a question that timed out: the standing OK that would have covered exactly this command, or null.
function suggest(cmd) { const r = checkRule('exact', cmd); return r.ok ? { kind: 'exact', text: r.text } : null; }

module.exports = { MAX_LEN, shape, checkRule, covers, suggest, NEVER };   // NEVER: for the tests
