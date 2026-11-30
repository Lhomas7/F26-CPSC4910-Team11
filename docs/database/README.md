# Database metadata snapshot

These Workbench exports describe `Team11_DB`; they contain no application row
data or credentials. They were supplied for the final-demo schema review on
November 29, 2026. The files do not include an extraction timestamp or prove that
the database has remained unchanged since export.

- `columns.csv`: all 272 exported columns across 42 tables, with physical types,
  nullability, default values, key indicators, and extra attributes.
- `relationships.csv`: all 57 exported foreign keys, including SQL update and
  delete rules.
- `indexes.csv`: 111 indexes (144 index-column rows), including 66 unique
  indexes counting primary keys, with column order and sort direction.
- `check_constraints.csv`: 22 CHECK constraints, including enforcement status
  and the exported SQL expressions.
- `django_migrations.csv`: 81 applied migration records, including every
  repository migration and its dependencies at review time.
- `triggers.csv`: header-only result; the exporting account returned no triggers.
- `export_schema.sql`: read-only Workbench queries for refreshing these files
  and separately exporting indexes, CHECK constraints, migrations, and triggers.

The original file supplied as `Team11_DB_Indexes.csv` was identical to the
relationships export. The corrected `indexes.csv` supplied afterward is the
index inventory used for this review.

Read the generated [ERD](../DATABASE_ERD.md) and
[data dictionary](../DATABASE_DICTIONARY.md) for the schema and repository
comparison. The dictionary lists both model declarations and exported MySQL
index/CHECK definitions. The automated comparison found no differences in the
checks it performs: table/column presence, nullability, FK targets, unique keys,
named indexes (including order/direction), named CHECK presence/enforcement,
and migration names/dependencies. It does not exhaustively compare physical
types, defaults, or SQL CHECK-expression equivalence.

The empty trigger result is subject to the exporting account's metadata
privileges. Application audit protections are not database triggers. No live
database connection, DDL change, or migration was performed for this review.

To regenerate from the repository root with backend dependencies installed:

```powershell
# Windows
.\backend\venv\Scripts\python.exe scripts/update_database_docs.py --review-date 2026-11-29
```

```bash
# macOS, with the backend virtual environment activated
python scripts/update_database_docs.py --review-date 2026-11-29
```

Use the actual review date when refreshing. The generator reads model metadata
using isolated Django settings; it does not load `.env`, read database rows,
connect to AWS, or apply migrations.
