# Skills

Skills for Claude (Claude Code, the Code tab of Claude Desktop) that know this
API. They are kept here, next to the code they describe, so that a change of the
API changes them in the same commit. Since 3.23.0 they are part of the install
package.

| Skill | What it does |
| --- | --- |
| [archimate-db-sql](archimate-db-sql/SKILL.md) | Writes SQL `SELECT` queries straight against the API's database (SQLite or MariaDB) for exports and reports: elements, relationships, views, folders, properties as columns, the record of changes |

**Install** (or update after a change): `.\skills\install.ps1` copies them to
`%USERPROFILE%\.claude\skills`, where Claude finds them in every project.
In an installation: `archimateapi.bat skills` does the same, and `deploy` (or
`archimateapi.bat deploy`) does it after every install or update, unless
`deploy.ps1` is given `-NoSkills`.

**Kept current by the tests:** `tests/test_sql_skill.py` fails when the schema
moves on (a new migration) and archimate-db-sql was not updated, when its column
reference differs from the database, or when one of its queries no longer runs
on SQLite or MariaDB. What to update is in the skill's own *Keeping this skill
current*; the README's *Development notes* (*Adding a migration*) point here.
