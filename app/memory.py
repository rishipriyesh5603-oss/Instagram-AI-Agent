import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATABASE_PATH = PROJECT_ROOT / "instagram_memory.db"


def get_connection():
    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=30
    )
    connection.row_factory = sqlite3.Row
    return connection


# =========================================================
# DATABASE INITIALIZATION
# =========================================================

def initialize_database():

    with get_connection() as connection:

        # -------------------------------------------------
        # CONVERSATION HISTORY
        # -------------------------------------------------

        connection.execute("""
            CREATE TABLE IF NOT EXISTS conversation_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_conversation_user_id
            ON conversation_history(user_id, id)
        """)

        # -------------------------------------------------
        # REEL CONTEXT
        # -------------------------------------------------

        table_exists = connection.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            AND name = 'reel_context'
        """).fetchone()

        if not table_exists:

            connection.execute("""
                CREATE TABLE reel_context (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    reel_url TEXT NOT NULL,
                    reel_title TEXT DEFAULT '',
                    video_analysis TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(user_id, reel_url)
                )
            """)

        else:

            columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(reel_context)"
                ).fetchall()
            }

            # Migrate old single-Reel table.
            if "id" not in columns:

                connection.execute("""
                    ALTER TABLE reel_context
                    RENAME TO reel_context_old
                """)

                connection.execute("""
                    CREATE TABLE reel_context (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id TEXT NOT NULL,
                        reel_url TEXT NOT NULL,
                        reel_title TEXT DEFAULT '',
                        video_analysis TEXT NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(user_id, reel_url)
                    )
                """)

                old_columns = {
                    row["name"]
                    for row in connection.execute(
                        "PRAGMA table_info(reel_context_old)"
                    ).fetchall()
                }

                created_expr = (
                    "created_at"
                    if "created_at" in old_columns
                    else "CURRENT_TIMESTAMP"
                )

                updated_expr = (
                    "updated_at"
                    if "updated_at" in old_columns
                    else "CURRENT_TIMESTAMP"
                )

                connection.execute(f"""
                    INSERT INTO reel_context (
                        user_id,
                        reel_url,
                        reel_title,
                        video_analysis,
                        created_at,
                        updated_at
                    )
                    SELECT
                        user_id,
                        reel_url,
                        COALESCE(reel_title, ''),
                        video_analysis,
                        {created_expr},
                        {updated_expr}
                    FROM reel_context_old
                """)

                connection.execute(
                    "DROP TABLE reel_context_old"
                )

            else:

                unique_url_exists = False

                indexes = connection.execute(
                    "PRAGMA index_list(reel_context)"
                ).fetchall()

                for index in indexes:

                    if index["unique"]:

                        index_columns = [
                            row["name"]
                            for row in connection.execute(
                                f"PRAGMA index_info('{index['name']}')"
                            ).fetchall()
                        ]

                        if index_columns == [
                            "user_id",
                            "reel_url"
                        ]:
                            unique_url_exists = True
                            break

                if not unique_url_exists:

                    connection.execute("""
                        CREATE UNIQUE INDEX IF NOT EXISTS
                        idx_reel_user_url_unique
                        ON reel_context(user_id, reel_url)
                    """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_reel_context_user_id
            ON reel_context(user_id, id)
        """)

        # -------------------------------------------------
        # UNIFIED ACTIVE MEDIA CONTEXT
        # -------------------------------------------------

        connection.execute("""
            CREATE TABLE IF NOT EXISTS active_media_context (
                user_id TEXT PRIMARY KEY,
                media_type TEXT NOT NULL,
                media_id TEXT DEFAULT '',
                media_url TEXT DEFAULT '',
                media_title TEXT DEFAULT '',
                analysis TEXT NOT NULL,
                web_research TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

    print("[MEMORY] Database initialized successfully.")


# =========================================================
# CONVERSATION HISTORY
# =========================================================

def get_history(user_id: str):

    with get_connection() as connection:

        rows = connection.execute("""
            SELECT role, content
            FROM (
                SELECT id, role, content
                FROM conversation_history
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT 8
            )
            ORDER BY id ASC
        """, (user_id,)).fetchall()

    return [
        {
            "role": row["role"],
            "content": row["content"]
        }
        for row in rows
    ]


def add_message(
    user_id: str,
    role: str,
    content: str
):

    with get_connection() as connection:

        connection.execute("""
            INSERT INTO conversation_history (
                user_id,
                role,
                content
            )
            VALUES (?, ?, ?)
        """, (
            user_id,
            role,
            content
        ))


# =========================================================
# SAVE REEL CONTEXT
# =========================================================

def save_reel_context(
    user_id: str,
    reel_url: str,
    video_analysis: str,
    reel_title: str = ""
):

    with get_connection() as connection:

        connection.execute("""
            INSERT INTO reel_context (
                user_id,
                reel_url,
                reel_title,
                video_analysis
            )
            VALUES (?, ?, ?, ?)

            ON CONFLICT(user_id, reel_url)
            DO UPDATE SET
                reel_title = excluded.reel_title,
                video_analysis = excluded.video_analysis,
                updated_at = CURRENT_TIMESTAMP

        """, (
            user_id,
            reel_url,
            reel_title,
            video_analysis
        ))


# =========================================================
# GET LATEST REEL
# =========================================================

def get_reel_context(user_id: str):

    with get_connection() as connection:

        row = connection.execute("""
            SELECT
                id,
                reel_url,
                reel_title,
                video_analysis,
                created_at,
                updated_at

            FROM reel_context

            WHERE user_id = ?

            ORDER BY updated_at DESC, id DESC

            LIMIT 1

        """, (user_id,)).fetchone()

    return dict(row) if row else None


# =========================================================
# GET ALL REELS
# =========================================================

def get_all_reel_contexts(user_id: str):

    with get_connection() as connection:

        rows = connection.execute("""
            SELECT
                id,
                reel_url,
                reel_title,
                video_analysis,
                created_at,
                updated_at

            FROM reel_context

            WHERE user_id = ?

            ORDER BY updated_at DESC, id DESC

        """, (user_id,)).fetchall()

    return [
        dict(row)
        for row in rows
    ]


# =========================================================
# GET REEL BY URL
# =========================================================

def get_reel_by_url(
    user_id: str,
    reel_url: str
):

    with get_connection() as connection:

        row = connection.execute("""
            SELECT
                id,
                reel_url,
                reel_title,
                video_analysis,
                created_at,
                updated_at

            FROM reel_context

            WHERE user_id = ?
            AND reel_url = ?

        """, (
            user_id,
            reel_url
        )).fetchone()

    return dict(row) if row else None


# =========================================================
# SAVE ACTIVE MEDIA CONTEXT
# =========================================================

def save_active_media_context(
    user_id: str,
    media_type: str,
    analysis: str,
    media_id: str = "",
    media_url: str = "",
    media_title: str = "",
    web_research: str = "",
):

    """
    Save the latest shared media as the active context.

    Supported media:
        image
        reel

    A new media item replaces the previous active context.
    Historical Reel records remain untouched.
    """

    with get_connection() as connection:

        connection.execute("""
            INSERT INTO active_media_context (
                user_id,
                media_type,
                media_id,
                media_url,
                media_title,
                analysis,
                web_research,
                created_at
            )

            VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)

            ON CONFLICT(user_id)
            DO UPDATE SET

                media_type = excluded.media_type,
                media_id = excluded.media_id,
                media_url = excluded.media_url,
                media_title = excluded.media_title,
                analysis = excluded.analysis,
                web_research = excluded.web_research,
                created_at = CURRENT_TIMESTAMP

        """, (
            user_id,
            media_type,
            media_id or "",
            media_url or "",
            media_title or "",
            analysis or "",
            web_research or ""
        ))

    print(
        f"[MEMORY] Active media saved: {media_type}"
    )


# =========================================================
# GET ACTIVE MEDIA CONTEXT
# =========================================================

def get_active_media_context(user_id: str):

    with get_connection() as connection:

        row = connection.execute("""
            SELECT
                user_id,
                media_type,
                media_id,
                media_url,
                media_title,
                analysis,
                web_research,
                created_at

            FROM active_media_context

            WHERE user_id = ?

        """, (user_id,)).fetchone()

    return dict(row) if row else None


# =========================================================
# CLEAR ACTIVE MEDIA
# =========================================================

def clear_active_media_context(user_id: str):

    with get_connection() as connection:

        connection.execute("""
            DELETE FROM active_media_context
            WHERE user_id = ?
        """, (user_id,))


# =========================================================
# CLEAR CONVERSATION HISTORY
# =========================================================

def clear_history(user_id: str):

    with get_connection() as connection:

        connection.execute("""
            DELETE FROM conversation_history
            WHERE user_id = ?
        """, (user_id,))


# =========================================================
# CLEAR REEL HISTORY
# =========================================================

def clear_reel_context(user_id: str):

    with get_connection() as connection:

        connection.execute("""
            DELETE FROM reel_context
            WHERE user_id = ?
        """, (user_id,))


# =========================================================
# INITIALIZE DATABASE
# =========================================================

initialize_database()