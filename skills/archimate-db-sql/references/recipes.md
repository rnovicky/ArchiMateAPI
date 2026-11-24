# Recipes

Tested queries for the common requests. They use the API's test model
**`Synthetic Test Model`** and its properties `Owner` (string, some values in
`en` and `cs`), `Cost` (number, one value `n/a`) and `Go-live` (date): replace
the model name, types and property names with the user's.

Each query's fence line says which engine it is for (`engine=both`, `sqlite`,
`mariadb`) and, for the test, how many rows it returns on the test models
(`rows=`). `tests/test_sql_skill.py` runs every block here; keep that line
when changing a query, and keep both engine variants in step.

Contents:
[R1 Models](#r1-the-models) ·
[R2 Elements with layer](#r2-elements-with-their-layer) ·
[R3 Folder paths](#r3-elements-with-their-folder-path) ·
[R4 Relationships](#r4-relationships-with-their-source-and-target) ·
[R5 Properties, long](#r5-every-property-value-long-format) ·
[R6 Properties to table](#r6-properties-to-table-pivot) ·
[R7 Several values per cell](#r7-properties-to-table-with-several-values-per-cell) ·
[R8 Pivot generator](#r8-a-query-that-writes-the-pivot-for-every-property) ·
[R9 Relationships with properties](#r9-relationships-with-their-properties-as-columns) ·
[R10 A view's elements](#r10-what-a-view-shows) ·
[R11 Where elements are shown](#r11-in-which-views-each-element-is-shown) ·
[R12 Quality](#r12-elements-in-no-view-or-without-relationships) ·
[R13 Across layers](#r13-application-components-and-the-business-processes-they-serve) ·
[R14 A folder's content](#r14-everything-below-a-folder) ·
[R15 Record of changes](#r15-who-changed-what) ·
[R16 Model properties and metadata](#r16-the-models-own-properties-and-metadata) ·
[R17 Export with folders](#r17-properties-to-table-with-the-folder-path-one-row-per-element) ·
[R18 Relationships and views](#r18-relationships-with-the-views-that-draw-them) ·
[R19 Renames](#r19-renames-in-the-last-n-days)

## R1. The models

Start here when the model's name is unclear: names are not unique.

```sql id=R1 engine=both rows=3
SELECT m.id, m.name, m.version, m.revision,
       (SELECT COUNT(*) FROM elements e WHERE e.model_id = m.id) AS elements,
       (SELECT COUNT(*) FROM relationships r WHERE r.model_id = m.id) AS relationships,
       (SELECT COUNT(*) FROM views v WHERE v.model_id = m.id) AS views,
       CASE WHEN l.model_id IS NULL THEN 'api' ELSE 'file' END AS mastered_in,
       l.path AS linked_file
FROM models m
LEFT JOIN model_links l ON l.model_id = m.id
ORDER BY m.name, m.id;
```

## R2. Elements with their layer

The layer is not stored; this `CASE` is the API's grouping
(`app/services/layers.py`, the test compares the two).

```sql id=R2 engine=both rows=30
SELECT e.id, e.xmi_identifier, e.type,
       CASE
         WHEN e.type IN ('Resource', 'Capability', 'CourseOfAction', 'ValueStream') THEN 'Strategy'
         WHEN e.type IN ('BusinessActor', 'BusinessRole', 'BusinessCollaboration', 'BusinessInterface',
                         'BusinessProcess', 'BusinessFunction', 'BusinessInteraction', 'BusinessEvent',
                         'BusinessService', 'BusinessObject', 'Contract', 'Representation', 'Product') THEN 'Business'
         WHEN e.type IN ('ApplicationComponent', 'ApplicationCollaboration', 'ApplicationInterface',
                         'ApplicationFunction', 'ApplicationInteraction', 'ApplicationProcess',
                         'ApplicationEvent', 'ApplicationService', 'DataObject') THEN 'Application'
         WHEN e.type IN ('Node', 'Device', 'SystemSoftware', 'TechnologyCollaboration', 'TechnologyInterface',
                         'Path', 'CommunicationNetwork', 'TechnologyFunction', 'TechnologyProcess',
                         'TechnologyInteraction', 'TechnologyEvent', 'TechnologyService', 'Artifact') THEN 'Technology'
         WHEN e.type IN ('Equipment', 'Facility', 'DistributionNetwork', 'Material') THEN 'Physical'
         WHEN e.type IN ('Stakeholder', 'Driver', 'Assessment', 'Goal', 'Outcome', 'Principle',
                         'Requirement', 'Constraint', 'Meaning', 'Value') THEN 'Motivation'
         WHEN e.type IN ('WorkPackage', 'Deliverable', 'ImplementationEvent', 'Plateau', 'Gap') THEN 'Implementation & Migration'
         WHEN e.type IN ('Grouping', 'Location', 'AndJunction', 'OrJunction') THEN 'Other'
       END AS layer,
       e.name, e.documentation
FROM elements e
JOIN models m ON m.id = e.model_id
WHERE m.name = 'Synthetic Test Model'
ORDER BY layer, e.type, e.name;
```

To count per layer, wrap it: `SELECT layer, COUNT(*) FROM (...) t GROUP BY layer`.

## R3. Elements with their folder path

One row per filing: an element filed twice gives two rows; one filed nowhere, or
directly at the top level, gives `folder` NULL. The anchor's `CAST` keeps MariaDB
from cutting the path (see `dialects.md`).

```sql id=R3 engine=sqlite rows=30
WITH RECURSIVE folder_path (id, path) AS (
  SELECT o.id, CAST(COALESCE(o.label, '') AS CHAR(2000))
  FROM organizations o
  JOIN models m ON m.id = o.model_id
  WHERE m.name = 'Synthetic Test Model' AND o.parent_id IS NULL
    AND o.ref_element_id IS NULL AND o.ref_relationship_id IS NULL AND o.ref_view_id IS NULL
  UNION ALL
  SELECT c.id, fp.path || ' / ' || COALESCE(c.label, '')
  FROM organizations c
  JOIN folder_path fp ON c.parent_id = fp.id
  WHERE c.ref_element_id IS NULL AND c.ref_relationship_id IS NULL AND c.ref_view_id IS NULL
)
SELECT e.type, e.name, fp.path AS folder
FROM elements e
JOIN models m ON m.id = e.model_id
LEFT JOIN organizations leaf ON leaf.ref_element_id = e.id
LEFT JOIN folder_path fp ON fp.id = leaf.parent_id
WHERE m.name = 'Synthetic Test Model'
ORDER BY folder IS NULL, folder, e.type, e.name;
```

```sql id=R3 engine=mariadb rows=30
WITH RECURSIVE folder_path (id, path) AS (
  SELECT o.id, CAST(COALESCE(o.label, '') AS CHAR(2000))
  FROM organizations o
  JOIN models m ON m.id = o.model_id
  WHERE m.name = 'Synthetic Test Model' AND o.parent_id IS NULL
    AND o.ref_element_id IS NULL AND o.ref_relationship_id IS NULL AND o.ref_view_id IS NULL
  UNION ALL
  SELECT c.id, CONCAT(fp.path, ' / ', COALESCE(c.label, ''))
  FROM organizations c
  JOIN folder_path fp ON c.parent_id = fp.id
  WHERE c.ref_element_id IS NULL AND c.ref_relationship_id IS NULL AND c.ref_view_id IS NULL
)
SELECT e.type, e.name, fp.path AS folder
FROM elements e
JOIN models m ON m.id = e.model_id
LEFT JOIN organizations leaf ON leaf.ref_element_id = e.id
LEFT JOIN folder_path fp ON fp.id = leaf.parent_id
WHERE m.name = 'Synthetic Test Model'
ORDER BY folder IS NULL, folder, e.type, e.name;
```

For relationships or views, join `leaf.ref_relationship_id` or `leaf.ref_view_id`
instead. For "everything in folder X and below", see R14.

## R4. Relationships with their source and target

An end may be a relationship (`source_kind`); the `LEFT JOIN`s keep those rows.

```sql id=R4 engine=both rows=31
SELECT r.id, r.type, r.name,
       CASE WHEN r.source_element_id IS NOT NULL THEN 'element' ELSE 'relationship' END AS source_kind,
       COALESCE(se.type, sr.type) AS source_type,
       COALESCE(se.name, sr.name) AS source_name,
       CASE WHEN r.target_element_id IS NOT NULL THEN 'element' ELSE 'relationship' END AS target_kind,
       COALESCE(te.type, tr.type) AS target_type,
       COALESCE(te.name, tr.name) AS target_name,
       r.access_type, r.influence_modifier, r.is_directed, r.documentation
FROM relationships r
JOIN models m ON m.id = r.model_id
LEFT JOIN elements se ON se.id = r.source_element_id
LEFT JOIN relationships sr ON sr.id = r.source_relationship_id
LEFT JOIN elements te ON te.id = r.target_element_id
LEFT JOIN relationships tr ON tr.id = r.target_relationship_id
WHERE m.name = 'Synthetic Test Model'
ORDER BY r.type, source_name, target_name;
```

## R5. Every property value, long format

One row per value, whoever owns it. The model comes from the owner, because
`properties.model_id` is set only for the model's own properties.

```sql id=R5 engine=both rows=16
SELECT CASE WHEN p.element_id IS NOT NULL THEN 'element'
            WHEN p.relationship_id IS NOT NULL THEN 'relationship'
            WHEN p.view_id IS NOT NULL THEN 'view'
            ELSE 'model' END AS owner_kind,
       COALESCE(e.type, r.type, CASE WHEN v.id IS NOT NULL THEN 'View' END, 'Model') AS owner_type,
       COALESCE(e.name, r.name, v.name, om.name) AS owner_name,
       pd.name AS property, pd.data_type, p.value, p.lang
FROM properties p
JOIN property_definitions pd ON pd.id = p.property_definition_id
JOIN models m ON m.id = pd.model_id
LEFT JOIN elements e ON e.id = p.element_id
LEFT JOIN relationships r ON r.id = p.relationship_id
LEFT JOIN views v ON v.id = p.view_id
LEFT JOIN models om ON om.id = p.model_id
WHERE m.name = 'Synthetic Test Model'
ORDER BY owner_kind, owner_type, owner_name, property, p.lang;
```

`property_definitions.model_id` is always the value's model, which makes it the
simplest filter here.

## R6. Properties to table (pivot)

One row per element, one column per property. The property filters sit in the
`LEFT JOIN`, so elements without any of them still appear (with NULLs). The
`lang` condition keeps values without a language and the English ones; drop it
when the model has no languages.

```sql id=R6 engine=both rows=9
SELECT e.id, e.name,
       MAX(CASE WHEN pd.name = 'Owner' THEN p.value END) AS `Owner`,
       MAX(CASE WHEN pd.name = 'Cost' THEN p.value END) AS `Cost`,
       MAX(CASE WHEN pd.name = 'Go-live' THEN p.value END) AS `Go-live`
FROM elements e
JOIN models m ON m.id = e.model_id
LEFT JOIN properties p ON p.element_id = e.id AND (p.lang IS NULL OR p.lang = 'en')
LEFT JOIN property_definitions pd ON pd.id = p.property_definition_id
WHERE m.name = 'Synthetic Test Model' AND e.type = 'ApplicationComponent'
GROUP BY e.id, e.name
ORDER BY e.name;
```

- **Only elements that have a value**: add `HAVING MAX(CASE WHEN pd.name = 'Owner' THEN 1 END) = 1`.
- **Numbers**: `CAST(MAX(CASE WHEN pd.name = 'Cost' THEN p.value END) AS REAL)` in
  SQLite, `AS DECIMAL(18,2)` in MariaDB. A value like `n/a` becomes `0`: keep the
  raw column next to it, or filter as in `dialects.md`.
- **Several types or the layer as a column**: add `e.type` (and the `CASE` of R2) to
  the `SELECT` and the `GROUP BY`.
- **Exactly the values of one language per column**: one column per language,
  `MAX(CASE WHEN pd.name = 'Owner' AND p.lang = 'cs' THEN p.value END) AS `` `Owner (cs)` ``.

## R7. Properties to table, with several values per cell

When an element can hold the same property more than once (repeated, or in several
languages - in the test model the process *Účtování objednávky* has `Owner` in `en`
and `cs`), `MAX` keeps one of them. `GROUP_CONCAT` keeps all - its syntax differs,
and the MariaDB form written the SQLite way gives wrong text without an error.

```sql id=R7 engine=sqlite rows=3
SELECT e.id, e.name,
       GROUP_CONCAT(CASE WHEN pd.name = 'Owner' THEN p.value || COALESCE(' (' || p.lang || ')', '') END, '; '
                    ORDER BY p.lang) AS `Owner`,
       GROUP_CONCAT(CASE WHEN pd.name = 'Cost' THEN p.value END, '; ') AS `Cost`
FROM elements e
JOIN models m ON m.id = e.model_id
LEFT JOIN properties p ON p.element_id = e.id
LEFT JOIN property_definitions pd ON pd.id = p.property_definition_id
WHERE m.name = 'Synthetic Test Model' AND e.type = 'BusinessProcess'
GROUP BY e.id, e.name
ORDER BY e.name;
```

```sql id=R7 engine=mariadb rows=3
SELECT e.id, e.name,
       GROUP_CONCAT(CASE WHEN pd.name = 'Owner' THEN CONCAT(p.value, COALESCE(CONCAT(' (', p.lang, ')'), '')) END
                    ORDER BY p.lang SEPARATOR '; ') AS `Owner`,
       GROUP_CONCAT(CASE WHEN pd.name = 'Cost' THEN p.value END SEPARATOR '; ') AS `Cost`
FROM elements e
JOIN models m ON m.id = e.model_id
LEFT JOIN properties p ON p.element_id = e.id
LEFT JOIN property_definitions pd ON pd.id = p.property_definition_id
WHERE m.name = 'Synthetic Test Model' AND e.type = 'BusinessProcess'
GROUP BY e.id, e.name
ORDER BY e.name;
```

`GROUP_CONCAT` skips NULLs, so the `CASE` picks one property per column. The
`ORDER BY` inside it needs SQLite 3.44; see R11 for older versions.

## R8. A query that writes the pivot for every property

SQL cannot make columns from data. When the user wants "all properties as
columns" without naming them, this query **writes** the R6 query for every
property the chosen elements use; run its one-cell result as a second query
(in MariaDB also `PREPARE s FROM @sql; EXECUTE s;`). Quotes in property names are
doubled, so the generated text stays valid.

```sql id=R8 engine=sqlite rows=1 generates=9
SELECT 'SELECT e.id, e.type, e.name'
       || GROUP_CONCAT(', MAX(CASE WHEN pd.name = ''' || REPLACE(name, '''', '''''')
                       || ''' THEN p.value END) AS `' || REPLACE(name, '`', '') || '`', '')
       || ' FROM elements e JOIN models m ON m.id = e.model_id'
       || ' LEFT JOIN properties p ON p.element_id = e.id'
       || ' LEFT JOIN property_definitions pd ON pd.id = p.property_definition_id'
       || ' WHERE m.name = ''Synthetic Test Model'' AND e.type = ''ApplicationComponent'''
       || ' GROUP BY e.id, e.type, e.name ORDER BY e.name' AS pivot_query
FROM (SELECT DISTINCT pd.name
      FROM properties p
      JOIN property_definitions pd ON pd.id = p.property_definition_id
      JOIN elements e ON e.id = p.element_id
      JOIN models m ON m.id = e.model_id
      WHERE m.name = 'Synthetic Test Model' AND e.type = 'ApplicationComponent'
      ORDER BY pd.name) names;
```

```sql id=R8 engine=mariadb rows=1 generates=9
SELECT CONCAT('SELECT e.id, e.type, e.name',
              GROUP_CONCAT(CONCAT(', MAX(CASE WHEN pd.name = ''', REPLACE(name, '''', ''''''),
                                  ''' THEN p.value END) AS `', REPLACE(name, '`', ''), '`')
                           ORDER BY name SEPARATOR ''),
              ' FROM elements e JOIN models m ON m.id = e.model_id',
              ' LEFT JOIN properties p ON p.element_id = e.id',
              ' LEFT JOIN property_definitions pd ON pd.id = p.property_definition_id',
              ' WHERE m.name = ''Synthetic Test Model'' AND e.type = ''ApplicationComponent''',
              ' GROUP BY e.id, e.type, e.name ORDER BY e.name') AS pivot_query
FROM (SELECT DISTINCT pd.name
      FROM properties p
      JOIN property_definitions pd ON pd.id = p.property_definition_id
      JOIN elements e ON e.id = p.element_id
      JOIN models m ON m.id = e.model_id
      WHERE m.name = 'Synthetic Test Model' AND e.type = 'ApplicationComponent') names;
```

Drop `AND e.type = ...` in both places for every element of the model.

## R9. Relationships with their properties as columns

The same pivot, owned by relationships, with the ends from R4.

```sql id=R9 engine=both rows=31
SELECT r.id, r.type,
       COALESCE(se.name, sr.name) AS source_name,
       COALESCE(te.name, tr.name) AS target_name,
       MAX(CASE WHEN pd.name = 'Owner' THEN p.value END) AS `Owner`
FROM relationships r
JOIN models m ON m.id = r.model_id
LEFT JOIN elements se ON se.id = r.source_element_id
LEFT JOIN relationships sr ON sr.id = r.source_relationship_id
LEFT JOIN elements te ON te.id = r.target_element_id
LEFT JOIN relationships tr ON tr.id = r.target_relationship_id
LEFT JOIN properties p ON p.relationship_id = r.id
LEFT JOIN property_definitions pd ON pd.id = p.property_definition_id
WHERE m.name = 'Synthetic Test Model'
GROUP BY r.id, r.type, se.name, sr.name, te.name, tr.name
ORDER BY r.type, source_name, target_name;
```

Views work the same way with `p.view_id = v.id`.

## R10. What a view shows

The elements of one view, each with the element it is drawn inside (nesting).

```sql id=R10 engine=both rows=8
SELECT DISTINCT e.type, e.name, pe.name AS drawn_inside
FROM views v
JOIN models m ON m.id = v.model_id
JOIN nodes n ON n.view_id = v.id AND n.type = 'Element'
JOIN elements e ON e.id = n.element_ref_id
LEFT JOIN nodes pn ON pn.id = n.parent_node_id
LEFT JOIN elements pe ON pe.id = pn.element_ref_id
WHERE m.name = 'Synthetic Test Model' AND v.name = 'Overview'
ORDER BY e.type, e.name;
```

Its relationships: `connections c JOIN relationships r ON r.id = c.relationship_ref_id`
with `c.view_id = v.id`.

## R11. In which views each element is shown

```sql id=R11 engine=sqlite rows=30
SELECT e.type, e.name, COUNT(sv.view_id) AS views,
       GROUP_CONCAT(sv.view_name, '; ' ORDER BY sv.view_name) AS view_names
FROM elements e
JOIN models m ON m.id = e.model_id
LEFT JOIN (SELECT DISTINCT n.element_ref_id, v.id AS view_id, v.name AS view_name
           FROM nodes n JOIN views v ON v.id = n.view_id
           WHERE n.element_ref_id IS NOT NULL) sv ON sv.element_ref_id = e.id
WHERE m.name = 'Synthetic Test Model'
GROUP BY e.id, e.type, e.name
ORDER BY views DESC, e.type, e.name;
```

```sql id=R11 engine=mariadb rows=30
SELECT e.type, e.name, COUNT(DISTINCT v.id) AS views,
       GROUP_CONCAT(DISTINCT v.name ORDER BY v.name SEPARATOR '; ') AS view_names
FROM elements e
JOIN models m ON m.id = e.model_id
LEFT JOIN nodes n ON n.element_ref_id = e.id
LEFT JOIN views v ON v.id = n.view_id
WHERE m.name = 'Synthetic Test Model'
GROUP BY e.id, e.type, e.name
ORDER BY views DESC, e.type, e.name;
```

SQLite's `GROUP_CONCAT(DISTINCT ...)` takes no separator, hence the `DISTINCT`
subquery. `ORDER BY` inside `GROUP_CONCAT` needs SQLite 3.44 (2023); with an older
one (some bundled tools), leave it out - the order of the names is then not
guaranteed.

## R12. Elements in no view, or without relationships

```sql id=R12 engine=both rows=11
SELECT e.type, e.name,
       CASE WHEN EXISTS (SELECT 1 FROM nodes n WHERE n.element_ref_id = e.id) THEN 'yes' ELSE 'no' END AS in_a_view,
       CASE WHEN EXISTS (SELECT 1 FROM relationships r
                         WHERE r.source_element_id = e.id OR r.target_element_id = e.id) THEN 'yes' ELSE 'no' END AS has_relationships
FROM elements e
JOIN models m ON m.id = e.model_id
WHERE m.name = 'Synthetic Test Model'
  AND (NOT EXISTS (SELECT 1 FROM nodes n WHERE n.element_ref_id = e.id)
       OR NOT EXISTS (SELECT 1 FROM relationships r
                      WHERE r.source_element_id = e.id OR r.target_element_id = e.id))
ORDER BY e.type, e.name;
```

## R13. Application components and the business processes they serve

Directly (`Serving`), or through an application service the component realizes.

```sql id=R13 engine=both rows=1
SELECT ac.name AS application, bp.name AS process, 'direct' AS how
FROM relationships s
JOIN elements ac ON ac.id = s.source_element_id AND ac.type = 'ApplicationComponent'
JOIN elements bp ON bp.id = s.target_element_id AND bp.type = 'BusinessProcess'
JOIN models m ON m.id = s.model_id
WHERE m.name = 'Synthetic Test Model' AND s.type = 'Serving'
UNION
SELECT ac.name, bp.name, 'via service'
FROM relationships rz
JOIN elements ac ON ac.id = rz.source_element_id AND ac.type = 'ApplicationComponent'
JOIN elements svc ON svc.id = rz.target_element_id AND svc.type = 'ApplicationService'
JOIN relationships s ON s.source_element_id = svc.id AND s.type = 'Serving'
JOIN elements bp ON bp.id = s.target_element_id AND bp.type = 'BusinessProcess'
JOIN models m ON m.id = rz.model_id
WHERE m.name = 'Synthetic Test Model' AND rz.type = 'Realization'
ORDER BY application, process;
```

`UNION` (not `UNION ALL`) drops a pair found both ways. Other layers follow the
same pattern: change the types and the relationship types.

## R14. Everything below a folder

The folder and all folders below it (walking down), then what is filed there.

```sql id=R14 engine=both rows=10
WITH RECURSIVE below (id) AS (
  SELECT o.id
  FROM organizations o
  JOIN models m ON m.id = o.model_id
  WHERE m.name = 'Synthetic Test Model' AND o.parent_id IS NULL AND o.label = 'Application'
    AND o.ref_element_id IS NULL AND o.ref_relationship_id IS NULL AND o.ref_view_id IS NULL
  UNION ALL
  SELECT c.id
  FROM organizations c
  JOIN below b ON c.parent_id = b.id
  WHERE c.ref_element_id IS NULL AND c.ref_relationship_id IS NULL AND c.ref_view_id IS NULL
)
SELECT DISTINCT e.type, e.name
FROM organizations leaf
JOIN below b ON b.id = leaf.parent_id
JOIN elements e ON e.id = leaf.ref_element_id
ORDER BY e.type, e.name;
```

A folder deeper down: start from its `id` (find it with
`SELECT id, label, parent_id FROM organizations WHERE label = '...'`), or combine
with the paths of R3.

## R15. Who changed what

The record of changes since a date, newest first, with the name before and after
(`before`/`after` are JSON and reserved words).

```sql id=R15 engine=sqlite rows=4
SELECT c.time, c.user_name, c.key_label, c.client, c.op, c.kind, c.name,
       json_extract(c.`before`, '$.name') AS name_before,
       json_extract(c.`after`, '$.name') AS name_after,
       c.model_name, c.revision
FROM change_log c
WHERE c.time >= '2000-01-01'
ORDER BY c.id DESC;
```

```sql id=R15 engine=mariadb rows=4
SELECT c.time, c.user_name, c.key_label, c.client, c.op, c.kind, c.name,
       JSON_VALUE(c.`before`, '$.name') AS name_before,
       JSON_VALUE(c.`after`, '$.name') AS name_after,
       c.model_name, c.revision
FROM change_log c
WHERE c.time >= '2000-01-01'
ORDER BY c.id DESC;
```

- One model: `AND c.model_id = (SELECT id FROM models WHERE name = '...')`, or
  `c.model_name = '...'` (also finds deleted models).
- One person: `AND c.user_name = 'jnovak'`; per person and day:
  `SELECT c.user_name, DATE(c.time) AS day, COUNT(*) ... GROUP BY c.user_name, DATE(c.time)`
  (`DATE()` works in both).
- Imports and replaces are one row each (`kind` `model`); `update` rows hold only
  the fields that changed. Renames only, in the last N days: R19.

## R16. The model's own properties and metadata

```sql id=R16 engine=both rows=1
SELECT m.name AS model, pd.name AS property, p.value, p.lang
FROM properties p
JOIN models m ON m.id = p.model_id
JOIN property_definitions pd ON pd.id = p.property_definition_id
WHERE m.name = 'Synthetic Test Model'
ORDER BY pd.name, p.lang;
```

Metadata blocks (e.g. Dublin Core) are XML text:
`SELECT schema_name, schema_version, content FROM model_metadata WHERE model_id = ...`.

## R17. Properties to table with the folder path, one row per element

The usual spreadsheet export: R6's columns plus R3's path. An element filed twice
would give two rows (and count its numbers twice in a sum), so its paths are
joined into one cell. The numeric column keeps only real numbers (`n/a` becomes
empty, not `0`) and the raw value stays next to it. The grouped query is wrapped
so the sort can put elements without a folder last - MariaDB refuses that sort
on the aggregate's alias directly (`dialects.md`, *Sorting*).

```sql id=R17 engine=sqlite rows=9
WITH RECURSIVE folder_path (id, path) AS (
  SELECT o.id, CAST(COALESCE(o.label, '') AS CHAR(2000))
  FROM organizations o
  JOIN models m ON m.id = o.model_id
  WHERE m.name = 'Synthetic Test Model' AND o.parent_id IS NULL
    AND o.ref_element_id IS NULL AND o.ref_relationship_id IS NULL AND o.ref_view_id IS NULL
  UNION ALL
  SELECT c.id, fp.path || ' / ' || COALESCE(c.label, '')
  FROM organizations c
  JOIN folder_path fp ON c.parent_id = fp.id
  WHERE c.ref_element_id IS NULL AND c.ref_relationship_id IS NULL AND c.ref_view_id IS NULL
),
props AS (
  SELECT e.id, e.name,
         MAX(CASE WHEN pd.name = 'Owner' THEN p.value END) AS owner,
         MAX(CASE WHEN pd.name = 'Cost' THEN p.value END) AS cost_raw
  FROM elements e
  JOIN models m ON m.id = e.model_id
  LEFT JOIN properties p ON p.element_id = e.id AND (p.lang IS NULL OR p.lang = 'en')
  LEFT JOIN property_definitions pd ON pd.id = p.property_definition_id
  WHERE m.name = 'Synthetic Test Model' AND e.type = 'ApplicationComponent'
  GROUP BY e.id, e.name
)
SELECT * FROM (
  SELECT pr.name AS `Name`,
         GROUP_CONCAT(fp.path, '; ') AS `Folder`,
         pr.owner AS `Owner`,
         CASE WHEN pr.cost_raw GLOB '*[0-9]*' AND pr.cost_raw NOT GLOB '*[^0-9.-]*'
              THEN CAST(pr.cost_raw AS REAL) END AS `Cost`,
         pr.cost_raw AS `Cost (as entered)`
  FROM props pr
  LEFT JOIN organizations leaf ON leaf.ref_element_id = pr.id
  LEFT JOIN folder_path fp ON fp.id = leaf.parent_id
  GROUP BY pr.id, pr.name, pr.owner, pr.cost_raw
) t
ORDER BY t.`Folder` IS NULL, t.`Folder`, t.`Name`;
```

```sql id=R17 engine=mariadb rows=9
WITH RECURSIVE folder_path (id, path) AS (
  SELECT o.id, CAST(COALESCE(o.label, '') AS CHAR(2000))
  FROM organizations o
  JOIN models m ON m.id = o.model_id
  WHERE m.name = 'Synthetic Test Model' AND o.parent_id IS NULL
    AND o.ref_element_id IS NULL AND o.ref_relationship_id IS NULL AND o.ref_view_id IS NULL
  UNION ALL
  SELECT c.id, CONCAT(fp.path, ' / ', COALESCE(c.label, ''))
  FROM organizations c
  JOIN folder_path fp ON c.parent_id = fp.id
  WHERE c.ref_element_id IS NULL AND c.ref_relationship_id IS NULL AND c.ref_view_id IS NULL
),
props AS (
  SELECT e.id, e.name,
         MAX(CASE WHEN pd.name = 'Owner' THEN p.value END) AS owner,
         MAX(CASE WHEN pd.name = 'Cost' THEN p.value END) AS cost_raw
  FROM elements e
  JOIN models m ON m.id = e.model_id
  LEFT JOIN properties p ON p.element_id = e.id AND (p.lang IS NULL OR p.lang = 'en')
  LEFT JOIN property_definitions pd ON pd.id = p.property_definition_id
  WHERE m.name = 'Synthetic Test Model' AND e.type = 'ApplicationComponent'
  GROUP BY e.id, e.name
)
SELECT * FROM (
  SELECT pr.name AS `Name`,
         GROUP_CONCAT(fp.path ORDER BY fp.path SEPARATOR '; ') AS `Folder`,
         pr.owner AS `Owner`,
         CASE WHEN pr.cost_raw REGEXP '^-?[0-9]+([.][0-9]+)?$'
              THEN CAST(pr.cost_raw AS DECIMAL(18,2)) END AS `Cost`,
         pr.cost_raw AS `Cost (as entered)`
  FROM props pr
  LEFT JOIN organizations leaf ON leaf.ref_element_id = pr.id
  LEFT JOIN folder_path fp ON fp.id = leaf.parent_id
  GROUP BY pr.id, pr.name, pr.owner, pr.cost_raw
) t
ORDER BY t.`Folder` IS NULL, t.`Folder`, t.`Name`;
```

## R18. Relationships with the views that draw them

One row per relationship; `views` is NULL when no view draws it. The `DISTINCT`
lists a view once even when it draws the relationship twice.

```sql id=R18 engine=sqlite rows=31
SELECT r.id, r.type,
       COALESCE(se.name, sr.name) AS source_name,
       COALESCE(te.name, tr.name) AS target_name,
       rv.views
FROM relationships r
JOIN models m ON m.id = r.model_id
LEFT JOIN elements se ON se.id = r.source_element_id
LEFT JOIN relationships sr ON sr.id = r.source_relationship_id
LEFT JOIN elements te ON te.id = r.target_element_id
LEFT JOIN relationships tr ON tr.id = r.target_relationship_id
LEFT JOIN (SELECT dv.relationship_ref_id, GROUP_CONCAT(dv.view_name, ', ' ORDER BY dv.view_name) AS views
           FROM (SELECT DISTINCT c.relationship_ref_id, v.name AS view_name
                 FROM connections c JOIN views v ON v.id = c.view_id
                 WHERE c.relationship_ref_id IS NOT NULL) dv
           GROUP BY dv.relationship_ref_id) rv ON rv.relationship_ref_id = r.id
WHERE m.name = 'Synthetic Test Model'
ORDER BY r.type, source_name, target_name;
```

```sql id=R18 engine=mariadb rows=31
SELECT r.id, r.type,
       COALESCE(se.name, sr.name) AS source_name,
       COALESCE(te.name, tr.name) AS target_name,
       rv.views
FROM relationships r
JOIN models m ON m.id = r.model_id
LEFT JOIN elements se ON se.id = r.source_element_id
LEFT JOIN relationships sr ON sr.id = r.source_relationship_id
LEFT JOIN elements te ON te.id = r.target_element_id
LEFT JOIN relationships tr ON tr.id = r.target_relationship_id
LEFT JOIN (SELECT c.relationship_ref_id,
                  GROUP_CONCAT(DISTINCT v.name ORDER BY v.name SEPARATOR ', ') AS views
           FROM connections c JOIN views v ON v.id = c.view_id
           WHERE c.relationship_ref_id IS NOT NULL
           GROUP BY c.relationship_ref_id) rv ON rv.relationship_ref_id = r.id
WHERE m.name = 'Synthetic Test Model'
ORDER BY r.type, source_name, target_name;
```

To keep only relationships touching one element type (say, business processes),
add `AND (se.type = 'BusinessProcess' OR te.type = 'BusinessProcess')`; when both
ends can be of that type, say which end the answer treats as "the" one.

## R19. Renames in the last N days

A rename is an `update` entry whose `after` has the key `name` - or `label` for a
folder (the keys are the column names in camelCase). Testing for the key also
finds renames to or from an empty name. Times are UTC: compare with UTC "now".

```sql id=R19 engine=sqlite rows=1
SELECT c.time AS changed_at_utc, c.user_name, u.display_name, c.model_name, c.kind,
       COALESCE(json_extract(c.`before`, '$.name'), json_extract(c.`before`, '$.label')) AS old_name,
       COALESCE(json_extract(c.`after`, '$.name'), json_extract(c.`after`, '$.label')) AS new_name,
       c.client
FROM change_log c
LEFT JOIN users u ON u.name = c.user_name
WHERE c.op = 'update'
  AND (json_type(c.`after`, '$.name') IS NOT NULL OR json_type(c.`after`, '$.label') IS NOT NULL)
  AND c.time >= datetime('now', '-30 days')
ORDER BY c.id DESC;
```

```sql id=R19 engine=mariadb rows=1
SELECT c.time AS changed_at_utc, c.user_name, u.display_name, c.model_name, c.kind,
       COALESCE(JSON_VALUE(c.`before`, '$.name'), JSON_VALUE(c.`before`, '$.label')) AS old_name,
       COALESCE(JSON_VALUE(c.`after`, '$.name'), JSON_VALUE(c.`after`, '$.label')) AS new_name,
       c.client
FROM change_log c
LEFT JOIN users u ON u.name = c.user_name
WHERE c.op = 'update'
  AND (JSON_CONTAINS_PATH(c.`after`, 'one', '$.name') OR JSON_CONTAINS_PATH(c.`after`, 'one', '$.label'))
  AND c.time >= UTC_TIMESTAMP() - INTERVAL 30 DAY
ORDER BY c.id DESC;
```

Renames brought in by re-importing or replacing a model from its file are not
here item by item: an import or replace is one `model` entry.
