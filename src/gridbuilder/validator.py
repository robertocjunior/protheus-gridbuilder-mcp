"""Completes and validates grids before they are sent or written to a file. Never touches a database."""
import json
import re

from .config import Failure

LAYOUTS = {"1x1": 1, "1x2": 2, "2x1": 2, "1T2B": 3, "2T1B": 3, "1L2R": 3, "2L1R": 3, "1x3": 3, "3x1": 3, "2x2": 4, "1x4": 4, "4x1": 4}
TYPES = {"Caractere": (50, 250), "Data": None, "Numero": (20, 20), "Numero Decimal": (9, 15), "Booleano": None, "Lista": None}
CONSTANTS = {"$CFILIAL", "$CFILIAIS", "$CUSUARIO", "$CLOGIN", "$CDATA", "$CHORA", "$CDATAHORA"}
BLOCKED = {"UPDATE", "DELETE", "INSERT", "DROP", "ALTER", "TRUNCATE", "EXEC", "EXECUTE", "CREATE", "MERGE", "GRANT", "REVOKE", "INTO",
           "OPENROWSET", "OPENQUERY", "OPENDATASOURCE"}
MAX_PARAMS, MAX_BYTES = 15, 900_000


def _str(v):
    return v if isinstance(v, str) else ""


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


# ------------------------------------------------------------------ SQL

def mask(sql):
    """Blanks literals, [names] and comments, keeping positions. Returns (sql, has_comment)."""
    comment = False

    def sub(m):
        nonlocal comment
        s = m.group(0)
        if s.startswith(("--", "/*")):
            comment = True
            return " " * len(s)
        return s[0] + "X" * (len(s) - 2) + s[-1]

    return re.sub(r"'(?:[^']|'')*'|\"[^\"]*\"|\[[^\]]*\]|--[^\r\n]*|/\*.*?\*/", sub, sql, flags=re.S), comment


def select_columns(sql):
    """Name of each column of the first SELECT (None = no name found)."""
    m, _ = mask(sql)
    start = re.match(r"\s*SELECT\b(\s+(DISTINCT|ALL)\b)?(\s+TOP\s*(\(\s*\d+\s*\)|\d+))?", m, re.I)
    if not start:
        return []
    depth, parts, begin, end = 0, [], start.end(), len(m)
    for tk in re.finditer(r"[(),]|\b\w+\b", m[start.end():]):
        p, t = start.end() + tk.start(), tk.group(0).upper()
        if t == "(":
            depth += 1
        elif t == ")":
            depth -= 1
        elif depth == 0 and t == ",":
            parts.append((begin, p))
            begin = p + 1
        elif depth == 0 and t in ("FROM", "UNION", "WHERE", "ORDER"):
            end = p
            break
    parts.append((begin, end))

    names = []
    for a, b in parts:
        orig, msk = sql[a:b].rstrip(), m[a:b].rstrip()
        if msk.endswith("*"):
            names.append("*")
            continue
        assign = re.match(r"\s*(\w+)\s*=(?!=)", msk)
        last = re.search(r"(\w+|\[[^\]]*\]|\"[^\"]*\"|'[^']*')$", msk)
        name = None
        if last:
            before = msk[:last.start()].rstrip()
            cand = orig[last.start():].strip("[]\"'")
            if re.search(r"\bAS$", before, re.I) or re.fullmatch(r"\s*(?:[\w\[\]]+\s*\.\s*)*[\w\[\]\"]+", msk):
                name = cand
            elif before and re.search(r"[\w)\]'\"]$", before) and cand.upper() != "END":
                name = cand
        if assign and not (last and re.search(r"\bAS\s*$", msk[:last.start()], re.I)):
            name = assign.group(1)
        names.append(None if name and name.isdigit() else name)
    return names


def tags(sql, letter):
    """$P... or $C... in the SQL: {NAME: appears outside quotes}."""
    found = {}
    for m in re.finditer(r"\$" + letter + r"[A-Z0-9_]+", sql.upper()):
        found[m.group(0)] = found.get(m.group(0), False) or sql.count("'", 0, m.start()) % 2 == 0
    return found


# ------------------------------------------------------------------ completion

def complete(g):
    """Fills in omitted keys and returns the grid with the key order used by the builder."""
    if not isinstance(g, dict):
        raise Failure("Each grid must be a JSON object.")
    for k in ("tables", "params", "allowed_groups"):
        if not isinstance(g.get(k, []), list) or (k != "allowed_groups" and not all(isinstance(x, dict) for x in g.get(k, []))):
            raise Failure(f"'{k}' must be a list" + ("." if k == "allowed_groups" else " of objects."))

    tables = []
    for n, t in enumerate(g.get("tables", []), 1):
        sql = re.sub(r"\r\n?|\n", "\r\n", _str(t.get("sql")).strip())
        if sql.endswith(";"):
            sql = sql[:-1].rstrip()
        names = [(x or "").upper() for x in select_columns(sql)]
        columns = t.get("columns") or []
        if not isinstance(columns, list) or not all(isinstance(c, dict) for c in columns):
            raise Failure(f"Table {n}: 'columns' must be a list of objects.")
        cols = []
        for i, c in enumerate(columns, 1):
            field = _str(c.get("field")).strip().upper()
            kind = _str(c.get("type")).strip().upper() or "C"
            pos = names.index(field) + 1 if field in names else c.get("pos", i)
            title = _str(c.get("title")).strip() or field
            col = {"id": c.get("id") or f"COL_{n}_{pos}_{field.lower()}", "pos": pos, "field": field, "type": kind,
                   "width": c.get("width") or (115 if kind == "N" else max(80, min(250, len(title) * 9))),
                   "decimals": c.get("decimals") or 0, "title": title}
            if c.get("link"):
                col["link"] = c["link"]
            cols.append(col)
        tables.append({"index": n, "title": _str(t.get("title")).strip() or f"Tabela {n}", "sql": sql, "columns": cols})

    params = []
    for p in g.get("params", []):
        tag, kind, opts, dec = _str(p.get("tag")).strip(), p.get("tipo", "Caractere"), p.get("opcoes") or "", p.get("decimais")
        if isinstance(opts, list):
            opts = "\r\n".join(str(x) for x in opts)
        size = TYPES.get(kind) if isinstance(kind, str) else None
        params.append({"tag": tag, "tipo": kind, "obrigatorio": p.get("obrigatorio", False), "nome": _str(p.get("nome")).strip() or tag[2:],
                       "tamanho": (p.get("tamanho") or size[0]) if size else 0, "opcoes": opts if kind == "Lista" else "",
                       "decimais": (2 if dec is None else dec) if kind == "Numero Decimal" else 0})

    return {"code": _str(g.get("code")).strip().upper(), "title": _str(g.get("title")).strip(), "layout": g.get("layout", "1x1"),
            "tables": tables, "params": params, "load_batch": g.get("load_batch") or 100, "load_total": g.get("load_total") or 0,
            "allowed_groups": [str(x).strip() for x in g.get("allowed_groups", ["000000"])], "hidden": g.get("hidden", False)}


# ------------------------------------------------------------------ validation

class _Check:
    def __init__(self):
        self.errors, self.warnings = [], []

    def sql(self, sql, at):
        err = self.errors.append
        if not re.match(r"SELECT\b", sql, re.I):
            err(f"{at}: the query must start with SELECT (no WITH, no leading comment)")
        if ";" in sql:
            err(f"{at}: semicolon is not allowed")
        for w in sorted(BLOCKED & set(re.findall(r"[A-Z0-9_]+", sql.upper()))):
            err(f"{at}: word blocked by the builder: {w} (even inside literals)")
        msk, comment = mask(sql)
        if comment:
            self.warnings.append(f"{at}: the SQL has comments; an apostrophe or $P inside them breaks the query")
        if sql.count("'") % 2:
            err(f"{at}: unbalanced single quotes")
        if msk.count("(") != msk.count(")"):
            err(f"{at}: unbalanced parentheses")
        for c, outside in tags(sql, "C").items():
            if c not in CONSTANTS and outside:
                err(f"{at}: unknown constant {c}. Valid: {', '.join(sorted(CONSTANTS))}")
        for m in re.finditer(r"'\$[PC]\w+'", sql, re.I):
            self.warnings.append(f"{at}: {m.group(0)} needs no quotes; the system adds them")
        if "D_E_L_E_T_" not in sql.upper():
            self.warnings.append(f"{at}: no D_E_L_E_T_ = ' ' filter; deleted records will show up")
        if not re.search(r"\bORDER\s+BY\b", msk, re.I):
            self.warnings.append(f"{at}: no ORDER BY")

    def columns(self, t, at):
        err, names = self.errors.append, select_columns(t["sql"])
        if "*" in names:
            return err(f"{at}: list the columns instead of using *")
        cols = []
        for i, n in enumerate(names, 1):
            if not n:
                err(f"{at}: column {i} of the SELECT needs an alias (AS NAME)")
                continue
            n = n.upper()
            if not re.fullmatch(r"[A-Z_][A-Z0-9_]*", n):
                err(f"{at}: invalid alias '{n}'; use A-Z, 0-9 and _, not starting with a digit")
            if n in cols:
                err(f"{at}: alias '{n}' repeated in the SELECT")
            cols.append(n)
        fields = [c["field"] for c in t["columns"]]
        for n in cols:
            if n not in fields:
                err(f"{at}: '{n}' is in the SELECT but missing in 'columns'")
        for c in t["columns"]:
            f = c["field"]
            if f not in cols:
                err(f"{at}: column '{f}' is not in the SELECT")
            if fields.count(f) > 1:
                err(f"{at}: column '{f}' repeated in 'columns'")
            if c["type"] not in ("C", "N"):
                err(f"{at}, column {f}: 'type' must be C or N (Protheus dates are C)")
            if not _int(c["width"]) or not 20 <= c["width"] <= 800:
                err(f"{at}, column {f}: 'width' must be an integer from 20 to 800")
            if not _int(c["decimals"]) or not 0 <= c["decimals"] <= 15:
                err(f"{at}, column {f}: 'decimals' must be an integer from 0 to 15")

    def link(self, c, t, at, grids):
        err, at, link = self.errors.append, f"{at}, link of {c['field']}", c["link"]
        if not isinstance(link, dict) or not _str(link.get("grid")) or not isinstance(link.get("params", []), list):
            return err(f'{at}: expected {{"grid": "CODE", "params": [{{"tag", "field"}}]}}')
        fields, passed = [x["field"] for x in t["columns"]], set()
        for p in link.get("params", []):
            if not isinstance(p, dict) or not _str(p.get("tag")) or not _str(p.get("field")):
                err(f"{at}: each parameter needs 'tag' and 'field'")
                continue
            passed.add(p["tag"].upper())
            if p["field"].upper() not in fields:
                err(f"{at}: '{p['field']}' is not a column of this table")
        target = grids.get(link["grid"])
        if target is None:
            return self.warnings.append(f"{at}: grid '{link['grid']}' was not sent together; it must exist in the environment")
        known = {p["tag"].upper(): p for p in target["params"]}
        for tag in sorted(passed - set(known)):
            err(f"{at}: {tag} is not a parameter of grid {link['grid']}")
        for tag, p in known.items():
            if p["obrigatorio"] is True and tag not in passed:
                self.warnings.append(f"{at}: {tag} is required in {link['grid']} and was not filled")

    def params(self, g, used, code):
        err, seen = self.errors.append, set()
        if len(g["params"]) > MAX_PARAMS:
            err(f"{code}: {len(g['params'])} parameters; the maximum is {MAX_PARAMS}")
        for p in g["params"]:
            tag, at = p["tag"].upper(), f"{code}, parameter {p['tag'] or '(no tag)'}"
            if not re.fullmatch(r"\$P[A-Z0-9_]+", tag):
                err(f"{at}: 'tag' must be $P followed by unaccented letters, digits or _")
            if tag in seen:
                err(f"{at}: repeated")
            seen.add(tag)
            if tag not in used:
                err(f"{at}: not used in any SQL")
            if not isinstance(p["obrigatorio"], bool):
                err(f"{at}: 'obrigatorio' must be true or false")
            if len(p["nome"]) > 40:
                err(f"{at}: 'nome' is longer than 40 characters")
            kind, size, dec = p["tipo"], p["tamanho"], p["decimais"]
            if not isinstance(kind, str) or kind not in TYPES:
                err(f"{at}: invalid tipo '{kind}'. Use: {', '.join(TYPES)}")
                continue
            if not _int(size) or not _int(dec):
                err(f"{at}: 'tamanho' and 'decimais' must be integers")
                continue
            if TYPES[kind] and not 1 <= size <= TYPES[kind][1]:
                err(f"{at}: tamanho must be from 1 to {TYPES[kind][1]}")
            if kind == "Numero Decimal" and (dec < 0 or size + dec > 15):
                err(f"{at}: tamanho + decimais cannot exceed 15")
            if kind == "Lista":
                lines = [x.strip() for x in re.split(r"[\r\n]+", _str(p["opcoes"])) if x.strip()]
                shown = [x.partition("=")[2].strip() or x.partition("=")[0].strip() for x in lines]
                if not lines:
                    err(f"{at}: tipo Lista needs 'opcoes' (VALUE=VISIBLE TEXT)")
                if len(set(shown)) != len(shown):
                    err(f"{at}: repeated visible text in opcoes")
        for tag in used:
            if tag not in seen:
                err(f"{code}: {tag} is in the SQL but missing in 'params'")

    def grid(self, g, grids):
        err, code = self.errors.append, g["code"] or "(no code)"
        if not re.fullmatch(r"[A-Z0-9_]{1,10}", g["code"]):
            err(f"{code}: 'code' must have 1 to 10 characters: A-Z, 0-9 and _")
        if not 1 <= len(g["title"]) <= 60:
            err(f"{code}: 'title' must have 1 to 60 characters")
        need = LAYOUTS.get(g["layout"]) if isinstance(g["layout"], str) else None
        if need is None:
            err(f"{code}: invalid layout '{g['layout']}'. Use: {', '.join(LAYOUTS)}")
        elif len(g["tables"]) != need:
            err(f"{code}: layout {g['layout']} needs {need} table(s); got {len(g['tables'])}")
        if not isinstance(g["hidden"], bool):
            err(f"{code}: 'hidden' must be true or false")
        if not _int(g["load_total"]) or not 0 <= g["load_total"] <= 999999:
            err(f"{code}: 'load_total' must be an integer from 0 to 999999")
        if not _int(g["load_batch"]) or g["load_batch"] < 1:
            err(f"{code}: 'load_batch' must be a positive integer")
        if not any(g["allowed_groups"]):
            self.warnings.append(f"{code}: empty 'allowed_groups' releases a new grid to ALL users")
        if len(";" + ";".join(g["allowed_groups"]) + ";") > 200:
            err(f"{code}: too many groups in 'allowed_groups' (limit of 200 characters)")
        used = {}
        for t in g["tables"]:
            at = f"{code}, table {t['index']}"
            if len(t["title"]) > 64:
                err(f"{at}: 'title' is longer than 64 characters")
            if not t["sql"]:
                err(f"{at}: no SQL")
                continue
            self.sql(t["sql"], at)
            self.columns(t, at)
            used.update(tags(t["sql"], "P"))
            for c in t["columns"]:
                if "link" in c:
                    self.link(c, t, at, grids)
        self.params(g, used, code)


def prepare(grids):
    """Completes and validates. Returns (grids, warnings) or raises Failure with every problem found."""
    if not isinstance(grids, list) or not grids:
        raise Failure("Send at least one grid.")
    try:
        gs, ck = [complete(g) for g in grids], _Check()
        by_code = {g["code"]: g for g in gs}
        if len(by_code) != len(gs):
            ck.errors.append("two grids have the same 'code'")
        for g in gs:
            ck.grid(g, by_code)
    except (AttributeError, KeyError, TypeError, ValueError) as e:
        raise Failure(f"Invalid grid format: {type(e).__name__}: {e}. Read grid_format.")
    text = json.dumps(gs, ensure_ascii=False)
    if len(text.encode()) > MAX_BYTES:
        ck.errors.append(f"larger than {MAX_BYTES} bytes")
    bad = sorted({c for c in text if not c.encode("cp1252", "ignore")})
    if bad:
        ck.errors.append("characters outside Windows-1252: " + " ".join(f"{c} (U+{ord(c):04X})" for c in bad))
    if ck.errors:
        raise Failure("Invalid grid, nothing was sent or written:\n- " + "\n- ".join(dict.fromkeys(ck.errors)))
    return gs, list(dict.fromkeys(ck.warnings))
