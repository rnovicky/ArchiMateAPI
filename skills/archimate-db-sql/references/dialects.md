# SQLite and MariaDB: where the SQL differs

Checked on SQLite 3.50 and MariaDB 11.7 (`tests/test_sql_skill.py` runs the
recipes on both). Several differences fail **silently** - the query runs and
gives wrong data - so they matter more than syntax errors.

## Portable (write it this way and it runs on both)

| Need | Write |
| --- | --- |
| Identifier with a space, dash or reserved word | Backticks: `` AS `Go-live` ``, `` `before` ``, `` `after` `` (SQLite accepts them too) |
| Conditional value | `CASE WHEN ... THEN ... ELSE ... END` (not `IIF`, which MariaDB lacks, nor `IF`) |
| Pivot a property into a column | ``MAX(CASE WHEN pd.name = 'Owner' THEN p.value END) AS `Owner` `` |
| Tree walk | `WITH RECURSIVE name (col, ...) AS (anchor UNION ALL step)` |
| Exists / not exists | `EXISTS (SELECT 1 FROM ...)` |
| First non-NULL | `COALESCE(a, b, ...)` |
| Paging | `LIMIT 100 OFFSET 200` |
| Text column of a set width in a recursive CTE | `CAST(o.label AS CHAR(2000))` in the anchor (see below) |
| Dates | Compare as text: `c.time >= '2026-10-01'` |

## Different

| Need | SQLite | MariaDB |
| --- | --- | --- |
| Join strings | `a \|\| ' / ' \|\| b` | `CONCAT(a, ' / ', b)` |
| ...trap | `concat()` exists only since 3.44 and treats NULL as `''` | **`a \|\| b` is a logical OR**: returns `0` or `1`, no error. **`CONCAT` with any NULL gives NULL**: wrap in `COALESCE(x, '')` or use `CONCAT_WS` |
| Join the values of a group | `GROUP_CONCAT(x, '; ')` | `GROUP_CONCAT(x SEPARATOR '; ')` |
| ...trap | | **`GROUP_CONCAT(x, '; ')` runs** and appends the separator to every value (`a; ,b; `) |
| ...ordered | `GROUP_CONCAT(x, '; ' ORDER BY x)` (3.44+) | `GROUP_CONCAT(x ORDER BY x SEPARATOR '; ')` |
| ...distinct | `GROUP_CONCAT(DISTINCT x)` only with the default `,` separator; for another, `DISTINCT` in a subquery first | `GROUP_CONCAT(DISTINCT x ORDER BY x SEPARATOR '; ')` |
| ...length | unlimited | cut at `group_concat_max_len` (1 MB by default) |
| A JSON field as text | ``json_extract(c.`after`, '$.name')`` | ``JSON_VALUE(c.`after`, '$.name')`` |
| ...trap | | `JSON_EXTRACT` returns it **quoted** (`"ERP"`); use `JSON_VALUE` or `JSON_UNQUOTE(JSON_EXTRACT(...))` |
| Case-insensitive match | `=` and `IN` are case-**sensitive**; `LIKE` ignores case for ASCII only (`'Účet' LIKE 'účet'` is false). Match `name_folded` with a lower-case pattern, or `lower(name) = 'erp'` for ASCII | `=` and `LIKE` ignore case and accents (`utf8mb4_unicode_ci`): `'ERP' = 'erp'` is true. Use `BINARY name = 'ERP'` for an exact match |
| Text to number | `CAST(v AS REAL)`; `'n/a'` gives `0` | `CAST(v AS DECIMAL(18,2))`; `'n/a'` gives `0` and a warning |
| Keep only numeric values | `v GLOB '*[0-9]*' AND v NOT GLOB '*[^0-9.-]*'` | `v REGEXP '^-?[0-9]+([.][0-9]+)?$'` (`[.]` rather than `\\.`, which depends on the `sql_mode` `NO_BACKSLASH_ESCAPES`) |
| The last N days | `c.time >= datetime('now', '-30 days')` (`'now'` is UTC, like the stored times) | `c.time >= UTC_TIMESTAMP() - INTERVAL 30 DAY` (not `NOW()`, the server's local time) |
| A JSON key is present (even with a `null` value) | ``json_type(c.`after`, '$.name') IS NOT NULL`` | ``JSON_CONTAINS_PATH(c.`after`, 'one', '$.name')`` |
| Running a generated query | Copy the generated text and run it | Copy it, or `PREPARE s FROM @sql; EXECUTE s;` |

## Recursive CTEs and text width (MariaDB)

MariaDB takes the type of each column of a recursive CTE from the **anchor**
part. A folder path started as `o.label` (`VARCHAR(500)`) and grown with
`CONCAT` fails with *Data too long for column* (strict mode) or is cut short
(otherwise). Cast the anchor's column wide enough:

```sql
WITH RECURSIVE folder_path (id, path) AS (
  SELECT o.id, CAST(COALESCE(o.label, '') AS CHAR(2000)) FROM organizations o WHERE ...
  UNION ALL
  SELECT c.id, CONCAT(fp.path, ' / ', COALESCE(c.label, '')) FROM organizations c JOIN folder_path fp ON c.parent_id = fp.id WHERE ...
)
```

SQLite ignores the width; the cast does no harm there, so keep it in both.

## Sorting

**MariaDB refuses an aggregate's alias inside an `ORDER BY` expression**:
`SELECT GROUP_CONCAT(...) AS folder ... GROUP BY ... ORDER BY folder IS NULL, folder`
fails with *Reference 'folder' not supported (reference to group function)*
(error 1247), though `ORDER BY folder` alone works. Wrap the grouped query and
sort outside it, which works in both:
`SELECT * FROM (... grouped ...) t ORDER BY t.folder IS NULL, t.folder` (recipe R17).

Both put NULLs first in `ASC`. To put them last in both:
`ORDER BY folder IS NULL, folder`. MariaDB sorts by its collation (Czech
letters with their base letters); SQLite sorts by code point (`Č` after `Z`)
unless `COLLATE NOCASE` (ASCII only).
