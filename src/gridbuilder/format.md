# Grid JSON format and builder rules

The JSON keys and the values of `tipo` are fixed by the Grid Builder and are partly in Portuguese: copy them literally.
Everything a person reads (`title`, `nome`, visible text of `opcoes`) goes in the **language of the user**, with correct accents.

**Ask the user the `code`, `title` and access (`allowed_groups`) of every new grid, linked ones included.** You may suggest, but never use a
suggestion before the answer.

Contents: 1 Structure, 2 Layouts, 3 SQL, 4 Parameters and constants, 5 Columns, 6 Links, 7 Permissions, 8 Changing a grid,
9 Troubleshooting, 10 Example

## 1. Structure

A grid is one object. Grids linked to each other go together, main one first.

```json
{
  "code": "SAL001", "title": "Invoices by Period", "layout": "1x1",
  "tables": [{
    "index": 1, "title": "Invoices", "sql": "SELECT F2_DOC AS INVOICE ...",
    "columns": [{"id": "COL_1_1_invoice", "pos": 1, "field": "INVOICE", "type": "C", "width": 90, "decimals": 0, "title": "Invoice"}]
  }],
  "params": [{"tag": "$PDTFROM", "tipo": "Data", "obrigatorio": true, "nome": "Issued from", "tamanho": 0, "opcoes": "", "decimais": 0}],
  "load_batch": 100, "load_total": 0, "allowed_groups": ["000000"], "hidden": false
}
```

| Key | Rule |
|---|---|
| `code` | up to 10 chars, `A-Z 0-9 _`, unique in the environment |
| `title` | up to 60 chars |
| `tables` | exactly the number the layout needs |
| `load_total` | row limit per table; `0` = no limit |
| `load_batch` | always `100` |
| `hidden` | `true` = not in the menu, opens only through a link |

May be omitted (filled in for you): `index`, `id`, `pos`, `width`, `decimals`, `type` (`C`), `tamanho`, `decimais`, `opcoes`, `load_*`,
`hidden` (`false`), `layout` (`1x1`), `params` (`[]`). `opcoes` may be a list: `["1=Open", "2=Paid"]`.

Limits: 900,000 bytes and only Windows-1252 characters (accents are fine, emoji are not).

## 2. Layouts

| Tables | Layouts |
|---|---|
| 1 | `1x1` |
| 2 | `1x2` (side by side), `2x1` (stacked) |
| 3 | `1T2B` (1 top, 2 bottom), `2T1B`, `1L2R` (1 left, 2 right), `2L1R`, `1x3` (columns), `3x1` (rows) |
| 4 | `2x2`, `1x4` (columns), `4x1` (rows) |

Table order: left to right, top to bottom. In `1L2R` table 1 is the left one; in `2L1R` tables 1 and 2 are on the left.
Prefer `1x1` unless the user wants views side by side.

## 3. SQL (SQL Server)

Rejected by the builder:

- anything not starting with `SELECT` (no `WITH`/CTE, no leading comment): use a subquery in `FROM`;
- `;` anywhere;
- the whole words `UPDATE DELETE INSERT DROP ALTER TRUNCATE EXEC EXECUTE CREATE MERGE GRANT REVOKE`, **even inside literals**;
- the API also rejects `INTO OPENROWSET OPENQUERY OPENDATASOURCE`.

Rules:

- Avoid comments: an apostrophe inside one breaks parameter replacement.
- List the columns; never `SELECT *`.
- Every column needs a unique uppercase alias with `A-Z 0-9 _`. The friendly name goes in `title`.
- Use physical table names: `SF2010` = table `SF2`, company `01`. Confirm the company.
- `D_E_L_E_T_ = ' '` for **every** table; for a `LEFT JOIN`, inside `ON`.
- Relate the branch (`*_FILIAL`) in joins. Sharing differs per table (`A1_FILIAL` may be blank or a prefix): confirm, do not assume.
- Dates are `YYYYMMDD` text. Compare without converting. To show DD/MM/YYYY and handle blanks:
  `CASE WHEN F2_EMISSAO = ' ' THEN '' ELSE SUBSTRING(F2_EMISSAO,7,2) + '/' + SUBSTRING(F2_EMISSAO,5,2) + '/' + SUBSTRING(F2_EMISSAO,1,4) END AS ISSUED`.
  `CAST(... AS DATE)` on a blank becomes 1900-01-01.
- Amounts: `CAST(... AS DECIMAL(15,2))`. Text: `RTRIM(...)`. Division: `NULLIF(divisor, 0)`. `LEFT JOIN`: `ISNULL(field, '')`.
- Add `ORDER BY`. The grid footer already totals numeric columns: no total row with `UNION`.
- `(NOLOCK)` is accepted, but the builder removes it.
- Transaction tables (SD1, SD2, SE1, SE2, SFT, CT2...) need a required period or key filter.
- Never invent tables or fields. Confirm them in the dictionary (SX2/SX3), the source code, SQL given by the user or a read-only query tool.

## 4. Parameters and constants

### Parameters: filled in by the user

`$P` + name (`A-Z 0-9 _`), e.g. `$PDTFROM`. The same name in several tables is a single filter. Every `$P` in the SQL must be in
`params` and vice versa. **At most 15** per grid. The order of `params` is the order on screen.

Do not quote them: the system does. Quote only to compose text: `A1_NOME LIKE '%$PNAME%'`.

| `tipo` (literal) | Meaning | `tamanho` | Becomes in SQL | When blank |
|---|---|---|---|---|
| `Caractere` | text | 1 to 250 (default 50) | `'text'` | `''` |
| `Data` | date | 0 | `'20270131'` | blank text (equals `''`) |
| `Numero` | digits only | 1 to 20 (default 20) | `123` (unquoted) | `0` |
| `Numero Decimal` | decimal | integer digits, 1 to 15 (default 9); `decimais` default 2; sum up to 15 | `10.50` | `0.00` |
| `Booleano` | yes/no | 0 | yes = `'1'`, no = `'0'` | never blank; starts as yes |
| `Lista` | list | 0 | `'option value'` | `''` |

- Codes with leading zeros (customer, invoice, branch) are `Caractere`, never `Numero`.
- `Lista`: `opcoes` is text, one option per line, `VALUE=VISIBLE TEXT`. Visible texts must be unique.
- `nome`: label on screen, up to 40 chars. `obrigatorio`: required. There is no default value.

Optional filter (`"obrigatorio": false`). Without the blank test, an empty filter returns nothing:

```sql
AND ($PCUSTOMER = '' OR F2_CLIENTE = $PCUSTOMER)
AND ($PDTTO = '' OR F2_EMISSAO <= $PDTTO)
AND ($PAMOUNT = 0 OR F2_VALBRUT >= $PAMOUNT)
```

Boolean: `AND ($POPEN = '0' OR E1_SALDO > 0)`.

### Constants: filled in by the system

| Constant | Value |
|---|---|
| `$CFILIAL` | current branch |
| `$CFILIAIS` | branches the user may access; use `IN ($CFILIAIS)` |
| `$CUSUARIO` / `$CLOGIN` | user code / login |
| `$CDATA` / `$CHORA` / `$CDATAHORA` | `YYYYMMDD` / `HHMMSS` / both together |

Also unquoted, and not listed in `params`. No others exist. Use `IN ($CFILIAIS)` on the main table when users may only see their branches.

## 5. Columns

One entry per `SELECT` column, in **display** order. `pos` is the position in the `SELECT`.

- `field`: same as the SQL alias. `type`: `C` or `N`; Protheus dates are `C`.
- `decimals`: `2` for amounts (shown with thousands separator); `0` for whole quantities.
- `width`: pixels, 20 to 800. Code 60-90, date 90, amount 115, name 250.
- `title`: header, accents and spaces allowed.

## 6. Links (drill-down)

Clicking the cell opens another grid with filters taken from the row:

```json
{"field": "INVOICE", "title": "Invoice", "link": {"grid": "SAL001IT", "params": [
  {"tag": "$PBRANCH", "field": "BRANCH"}, {"tag": "$PINVOICE", "field": "INVOICE"}]}}
```

- `tag`: parameter of the **target** grid. `field`: column of the **same table** as the link (must be in the `SELECT`).
- Fill every required parameter of the target, otherwise its filter screen opens.
- Pass the full key (invoice = branch + document + series + customer + store).
- For a `Data` parameter the column may be `YYYYMMDD` or `DD/MM/YYYY`.
- Save the target together, with `"hidden": true` if it makes no sense alone.
- Access through a link follows the permission of the source grid.

## 7. Permissions

`allowed_groups`: Protheus user group codes. `[]` = **everyone**. `["000000"]` = administrators only, a good
suggestion while the user checks the report. There is no default: always ask who gets access. Replacing a grid keeps its current permissions and visibility.
Grids opened by link that were public, or had the same groups as the parent, follow the permissions of the parent.

## 8. Changing a grid

- Always read the current version first; never reuse an old file. The same grid may differ between environments.
- Change **only what was asked**. Keep code, widths, `id`, order, links, groups and SQL style. Report other problems instead of fixing them.
- New column: in the `SELECT` (and `GROUP BY`) and in `columns`, where it should appear.
- Removed column: first check whether a `link` uses it. Remove it from both places.
- New or removed filter: in the SQL and in `params`.
- Another name: change only `title`. Changing `code` creates a second grid.
- Parameters changed: check `opened_by` and update the links of those grids.

## 9. Troubleshooting

- Conversion errors only show up with data: test with `rows` > 0, not only with 0.
- No rows: check the blank test of optional filters, the branch and `D_E_L_E_T_`.
- Duplicated rows: incomplete join key (branch, store, series, item).
- Slow: missing period filter, function applied to an indexed field in `WHERE`, or `LIKE '%...'` on a large table.

## 10. Example: summary that opens a detail grid

```json
{"grids": [
  {"code": "SAMPLE", "title": "Invoices by Customer", "allowed_groups": ["000000"],
   "tables": [{"title": "Customers",
     "sql": "SELECT SF2.F2_FILIAL AS BRANCH, SF2.F2_CLIENTE AS CUSTOMER, SF2.F2_LOJA AS STORE, RTRIM(MAX(ISNULL(SA1.A1_NOME, ''))) AS NAME, MIN(SF2.F2_EMISSAO) AS FIRSTNF, MAX(SF2.F2_EMISSAO) AS LASTNF, COUNT(*) AS QTY, CAST(SUM(SF2.F2_VALBRUT) AS DECIMAL(15,2)) AS TOTAL FROM SF2010 SF2 LEFT JOIN SA1010 SA1 ON SA1.A1_FILIAL = ' ' AND SA1.A1_COD = SF2.F2_CLIENTE AND SA1.A1_LOJA = SF2.F2_LOJA AND SA1.D_E_L_E_T_ = ' ' WHERE SF2.D_E_L_E_T_ = ' ' AND SF2.F2_FILIAL IN ($CFILIAIS) AND SF2.F2_EMISSAO BETWEEN $PDTFROM AND $PDTTO AND ($PCUSTOMER = '' OR SF2.F2_CLIENTE = $PCUSTOMER) GROUP BY SF2.F2_FILIAL, SF2.F2_CLIENTE, SF2.F2_LOJA ORDER BY TOTAL DESC",
     "columns": [
       {"field": "BRANCH", "title": "Branch", "width": 70}, {"field": "CUSTOMER", "title": "Customer", "width": 85},
       {"field": "STORE", "title": "Store", "width": 60},
       {"field": "NAME", "title": "Customer Name", "width": 280, "link": {"grid": "SAMPLENF", "params": [
         {"tag": "$PBRANCH", "field": "BRANCH"}, {"tag": "$PCUSTOMER", "field": "CUSTOMER"}, {"tag": "$PSTORE", "field": "STORE"},
         {"tag": "$PDTFROM", "field": "FIRSTNF"}, {"tag": "$PDTTO", "field": "LASTNF"}]}},
       {"field": "QTY", "title": "Invoices", "type": "N", "width": 85}, {"field": "TOTAL", "title": "Total", "type": "N", "decimals": 2},
       {"field": "FIRSTNF", "title": "First Issue", "width": 120}, {"field": "LASTNF", "title": "Last Issue", "width": 120}]}],
   "params": [
     {"tag": "$PDTFROM", "tipo": "Data", "obrigatorio": true, "nome": "Issued from"},
     {"tag": "$PDTTO", "tipo": "Data", "obrigatorio": true, "nome": "Issued to"},
     {"tag": "$PCUSTOMER", "tipo": "Caractere", "nome": "Customer (blank = all)", "tamanho": 6}]},
  {"code": "SAMPLENF", "title": "Customer Invoices", "hidden": true, "allowed_groups": ["000000"],
   "tables": [{"title": "Invoices",
     "sql": "SELECT SF2.F2_DOC AS INVOICE, SF2.F2_SERIE AS SERIES, SUBSTRING(SF2.F2_EMISSAO, 7, 2) + '/' + SUBSTRING(SF2.F2_EMISSAO, 5, 2) + '/' + SUBSTRING(SF2.F2_EMISSAO, 1, 4) AS ISSUED, CAST(SF2.F2_VALBRUT AS DECIMAL(15,2)) AS AMOUNT FROM SF2010 SF2 WHERE SF2.D_E_L_E_T_ = ' ' AND SF2.F2_FILIAL = $PBRANCH AND SF2.F2_CLIENTE = $PCUSTOMER AND SF2.F2_LOJA = $PSTORE AND SF2.F2_EMISSAO BETWEEN $PDTFROM AND $PDTTO ORDER BY SF2.F2_EMISSAO, SF2.F2_DOC",
     "columns": [
       {"field": "INVOICE", "title": "Invoice", "width": 90}, {"field": "SERIES", "title": "Series", "width": 60},
       {"field": "ISSUED", "title": "Issued", "width": 90}, {"field": "AMOUNT", "title": "Amount", "type": "N", "decimals": 2}]}],
   "params": [
     {"tag": "$PBRANCH", "tipo": "Caractere", "obrigatorio": true, "nome": "Branch", "tamanho": 6},
     {"tag": "$PCUSTOMER", "tipo": "Caractere", "obrigatorio": true, "nome": "Customer", "tamanho": 6},
     {"tag": "$PSTORE", "tipo": "Caractere", "obrigatorio": true, "nome": "Store", "tamanho": 2},
     {"tag": "$PDTFROM", "tipo": "Data", "obrigatorio": true, "nome": "Issued from"},
     {"tag": "$PDTTO", "tipo": "Data", "obrigatorio": true, "nome": "Issued to"}]}
]}
```
