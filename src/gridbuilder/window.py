"""Authorization window (Tk). Runs as a separate process: JSON on stdin, answer on stdout.

This file is executed by path and must not import the package: the interpreter may be another one that has Tk.
"""
import json
import os
import secrets
import shutil
import subprocess
import sys

KEEP = ("PATH", "HOME", "LANG", "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "WSL_INTEROP", "WSL_DISTRO_NAME",
        "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE")
TIMEOUT_MS = 540_000


class WindowError(Exception):
    pass


def _interpreter(env):
    """On Linux prefer a system Python with Tk: it has proper fonts, which standalone builds lack."""
    if sys.platform.startswith("linux"):
        for exe in ("/usr/bin/python3", shutil.which("python3"), sys.executable):
            if exe and os.path.exists(exe) and subprocess.run([exe, "-I", "-c", "import tkinter"], capture_output=True, env=env).returncode == 0:
                return exe
        raise WindowError("no Python with Tk; install python3-tk, or reinstall with `uv tool install --managed-python`")
    return sys.executable


def ask(data):
    """True only if the user clicked the confirmation button. If the window cannot open: WindowError."""
    env = {k: os.environ[k] for k in KEEP if k in os.environ}
    if sys.platform.startswith("linux"):
        env.setdefault("DISPLAY", ":0")
    data = {**data, "token": secrets.token_hex(16)}
    data["fields"] = [[k, _visible(v)] for k, v in data.get("fields", []) if v]
    p = subprocess.run([_interpreter(env), "-I", os.path.abspath(__file__)], input=json.dumps(data).encode(),
                       capture_output=True, env=env)
    if p.returncode:
        raise WindowError((p.stderr.decode("utf-8", "replace").strip().splitlines() or ["unknown error"])[-1])
    try:
        out = json.loads(p.stdout or b"null")
    except ValueError:
        return False
    return isinstance(out, dict) and out.get("token") == data["token"]


def _visible(s):
    """No invisible characters that could disguise the text."""
    return "".join(c if c == "\n" or c.isprintable() else f"<U+{ord(c):04X}>" for c in s)


def main():
    d = json.load(sys.stdin)
    import tkinter as tk
    from tkinter import font
    bg, fg, muted = "#f6f7f9", "#1c1f24", "#5d6570"
    color = "#b3261e" if d.get("danger") else "#1b6e3c"
    r = tk.Tk(className="gridbuilder")
    r.withdraw()  # window managers only honor a position set before the window appears
    r.title(d["title"])
    r.configure(bg=bg)
    r.attributes("-topmost", True)
    fam = next((f for f in ("Segoe UI", "Ubuntu", "DejaVu Sans", "Helvetica Neue", "Noto Sans") if f in font.families()), "TkDefaultFont")
    w, answer = 820, {}

    tk.Label(r, text=d["banner"], bg=color, fg="white", font=(fam, 16, "bold"), anchor="w", justify="left", wraplength=w - 40,
             padx=18, pady=12).pack(fill="x")
    grid = tk.Frame(r, bg=bg)
    grid.pack(fill="both", expand=True, padx=18, pady=(12, 8))
    grid.columnconfigure(1, weight=1)
    row = 0
    for k, v in d["fields"]:
        tk.Label(grid, text=k, bg=bg, fg=muted, font=(fam, 12), anchor="nw").grid(row=row, column=0, sticky="nw", padx=(0, 16), pady=3)
        tk.Label(grid, text=v if len(v) <= 700 else v[:700] + " (...)", bg=bg, fg=fg, font=(fam, 12), anchor="nw", justify="left",
                 wraplength=w - 260).grid(row=row, column=1, sticky="nw", pady=3)
        row += 1

    def done(ok):
        if ok:
            answer["token"] = d["token"]
        r.destroy()

    bar = tk.Frame(r, bg=bg)
    bar.pack(side="bottom", fill="x", padx=18, pady=14)
    ok = tk.Button(bar, text=d["ok"], font=(fam, 12, "bold"), bg=color, fg="white", activebackground=color, activeforeground="white",
                   relief="flat", padx=14, pady=6, state="disabled", command=lambda: done(True))
    ok.pack(side="right", padx=(10, 0))
    no = tk.Button(bar, text=d["cancel"], font=(fam, 12), relief="flat", bg="#dfe3e8", padx=14, pady=6, command=lambda: done(False))
    no.pack(side="right")
    tk.Label(bar, text=d["hint"], bg=bg, fg=muted, font=(fam, 10)).pack(side="left")

    r.protocol("WM_DELETE_WINDOW", lambda: done(False))
    r.bind("<Escape>", lambda e: done(False))
    r.after(200, lambda: (r.lift(), no.focus_force()))
    r.after(1000, lambda: ok.configure(state="normal"))  # avoids an accidental click when the window appears
    r.update_idletasks()
    h = min(r.winfo_reqheight(), r.winfo_screenheight() - 80)
    r.geometry(f"{w}x{h}+{max(0, (min(r.winfo_screenwidth(), 1920) - w) // 2)}+{max(0, (min(r.winfo_screenheight(), 1080) - h) // 3)}")
    r.deiconify()
    r.after(TIMEOUT_MS, lambda: done(False))
    r.mainloop()
    if answer.get("token"):
        print(json.dumps(answer))


if __name__ == "__main__":
    main()
