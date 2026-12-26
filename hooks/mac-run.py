#!/usr/bin/env python3
# One command that waits for a heavy-job slot: `mac-run.py [--max-wait MIN] -- <command...>`, first come first served, mac-guard's limits.
import contextlib, fcntl, hashlib, importlib.util, os, shlex, signal, subprocess, sys, time

spec = importlib.util.spec_from_file_location("mac_guard", os.path.join(os.path.dirname(os.path.realpath(__file__)), "mac-guard.py"))
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

STATE_DIR = os.path.expanduser("~/.claude/hooks/state/mac-run")
POLL = 15
KEEP_PLACE = 5 * 60  # a command asked again this soon after it gave up keeps its place
USAGE = "usage: mac-run.py [--max-wait MINUTES] -- <command...>"


def not_run(why):
    print(f"error: fail: tests NOT run: {why}", file=sys.stderr, flush=True)


def say(text):
    print(f"mac-run: {text}", file=sys.stderr, flush=True)


@contextlib.contextmanager
def locked():
    with open(os.path.join(STATE_DIR, "lock"), "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def alive(path):
    """A live mac-run holds an flock on its ticket; the system drops it when the process dies."""
    with open(path) as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return True
    return False


def tickets():
    """(path, seq, state, started, pid, alive) of every ticket; removes the dead ones that hold no place. Call under locked()."""
    found, folder = [], os.path.join(STATE_DIR, "q")
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        try:
            with open(path) as f:
                seq, state, started, pid = f.read().split()
            live = alive(path)
            if not live and (state == "running" or time.time() - os.path.getmtime(path) >= KEEP_PLACE):
                os.remove(path)
                continue
            found.append((path, int(seq), state, float(started), int(pid), live))
        except ValueError:
            if not alive(path):
                os.remove(path)
    return found


def record(ticket, seq, state, started=0):
    ticket.seek(0)
    ticket.truncate()
    ticket.write(f"{seq} {state} {started} {os.getpid()}")
    ticket.flush()


def take_ticket(command):
    os.makedirs(os.path.join(STATE_DIR, "q"), exist_ok=True)
    key = hashlib.md5("\0".join([os.getcwd(), *command]).encode()).hexdigest()
    with locked():
        old = {t[0]: t for t in tickets()}
        path, seq = os.path.join(STATE_DIR, "q", key), None
        if path in old and old[path][5]:
            path += f".{os.getpid()}"
        elif path in old:
            seq = old[path][1]
        if seq is None:
            counter = os.path.join(STATE_DIR, "counter")
            try:
                with open(counter) as f:
                    seq = int(f.read()) + 1
            except (OSError, ValueError):
                seq = 1 + max((t[1] for t in old.values()), default=0)
            with open(counter, "w") as f:
                f.write(str(seq))
        ticket = open(path, "w")
        fcntl.flock(ticket, fcntl.LOCK_EX)
        record(ticket, seq, "waiting")
    return path, ticket, seq


def goes_to_server(command, env):
    """True when remote-test's route-heavy hook sends this command, typed directly, to the test server."""
    try:
        here = os.path.dirname(os.path.realpath(__file__))
        path = os.path.join(here, "..", "remote-test", "hooks", "route-heavy.py")
        if not os.path.exists(path):  # the installed copy lives in ~/.claude/hooks
            path = os.path.expanduser("~/Desktop/Repos/orchestrator/remote-test/hooks/route-heavy.py")
        found = importlib.util.spec_from_file_location("route_heavy", path)
        route = importlib.util.module_from_spec(found)
        found.loader.exec_module(route)
        prefix = [f"{k}={env[k]}" for k in ("ALLOW_FULL_SUITE", "REMOTE_TEST") if env.get(k) in ("0", "1")]
        return (os.path.exists(route.RT) and os.path.exists(route.CONFIG)
                and route.goes_to_server(" ".join([*prefix, shlex.join(command)]), os.getcwd()))
    except Exception:
        return False


def with_running(ps_text, running):
    """Shows each mac-run job ({pid: start time}) to guard.count_jobs as one job, also before ps can see it."""
    lines, parents = [], {}
    for line in ps_text.splitlines():
        parts = line.split(None, 2)
        if len(parts) > 2 and parts[0].isdigit() and int(parts[0]) in running:
            parents[int(parts[0])] = parts[1]
        else:
            lines.append(line)
    for pid, started in running.items():
        age = max(0, int(time.time() - started))
        lines.append(f"{pid} {parents.get(pid, 1)} {age // 60}:{age % 60:02d} bun test")
    return "\n".join(lines)


def problem(running):
    """(limit, text) of the first of mac-guard's checks that fails, else None."""
    read = guard.output_of

    def output_of(override, argv):
        text = read(override, argv)
        return with_running(text, running) if override == "MAC_GUARD_PS_FILE" else text

    guard.output_of = output_of
    try:
        for check in (guard.disk_problem, guard.load_problem, guard.memory_problem, guard.jobs_problem):
            try:
                found = check()
            except Exception:
                name = check.__name__.removesuffix("_problem")
                return "reading", f"the {name} reading could not be read"
            if found:
                return found[0], found[2]
    finally:
        guard.output_of = read


def wait_for_slot(command, max_wait):
    """Holds until it is this command's turn and the checks pass; returns (path, open ticket), or None after saying why not."""
    path, ticket, seq = take_ticket(command)
    start, told = time.monotonic(), False
    while True:
        with locked():
            others = [t for t in tickets() if t[5] and t[0] != path]
            ahead = sum(t[2] == "waiting" and t[1] < seq for t in others)
            if ahead:
                found = "queue", f"{ahead} earlier command(s) are waiting"
            else:
                found = problem({t[4]: t[3] for t in others if t[2] == "running"})
            if not found:
                record(ticket, seq, "running", time.time())
                return path, ticket
            if found[0] == "disk":
                os.remove(path)
                not_run(f"{found[1]}. Waiting will not help: the disk needs a cleanup.")
                return None
        left = max_wait - (time.monotonic() - start)
        if left <= 0:
            os.utime(path)
            not_run(f"mac-run gave up after {max_wait / 60:g} minutes, because {found[1]}. "
                    "Your place is kept for 5 minutes: run the same command again to keep it.")
            return None
        if not told:
            say(f"waiting to start, because {found[1]}.")
            told = True
        os.utime(path)
        time.sleep(min(POLL, left))


def run(command, env):
    child = None

    def forward(number, frame):
        if child:
            child.send_signal(number)

    try:
        child = subprocess.Popen(command, env=env)
    except OSError as e:
        say(f"cannot start {command[0]}: {e.strerror}")
        return 127 if isinstance(e, FileNotFoundError) else 126
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGALRM):
        signal.signal(number, forward)
    code = child.wait()
    return code if code >= 0 else 128 - code


def main(argv, env=None):
    max_wait = 4.0
    try:
        split = argv.index("--")
        options, command = argv[:split], argv[split + 1:]
        if options:
            flag, value = options
            max_wait = float(value)
            if flag != "--max-wait" or not max_wait >= 0:
                raise ValueError
        if not command:
            raise ValueError
    except ValueError:
        say(USAGE)
        return 2
    if goes_to_server(command, os.environ if env is None else env):
        say("NOT started: run this without mac-run, it goes to the test server.")
        return 2
    if os.path.exists(os.environ.get("MAC_GUARD_OFF") or os.path.expanduser("~/.claude/hooks/mac-guard.off")):
        return run(command, env)  # the owner's off switch, as in the hook
    held = wait_for_slot(command, max_wait * 60)
    if not held:
        return 75
    say(f"starting {os.path.basename(command[0])}")
    try:
        return run(command, env)
    finally:
        with locked():
            with contextlib.suppress(FileNotFoundError):
                os.remove(held[0])


if __name__ == "__main__":
    # MAC_GUARD_* fake the readings in tests; here they could come from the command text, so the checks never see them.
    original = dict(os.environ)
    for name in [n for n in os.environ if n.startswith("MAC_GUARD")]:
        del os.environ[name]
    try:
        sys.exit(main(sys.argv[1:], original))
    except KeyboardInterrupt:
        sys.exit(130)
