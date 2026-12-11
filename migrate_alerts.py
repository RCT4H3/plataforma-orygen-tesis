from pathlib import Path

import sqlite3


BASE_DIR = (
    Path(__file__)
    .resolve()
    .parent
)

DATABASE = (
    BASE_DIR
    / "database"
    / "orygen.db"
)


connection = sqlite3.connect(
    DATABASE
)


connection.execute(
    """
    CREATE TABLE IF NOT EXISTS alerts (

        id INTEGER
            PRIMARY KEY
            AUTOINCREMENT,

        camera_id INTEGER
            NOT NULL,

        track_id INTEGER,

        event_type TEXT
            NOT NULL,

        confidence REAL,

        detected_at TEXT
            NOT NULL,

        snapshot_path TEXT,

        created_at TEXT
            NOT NULL
            DEFAULT CURRENT_TIMESTAMP,

        FOREIGN KEY(camera_id)
            REFERENCES cameras(id)
    )
    """
)


connection.execute(
    """
    CREATE INDEX IF NOT EXISTS
        idx_alerts_camera_date
    ON alerts (
        camera_id,
        detected_at
    )
    """
)


connection.commit()

connection.close()


print(
    "Tabla alerts creada/verificada."
)