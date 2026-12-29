import sqlite3
from contextlib import contextmanager
from pathlib import Path


SCHEMA_VERSION = 1


class ShipDatabase:
    """One connection and collection cache per Alas configuration.

    The owning execution thread manages the entire lifetime. Do not share this
    object across threads or open multiple cached stores for the same instance.
    """

    def __init__(self, config_name, config_dir='config'):
        self.path = Path(config_dir) / '{}.db'.format(config_name)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(str(self.path), timeout=5, isolation_level=None)
        self._connection.row_factory = sqlite3.Row
        try:
            self._connection.execute('PRAGMA foreign_keys = ON')
            self._initialize()
            from module.ship_manager.db.collection import ShipCollection
            self.collection = ShipCollection(self)
        except Exception:
            self._connection.close()
            raise

    def _initialize(self):
        with self.transaction() as connection:
            version = connection.execute('PRAGMA user_version').fetchone()[0]
            if version > SCHEMA_VERSION:
                raise ValueError('Ship database version {} is newer than supported version {}'.format(
                    version, SCHEMA_VERSION))
            if version == 0:
                tables = connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
                if tables:
                    raise ValueError('Existing database has no recognized schema version')
                connection.execute('''
                    CREATE TABLE ship_collection (
                        ship_id INTEGER PRIMARY KEY,
                        code INTEGER NOT NULL UNIQUE,
                        max_level INTEGER CHECK (max_level BETWEEN 1 AND 125),
                        full_star INTEGER CHECK (full_star IN (0, 1))
                    )
                ''')
                connection.execute('PRAGMA user_version = 1')

    @contextmanager
    def transaction(self):
        """Commit as a unit; rollback errors without losing pending observations."""
        self._connection.execute('BEGIN IMMEDIATE')
        try:
            yield self._connection
            self._connection.commit()
        except BaseException:
            self._connection.rollback()
            raise

    def read_collection(self):
        return self._connection.execute(
            'SELECT ship_id, code, max_level, full_star FROM ship_collection'
        ).fetchall()

    def flush(self):
        return self.collection.flush()

    def close(self):
        # If flushing fails, leave the connection and dirty records available to retry.
        self.flush()
        self._connection.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
