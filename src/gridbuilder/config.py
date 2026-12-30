"""Profiles (config.json) and credentials. Credentials use DPAPI on Windows and WSL."""
import base64
import json
import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from .i18n import detect

ENVS = ("hml", "prd")
API_PATH = "/api/v1/gridbuilder"


class Failure(Exception):
    """Expected error. The message goes to the agent or to the terminal."""


def _dir(var, windows, unix):
    if os.name == "nt":
        return Path(os.environ.get(windows) or Path.home()) / "gridbuilder"
    return Path(os.environ.get(var) or Path.home() / unix) / "gridbuilder"


CONFIG_DIR = _dir("XDG_CONFIG_HOME", "APPDATA", ".config")
BACKUP_DIR = _dir("XDG_DATA_HOME", "LOCALAPPDATA", ".local/share") / "backup"


def load():
    try:
        cfg = json.loads((CONFIG_DIR / "config.json").read_text("utf-8"))
    except FileNotFoundError:
        cfg = {}
    except ValueError as e:
        raise Failure(f"Invalid {CONFIG_DIR / 'config.json'}: {e}")
    return {"language": cfg.get("language") or detect(), "default": cfg.get("default"), "profiles": cfg.get("profiles") or {}}


def save(cfg):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_DIR / "config.json.tmp"
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", "utf-8")
    tmp.replace(CONFIG_DIR / "config.json")


def profile(cfg, env=None):
    """(env, profile) for the requested or default environment."""
    env = env or cfg["default"]
    if not cfg["profiles"]:
        raise Failure("Not configured. Ask the user to run `gridbuilder config` in a terminal.")
    if env not in cfg["profiles"]:
        raise Failure(f"Environment {env!r} is not configured. Configured: {', '.join(cfg['profiles'])}. "
                      f"The user can add it with `gridbuilder config`.")
    return env, cfg["profiles"][env]


def clean_url(text):
    """REST base address, or None. Accepts the address of any route below it."""
    text = text.strip()
    p = urlsplit(text if "://" in text else "https://" + text)
    try:
        port = p.port
    except ValueError:
        return None
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password or p.query or p.fragment:
        return None
    host = f"[{p.hostname}]" if ":" in p.hostname else p.hostname
    return f"{p.scheme}://{host}{f':{port}' if port else ''}{p.path.split('/api/')[0].rstrip('/')}"


# ------------------------------------------------------------------ credentials

def _powershell_path():
    if os.name == "nt":
        return shutil.which("powershell.exe")
    wsl = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
    return wsl if os.path.exists(wsl) else None


# Works in Constrained Language Mode: cmdlets only. Text crosses as character codes, never in the command line.
_PS_SAVE = r"""
$dir = Join-Path (Join-Path $env:LOCALAPPDATA 'gridbuilder') '__ENV__'
$u = Read-Host; $p = Read-Host
$s = ConvertTo-SecureString -String (-join [char[]][int[]]($p -split ',')) -AsPlainText -Force
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$s | ConvertFrom-SecureString | Set-Content -Path (Join-Path $dir 'cred.txt')
(-join [char[]][int[]]($u -split ',')) | Set-Content -Encoding UTF8 -Path (Join-Path $dir 'user.txt')
Write-Output 'SAVED'
"""
_PS_LOAD = r"""
$dir = Join-Path (Join-Path $env:LOCALAPPDATA 'gridbuilder') '__ENV__'
$fu = Join-Path $dir 'user.txt'; $fp = Join-Path $dir 'cred.txt'
if (-not ((Test-Path $fu) -and (Test-Path $fp))) { Write-Output 'NONE'; exit 0 }
$u = Get-Content -Encoding UTF8 -Path $fu
$n = New-Object System.Management.Automation.PSCredential('x', (Get-Content -Path $fp | ConvertTo-SecureString))
Write-Output ('U:' + (([int[]][char[]][string]$u) -join ','))
Write-Output ('P:' + (([int[]][char[]]$n.GetNetworkCredential().Password) -join ','))
"""
_PS_ASK = r"""
$m = Read-Host; $d = Read-Host
$a = @{ Message = (-join [char[]][int[]]($m -split ',')) }
if ($d) { $a.UserName = (-join [char[]][int[]]($d -split ',')) }
$c = Get-Credential @a
if ($c -eq $null) { Write-Output 'CANCELLED'; exit 0 }
Write-Output ('U:' + (([int[]][char[]][string]$c.UserName) -join ','))
Write-Output ('P:' + (([int[]][char[]]$c.GetNetworkCredential().Password) -join ','))
"""
_PS_DELETE = r"""
$dir = Join-Path (Join-Path $env:LOCALAPPDATA 'gridbuilder') '__ENV__'
foreach ($a in 'user.txt', 'cred.txt') { $f = Join-Path $dir $a; if (Test-Path $f) { Remove-Item -Force $f } }
"""


def _ps(script, env, text="", timeout=60):
    if env not in ENVS:
        raise Failure(f"Invalid environment: {env!r}")
    code = base64.b64encode(script.replace("__ENV__", env).encode("utf-16-le")).decode()
    try:
        p = subprocess.run([_powershell_path(), "-NoProfile", "-STA", "-EncodedCommand", code], input=text.encode("ascii"),
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout, cwd=None if os.name == "nt" else "/mnt/c")
    except subprocess.TimeoutExpired:
        raise Failure("Windows PowerShell did not answer in time" + (": the login window was left open. Tell the user before retrying."
                                                                    if script is _PS_ASK else "."))
    except OSError as e:
        raise Failure(f"Windows PowerShell failed: {type(e).__name__}")
    return p.stdout.decode("ascii", "replace")


def _codes(s):
    raw = s.encode("utf-16-le")
    return ",".join(str(int.from_bytes(raw[i:i + 2], "little")) for i in range(0, len(raw), 2))


def _text(codes):
    return b"".join(int(c).to_bytes(2, "little") for c in codes.split(",")).decode("utf-16-le")


def _pair(out):
    found = dict(x.strip().split(":", 1) for x in out.splitlines() if x[:2] in ("U:", "P:"))
    return (_text(found["U"]), _text(found["P"])) if found.get("U") and found.get("P") else None


def _plain_file(env):
    return CONFIG_DIR / f"credentials-{env}.json"


def plain_store(env):
    """Path of the unencrypted store, or None when DPAPI is available."""
    return None if _powershell_path() else _plain_file(env)


def ask_login(env, message, user=""):
    """Opens the Windows sign-in dialog. Returns (user, password), or None if cancelled or left blank. Does not store anything."""
    if not _powershell_path():
        raise Failure("The login window exists only on Windows and WSL. Ask the user to run `gridbuilder config` in a terminal.")
    found = _pair(_ps(_PS_ASK, env, f"{_codes(message)}\n{_codes(user)}\n", timeout=300))
    return (found[0].lstrip("\\"), found[1]) if found else None  # some Windows versions return "\\user"


def save_login(env, user, password):
    if _powershell_path():
        if "SAVED" not in _ps(_PS_SAVE, env, f"{_codes(user)}\n{_codes(password)}\n"):
            raise Failure("Windows could not store the login.")
        return
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    f = _plain_file(env)
    f.unlink(missing_ok=True)
    with os.fdopen(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as h:
        json.dump({"user": user, "password": password}, h)


def load_login(env):
    """(user, password) or None."""
    if _powershell_path():
        return _pair(_ps(_PS_LOAD, env))
    try:
        d = json.loads(_plain_file(env).read_text("utf-8"))
        return d["user"], d["password"]
    except (OSError, ValueError, KeyError):
        return None


def delete_login(env):
    if _powershell_path():
        _ps(_PS_DELETE, env)
    else:
        _plain_file(env).unlink(missing_ok=True)
