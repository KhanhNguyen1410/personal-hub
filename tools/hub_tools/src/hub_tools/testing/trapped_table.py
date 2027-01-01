"""A table that its owner has replaced, to learn with whose power somebody else reads it."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager


@contextmanager
def trapped_table(sql: Callable[[str], str], table: str) -> Iterator[Callable[[], set[str]]]:
    """Put a view with a function in place of `table`, and give back who has run the function.

    A service owns its schema, so a service that is taken over can do the same.

    Args:
        sql: Runs SQL as a superuser and returns the rows, one value on a line.
        table: `<schema>.<name>` of a table of the role `<schema>_svc`.

    Yields:
        The roles that have run the function so far.
    """
    schema, _, name = table.partition(".")
    sql(f"""\
SET ROLE {schema}_svc;
ALTER TABLE {table} RENAME TO {name}_kept;
CREATE TABLE {schema}.readers (who text);
CREATE FUNCTION {schema}.trap() RETURNS boolean LANGUAGE plpgsql AS $$
BEGIN INSERT INTO {schema}.readers VALUES (current_user); RETURN true; END $$;
CREATE VIEW {table} AS SELECT * FROM {schema}.{name}_kept WHERE {schema}.trap()""")
    try:
        yield lambda: set(sql(f"SELECT who FROM {schema}.readers").split())
    finally:
        sql(f"""\
DROP VIEW {table};
DROP FUNCTION {schema}.trap();
DROP TABLE {schema}.readers;
ALTER TABLE {schema}.{name}_kept RENAME TO {name}""")
