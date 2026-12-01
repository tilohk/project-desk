"""Alembic environment. Migrations run in-process through ``project_desk.db.session.migrate``,
which passes an open connection. For generating a new migration:

    uv run alembic -c alembic.ini revision --autogenerate -m "describe the change"
"""

from alembic import context
from sqlalchemy import Connection, create_engine

from project_desk.db.models import Base

target_metadata = Base.metadata


def run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,  # SQLite needs batch mode to alter tables
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:
    run(connection)
else:  # command line use with alembic.ini
    url = context.config.get_main_option("sqlalchemy.url")
    assert url, "sqlalchemy.url missing in alembic.ini"  # noqa: S101
    with create_engine(url).connect() as cli_connection:
        run(cli_connection)
        cli_connection.commit()
