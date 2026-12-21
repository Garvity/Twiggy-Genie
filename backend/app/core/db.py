
from psycopg_pool import ConnectionPool

from app.core.config import settings


pool = ConnectionPool(
    conninfo=settings.supabase_database_url,
    min_size=1,
    max_size=10,
    kwargs={
        "sslmode": "require",
    },
    open=False,
)


def connect_db():
    """Open the PostgreSQL connection pool."""
    pool.open()


def close_db():
    """Close all database connections."""
    pool.close()


def get_db_connection():
    """Get a connection from the pool."""
    return pool.connection()


def check_db_connection() -> bool:
    """Check whether PostgreSQL is reachable."""
    try:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                return cur.fetchone()[0] == 1
    except Exception:
        return False
