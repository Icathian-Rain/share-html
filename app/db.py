from contextlib import contextmanager
import sqlite3
from pathlib import Path
from typing import Any, Iterator


@contextmanager
def connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init_db(db_path: Path) -> None:
    with connect(db_path) as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS shares (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT NOT NULL UNIQUE,
                filename TEXT NOT NULL,
                original_filename TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                pickcode TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(shares)").fetchall()
        }
        if "pickcode" not in columns:
            db.execute("ALTER TABLE shares ADD COLUMN pickcode TEXT NOT NULL DEFAULT ''")
        if "description" not in columns:
            db.execute("ALTER TABLE shares ADD COLUMN description TEXT NOT NULL DEFAULT ''")
        db.execute(
            """
            UPDATE shares
            SET pickcode = 'pickcode'
            WHERE pickcode = ''
            """
        )


def list_shares(db_path: Path) -> list[sqlite3.Row]:
    with connect(db_path) as db:
        return db.execute(
            "SELECT * FROM shares ORDER BY created_at DESC, id DESC"
        ).fetchall()


def create_share(
    db_path: Path,
    *,
    slug: str,
    filename: str,
    original_filename: str,
    password_hash: str,
    pickcode: str,
    description: str = "",
) -> int:
    with connect(db_path) as db:
        cursor = db.execute(
            """
            INSERT INTO shares (slug, filename, original_filename, password_hash, pickcode, description)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (slug, filename, original_filename, password_hash, pickcode, description),
        )
        return int(cursor.lastrowid)


def get_share_by_slug(db_path: Path, slug: str) -> sqlite3.Row | None:
    with connect(db_path) as db:
        return db.execute("SELECT * FROM shares WHERE slug = ?", (slug,)).fetchone()


def get_share_by_id(db_path: Path, share_id: int) -> sqlite3.Row | None:
    with connect(db_path) as db:
        return db.execute("SELECT * FROM shares WHERE id = ?", (share_id,)).fetchone()


def update_share_password(db_path: Path, share_id: int, password_hash: str, pickcode: str) -> None:
    with connect(db_path) as db:
        db.execute(
            """
            UPDATE shares
            SET password_hash = ?, pickcode = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (password_hash, pickcode, share_id),
        )


def update_share_description(db_path: Path, share_id: int, description: str) -> None:
    with connect(db_path) as db:
        db.execute(
            """
            UPDATE shares
            SET description = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (description, share_id),
        )


def update_share_file(db_path: Path, share_id: int, original_filename: str) -> None:
    with connect(db_path) as db:
        db.execute(
            """
            UPDATE shares
            SET original_filename = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (original_filename, share_id),
        )


def delete_share(db_path: Path, share_id: int) -> sqlite3.Row | None:
    share = get_share_by_id(db_path, share_id)
    if share is None:
        return None

    with connect(db_path) as db:
        db.execute("DELETE FROM shares WHERE id = ?", (share_id,))
    return share


def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)
