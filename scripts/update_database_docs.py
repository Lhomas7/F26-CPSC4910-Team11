"""Build schema documentation from Workbench metadata; never connect to a database.

Run with backend's Python environment. Django is used only to read model metadata,
with isolated settings and an in-memory database configuration (no application .env).
"""

import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def read_csv(path, required):
    with path.open(encoding='utf-8-sig', newline='') as source:
        reader = csv.DictReader(source)
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f'{path.name} must contain {sorted(required)}')
        return list(reader)


def model_metadata():
    import django
    from django.conf import settings

    sys.path.insert(0, str(ROOT / 'backend'))
    settings.configure(
        SECRET_KEY='offline-schema-documentation',
        INSTALLED_APPS=[
            'django.contrib.auth',
            'django.contrib.contenttypes',
            'django.contrib.admin',
            'django.contrib.sessions',
            'accounts',
            'about_page',
            'drivers',
            'catalog',
            'reports',
        ],
        DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
        DEFAULT_AUTO_FIELD='django.db.models.BigAutoField',
    )
    django.setup()
    from django.apps import apps

    return {model._meta.db_table: model for model in apps.get_models(include_auto_created=True)}


def cell(value):
    return str(value).replace('|', '\\|').replace('\n', ' ')


def audit_inventories(models, indexes, checks, migrations, loader):
    """Compare exported key definitions and migration names without connecting."""
    from django.db.models import CheckConstraint, UniqueConstraint

    issues = []
    grouped = defaultdict(list)
    for row in indexes:
        grouped[(row['TABLE_NAME'], row['INDEX_NAME'])].append(row)
    for rows in grouped.values():
        rows.sort(key=lambda row: int(row['SEQ_IN_INDEX']))

    def signature(rows):
        return tuple((row['COLUMN_NAME'], row['COLLATION']) for row in rows)

    def full_columns(rows):
        return all(
            row['SUB_PART'] in ('', 'NULL') and row['EXPRESSION'] in ('', 'NULL') for row in rows
        )

    def unique_key(table, columns):
        return any(
            name_table == table
            and rows[0]['NON_UNIQUE'] == '0'
            and full_columns(rows)
            and tuple(row['COLUMN_NAME'] for row in rows) == tuple(columns)
            for (name_table, _), rows in grouped.items()
        )

    checks_by_name = {(row['TABLE_NAME'], row['CONSTRAINT_NAME']): row for row in checks}
    for table, model in models.items():
        for field in model._meta.local_fields:
            if field.unique and not unique_key(table, [field.column]):
                issues.append(f'Missing full-column unique key: `{table}.{field.column}`')
            if field.db_index or field.is_relation:
                if not any(
                    t == table and rows[0]['COLUMN_NAME'] == field.column and full_columns(rows)
                    for (t, _), rows in grouped.items()
                ):
                    issues.append(f'Missing leading-column index: `{table}.{field.column}`')
        for fields in model._meta.unique_together:
            columns = [model._meta.get_field(name).column for name in fields]
            if not unique_key(table, columns):
                issues.append(f'Missing unique-together key: `{table}` ({", ".join(columns)})')
        for constraint in model._meta.constraints:
            if isinstance(constraint, CheckConstraint):
                observed = checks_by_name.get((table, constraint.name))
                if observed is None or observed['ENFORCED'] != 'YES':
                    issues.append(f'Missing or unenforced CHECK: `{table}.{constraint.name}`')
            elif isinstance(constraint, UniqueConstraint):
                columns = [model._meta.get_field(name).column for name in constraint.fields]
                rows = grouped.get((table, constraint.name), [])
                if (
                    not rows
                    or rows[0]['NON_UNIQUE'] != '0'
                    or not full_columns(rows)
                    or tuple(row['COLUMN_NAME'] for row in rows) != tuple(columns)
                ):
                    issues.append(f'Unique constraint differs: `{table}.{constraint.name}`')
        for index in model._meta.indexes:
            expected = tuple(
                (
                    model._meta.get_field(name.lstrip('-')).column,
                    'D' if name.startswith('-') else 'A',
                )
                for name in index.fields
            )
            rows = grouped.get((table, index.name), [])
            if not rows or signature(rows) != expected or not full_columns(rows):
                issues.append(f'Named index differs: `{table}.{index.name}`')
    applied = {(row['app'], row['name']) for row in migrations}
    disk = set(loader.disk_migrations)
    for app, name in sorted(disk - applied):
        issues.append(f'Repository migration not recorded as applied: `{app}.{name}`')
    for app, name in sorted(applied - disk):
        issues.append(f'Applied migration not present in repository/runtime: `{app}.{name}`')
    for node in applied & disk:
        for parent in loader.graph.node_map[node].parents:
            if parent.key not in applied:
                issues.append(
                    f'Applied migration has an unapplied dependency: `{node[0]}.{node[1]}` → `{parent.key}`'
                )
    return grouped, issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review-date', required=True)
    args = parser.parse_args()
    source = ROOT / 'docs' / 'database'
    columns = read_csv(
        source / 'columns.csv',
        {'TABLE_NAME', 'COLUMN_NAME', 'COLUMN_TYPE', 'IS_NULLABLE', 'COLUMN_KEY'},
    )
    relations = read_csv(
        source / 'relationships.csv',
        {'TABLE_NAME', 'COLUMN_NAME', 'REFERENCED_TABLE_NAME', 'REFERENCED_COLUMN_NAME'},
    )
    indexes = read_csv(
        source / 'indexes.csv',
        {
            'TABLE_NAME',
            'INDEX_NAME',
            'NON_UNIQUE',
            'SEQ_IN_INDEX',
            'COLUMN_NAME',
            'SUB_PART',
            'COLLATION',
            'EXPRESSION',
        },
    )
    checks = read_csv(
        source / 'check_constraints.csv',
        {'TABLE_NAME', 'CONSTRAINT_NAME', 'ENFORCED', 'CHECK_CLAUSE'},
    )
    migrations = read_csv(source / 'django_migrations.csv', {'app', 'name', 'applied'})
    triggers = read_csv(
        source / 'triggers.csv',
        {'TRIGGER_NAME', 'EVENT_MANIPULATION', 'EVENT_OBJECT_TABLE', 'ACTION_TIMING'},
    )
    tables = defaultdict(list)
    for column in columns:
        tables[column['TABLE_NAME']].append(column)
    for rows in tables.values():
        rows.sort(key=lambda row: int(row['ORDINAL_POSITION']))
    foreign = {(row['TABLE_NAME'], row['COLUMN_NAME']): row for row in relations}
    if len(foreign) != len(relations):
        raise ValueError(
            'Repeated FK columns need a composite/overlapping-key review before diagram generation.'
        )
    for relation in relations:
        for table_key, column_key in [
            ('TABLE_NAME', 'COLUMN_NAME'),
            ('REFERENCED_TABLE_NAME', 'REFERENCED_COLUMN_NAME'),
        ]:
            if not any(
                c['COLUMN_NAME'] == relation[column_key] for c in tables[relation[table_key]]
            ):
                raise ValueError(f'Unknown relationship endpoint: {relation}')

    models = model_metadata()
    from django.db.migrations.loader import MigrationLoader

    # No database connection: this reads migration files, not applied history.
    loader = MigrationLoader(None)
    leaves = sorted(loader.graph.leaf_nodes())
    index_groups, inventory_issues = audit_inventories(models, indexes, checks, migrations, loader)
    single_unique = {
        (table, rows[0]['COLUMN_NAME'])
        for (table, _), rows in index_groups.items()
        if len(rows) == 1
        and rows[0]['NON_UNIQUE'] == '0'
        and rows[0]['SUB_PART'] in ('', 'NULL')
        and rows[0]['EXPRESSION'] in ('', 'NULL')
    }
    differences = []
    for table, model in models.items():
        expected = {field.column: field for field in model._meta.local_fields}
        observed = {row['COLUMN_NAME']: row for row in tables.get(table, [])}
        for name in sorted(expected.keys() - observed.keys()):
            differences.append(f'Missing exported column: `{table}.{name}`')
        for name in sorted(observed.keys() - expected.keys()):
            differences.append(f'Export-only column: `{table}.{name}`')
        for name in expected.keys() & observed.keys():
            field, row = expected[name], observed[name]
            if field.null != (row['IS_NULLABLE'] == 'YES'):
                differences.append(f'Nullability differs: `{table}.{name}`')
            relation = foreign.get((table, name))
            target = (
                (field.related_model._meta.db_table, field.target_field.column)
                if field.is_relation
                else None
            )
            actual = (
                (relation['REFERENCED_TABLE_NAME'], relation['REFERENCED_COLUMN_NAME'])
                if relation
                else None
            )
            if target != actual:
                differences.append(f'Foreign-key target differs: `{table}.{name}`')
    for table in sorted(tables.keys() - models.keys() - {'django_migrations'}):
        differences.append(f'Export-only table: `{table}`')

    erd = [
        '# Good Driver Incentive Program Database ERD',
        '',
        f'Reviewed {args.review_date} against the supplied Team11_DB Workbench metadata exports.',
        f'This snapshot contains **{len(tables)} tables, {len(columns)} columns, and {len(relations)} foreign keys**.',
        'It supersedes the October baseline and catalog-only supplement in the previous version of this document.',
        '',
        'Sources: [columns](database/columns.csv), [foreign keys](database/relationships.csv).',
        'See the [data dictionary](DATABASE_DICTIONARY.md) for every physical type, nullable field,',
        'exported default, relationship, and the repository comparison.',
        '',
        '## Reading the diagram',
        '',
        '- Names are actual MySQL table and column names; these are not proposed entities.',
        '- `PK` reflects the exported primary key; `UK` marks verified full-column single-column unique indexes. Composite unique keys are listed in the dictionary.',
        '- A required FK has exactly one parent; a nullable FK has zero or one parent.',
        '- A parent can have zero or many child rows unless an exported full-column unique index limits it to zero or one.',
        '- Cardinalities now use the actual index export, including one-to-one FK uniqueness.',
        '- Foreign-key field names label the lines, so actor, owner, and target relationships stay distinguishable.',
        '- Django ORM deletion policies differ from physical MySQL FK rules; the dictionary lists both.',
        '',
        '## Complete physical database',
        '',
        '```mermaid',
        'erDiagram',
    ]
    for table in sorted(tables):
        erd.append(f'    {table} {{')
        for row in tables[table]:
            keys = []
            if row['COLUMN_KEY'] == 'PRI':
                keys.append('PK')
            if (table, row['COLUMN_NAME']) in foreign:
                keys.append('FK')
            if (table, row['COLUMN_NAME']) in single_unique and row['COLUMN_KEY'] != 'PRI':
                keys.append('UK')
            physical_type = row['COLUMN_TYPE']
            kind = re.match(r'[a-zA-Z0-9_]+', physical_type).group()
            comment = physical_type + ('; nullable' if row['IS_NULLABLE'] == 'YES' else '')
            erd.append(
                f'        {kind} {row["COLUMN_NAME"]}{" " + ", ".join(keys) if keys else ""} "{comment}"'
            )
        erd.append('    }')
    for relation in relations:
        table, name = relation['TABLE_NAME'], relation['COLUMN_NAME']
        row = next(c for c in tables[table] if c['COLUMN_NAME'] == name)
        parent = '|o' if row['IS_NULLABLE'] == 'YES' else '||'
        child = 'o|' if (table, name) in single_unique else 'o{'
        erd.append(f'    {relation["REFERENCED_TABLE_NAME"]} {parent}--{child} {table} : {name}')
    erd += [
        '```',
        '',
        '## Suggested Lucidchart layout',
        '',
        '| Area | Tables |',
        '| --- | --- |',
        '| Identity and security | `auth_user`, `accounts_accountprofile`, MFA, password, registration, trusted-device and login tables |',
        '| Organizations and enrollment | `accounts_sponsorcompany`, `accounts_sponsoraccount`, `drivers_driver`, `drivers_driversponsormembership` |',
        '| Driver operations and points | Driver notes, status changes, point transactions, sponsor behaviors, recurring rules |',
        '| Catalog, checkout and reporting | Products, cart items, cancelled checkouts, redemptions, redemption items, completed sales |',
        '| Notifications | Notifications, driver/sponsor preferences, sponsor-driver alerts |',
        '| Django infrastructure | Auth permission/group join tables, content types, admin log, sessions, migrations |',
        '',
        'Place `auth_user`, `drivers_driver`, and `accounts_sponsorcompany` near the center; they connect the feature areas.',
        'Reports and invoices are derived views of completed sales/redemptions, not additional physical tables.',
        '',
        '## Additional schema inventories',
        '',
        f'The corrected exports contain **{len(index_groups)} indexes, {len(checks)} CHECK constraints, {len(migrations)} applied migration records, and {len(triggers)} triggers**.',
        'Sources: [indexes](database/indexes.csv), [CHECK constraints](database/check_constraints.csv),',
        '[migration history](database/django_migrations.csv), and [trigger inventory](database/triggers.csv).',
        'The dictionary includes the verification results and per-table definitions.',
        'This is an exported snapshot, not a live schema guarantee. Types/defaults have not been exhaustively compared with Django,',
        'and named CHECK presence/enforcement is compared automatically, not SQL-expression equivalence.',
        'No live database was queried or modified to generate these documents.',
        '',
    ]
    (ROOT / 'docs' / 'DATABASE_ERD.md').write_text('\n'.join(erd), encoding='utf-8')

    dictionary = [
        '# Team11 database data dictionary',
        '',
        f'Reviewed: {args.review_date}.',
        '',
        'Generated from the checked-in [Workbench columns](database/columns.csv) and',
        '[foreign-key metadata](database/relationships.csv), with Django model annotations.',
        'These files contain schema metadata only, not user records or credentials.',
        '',
        '## Repository comparison',
        '',
        'The offline comparison checks table/column presence, nullability, and FK targets, including Django auto-created join tables.',
        'It also compares single-column uniqueness, unique-together keys, named unique constraints, named index column order/direction,',
        'named CHECK presence/enforcement, and applied migration names/dependencies using the corrected exports.',
        'It does not connect to AWS or apply migrations. Types/defaults and SQL CHECK-expression equivalence are not exhaustively compared.',
        '',
    ]
    dictionary += (
        [f'- {item}' for item in sorted(differences)]
        if differences
        else [
            'No table/column, nullability, or FK-target differences were found between the supplied export and the current model metadata.',
        ]
    )
    dictionary += [
        '',
        f'Inventories: {len(index_groups)} indexes ({sum(rows[0]["NON_UNIQUE"] == "0" for rows in index_groups.values())} unique, including primary keys), {len(checks)} CHECK constraints, {len(migrations)} applied migrations, {len(triggers)} exported triggers.',
        '',
    ]
    dictionary += (
        [f'- {item}' for item in inventory_issues]
        if inventory_issues
        else [
            'No differences found by the index/constraint-presence/migration checks described above.',
            'All repository migration files are recorded as applied, with their dependencies present in the export.',
        ]
    )
    dictionary += (
        [
            '',
            'No triggers were returned in the supplied inventory. Metadata visibility depends on the exporting account’s privileges.',
            'Completed-sale immutability is enforced by application model/service behavior; this inventory does not show a database trigger enforcing it.',
            '',
        ]
        if not triggers
        else []
    )
    dictionary += [
        '',
        '## Repository migration endpoints',
        '',
        'These are the repository graph leaves. Their applied status is checked against the supplied migration export above.',
        '',
    ]
    dictionary += [f'- `{app}.{name}`' for app, name in leaves]
    dictionary += [
        '',
        'Do not create replacement tables or hand-edit the shared schema from an ERD.',
        'If a deployment is behind, inspect `python manage.py migrate --plan` against its configured database',
        'and use the existing migrations as described in [the migration guide](MIGRATIONS.md).',
        '',
        '## Field conventions',
        '',
        '- `Default` and `Key` below are literal export values. `NULL` can mean no server default; it is not evidence that Django supplies no default.',
        '- `MUL` means MySQL reports a non-unique/indexed key indicator; it is not a complete index definition.',
        '- `UNI` is a MySQL column indicator, not a full description of a composite unique key.',
        '- Django defaults and `auto_now`/`auto_now_add` normally run in application code.',
        '- SQL delete/update rules are from MySQL; ORM policies such as `PROTECT`, `CASCADE`, and `SET_NULL` are listed separately.',
        '- Completed sales store gross USD with two decimals and the exact project share with four; UI currency rounding does not alter those fields.',
        '',
    ]
    for table in sorted(tables):
        model = models.get(table)
        dictionary += [f'## `{table}`', '']
        if model:
            dictionary += [f'Django model: `{model._meta.label}`.', '']
        dictionary += [
            '| Column | MySQL type | Nullable | Default | Key | Extra |',
            '| --- | --- | --- | --- | --- | --- |',
        ]
        for row in tables[table]:
            dictionary.append(
                '| '
                + ' | '.join(
                    cell(row[key]) or '—'
                    for key in [
                        'COLUMN_NAME',
                        'COLUMN_TYPE',
                        'IS_NULLABLE',
                        'COLUMN_DEFAULT',
                        'COLUMN_KEY',
                        'EXTRA',
                    ]
                )
                + ' |'
            )
        for relation in [r for r in relations if r['TABLE_NAME'] == table]:
            name = relation['COLUMN_NAME']
            field = (
                next((f for f in model._meta.local_fields if f.column == name), None)
                if model
                else None
            )
            policy = (
                getattr(field.remote_field.on_delete, '__name__', 'unknown')
                if field is not None
                else 'unverified'
            )
            dictionary += [
                '',
                f'- `{name}` → `{relation["REFERENCED_TABLE_NAME"]}.{relation["REFERENCED_COLUMN_NAME"]}`; SQL update `{relation["UPDATE_RULE"]}`, delete `{relation["DELETE_RULE"]}`; Django `{policy}`.',
            ]
        if model and (
            model._meta.constraints or model._meta.indexes or model._meta.unique_together
        ):
            dictionary += [
                '',
                'Repository declarations (compare with the exported definitions below):',
                '',
            ]
            for constraint in model._meta.constraints:
                dictionary.append(
                    f'- `{constraint.name}`: `{type(constraint).__name__}`; `{cell(str(constraint))}`.'
                )
            for index in model._meta.indexes:
                dictionary.append(f'- `{index.name}`: index on `{", ".join(index.fields)}`.')
            for fields in model._meta.unique_together:
                dictionary.append(f'- Unique together: `{", ".join(fields)}` (Django field names).')
        table_indexes = [
            (name, rows) for (name_table, name), rows in index_groups.items() if name_table == table
        ]
        if table_indexes:
            dictionary += [
                '',
                'Exported indexes:',
                '',
                '| Name | Unique | Columns in order | Type | Visible |',
                '| --- | --- | --- | --- | --- |',
            ]
            for name, rows in table_indexes:
                names = ', '.join(
                    row['COLUMN_NAME']
                    + (' DESC' if row['COLLATION'] == 'D' else '')
                    + (f' prefix({row["SUB_PART"]})' if row['SUB_PART'] not in ('', 'NULL') else '')
                    for row in rows
                )
                dictionary.append(
                    f'| {cell(name)} | {"Yes" if rows[0]["NON_UNIQUE"] == "0" else "No"} | {cell(names)} | {rows[0]["INDEX_TYPE"]} | {rows[0]["IS_VISIBLE"]} |'
                )
        table_checks = [row for row in checks if row['TABLE_NAME'] == table]
        if table_checks:
            dictionary += [
                '',
                'Exported CHECK constraints:',
                '',
                '| Name | Enforced | SQL expression |',
                '| --- | --- | --- |',
            ]
            for row in table_checks:
                # Double-backtick spans preserve MySQL's identifier backticks.
                dictionary.append(
                    f'| {cell(row["CONSTRAINT_NAME"])} | {row["ENFORCED"]} | `` {cell(row["CHECK_CLAUSE"])} `` |'
                )
        dictionary.append('')
    dictionary += [
        '## Applied migration history',
        '',
        'Timestamps are preserved exactly as exported; the CSV does not specify their timezone.',
        '',
        '| App | Migration | Applied |',
        '| --- | --- | --- |',
    ]
    dictionary += [f'| {row["app"]} | {row["name"]} | {row["applied"]} |' for row in migrations]
    if triggers:
        dictionary += [
            '',
            '## Exported triggers',
            '',
            '| Name | Table | Event | Timing |',
            '| --- | --- | --- | --- |',
        ]
        dictionary += [
            f'| {row["TRIGGER_NAME"]} | {row["EVENT_OBJECT_TABLE"]} | {row["EVENT_MANIPULATION"]} | {row["ACTION_TIMING"]} |'
            for row in triggers
        ]
    dictionary += [
        '## Refreshing this snapshot',
        '',
        'Run the read-only queries in [export_schema.sql](database/export_schema.sql) in Workbench.',
        'Export all six results using the filenames specified in that SQL file into `docs/database/`.',
        'Then, from the repository root, using a Python environment with backend dependencies:',
        '',
        '```text',
        'python scripts/update_database_docs.py --review-date YYYY-MM-DD',
        '```',
        '',
        'The script uses isolated Django settings and model metadata; it does not load your .env, access AWS, or open a database connection.',
        '',
    ]
    (ROOT / 'docs' / 'DATABASE_DICTIONARY.md').write_text('\n'.join(dictionary), encoding='utf-8')
    print(
        f'{len(tables)} tables; {len(columns)} columns; {len(relations)} foreign keys; {len(differences)} comparison differences.'
    )
    for difference in sorted(differences):
        print(difference)
    print(
        f'{len(index_groups)} indexes; {len(checks)} CHECK constraints; {len(migrations)} migrations; {len(triggers)} triggers; {len(inventory_issues)} inventory differences.'
    )
    for issue in inventory_issues:
        print(issue)


if __name__ == '__main__':
    main()
