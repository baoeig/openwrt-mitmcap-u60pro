"""Drop privileges, then start mitmweb in this process. Options never appear on the command line, so ps cannot reveal the web token."""

import ctypes
import grp
import os
import pwd
import re
import signal
import sys

sys.path.insert(0, "/usr/lib/mitmcap/site-packages")

CONFDIR = "/etc/mitmcap/ca"
env = os.environ


def drop_privileges() -> None:
    # When memory runs out, kill this process first so the router's other services are unaffected.
    with open("/proc/self/oom_score_adj", "w") as f:
        f.write("800")
    if os.getuid() == 0:
        user = pwd.getpwnam("mitmcap")
        os.setgroups([])
        os.setgid(grp.getgrnam("mitmcap").gr_gid)
        os.setuid(user.pw_uid)
    os.umask(0o077)
    # setuid clears this flag, so it must be set after dropping privileges: exit when the parent process goes away.
    ctypes.CDLL(None).prctl(1, signal.SIGTERM)


def host_pattern(domain: str) -> str:
    domain = domain.strip().lower()
    for prefix in ("*.", "."):
        domain = domain.removeprefix(prefix)
    return rf"^(.+\.)?{re.escape(domain)}(:\d+)?$"


def allow_embedding() -> None:
    """mitmweb forbids embedding by default; allow it only for the router's own admin pages."""
    from mitmproxy.tools.web import app

    hosts = [env["MITMCAP_WEB_IP"]]
    name = env.get("MITMCAP_HOSTNAME", "")
    if re.fullmatch(r"[A-Za-z0-9-]+", name):
        hosts += [name.lower(), f"{name.lower()}.lan"]
    ancestors = " ".join(f"http://{h}" for h in hosts)
    original = app.RequestHandler.set_default_headers

    def set_default_headers(self):
        original(self)
        self.clear_header("X-Frame-Options")
        policy = self._headers.get("Content-Security-Policy", "")
        self.set_header(
            "Content-Security-Policy", f"{policy}; frame-ancestors {ancestors}"
        )

    app.RequestHandler.set_default_headers = set_default_headers


def build_args() -> list[str]:
    with open(os.path.join(env["MITMCAP_RUN_DIR"], "token")) as f:
        token = f.read().strip()
    if len(token) < 32:
        sys.exit("Invalid web token")

    options = {
        "confdir": CONFDIR,
        "web_host": env["MITMCAP_WEB_IP"],
        "web_port": env["MITMCAP_WEB_PORT"],
        "web_open_browser": "false",
        # By default every connection is printed, which would flood the router's system log over long runs.
        "termlog_verbosity": "warn",
        "web_password": token,
        "stream_large_bodies": f"{int(env['MITMCAP_BODY_LIMIT'])}m",
    }
    # CVE-2026-114015 compatibility mode is always on; there is no configuration switch.
    options["boringfail"] = "true"
    save_dir = env.get("MITMCAP_SAVE_DIR", "")
    if save_dir:
        if os.path.isdir(save_dir) and os.access(save_dir, os.W_OK | os.X_OK):
            path = os.path.join(save_dir.replace("%", "%%"), "mitmcap-%Y%m%d-%H.mitm")
            options["save_stream_file"] = f"+{path}"
        else:
            print(f"Save directory is missing or not writable by user mitmcap, not saving: {save_dir}", flush=True)

    args = [
        "--mode",
        f"transparent@{env['MITMCAP_PROXY_IP']}:{env['MITMCAP_PROXY_PORT']}",
        "-s",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "addon.py"),
    ]
    for key, value in options.items():
        args += ["--set", f"{key}={value}"]
    for domain in env.get("MITMCAP_IGNORE_HOSTS", "").split():
        args += ["--ignore-hosts", host_pattern(domain)]
    return args


if __name__ == "__main__":
    drop_privileges()
    args = build_args()
    allow_embedding()
    from mitmproxy.tools.main import mitmweb

    mitmweb(args)
