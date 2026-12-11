import os
import sqlite3


BASE_DIR = os.path.abspath(
    os.path.dirname(__file__)
)

DATABASE = os.path.join(
    BASE_DIR,
    "database",
    "orygen.db"
)


connection = sqlite3.connect(DATABASE)

cursor = connection.cursor()


cursor.execute("""
CREATE TABLE IF NOT EXISTS cameras (

    id INTEGER PRIMARY KEY AUTOINCREMENT,

    name TEXT NOT NULL,

    path_name TEXT NOT NULL UNIQUE,

    ip_address TEXT NOT NULL,

    rtsp_port INTEGER NOT NULL DEFAULT 554,

    rtsp_path TEXT NOT NULL,

    username TEXT,

    password TEXT,

    active INTEGER NOT NULL DEFAULT 1

)
""")


connection.commit()
connection.close()


print(
    "Tabla cameras creada correctamente."
)