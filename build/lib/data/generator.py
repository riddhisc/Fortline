"""Load the synthetic dataset. Usage: python -m data.generator"""

from app.db.base import Base
from app.db.session import get_engine, get_session_factory
from app.main import init_db
from app.services.seed import SEED_PROFILE, seed_database

__all__ = ["SEED_PROFILE", "seed_database"]


def main() -> None:
    init_db()
    Base.metadata.create_all(get_engine())
    session = get_session_factory()()
    try:
        result = seed_database(session)
        session.commit()
    finally:
        session.close()
    print(result)


if __name__ == "__main__":
    main()
