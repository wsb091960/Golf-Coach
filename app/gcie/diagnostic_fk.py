"""Opt-in SQLite integrity gate; do not activate on existing live databases without audit."""
from sqlalchemy import event

def _enable_fk(connection, record):
    connection.execute("PRAGMA foreign_keys=ON")

def enable_foreign_keys(engine):
    if engine.dialect.name != "sqlite":
        raise ValueError("SQLite integrity gate only")
    if not event.contains(engine,"connect",_enable_fk):
        event.listen(engine,"connect",_enable_fk)
    engine.dispose()

def verify_foreign_keys(engine):
    with engine.connect() as connection:
        if connection.exec_driver_sql("PRAGMA foreign_keys").scalar()!=1:
            raise RuntimeError("Foreign key enforcement disabled")
        if connection.exec_driver_sql("PRAGMA foreign_key_check").first() is not None:
            raise RuntimeError("Existing foreign key violations; migration blocked")
