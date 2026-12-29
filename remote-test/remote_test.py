#!/usr/bin/env python3
"""remote-test: run one test command for the current git repo on the remote test server (EC2, reached by SSM).

Flow: pick files (tracked + untracked-not-ignored, minus secrets) -> tar -> SSH inside an SSM session (no open port) ->
job.sh unpacks it in its own folder, runs the command, streams the output -> exit with the command's exit code.
Exit 75 = remote unavailable (the caller may run locally); --fallback-local does that itself.
"""
import argparse
import base64
import fnmatch
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid

EX_UNAVAILABLE = 75  # EX_TEMPFAIL: server or AWS login not usable; nothing ran remotely
EX_REFUSED = 64
SHARD = os.path.join(os.path.dirname(os.path.realpath(__file__)), "shard_test.py")
CONFIG = os.path.expanduser(os.environ.get("REMOTE_TEST_CONFIG", "~/.config/remote-test/config.json"))
MAX_FILE = 50 * 1024 * 1024
MAX_TOTAL = 1024 * 1024 * 1024

# Never copied, wherever they sit in the tree (matched on the file name and on the full path).
DENY = [
    ".env", ".env.*", "*.env", ".envrc", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore", "id_rsa*", "id_ed25519*",
    "*.kdbx", "credentials", "credentials.*", "*credentials*.json", "service-account*.json", ".npmrc", ".pypirc", ".netrc",
    "settings.local.json", ".git-credentials", "*.tfstate", "*.tfvars", "secrets.*", "*.secret", "*.secrets",
    ".pgpass", "*.sql", "*.dump", "*.csv", "*.xlsx",
]
DENY_DIRS = {".git", "node_modules", ".aws", ".ssh", "secrets", ".secrets", "target", ".gradle", ".venv", "venv",
             "__pycache__", ".next", "dist", "coverage", ".turbo"}
KEY_RE = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|(AKIA|ASIA)[0-9A-Z]{16}|xox[abprce]-[0-9A-Za-z-]{10,}|gh[pousr]_[0-9A-Za-z]{30,}"
                    rb"|github_pat_[0-9A-Za-z_]{30,}|shp(at|ss|ca)_[0-9a-fA-F]{20,}|ATATT[0-9A-Za-z_\-=]{20,}|sk-ant-[0-9A-Za-z_\-]{20,}")
BSC_RE = re.compile(r"bitbucket\.org[:/]bsctech/|github\.com[:/]devx-commerce/(BSC|bsc)[-_]", re.I)


def log(msg):
    print(f"[remote-test] {msg}", file=sys.stderr, flush=True)


def load_config():
    try:
        with open(CONFIG) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def git(root, *args):
    return subprocess.run(["git", "-C", root, *args], capture_output=True, check=True).stdout


def repo_root(start):
    try:
        return git(start, "rev-parse", "--show-toplevel").decode().strip()
    except subprocess.CalledProcessError:
        return None


def repo_name(root):
    """The main repo's folder name, also from a worktree (companyOS-base-wt-x is companyOS-base)."""
    try:
        common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip()
    except subprocess.CalledProcessError:
        return os.path.basename(root)
    return os.path.basename(os.path.dirname(common) if os.path.basename(common) == ".git" else root)


def is_bsc(root):
    try:
        remotes = git(root, "remote", "-v").decode()
    except subprocess.CalledProcessError:
        return False
    return bool(BSC_RE.search(remotes))


def denied(rel):
    parts = rel.split("/")
    if any(p in DENY_DIRS for p in parts[:-1]):
        return True
    name = parts[-1]
    return any(fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(rel, pat) for pat in DENY)


def _has_head(root):
    return subprocess.run(["git", "-C", root, "rev-parse", "--verify", "-q", "HEAD"], capture_output=True).returncode == 0


class KeyLike(Exception):
    """A changed or new file holds a key-like value: the run stops, so a test file never goes missing silently."""


def pick_files(root):
    """Tracked files (already on the git host) plus untracked files that git does not ignore. Untracked files with a
    denied name or a key-looking body are left out; tracked ones are kept (tests often have fake-secret fixtures)."""
    tracked = {x for x in git(root, "ls-files", "-z").split(b"\0") if x}
    # Tracked files changed locally are checked like untracked ones (a password added to a tracked config).
    changed = {x for x in git(root, "diff", "--name-only", "-z", "HEAD").split(b"\0") if x} if _has_head(root) else set()
    tracked -= changed
    out = git(root, "ls-files", "-co", "--exclude-standard", "-z").split(b"\0")
    keep, skipped, keyed, total = [], [], [], 0
    for raw in out:
        if not raw:
            continue
        rel = raw.decode("utf-8", "surrogateescape")
        full = os.path.join(root, rel)
        is_tracked = raw in tracked
        if denied(rel) and not (is_tracked and rel.split("/")[-1] != "settings.local.json"):
            skipped.append(rel)
            continue
        if os.path.islink(full):
            target = os.path.realpath(full)
            if not target.startswith(os.path.realpath(root) + os.sep):
                skipped.append(rel)
                continue
        if not os.path.isfile(full):
            continue
        size = os.path.getsize(full)
        if size > MAX_FILE:
            skipped.append(rel)
            continue
        if not is_tracked:
            with open(full, "rb") as f:
                if KEY_RE.search(f.read(8 * 1024 * 1024)):
                    keyed.append(rel)
                    continue
        total += size
        keep.append(rel)
    if keyed:
        raise KeyLike(", ".join(keyed[:8]))
    if total > MAX_TOTAL:
        raise SystemExit(f"[remote-test] repo is {total >> 20} MB after filtering; limit is {MAX_TOTAL >> 20} MB")
    return keep, skipped


def history_snapshot(root, dest):
    """For a repo with git-refs/<repo>.txt: a shallow bare repo in dest (HEAD, origin/main, the listed commits and tags).
    Returns {"head": sha, "origin": sha} for the server to check out, or None."""
    listing = os.path.join(os.path.dirname(SHARD), "git-refs", repo_name(root) + ".txt")
    if not os.path.exists(listing):
        return None
    if not _has_head(root):
        return None
    specs = []
    with open(listing) as f:
        for name in (x.strip() for x in f):
            if not name or name.startswith("#"):
                continue
            tag = subprocess.run(["git", "-C", root, "rev-parse", "-q", "--verify", f"refs/tags/{name}"], capture_output=True)
            if tag.returncode == 0:
                specs.append(f"refs/tags/{name}:refs/tags/{name}")
                continue
            sha = subprocess.run(["git", "-C", root, "rev-parse", "-q", "--verify", f"{name}^{{commit}}"], capture_output=True, text=True)
            if sha.returncode == 0:
                specs.append(f"{sha.stdout.strip()}:refs/rt/{name}")
            else:
                log(f"git history: {name} is not in this clone; tests that read it will fail")
    subprocess.run(["git", "init", "-q", "--bare", dest], check=True, capture_output=True)
    def fetch(depth, *what):
        subprocess.run(["git", "-C", dest, "fetch", "-q", f"--depth={depth}", "--no-tags", "file://" + os.path.abspath(root), *what],
                       check=True, capture_output=True)

    if specs:
        fetch(1, *specs)
    refs = {"head": git(root, "rev-parse", "HEAD").decode().strip()}
    main = subprocess.run(["git", "-C", root, "rev-parse", "-q", "--verify", "refs/remotes/origin/main"], capture_output=True, text=True)
    if main.returncode != 0:
        fetch(2, f"{refs['head']}:refs/rt/head")
        return refs
    refs["origin"] = main.stdout.strip()
    count = lambda spec: int(git(root, "rev-list", "--count", spec).decode())
    # Deep enough for `merge-base origin/main HEAD` on both sides, plus the parent the baseline gates compare with.
    # One fetch: a second, shallower one would cut the chain again.
    depth = max(count(f"{refs['origin']}..{refs['head']}"), count(f"{refs['head']}..{refs['origin']}")) + 2
    fetch(depth, f"{refs['origin']}:refs/rt/origin", f"{refs['head']}:refs/rt/head")
    return refs


def make_tar(root, files, with_shard=False):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=5) as tar:
        for rel in files:
            tar.add(os.path.join(root, rel), arcname=rel, recursive=False)
        with tempfile.TemporaryDirectory() as tmp:
            refs = history_snapshot(root, os.path.join(tmp, "git"))
            if refs:
                tar.add(os.path.join(tmp, "git"), arcname=".remote-test/git")
                sent = set(files)
                tracked = [x for x in git(root, "ls-files", "-z").split(b"\0") if x.decode("utf-8", "surrogateescape") in sent]
                extra = {"tracked": b"".join(x + b"\0" for x in tracked), **{k: v.encode() for k, v in refs.items()}}
                for name, data in extra.items():
                    info = tarfile.TarInfo(f".remote-test/{name}")
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
        if with_shard:
            tar.add(SHARD, arcname=".remote-test/shard_test.py", recursive=False)
            timings = os.path.join(os.path.dirname(SHARD), "timings", repo_name(root) + ".json")
            if os.path.exists(timings):
                tar.add(timings, arcname=".remote-test/timings.json", recursive=False)
    return buf.getvalue()


def local_bun_version():
    try:
        v = subprocess.run(["bun", "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return v if re.fullmatch(r"\d+\.\d+\.\d+", v) else None


def mac_mode():
    path = os.environ.get("REMOTE_TEST_MODE_FILE") or os.path.expanduser("~/.config/remote-test/mode")
    try:
        return open(path).read().strip() == "mac"
    except OSError:
        return False


SERVER_ONLY = re.compile(r"/srv/|\bflock\b|\bgit(\s+-[Cc]\s+\S+)*\s+(init|add|commit|checkout|switch|restore|reset|clean|stash)\b")


def inside_mac_run():
    pid = os.getppid()
    while pid > 1:
        out = subprocess.run(["ps", "-o", "ppid=,command=", "-p", str(pid)], capture_output=True, text=True).stdout.split(None, 1)
        if len(out) < 2:
            return False
        if re.match(r"\S*[Pp]ython\S*(\s+-\S+)*\s+\S*mac-run\.py(\s|$)", out[1]):  # the script itself, not a shell naming it
            return True
        pid = int(out[0])
    return False


def mac_run(cmd, cwd):
    """Run on the Mac through mac-run's queue and limits; a call already inside mac-run holds its slot."""
    argv = ["bash", "-lc", cmd]
    if not inside_mac_run():
        path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "hooks", "mac-run.py")
        argv = [sys.executable, path, "--", *argv]
    return subprocess.call(argv, cwd=cwd)


def mac_limits():
    """mac-guard's disk, load, memory and job checks, for a run that falls back to the Mac (mac-guard let it pass because
    it was meant for the server). Returns mac-guard's refusal text, or None. A guard that cannot be read never blocks."""
    try:
        import importlib.util
        path = os.environ.get("REMOTE_TEST_MAC_GUARD") or os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "hooks", "mac-guard.py")
        spec = importlib.util.spec_from_file_location("mac_guard", path)
        g = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(g)
        for check in (g.disk_problem, g.load_problem, g.memory_problem, g.jobs_problem):
            problem = check()
            if problem:
                return (f"mac-guard: not starting this run on the Mac now, because {problem[2]} (the test server is unavailable). "
                        "Do other work first, or wait about 110 s and try again. Do not work around this check.")
    except Exception:
        return None
    return None


class Remote:
    def __init__(self, cfg):
        import boto3  # from the remote-test venv
        s = boto3.Session(profile_name=cfg["profile"], region_name=cfg["region"])
        self.cfg, self.ec2, self.ssm, self.sts = cfg, s.client("ec2"), s.client("ssm"), s.client("sts")

    def login_ok(self):
        try:
            self.sts.get_caller_identity()
            return True
        except Exception as e:  # expired SSO, no network
            log(f"AWS login not usable: {str(e)[:160]}")
            return False

    def ensure_running(self, wait=420):
        iid = self.cfg["instance_id"]
        t0 = time.time()
        while time.time() - t0 < wait:
            st = self.ec2.describe_instances(InstanceIds=[iid])["Reservations"][0]["Instances"][0]["State"]["Name"]
            if mac_mode():  # switched while this client waited: do not start the server again
                log("test-where is now mac: not using the server")
                return False
            if st == "stopped":
                log("server is stopped: starting it (about 1-2 minutes)")
                self.ec2.start_instances(InstanceIds=[iid])
            elif st == "running":
                info = self.ssm.describe_instance_information(Filters=[{"Key": "InstanceIds", "Values": [iid]}])
                lst = info.get("InstanceInformationList", [])
                if lst and lst[0].get("PingStatus") == "Online":
                    return True
            elif st in ("terminated", "shutting-down"):
                log(f"server is {st}")
                return False
            time.sleep(6)
        log("server did not come online in time")
        return False

    def ssh_cmd(self, remote_args):
        c = self.cfg
        proxy = (f"aws ssm start-session --target %h --document-name AWS-StartSSHSession --parameters portNumber=%p "
                 f"--profile {c['profile']} --region {c['region']}")
        kh = os.path.join(os.path.dirname(CONFIG), "known_hosts")
        return ["ssh", "-q", "-i", c["key"], "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes", "-o", "StrictHostKeyChecking=accept-new",
                "-o", f"UserKnownHostsFile={kh}", "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=6",
                "-o", "ConnectTimeout=60", "-o", f"ProxyCommand={proxy}", f"runner@{c['instance_id']}", *remote_args]


def run(argv=None):
    ap = argparse.ArgumentParser(prog="remote-test", description="Run a test command for this git repo on the remote server.")
    ap.add_argument("--repo", default=os.getcwd(), help="any folder inside the git repo (default: current folder)")
    ap.add_argument("--timeout", type=int, default=7200, help="seconds before the remote command is stopped (default 7200, max 14400)")
    ap.add_argument("--fallback-local", action="store_true", help="run the command on this Mac when the server is unavailable")
    ap.add_argument("--dry-run", action="store_true", help="list what would be copied; touch nothing remote")
    ap.add_argument("--shard", type=int, default=0, help="run the `bun test` command as N parallel groups (on the Mac: at most 2)")
    ap.add_argument("--setup", default="", help="shell step run before the command, on the server only (e.g. bun install)")
    ap.add_argument("command", nargs=argparse.REMAINDER, help="-- <command ...> (run with bash -lc in the repo copy)")
    a = ap.parse_args(argv)
    cmd = a.command[1:] if a.command[:1] == ["--"] else a.command
    if not cmd:
        ap.error("give the command after --")
    cmd_str = cmd[0] if len(cmd) == 1 else " ".join(_q(c) for c in cmd)
    local_cmd = cmd_str
    if a.shard:
        tm = os.path.join(os.path.dirname(SHARD), "timings", repo_name(repo_root(a.repo) or "none") + ".json")
        local_cmd = f"REMOTE_TEST_TIMINGS={shlex.quote(tm)} python3 {shlex.quote(SHARD)} -j {min(2, a.shard)} -- {shlex.quote(cmd_str)}"
        cmd_str = f"python3 .remote-test/shard_test.py -j {a.shard} -- {shlex.quote(cmd_str)}"
    if a.setup:
        cmd_str = f"{a.setup}; {cmd_str}"
    bunv = local_bun_version()
    if bunv:  # the same Bun as this Mac (Base 26/12): installed once per version on the server, kept in /srv/cache
        cmd_str = (f"B=/srv/cache/bun-versions/{bunv}; (flock 9; [ -x $B/bin/bun ] || curl -fsSL https://bun.sh/install | "
                   f"BUN_INSTALL=$B bash -s bun-v{bunv} >/dev/null 2>&1) 9>/srv/cache/bun-install.lock; "
                   f"export PATH=$B/bin:$PATH BUN_INSTALL_CACHE_DIR=/srv/cache/bun-cache-{bunv}; echo \"[remote-test] bun $(bun --version) (Mac: {bunv})\" >&2; {cmd_str}")

    def unavailable(why):
        log(f"unavailable: {why}")
        if not a.fallback_local:
            log("nothing ran. Try again later, run `aws sso login --profile <profile>` if the login expired, "
                "or ask Pratham to run `test-where mac` to use the Mac")
        if a.fallback_local:
            refused = mac_limits()
            if refused:
                print(refused, file=sys.stderr)  # the Mac is full too: same rule as mac-guard, nothing runs
                return EX_UNAVAILABLE
            log("running on this Mac instead")
            return subprocess.call(["bash", "-lc", local_cmd], cwd=a.repo)
        return EX_UNAVAILABLE

    if mac_mode() and not a.dry_run:  # `test-where mac`: never contact (and so never start) the server
        if SERVER_ONLY.search(local_cmd):  # written for the server's throwaway copy: here it would act on the live checkout
            log("refused: test-where is mac, and this command is written for the server's copy (git writes, flock or /srv). "
                "Nothing ran.")
            return EX_REFUSED
        log("test-where is mac: running on this Mac")
        return mac_run(local_cmd, a.repo)

    root = repo_root(a.repo)
    if not root:
        log("not inside a git repo")
        return EX_REFUSED
    cfg = load_config()
    if not cfg:
        return unavailable(f"no config at {CONFIG}")
    if is_bsc(root) and not cfg.get("allow_bsc"):
        log("BSC repos are not allowed on this server (config allow_bsc=false)")
        return unavailable("BSC repo") if a.fallback_local else EX_REFUSED
    rel_cwd = os.path.relpath(os.path.realpath(a.repo), os.path.realpath(root))
    try:
        files, skipped = pick_files(root)
    except KeyLike as e:
        log(f"refused: these changed or new files hold a key-like value and would be missing on the server: {e}. "
            "Commit them (committed files are copied), remove the value, or run on the Mac")
        return EX_REFUSED
    if skipped:
        log(f"left out {len(skipped)} file(s) (secrets, big or outside the repo): {', '.join(skipped[:8])}{' ...' if len(skipped) > 8 else ''}")
    if a.dry_run:
        print("\n".join(files))
        return 0
    try:
        r = Remote(cfg)
    except Exception as e:
        return unavailable(f"boto3 not ready: {e}")
    if not r.login_ok():
        return unavailable("AWS login")
    if not r.ensure_running():
        return unavailable("server not online")

    job = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    t0 = time.time()
    blob = make_tar(root, files, with_shard=bool(a.shard))
    b64 = lambda x: base64.b64encode(x.encode()).decode()
    remote = [shlex.quote(x) for x in ("/opt/remote-test/job.sh", job, b64("" if rel_cwd == "." else rel_cwd), b64(cmd_str), str(a.timeout))]
    log(f"job {job}: {len(files)} files, {len(blob) >> 10} KB")
    p = subprocess.Popen(r.ssh_cmd(remote), stdin=subprocess.PIPE)
    try:
        p.stdin.write(blob)
        p.stdin.close()
    except BrokenPipeError:
        pass
    code = p.wait()
    if code == 255 and time.time() - t0 < 90:
        return unavailable("SSH over SSM failed (exit 255)")  # never started; after 90 s it may have run, so no rerun
    log(f"done: exit {code} in {time.time() - t0:.0f}s")
    return code


def _q(s):
    return s if re.fullmatch(r"[A-Za-z0-9_@%+=:,./-]+", s) else "'" + s.replace("'", "'\"'\"'") + "'"


if __name__ == "__main__":
    sys.exit(run())
