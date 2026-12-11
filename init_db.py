import sqlite3
from werkzeug.security import generate_password_hash


DATABASE = "database/orygen.db"


connection = sqlite3.connect(DATABASE)

cursor = connection.cursor()


cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
)
""")


#Usuario administrador inicial
username = "admin"
password = "Orygen2026!"
role = "admin"

password_hash = generate_password_hash(password)


cursor.execute("""
INSERT OR IGNORE INTO users (
    username,
    password_hash,
    role,
    active
)
VALUES (?, ?, ?, ?)
""", (
    username,
    password_hash,
    role,
    1
))


connection.commit()
connection.close()


print("Base de datos creada correctamente.")