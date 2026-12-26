"""Run SENTINEL AI locally with one command.

Usage:
  python scripts/dev.py [up] [--lan] [--api-port 8000] [--web-port 5173] [--skip worker,frontend]
  python scripts/dev.py status
  python scripts/dev.py db init|start|stop

``up`` starts the project PostgreSQL cluster if there is one and it is not running, applies the
migrations, then runs the API, the worker and the frontend until Ctrl+C. It stops only what it
started: a database that was already running keeps running.

``--lan`` opens the app to phones in the same Wi-Fi. It serves a finished build instead of the development
server; the API and the database still answer only this computer. ``--lan 192.168.1.20`` names the address
when this computer has several.

``db init`` creates a cluster in SENTINEL_RUNTIME_DIR/pgdata with the user, password, port and
database of SENTINEL_DATABASE_URL, plus the ``sentinel_test`` database that the tests use.
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import psutil
from pg_tools import (
    LOCAL_HOSTS,
    connection_args,
    database_url,
    find_binary,
    get_settings,
    password_env,
    port_open,
)

from shared.network import lan_address

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = os.name == "nt"
# A separate process group, so that Ctrl+C reaches this script only and it can stop children in order.
GROUP = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {"start_new_session": True}
_print_lock = threading.Lock()


def say(message: str, source: str = "dev") -> None:
    with _print_lock:
        print(f"[{source:<8}] {message}", flush=True)


# -------------------------------------------------------------------------------- database ---
def pgdata() -> Path:
    return get_settings().runtime_dir / "pgdata"


def has_cluster() -> bool:
    return (pgdata() / "PG_VERSION").exists() and database_url().host in LOCAL_HOSTS


def _pg_ctl(*arguments: str) -> int:
    # The server inherits these handles, so a pipe here would never close.
    return subprocess.run([find_binary("pg_ctl"), "-D", str(pgdata()), *arguments],
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **GROUP).returncode


def cluster_running() -> bool:
    return _pg_ctl("status") == 0


def start_database() -> bool:
    """Return True if this call started the cluster."""
    if not has_cluster():
        raise SystemExit(f"There is no project cluster in {pgdata()}. Create one with: python scripts/dev.py db init")
    if cluster_running():
        return False
    port = database_url().port or 5432
    if port_open(port):
        raise SystemExit(f"Port {port} is in use by another PostgreSQL server or program.")
    log = get_settings().runtime_dir / "logs" / "postgres.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    if _pg_ctl("-o", f"-p {port} -c listen_addresses=localhost", "-l", str(log), "-w", "start"):
        raise SystemExit(f"PostgreSQL did not start. See {log}")
    say(f"PostgreSQL started on port {port}", "database")
    return True


def stop_database() -> None:
    if not cluster_running():
        say("PostgreSQL is not running", "database")
    elif _pg_ctl("-m", "fast", "-w", "stop"):
        raise SystemExit("PostgreSQL did not stop")
    else:
        say("PostgreSQL stopped", "database")


def init_database() -> None:
    url = database_url()
    if url.host not in LOCAL_HOSTS or not url.password or not url.username:
        raise SystemExit("SENTINEL_DATABASE_URL must point to localhost and contain a user and a password.")
    if pgdata().exists() and any(pgdata().iterdir()):
        raise SystemExit(f"{pgdata()} is not empty. Nothing was changed.")
    if port_open(url.port or 5432):
        raise SystemExit(f"Port {url.port} is already in use. Choose a free port in SENTINEL_DATABASE_URL.")
    pgdata().parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        password_file = Path(folder) / "password"
        password_file.write_text(url.password, encoding="utf-8")
        result = subprocess.run(
            [find_binary("initdb"), "-D", str(pgdata()), "-U", url.username, "-E", "UTF8", "--locale=C",
             "--auth=scram-sha-256", f"--pwfile={password_file}"], capture_output=True, text=True)
    if result.returncode:
        raise SystemExit(f"initdb failed: {result.stderr.strip()}")
    start_database()
    for name in (url.database, f"{url.database}_test"):
        subprocess.run([find_binary("createdb"), *connection_args(url), "--maintenance-db=postgres", name],
                       env=password_env(url), check=True)
        say(f"Created database {name}", "database")


# ------------------------------------------------------------------------------- processes ---
class Service:
    def __init__(self, name: str, command: list[str], env: dict[str, str], ready_url: str | None = None) -> None:
        self.name, self.ready_url = name, ready_url
        self.process = subprocess.Popen(
            command, cwd=ROOT, env={**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1", **env},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
            errors="replace", **GROUP)
        threading.Thread(target=self._forward, daemon=True).start()

    def _forward(self) -> None:
        for line in self.process.stdout:
            say(line.rstrip(), self.name)

    def is_ready(self) -> bool:
        if self.ready_url is None:
            return self.process.poll() is None
        try:
            with urllib.request.urlopen(self.ready_url, timeout=2) as response:  # noqa: S310 (localhost)
                return response.status == 200
        except (urllib.error.URLError, OSError):
            return False

    def stop(self) -> None:
        """Stop the whole tree: npm and uvicorn's reloader both run the real server as a child."""
        try:
            parent = psutil.Process(self.process.pid)
        except psutil.NoSuchProcess:
            return
        family = [*parent.children(recursive=True), parent]
        for process in family:
            try:
                process.terminate()
            except psutil.NoSuchProcess:
                pass  # it ended by itself in the meantime, which is what we want
        _, alive = psutil.wait_procs(family, timeout=8)
        for process in alive:
            process.kill()
        say("stopped", self.name)


def web_command(npm: str, port: int, lan: bool) -> list[str]:
    """The development server, or a finished build that listens on the network."""
    run = [npm, "--prefix", "frontend", "run"]
    if not lan:
        return [*run, "dev", "--", "--port", str(port), "--strictPort"]
    folder = str(get_settings().runtime_dir / "web")
    say("building the pages", "frontend")
    subprocess.run([*run, "build", "--", "--outDir", folder, "--emptyOutDir", "--logLevel", "warn"], cwd=ROOT, check=True)
    host = "0.0.0.0"  # noqa: S104 (the purpose of --lan)
    return [*run, "preview", "--", "--outDir", folder, "--host", host, "--port", str(port), "--strictPort"]


def _interrupt(*_: object) -> None:
    raise KeyboardInterrupt


def up(api_port: int, web_port: int, skip: set[str], lan: str | None = None) -> int:
    # a closed terminal or a process manager must clean up exactly like Ctrl+C
    for name in ("SIGTERM", "SIGBREAK", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), _interrupt)
    wanted = {"api": api_port, "frontend": web_port}
    for name, port in wanted.items():
        if name not in skip and port_open(port):
            option = "--api-port" if name == "api" else "--web-port"
            raise SystemExit(f"Port {port} is already in use. Stop that program or choose another port with {option}.")
    npm = shutil.which("npm")
    if "frontend" not in skip:
        if npm is None:
            raise SystemExit("npm was not found. Install Node.js 22 or use --skip frontend.")
        if not (ROOT / "frontend" / "node_modules").exists():
            raise SystemExit("Frontend packages are missing. Run: npm --prefix frontend ci")

    follow = lan == ""  # no address given: use the current one, also after a change of the Wi-Fi
    if follow:
        lan = lan_address()
        if lan is None:
            raise SystemExit("This computer is not in a home network. Connect to the Wi-Fi, or name the address: --lan 192.168.1.20")
    public = {"SENTINEL_PUBLIC_URL": f"http://{'{lan}' if follow else lan}:{web_port}"} if lan else {}

    started_database = start_database() if has_cluster() else False
    services: list[Service] = []
    code = 0
    try:
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True)
        if "api" not in skip:
            services.append(Service("api", [sys.executable, "-m", "uvicorn", "backend.main:app", "--port", str(api_port)],
                                    public, f"http://localhost:{api_port}/api/v1/health"))
        if "worker" not in skip:
            services.append(Service("worker", [sys.executable, "-m", "backend.worker"], {}))
        if "frontend" not in skip:
            services.append(Service(
                "frontend", web_command(npm, web_port, bool(lan)),
                {"SENTINEL_API_URL": f"http://localhost:{api_port}"}, f"http://localhost:{web_port}/"))
        waiting, deadline = list(services), time.monotonic() + 90
        while True:
            for service in list(waiting):
                if service.is_ready():
                    waiting.remove(service)
                    say(f"ready {service.ready_url or ''}".strip(), service.name)
                    if lan and not waiting:
                        say(f"phones in the same Wi-Fi: http://{lan}:{web_port}/phone")
            if follow and not waiting and (now := lan_address()) and now != lan:
                lan = now
                say(f"the network changed, phones now use: http://{lan}:{web_port}/phone")
            if waiting and time.monotonic() > deadline:
                say(f"not ready after 90 seconds: {', '.join(s.name for s in waiting)}")
                deadline = float("inf")
            ended = next((s for s in services if s.process.poll() is not None), None)
            if ended:
                say(f"exited with code {ended.process.returncode}, stopping the rest", ended.name)
                code = 1
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        say("stopping")
    except subprocess.CalledProcessError as exc:
        say(f"{'the build' if 'build' in exc.cmd else 'the migrations'} failed with code {exc.returncode}")
        code = 1
    finally:
        for service in reversed(services):
            service.stop()
        if started_database:
            stop_database()
    return code


def status(api_port: int, web_port: int) -> int:
    url = database_url()
    state = "running" if port_open(url.port or 5432, url.host or "localhost") else "not running"
    print(f"database  {url.host}:{url.port or 5432}  {state}{'  (project cluster)' if has_cluster() else ''}")
    for name, port in (("api", api_port), ("frontend", web_port)):
        print(f"{name:<9} localhost:{port}  {'running' if port_open(port) else 'not running'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", choices=["up", "status", "db"], default="up")
    parser.add_argument("action", nargs="?", choices=["init", "start", "stop"], help="for db")
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--web-port", type=int, default=5173)
    parser.add_argument("--skip", default="", help="comma-separated: api, worker, frontend")
    parser.add_argument("--lan", nargs="?", const="", metavar="ADDRESS", help="open the app to phones in the same Wi-Fi")
    args = parser.parse_args()
    skip = {name for name in args.skip.split(",") if name}
    if skip - {"api", "worker", "frontend"}:
        parser.error("--skip accepts api, worker and frontend")
    if (args.command == "db") != (args.action is not None):
        parser.error("use: db init, db start or db stop")
    if args.command == "db":
        if args.action == "start" and not start_database():
            say("PostgreSQL is already running", "database")
        elif args.action == "stop":
            stop_database()
        elif args.action == "init":
            init_database()
        return 0
    if args.command == "status":
        return status(args.api_port, args.web_port)
    if args.lan is not None and "frontend" in skip:
        parser.error("--lan needs the frontend")
    if args.lan:
        try:
            ipaddress.ip_address(args.lan)
        except ValueError:
            parser.error("--lan takes an address such as 192.168.1.20")
    return up(args.api_port, args.web_port, skip, args.lan)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
