"""Opening the database: the engine, the tables and sessions.

SQLite ignores foreign keys unless they are switched on for every connection.
"""

from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from config.settings import DB_PATH
from db.models import Base
from db.schema_patch import add_missing_columns

_engines: dict = {}


def get_engine(db_path=DB_PATH):
    key = str(db_path)
    if key not in _engines:
        engine = create_engine(URL.create("sqlite", database=key))

        @event.listens_for(engine, "connect")
        def _foreign_keys_on(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        _engines[key] = engine
        add_missing_columns(engine)   # any command can open an older database, not only the ones that call init_db
    return _engines[key]


def create_tables(engine) -> None:
    with engine.connect() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(jobs)")}
    if cols and "is_duplicate" not in cols:
        raise SystemExit(
            "[DB] This database still has the OLD schema, so it was left alone. Point at the migrated file: "
            '$env:JOBS_DB = "$PWD\\data\\jobs_db_new.sqlite"   (or finish the switch-over).'
        )
    Base.metadata.create_all(engine)
    add_missing_columns(engine)


@contextmanager
def session_scope(db_path=DB_PATH):
    """A session that commits when the block ends and rolls back if it raises."""
    with Session(get_engine(db_path)) as session:
        with session.begin():
            yield session
