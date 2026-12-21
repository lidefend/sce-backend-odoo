"""Persistent integer identities for product reports backed by live SQL views."""


def dimension_key(*expressions):
    return "ARRAY[" + ", ".join(f"({expression})::text" for expression in expressions) + "]"


def install_dimension_source(cr, report, table, update_columns, query):
    """Allocate a key when a source gains a dimension, including existing data.

    The source query returns source_id and dimensions. The mapping survives
    source deletion, archival and module updates. Reading a report only joins
    this mapping. Source changes and key allocation commit together.
    """
    cr.execute("""
        CREATE TABLE IF NOT EXISTS sc_product_report_dimension (
            id bigint GENERATED ALWAYS AS IDENTITY (
                START WITH 4294967296 MAXVALUE 9007199254740991
            ) PRIMARY KEY,
            report text NOT NULL,
            dimensions text[] NOT NULL,
            UNIQUE (report, dimensions)
        )
    """)
    # Identifiers and the source SELECT are owned by the installed projection.
    trigger = f"sc_report_id_{report}"
    function = f"{trigger}_{table}"
    columns = ", ".join(update_columns)
    insert = f"""
        INSERT INTO sc_product_report_dimension (report, dimensions)
        SELECT DISTINCT '{report}', source.dimensions
        FROM ({query}) source
        WHERE NOT EXISTS (
            SELECT 1 FROM sc_product_report_dimension identity
            WHERE identity.report = '{report}' AND identity.dimensions = source.dimensions
        )
    """
    cr.execute(f"""
        CREATE OR REPLACE FUNCTION {function}()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            {insert}
                AND source.source_id = NEW.id
            ORDER BY source.dimensions
            ON CONFLICT (report, dimensions) DO NOTHING;
            RETURN NEW;
        END;
        $$
    """)
    cr.execute(f"DROP TRIGGER IF EXISTS {trigger} ON {table}")
    cr.execute(f"""
        CREATE TRIGGER {trigger}
        AFTER INSERT OR UPDATE OF {columns} ON {table}
        FOR EACH ROW EXECUTE FUNCTION {function}()
    """)
    cr.execute(f"{insert} ORDER BY source.dimensions ON CONFLICT (report, dimensions) DO NOTHING")
