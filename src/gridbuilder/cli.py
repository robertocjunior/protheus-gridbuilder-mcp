"""`gridbuilder` command."""
import argparse
import getpass
import json
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__, config
from .api import UntrustedCertificate, Rejected, basic, http, parse
from .config import ENVS, Failure
from .i18n import LANGS, tr

AGENTS = {
    "claude": (["mcp", "remove", "-s", "user", "gridbuilder"], ["mcp", "add", "-s", "user", "gridbuilder", "--"]),
    "agy": (["mcp", "remove", "gridbuilder"], ["mcp", "add", "gridbuilder"]),
    "gemini": (["mcp", "remove", "-s", "user", "gridbuilder"], ["mcp", "add", "-s", "user", "gridbuilder"]),
}


class Cancelled(Exception):
    pass


def ask(label, default="", check=lambda v: v):
    """Repeats until check() returns something."""
    lang = _lang[0]
    while True:
        v = check(input(f"{label}{f' [{default}]' if default else ''}: ").strip() or default)
        if v:
            return v
        print(tr(lang, "invalid"))


def confirmed(text):
    return input(f"{text} ({tr(_lang[0], 'yes')}/N) ").strip().lower().startswith(("y", "s"))


def yes(text):
    if not confirmed(text):
        raise Cancelled


_lang = ["en"]


def cmd_config(a):
    cfg = config.load()
    _lang[0] = cfg["language"]
    lang = a.language or ask(f"{tr(_lang[0], 'language')} ({', '.join(LANGS)})", cfg["language"], lambda v: v if v in LANGS else None)
    _lang[0] = cfg["language"] = lang
    env = a.env or ask(tr(lang, "env"), cfg["default"] or "hml", lambda v: v.lower() if v.lower() in ENVS else None)
    old = cfg["profiles"].get(env, {})
    url = config.clean_url(a.url) if a.url else ask(tr(lang, "url"), old.get("url", ""), config.clean_url)
    if not url:
        raise Failure(tr(lang, "invalid"))
    new = {"url": url}
    if url.startswith("http://"):
        yes(tr(lang, "http"))
        new["allow_http"] = True
    saved = config.load_login(env)
    same = saved and old.get("url") == url and a.user in (None, saved[0])  # never sends a stored password to a new address
    if same and not confirmed(tr(lang, "change_login", user=saved[0])):
        login = saved
    elif config.plain_store(env):  # no Windows dialog on this system
        user = a.user or ask(tr(lang, "user"), saved[0] if saved else "")
        login = user, getpass.getpass(tr(lang, "password") + ": ")
    else:
        print(tr(lang, "login_window"))
        login = config.ask_login(env, tr(lang, "login_message", env=tr(lang, env), url=url), a.user or (saved[0] if saved else ""))
    if not login or not login[1]:
        raise Cancelled

    print(tr(lang, "testing"))
    problem = status = None
    while True:
        try:
            status = parse(*http(new, "GET", "/status", auth=basic(*login)))
        except UntrustedCertificate as e:
            yes(tr(lang, "cert", why=e.why, fp=":".join(e.fingerprint[i:i + 2] for i in range(0, 64, 2)).upper()))
            new["cert_sha256"] = e.fingerprint
            continue
        except Rejected:
            print(tr(lang, "rejected"))
            return 1
        except Failure as e:
            problem = e
        break

    config.save_login(env, *login)
    cfg["profiles"][env] = new
    cfg["default"] = env if a.default or not cfg["default"] or len(cfg["profiles"]) == 1 else cfg["default"]
    config.save(cfg)
    if problem:
        print(f"{tr(lang, 'saved_untested')}\n{problem}")
    else:
        print(tr(lang, "ok", user=status["usuario"], db=status["banco"], n=status["grades"]))
        print(tr(lang, "saved", env=cfg["default"]))
    if config.plain_store(env):
        print(tr(lang, "plain_store", path=config.plain_store(env)))
    return 1 if problem else 0


def cmd_use(a):
    cfg = config.load()
    cfg["default"] = config.profile(cfg, a.env)[0]
    config.save(cfg)
    print(tr(cfg["language"], "saved", env=a.env))


def cmd_status(a):
    from .server import grid_status
    print(json.dumps(grid_status({"environment": a.env}), ensure_ascii=False, indent=2))


def cmd_logout(a):
    config.delete_login(a.env)
    print(tr(config.load()["language"], "logout", env=a.env))


def cmd_install(a):
    exe = shutil.which("gridbuilder") or str(Path(sys.argv[0]).resolve())
    if a.agent == "print":
        print(json.dumps({"mcpServers": {"gridbuilder": {"command": exe, "args": ["mcp"]}}}, indent=2))
        return 0
    lang, done = config.load()["language"], 0
    for name in [a.agent] if a.agent != "all" else AGENTS:
        cli = shutil.which(name)
        if not cli:
            if a.agent != "all":
                print(tr(lang, "not_found", agent=name))
            continue
        remove, add = AGENTS[name]
        subprocess.run([cli, *remove], capture_output=True, stdin=subprocess.DEVNULL)
        p = subprocess.run([cli, *add, exe, "mcp"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if p.returncode:
            print(f"{name}: {(p.stderr or p.stdout).strip()}")
            continue
        print(tr(lang, "installed", agent=name))
        done += 1
    return 0 if done else 1


def cmd_validate(a):
    from .validator import prepare
    try:
        data = json.loads(Path(a.file).read_text("utf-8-sig"))
    except (OSError, ValueError) as e:
        raise Failure(f"{a.file}: {e}")
    gs, warnings = prepare(data["grids"] if isinstance(data, dict) and isinstance(data.get("grids"), list) else [data])
    for w in warnings:
        print("WARNING:", w)
    print("Valid format (SQL not executed): " + ", ".join(f"{g['code']} - {g['title']}" for g in gs))


def cmd_mcp(_):
    from .server import serve
    serve()


def main():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="gridbuilder", description="Lets AI agents build reports in the Protheus Grid Builder (MCP).")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("config", help="set address, environment type (hml/prd), user and password")
    c.add_argument("--env", choices=ENVS)
    c.add_argument("--url")
    c.add_argument("--user")
    c.add_argument("--language", choices=list(LANGS))
    c.add_argument("--default", action="store_true", help="make this the default environment")
    c.set_defaults(func=cmd_config)
    c = sub.add_parser("use", help="choose the default environment")
    c.add_argument("env", choices=ENVS)
    c.set_defaults(func=cmd_use)
    c = sub.add_parser("status", help="test the connection")
    c.add_argument("--env", choices=ENVS)
    c.set_defaults(func=cmd_status)
    c = sub.add_parser("logout", help="remove the stored login")
    c.add_argument("env", choices=ENVS)
    c.set_defaults(func=cmd_logout)
    c = sub.add_parser("install", help="register the MCP server in your agents")
    c.add_argument("agent", nargs="?", default="all", choices=["all", *AGENTS, "print"], help="'print' shows the JSON for other agents")
    c.set_defaults(func=cmd_install)
    c = sub.add_parser("validate", help="validate a grid .json file")
    c.add_argument("file")
    c.set_defaults(func=cmd_validate)
    sub.add_parser("mcp", help="run the MCP server (started by the agent)").set_defaults(func=cmd_mcp)
    a = ap.parse_args()
    try:
        return a.func(a) or 0
    except (Cancelled, KeyboardInterrupt, EOFError):
        print("\n" + tr(config.load()["language"] if a.cmd != "config" else _lang[0], "cancelled"))
        return 1
    except Failure as e:
        print(e, file=sys.stderr)
        return 1
