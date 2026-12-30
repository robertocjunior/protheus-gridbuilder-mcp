"""python3 -m unittest discover tests (no network, no windows, nothing outside a temporary folder)"""
import copy
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from gridbuilder import api, cli, config, i18n, server as s, window
from gridbuilder.config import Failure
from gridbuilder.validator import prepare


def grid(code="NEW", **k):
    return {"code": code, "title": "Título " + code, "allowed_groups": ["000000"], "tables": [
        {"sql": "SELECT A1_COD AS COD FROM SA1010 WHERE D_E_L_E_T_ = ' ' ORDER BY A1_COD", "columns": [{"field": "COD"}]}], **k}


class FakeApi:
    def __init__(self, *gs):
        self.base = {g["code"]: g for g in prepare(list(gs))[0]}
        self.sql_error = None

    def rev(self, c):
        return hashlib.md5(json.dumps(self.base[c], sort_keys=True).encode()).hexdigest()

    def call(self, method, path, body=None, query=None):
        if path == "/grids" and method == "GET":
            return {"grids": [{**{k: g[k] for k in ("code", "title", "layout", "allowed_groups", "hidden")}, "abre": [], "valida": True,
                               "revision": self.rev(c)} for c, g in self.base.items()]}
        if path == "/test":
            t = {"index": 1, "ok": not self.sql_error, "rows": [], "columns": [{"field": "COD", "type": "C"}]}
            return {"ok": t["ok"], "tables": [{**t, "erro": self.sql_error} if self.sql_error else t]}
        if path == "/grids":
            new = [g["code"] for g in body["grids"] if g["code"] not in self.base]
            for g in body["grids"]:
                c = g["code"]
                if c in self.base:
                    if body["replace"].get(c) != self.rev(c):
                        raise api.ApiError(409, "REVISAO_DIFERENTE", "x")
                    g = {**g, "allowed_groups": self.base[c]["allowed_groups"]}
                self.base[c] = copy.deepcopy(g)
            codes = [g["code"] for g in body["grids"]]
            return {"criadas": new, "substituidas": [c for c in codes if c not in new], "revisions": {c: self.rev(c) for c in codes},
                    "permissoesRepassadas": []}
        c = path.split("/")[2]
        if c not in self.base:
            raise api.ApiError(404, "NAO_ENCONTRADA", "x")
        if method == "GET":
            return {"grids": [copy.deepcopy(self.base[c])], "revisions": {c: self.rev(c)}, "faltando": [], "abertaPor": []}
        if (query or body)["revision"] != self.rev(c):
            raise api.ApiError(409, "REVISAO_DIFERENTE", "x")
        if method == "DELETE":
            del self.base[c]
            return {"excluida": c, "linksQuebrados": []}
        if path.endswith("visibility"):
            self.base[c]["hidden"] = body["hidden"]
            return {"hidden": body["hidden"], "revision": self.rev(c)}
        before, self.base[c]["allowed_groups"] = self.base[c]["allowed_groups"], body["allowed_groups"]
        return {"antes": before, "allowed_groups": body["allowed_groups"], "revision": self.rev(c), "permissoesRepassadas": []}


class Isolated(unittest.TestCase):
    """Temporary configuration, credentials in memory."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.logins, self.windows, self.answers, self.screens = Path(tmp.name), {}, [], [], []
        for target, name, value in [
                (config, "CONFIG_DIR", self.tmp / "cfg"), (config, "BACKUP_DIR", self.tmp / "backup"),
                (config, "load_login", self.logins.get), (config, "delete_login", lambda e: self.logins.pop(e, None)),
                (config, "save_login", lambda e, u, p: self.logins.__setitem__(e, (u, p))),
                (config, "ask_login", lambda e, m, u="": self.screens.append(m) or (self.answers.pop(0) if self.answers else None)),
                (config, "plain_store", lambda e: None),
                (window, "ask", lambda d: self.windows.append(d) or bool(self.answers and self.answers.pop(0)))]:
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        config.save({"language": "pt", "default": "hml", "profiles": {e: {"url": f"https://{e}.example.com/rest"} for e in config.ENVS}})


class Rules(Isolated):
    def setUp(self):
        super().setUp()
        s.created.clear()
        s.apis.clear()
        self.hml, self.prd = FakeApi(grid("OLD")), FakeApi(grid("OLD"))
        s.apis.update(hml=self.hml, prd=self.prd)
        self.addCleanup(s.apis.clear)

    def create(self, code="NEW", **k):
        return s.grid_save({"mode": "create", "grids": [grid(code)], "confirmed_by_user": True, **k})

    def update_old(self, **k):
        return s.grid_save({"mode": "update", "grids": [grid("OLD", title="X")], "revisions": {"OLD": self.hml.rev("OLD")}, **k})

    def test_delete_own_grid_does_not_ask(self):
        self.create()
        s.grid_permissions({"code": "NEW", "groups": ["000012"]})
        s.grid_hide({"code": "NEW", "hidden": True})
        s.grid_delete({"code": "NEW"})
        self.assertEqual(self.windows, [])
        self.assertNotIn("NEW", self.hml.base)

    def test_delete_old_grid_asks_and_respects_denial(self):
        with self.assertRaisesRegex(Failure, "DENIED"):
            s.grid_delete({"code": "OLD", "reason": "teste"})
        self.assertIn("OLD", self.hml.base)
        self.assertIn("HOMOLOGAÇÃO", self.windows[0]["banner"])

    def test_delete_old_grid_authorized_keeps_copy(self):
        self.answers = [True]
        r = s.grid_delete({"code": "OLD", "reason": "teste"})
        self.assertNotIn("OLD", self.hml.base)
        self.assertEqual(json.loads(Path(r["backup"]).read_text("utf-8"))["code"], "OLD")

    def test_delete_old_grid_needs_reason(self):
        with self.assertRaisesRegex(Failure, "reason"):
            s.grid_delete({"code": "OLD"})

    def test_updating_does_not_make_it_mine(self):
        self.update_old()
        self.assertEqual(self.windows, [])
        with self.assertRaisesRegex(Failure, "DENIED"):
            s.grid_delete({"code": "OLD", "reason": "teste"})

    def test_own_grid_changed_by_someone_else_asks(self):
        self.create()
        self.hml.base["NEW"]["title"] = "Changed in the builder"
        with self.assertRaisesRegex(Failure, "DENIED"):
            s.grid_delete({"code": "NEW", "reason": "teste"})

    def test_created_in_hml_is_not_mine_in_prd(self):
        self.create("OLD2")
        self.prd.base["OLD2"] = copy.deepcopy(self.hml.base["OLD2"])
        with self.assertRaisesRegex(Failure, "DENIED"):
            s.grid_delete({"code": "OLD2", "reason": "teste", "environment": "prd"})

    def test_every_write_in_prd_asks(self):
        e = {"environment": "prd", "reason": "teste"}
        for f in (lambda: self.create(**e), lambda: self.update_old(**e), lambda: s.grid_hide({"code": "OLD", "hidden": True, **e}),
                  lambda: s.grid_permissions({"code": "OLD", "groups": ["000012"], **e}), lambda: s.grid_delete({"code": "OLD", **e})):
            before = copy.deepcopy(self.prd.base)
            with self.assertRaisesRegex(Failure, "DENIED"):
                f()
            self.assertEqual(self.prd.base, before)
        self.assertEqual(len(self.windows), 5)
        self.answers = [True] * 2
        self.create(**e)
        s.grid_delete({"code": "NEW", **e})
        self.assertEqual(len(self.windows), 7)

    def test_no_window_means_nothing_done(self):
        with mock.patch.object(window, "ask", side_effect=window.WindowError("no display")), self.assertRaisesRegex(Failure, "Nothing was done"):
            s.grid_delete({"code": "OLD", "reason": "teste"})
        self.assertIn("OLD", self.hml.base)

    def test_create_does_not_replace(self):
        with self.assertRaisesRegex(Failure, "Already exists"):
            self.create("OLD")

    def test_new_grid_needs_answers_from_the_user(self):
        no_access = {k: v for k, v in grid().items() if k != "allowed_groups"}
        for f, extra in ((s.grid_save, {"mode": "create"}), (s.grid_write_file, {"folder": str(self.tmp / "x")})):
            with self.assertRaisesRegex(Failure, "Ask the user to confirm"):
                f({"grids": [grid()], **extra})
            with self.assertRaisesRegex(Failure, "who gets access"):
                f({"grids": [no_access], "confirmed_by_user": True, **extra})
        with self.assertRaisesRegex(Failure, "NEW \\| Título NEW"):  # new grid sent along with an update
            s.grid_save({"mode": "update", "grids": [grid("OLD"), grid()], "revisions": {"OLD": self.hml.rev("OLD")}})
        self.assertEqual((list(self.hml.base), (self.tmp / "x").exists()), (["OLD"], False))

    def test_update_needs_revision(self):
        with self.assertRaisesRegex(Failure, "revision"):
            s.grid_save({"mode": "update", "grids": [grid("OLD")]})

    def test_rejected_sql_is_not_saved(self):
        self.hml.sql_error = ("Error : 207 (S0022) (RC=-1) - [Microsoft][ODBC Driver 17 for SQL Server][SQL Server]Invalid column name 'A1_X'. "
                              "Error : 207 (00000) (RC=-1) -   ( From tDBServer::ROP_SQLEXEC ) Thread ID [1]")
        self.assertEqual(s.grid_test({"grid": grid()})["tables"][0]["error"], "Invalid column name 'A1_X'.")
        with self.assertRaisesRegex(Failure, "Invalid column name"):
            self.create()
        self.assertNotIn("NEW", self.hml.base)

    def test_public_only_when_explicit(self):
        with self.assertRaisesRegex(Failure, "ALL"):
            s.grid_save({"mode": "create", "grids": [grid(allowed_groups=[])], "confirmed_by_user": True})
        with self.assertRaisesRegex(Failure, "ALL"):
            s.grid_permissions({"code": "OLD", "groups": []})

    def test_files_are_valid_and_keep_accents(self):
        for r in (s.grid_export({"code": "OLD", "folder": str(self.tmp / "a")}), s.grid_write_file({"grids": [grid()], "folder": str(self.tmp / "b"), "confirmed_by_user": True})):
            text = Path(r["file"]).read_text("utf-8")
            self.assertIn("Título", text)
            prepare([json.loads(text)])

    def test_unknown_environment(self):
        config.save({"language": "en", "default": "hml", "profiles": {}})
        with self.assertRaisesRegex(Failure, "gridbuilder config"):
            s.grid_list({})


class Login(Isolated):
    def client(self, valid="new", status=None):
        self.sent = []

        def http(profile, method, path, body=None, auth=None, query=None):
            self.sent.append((profile["url"], auth))
            if status:
                return status, b""
            return (200, b'{"success": true}') if auth == api.basic("u", valid) else (401, b"{}")

        p = mock.patch.object(api, "http", http)
        p.start()
        self.addCleanup(p.stop)
        return api.Api("hml")

    def test_first_use_asks_and_stores(self):
        c, self.answers = self.client(), [("u", "new")]
        c.call("GET", "/x")
        c.call("GET", "/x")
        self.assertEqual((len(self.screens), self.logins["hml"]), (1, ("u", "new")))

    def test_password_changed_reopens_and_repeats(self):
        self.logins["hml"] = ("u", "old")
        c, self.answers = self.client(), [("u", "new")]
        c.call("PUT", "/x", {})
        self.assertIn("RECUSADO", self.screens[0])
        self.assertEqual(self.logins["hml"], ("u", "new"))

    def test_only_two_attempts(self):
        self.logins["hml"] = ("u", "old")
        c, self.answers = self.client(), [("u", "wrong")] * 3
        with self.assertRaisesRegex(Failure, "twice"):
            c.call("GET", "/x")
        self.assertEqual((len(self.sent), self.logins), (2, {}))

    def test_password_changed_in_terminal_is_picked_up(self):
        self.logins["hml"] = ("u", "old")
        c = self.client(valid="old")
        c.call("GET", "/x")
        self.logins["hml"] = ("u", "new")
        with mock.patch.object(api, "http", lambda p, m, r, b=None, a=None, q=None: (200, b'{"success": true}') if a == api.basic("u", "new") else (401, b"")):
            c.call("GET", "/x")
        self.assertEqual((self.screens, self.logins["hml"]), ([], ("u", "new")))

    def test_cached_login_is_not_sent_to_a_new_address(self):
        self.logins["hml"] = ("u", "new")
        c = self.client()
        c.call("GET", "/x")
        cfg = config.load()
        cfg["profiles"]["hml"]["url"] = "https://other.example.com"
        config.save(cfg)
        self.logins.clear()
        with self.assertRaisesRegex(Failure, "cancelled"):
            c.call("GET", "/x")
        self.assertEqual(self.sent[-1], ("https://other.example.com", None))

    def test_cancelling_a_change_keeps_the_login(self):
        self.logins["hml"] = ("u", "new")
        c = self.client()
        with self.assertRaisesRegex(Failure, "cancelled"):
            c.change_login()
        c.call("GET", "/x")
        self.assertEqual(self.logins["hml"], ("u", "new"))

    def test_service_problems_do_not_open_the_window(self):
        for status, text in ((404, "Route not found"), (502, "did not answer"), (428, "http-root")):
            with self.assertRaisesRegex(Failure, text):
                self.client(status=status).call("GET", "/x")
        self.assertEqual(self.screens, [])


class Config(Isolated):
    def run_cli(self, *args, inputs=(), login=("u", "p"), http=None):
        self.answers = [login]
        ok = (200, json.dumps({"success": True, "usuario": "u", "banco": "DB", "grades": 1}).encode())
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["gridbuilder", *args]), mock.patch("builtins.input", side_effect=list(inputs)), \
                mock.patch.object(cli, "http", http or (lambda *a, **k: ok)), redirect_stdout(out):
            return cli.main(), out.getvalue()

    def test_config_saves(self):
        code, out = self.run_cli("config", inputs=["pt", "prd", "server.example.com:8080/rest/"])
        self.assertEqual(code, 0, out)
        cfg = config.load()
        self.assertEqual(cfg["profiles"]["prd"]["url"], "https://server.example.com:8080/rest")
        self.assertEqual((cfg["default"], self.logins["prd"]), ("hml", ("u", "p")))
        self.assertNotIn('"p"', (config.CONFIG_DIR / "config.json").read_text())

    def test_config_again_can_keep_the_login(self):
        self.logins["hml"] = ("u", "kept")
        args = ("config", "--language", "en", "--env", "hml", "--url")
        self.assertEqual(self.run_cli(*args, "https://hml.example.com/rest", inputs=["n"])[0], 0)
        self.assertEqual((self.logins["hml"], self.screens), (("u", "kept"), []))
        self.run_cli(*args, "https://other.example.com")  # new address: always asks
        self.assertEqual((self.logins["hml"], len(self.screens)), (("u", "p"), 1))

    def test_without_the_windows_dialog_the_terminal_asks(self):
        with mock.patch.object(config, "plain_store", lambda e: "file"), mock.patch.object(cli.getpass, "getpass", return_value="t"):
            self.assertEqual(self.run_cli("config", "--language", "en", "--env", "prd", "--url", "https://x.example.com", inputs=["u"])[0], 0)
        self.assertEqual((self.logins["prd"], self.screens), (("u", "t"), []))

    def test_cancelled_dialog_saves_nothing(self):
        self.assertEqual(self.run_cli("config", "--language", "en", "--env", "hml", "--url", "https://x.example.com", login=None)[0], 1)
        self.assertEqual(self.logins, {})

    def test_rejected_login_saves_nothing(self):
        before = config.load()
        code, _ = self.run_cli("config", "--language", "en", "--env", "hml", "--url", "https://x.example.com", "--user", "u", http=lambda *a, **k: (401, b""))
        self.assertEqual((code, config.load(), self.logins), (1, before, {}))

    def test_http_needs_confirmation(self):
        args = ("config", "--language", "en", "--env", "hml", "--url", "http://x.example.com", "--user", "u")
        self.assertEqual(self.run_cli(*args, inputs=["n"])[0], 1)
        self.assertEqual(self.logins, {})
        self.assertEqual(self.run_cli(*args, inputs=["y"])[0], 0)
        self.assertTrue(config.load()["profiles"]["hml"]["allow_http"])

    def test_untrusted_certificate_is_pinned_when_accepted(self):
        def http(profile, *a, **k):
            if "cert_sha256" not in profile:
                raise api.UntrustedCertificate("self-signed", "ab" * 32)
            return 200, b'{"success": true, "usuario": "u", "banco": "DB", "grades": 1}'
        self.assertEqual(self.run_cli("config", "--language", "en", "--env", "hml", "--url", "https://x.example.com", "--user", "u", inputs=["y"], http=http)[0], 0)
        self.assertEqual(config.load()["profiles"]["hml"]["cert_sha256"], "ab" * 32)

    def test_clean_url(self):
        self.assertEqual(config.clean_url("https://h:1/rest/api/v1/gridbuilder/status"), "https://h:1/rest")
        for bad in ("ftp://h", "https://u:p@h/rest", "https://", "https://h/rest?a=1", "https://h:x"):
            self.assertIsNone(config.clean_url(bad), bad)

    def test_translations_are_complete(self):
        self.assertTrue(all(len(v) == 3 and all(v) for v in i18n.T.values()))


class Validator(unittest.TestCase):
    def bad(self, text, **k):
        with self.assertRaisesRegex(Failure, text):
            prepare([grid(**k)])

    def table(self, sql, *fields):
        return [{"sql": sql, "columns": [{"field": f} for f in fields]}]

    def test_example_in_the_guide_is_the_example_file(self):
        guide = s.grid_format({}).rsplit("```json", 1)[1].split("```")[0]
        gs, warnings = prepare(json.loads(guide)["grids"])
        self.assertEqual(warnings, [])
        self.assertEqual(gs, json.loads((ROOT / "examples/invoices-by-customer.json").read_text("utf-8"))["grids"])

    def test_sql_rules(self):
        self.bad("start with SELECT", tables=self.table("WITH X AS (SELECT 1 A) SELECT A FROM X", "A"))
        self.bad("blocked by the builder: DELETE", tables=self.table("SELECT 'DELETE' AS A FROM X", "A"))
        self.bad("semicolon", tables=self.table("SELECT 1 AS A; SELECT 2 AS B", "A"))
        self.bad("instead of using", tables=self.table("SELECT * FROM X"))
        self.bad("needs an alias", tables=self.table("SELECT COUNT(*) FROM X"))
        self.bad("unknown constant", tables=self.table("SELECT A FROM X WHERE A = $CNADA", "A"))

    def test_params_and_columns(self):
        self.bad("missing in 'params'", tables=self.table("SELECT A FROM X WHERE A = $PA", "A"))
        self.bad("not used", params=[{"tag": "$PZ"}])
        self.bad("invalid tipo", params=[{"tag": "$PZ", "tipo": "Date"}])
        self.bad("missing in 'columns'", tables=self.table("SELECT A, B FROM X", "A"))
        self.bad("needs 2 table", layout="1x2")
        self.bad("Windows-1252", title="ok 🚀")

    def test_malformed_input_is_a_clean_error(self):
        for x in (None, [], [None], ["a"], [{}], [{"code": 1, "tables": "x"}], [grid(tables=[{"sql": 1, "columns": [1]}])],
                  [grid(allowed_groups=None)], [grid(layout=[])]):
            with self.assertRaises(Failure):
                prepare(x)


class Protocol(unittest.TestCase):
    def test_conversation(self):
        msgs = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"method": "notifications/initialized"},
                {"id": 2, "method": "tools/list"}, {"id": 3, "method": "tools/call", "params": {"name": "grid_format"}},
                {"id": 4, "method": "tools/call", "params": {"name": "grid_read", "arguments": {"code": "a;b"}}}, {"id": 5, "method": "nothing"}]
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "XDG_CONFIG_HOME": tmp, "APPDATA": tmp}
            p = subprocess.run([sys.executable, "-m", "gridbuilder", "mcp"], input="".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in msgs),
                               capture_output=True, text=True, encoding="utf-8", timeout=20, env=env)
        r = [json.loads(x) for x in p.stdout.splitlines()]
        self.assertEqual([x["id"] for x in r], [1, 2, 3, 4, 5], p.stderr)
        self.assertEqual(len(r[1]["result"]["tools"]), 13)
        self.assertIn("Grid JSON format", r[2]["result"]["content"][0]["text"])
        self.assertTrue(r[3]["result"]["isError"])
        self.assertIn("error", r[4])


if __name__ == "__main__":
    unittest.main()
