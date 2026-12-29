from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from backend.app.config import settings


def normalize_database_url(database_url: str) -> str:
    for scheme in ("postgres://", "postgresql://", "postgresql+psycopg://"):
        if database_url.startswith(scheme):
            return "postgresql+psycopg2://" + database_url[len(scheme):]
    return database_url


database_url = normalize_database_url(settings.DATABASE_URL)

# SQLite needs check_same_thread=False
connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    database_url,
    connect_args=connect_args,
    echo=False
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
