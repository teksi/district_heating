from __future__ import annotations

import psycopg
from pum import SqlContent


class TableOwnershipError(Exception):
    """Raised when the current user is not, or cannot be verified as, the owner of a table."""


def check_owner(connection: psycopg.Connection, table_schema: str, table_name: str) -> bool:
    try:
        cursor = SqlContent(
            " SELECT rolname FROM pg_roles WHERE pg_has_role( CURRENT_USER, oid, 'member');"
        ).execute(connection)
        roles = cursor.fetchall()

        cursor = SqlContent(
            f"SELECT tableowner from pg_tables WHERE tablename='{table_name}' and schemaname='{table_schema}';"
        ).execute(connection)
        owner = cursor.fetchone()

    except psycopg.Error as e:
        raise TableOwnershipError(
            f"Could not check owner of {table_schema}.{table_name}: {e}"
        ) from e
    return owner in roles


def create_last_modification_trigger(tbl: str, parent_tbl: str | None = None):
    parent = (
        f"_parent('tdh_od.{parent_tbl}')" if parent_tbl else "()"
    )  # as parent:_tbl is a tuple, we don't need additional brackets
    query = f"""
    CREATE OR REPLACE TRIGGER
    update_last_modified_{tbl}
    BEFORE UPDATE OR INSERT ON
     tdh_od.{tbl}
    FOR EACH ROW EXECUTE PROCEDURE
     tdh_app.modification_last_modified{parent};
     """
    return query


def create_oid_default(tbl: str):
    query = f"""
    ALTER TABLE
     tdh_od.{tbl}
    ALTER COLUMN obj_id
    SET DEFAULT tdh_app.generate_oid('tdh_od','{tbl}');
     """
    return query


def set_defaults_and_triggers(
    connection: psycopg.Connection,
    SingleInheritances: dict | None = None,
):
    """
    Creates the triggers and sets default values for TEKSI District Heating
    :param pg_service: the PostgreSQL service, if not given it will be determined from environment variable in Pirogue
    :param SingleInheritances: dictionary of all SingleInheritances in database
    """

    if SingleInheritances is None:
        SingleInheritances = {}
    cursor = SqlContent(
        "select table_name from information_schema.tables WHERE table_schema = 'tdh_od'"
    ).execute(connection)
    entries = cursor.fetchall()

    for entry in entries:
        cursor = SqlContent(f"""select 1 from information_schema.columns
            WHERE table_schema = 'tdh_od'
            AND table_name = '{entry[0]}'
            and column_name = 'obj_id'""").execute(connection)
        found = cursor.fetchone()
        if found:
            query = create_oid_default(entry[0])
            SqlContent(query).execute(connection)
        if entry[0] in SingleInheritances:  # Find Subclasses
            cursor = SqlContent(f"""select 1 from information_schema.columns
                WHERE table_schema = 'tdh_od'
                AND table_name = '{SingleInheritances[entry[0]]}'
                and column_name = 'last_modification'""").execute(connection)
            found = cursor.fetchone()
            if found:
                if check_owner(connection, "tdh_od", entry[0]):
                    query = create_last_modification_trigger(
                        entry[0], SingleInheritances[entry[0]]
                    )
                    SqlContent(query).execute(connection)
                else:
                    raise TableOwnershipError(
                        f"Must be owner of tdh_od.{entry[0]} to create triggers"
                    )
        else:
            cursor = SqlContent(f"""select 1 from information_schema.columns
                WHERE table_schema = 'tdh_od'
                AND table_name = '{entry[0]}'
                and column_name = 'last_modification'""").execute(connection)
            found = cursor.fetchone()
            if found:
                if check_owner(connection, "tdh_od", entry[0]):
                    query = create_last_modification_trigger(entry[0])
                    SqlContent(query).execute(connection)
                else:
                    raise TableOwnershipError(
                        f"Must be owner of tdh_od.{entry[0]} to create triggers"
                    )
