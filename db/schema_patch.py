"""Adds columns that were invented after a table was first created. create_all() never alters an existing table."""

# Columns added after a table was first created. create_all() never alters an existing table, so they are added here.
_NEW_COLUMNS = {
    "jobs": {
        "last_checked": "DATETIME",
        "sign_in": "BOOLEAN DEFAULT 0",
        "by_hand": "BOOLEAN DEFAULT 0",
    },
    "job_scores": {
        "compat_detail_pct": "FLOAT",
        "compat_missing": "TEXT DEFAULT '[]'",
        "compat_capped": "INTEGER DEFAULT 0",
        "search_location": "TEXT",
    },
    "applications": {
        "park_reason": "TEXT",
        "park_detail": "TEXT",
        "park_questions": "TEXT",
        "given_answers": "TEXT",
        "park_tries": "INTEGER DEFAULT 0",
        "parked_at": "DATETIME",
    },
}


def add_missing_columns(engine) -> None:
    with engine.begin() as conn:
        for table, columns in _NEW_COLUMNS.items():
            have = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            if not have:   # the table doesn't exist yet: create_all() makes it with every column
                continue
            for name, ddl in columns.items():
                if name not in have:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
