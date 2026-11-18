"""Raw schema text for the baseline text-to-SQL condition.

The text is limited to what PostgreSQL stores about the requested tables:
column names, data types, and foreign keys between those tables.
"""

from aact_sl.executor import run_sql

CORE_TABLES = [
    "studies",
    "conditions",
    "interventions",
    "sponsors",
    "facilities",
    "browse_conditions",
]


def raw_schema_text(tables: list[str] = CORE_TABLES, schema: str = "ctgov") -> str:
    """Build CREATE TABLE blocks and foreign-key lines for `tables`.

    Tables are emitted in the given order, columns in definition order.
    A foreign key is included only when both the child table and the
    referenced table are in `tables`. A failed catalog query is raised.
    """
    if not tables:
        return ""
    columns = _columns_by_table(schema, tables)
    foreign_keys = _foreign_key_lines(schema, tables)
    return _render(schema, tables, columns, foreign_keys)


def _columns_by_table(
    schema: str, tables: list[str]
) -> dict[str, list[tuple[str, str]]]:
    """Return each table's (column name, data type) pairs, in attnum order.

    format_type is the type string PostgreSQL prints for a column, including
    length and precision when the column defines them.
    """
    sql = f"""
        SELECT c.relname, a.attnum, a.attname,
               pg_catalog.format_type(a.atttypid, a.atttypmod)
        FROM pg_catalog.pg_attribute AS a
        JOIN pg_catalog.pg_class AS c ON c.oid = a.attrelid
        JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
        WHERE n.nspname = {_literal(schema)}
          AND c.relname IN ({_literal_list(tables)})
          AND c.relkind IN ('r', 'p')
          AND a.attnum > 0
          AND NOT a.attisdropped
        ORDER BY c.relname, a.attnum
    """
    grouped: dict[str, list[tuple[int, str, str]]] = {name: [] for name in tables}
    for table_name, position, column_name, data_type in _metadata_rows(sql):
        if table_name not in grouped:
            continue
        grouped[table_name].append((int(position), str(column_name), str(data_type)))

    missing = [name for name in tables if not grouped[name]]
    if missing:
        raise RuntimeError(
            f"tables not found in schema {schema}: {', '.join(missing)}"
        )

    columns: dict[str, list[tuple[str, str]]] = {}
    for name, items in grouped.items():
        items.sort(key=lambda item: item[0])
        columns[name] = [(column_name, data_type) for _, column_name, data_type in items]
    return columns


def _foreign_key_lines(schema: str, tables: list[str]) -> list[str]:
    """Foreign-key lines whose child and parent tables are both requested.

    conkey and confkey list the column positions on each side of the key,
    in the same order. The line is built from those names so the text does
    not depend on search_path.
    """
    sql = f"""
        SELECT src.relname, con.conname, u.ord,
               src_att.attname, tgt.relname, tgt_att.attname
        FROM pg_catalog.pg_constraint AS con
        JOIN pg_catalog.pg_class AS src ON src.oid = con.conrelid
        JOIN pg_catalog.pg_namespace AS src_ns ON src_ns.oid = src.relnamespace
        JOIN pg_catalog.pg_class AS tgt ON tgt.oid = con.confrelid
        JOIN pg_catalog.pg_namespace AS tgt_ns ON tgt_ns.oid = tgt.relnamespace
        JOIN LATERAL unnest(con.conkey, con.confkey)
            WITH ORDINALITY AS u(src_attnum, tgt_attnum, ord) ON true
        JOIN pg_catalog.pg_attribute AS src_att
          ON src_att.attrelid = src.oid AND src_att.attnum = u.src_attnum
        JOIN pg_catalog.pg_attribute AS tgt_att
          ON tgt_att.attrelid = tgt.oid AND tgt_att.attnum = u.tgt_attnum
        WHERE con.contype = 'f'
          AND src_ns.nspname = {_literal(schema)}
          AND tgt_ns.nspname = {_literal(schema)}
          AND src.relname IN ({_literal_list(tables)})
          AND tgt.relname IN ({_literal_list(tables)})
        ORDER BY src.relname, con.conname, u.ord
    """
    # Group columns of one constraint, then sort by the caller's table order.
    grouped: dict[tuple[str, str], list[tuple[int, str, str, str]]] = {}
    for src_table, constraint_name, position, src_column, tgt_table, tgt_column in _metadata_rows(sql):
        if src_table not in tables or tgt_table not in tables:
            continue
        key = (str(src_table), str(constraint_name))
        grouped.setdefault(key, []).append(
            (int(position), str(src_column), str(tgt_table), str(tgt_column))
        )

    order = {name: index for index, name in enumerate(tables)}
    lines: list[str] = []
    for (src_table, _constraint_name), columns in sorted(
        grouped.items(), key=lambda item: (order[item[0][0]], item[0][1])
    ):
        columns.sort(key=lambda column: column[0])
        src_columns = ", ".join(column[1] for column in columns)
        tgt_table = columns[0][2]
        tgt_columns = ", ".join(column[3] for column in columns)
        lines.append(
            f"ALTER TABLE {schema}.{src_table} ADD "
            f"FOREIGN KEY ({src_columns}) REFERENCES {schema}.{tgt_table}({tgt_columns});"
        )
    return lines


def _render(
    schema: str,
    tables: list[str],
    columns: dict[str, list[tuple[str, str]]],
    foreign_keys: list[str],
) -> str:
    """Join the table blocks and foreign-key lines into one stable string."""
    blocks: list[str] = []
    for table in tables:
        column_lines = [
            f"    {column_name} {data_type}"
            for column_name, data_type in columns[table]
        ]
        body = ",\n".join(column_lines)
        blocks.append(f"CREATE TABLE {schema}.{table} (\n{body}\n);")

    parts = ["\n\n".join(blocks)]
    if foreign_keys:
        parts.append("\n".join(foreign_keys))
    return "\n\n".join(parts) + "\n"


def _metadata_rows(sql: str) -> list[tuple]:
    """Run a catalog query. Failure or truncation is an infrastructure error."""
    result = run_sql(sql)
    if not result.ok:
        raise RuntimeError(result.error or "schema metadata query failed")
    if result.truncated:
        raise RuntimeError("schema metadata query was truncated")
    return list(result.rows or [])


def _literal(value: str) -> str:
    """Quote a string for SQL. Catalog names are data, not identifiers."""
    return "'" + value.replace("'", "''") + "'"


def _literal_list(values: list[str]) -> str:
    """A stable IN-list. Sorting here does not change the rendered schema."""
    return ", ".join(_literal(value) for value in sorted(set(values)))
