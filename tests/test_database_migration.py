from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.database import Base
from backend.app.database import normalize_database_url
from backend.app.models.directory import DoctorContactListing
from backend.migrate_sqlite_to_supabase import migrate


def test_postgresql_urls_use_installed_psycopg2_driver():
    assert normalize_database_url("postgresql://user:pass@host/db") == (
        "postgresql+psycopg2://user:pass@host/db"
    )
    assert normalize_database_url("postgresql+psycopg://user:pass@host/db") == (
        "postgresql+psycopg2://user:pass@host/db"
    )


def _database_url(path):
    return f"sqlite:///{path.as_posix()}"


def test_migration_adds_missing_rows_and_skips_identical_directory_records(tmp_path):
    source_path = tmp_path / "source.db"
    target_path = tmp_path / "target.db"
    source_engine = create_engine(_database_url(source_path))
    target_engine = create_engine(_database_url(target_path))
    Base.metadata.create_all(source_engine)
    Base.metadata.create_all(target_engine)

    with Session(source_engine) as source:
        source.add_all(
            [
                DoctorContactListing(
                    source_index=0,
                    doctor_name="Dr One",
                    specialist="Cardiology",
                    address="Clinic One",
                    phone_number="03000000001",
                ),
                DoctorContactListing(
                    source_index=1,
                    doctor_name="Dr Two",
                    specialist="Neurology",
                    address="Clinic Two",
                    phone_number="03000000002",
                ),
            ]
        )
        source.commit()

    with Session(target_engine) as target:
        target.add(
            DoctorContactListing(
                id=20,
                source_index=0,
                doctor_name="Dr One",
                specialist="Cardiology",
                address="Clinic One",
                phone_number="03000000001",
            )
        )
        target.commit()

    result = migrate(_database_url(source_path), _database_url(target_path))

    with Session(target_engine) as target:
        listings = target.query(DoctorContactListing).order_by(
            DoctorContactListing.source_index
        ).all()
        assert len(listings) == 2
        assert listings[0].id == 20
        assert result["doctor_contact_listings"] == (1, 1)

    source_engine.dispose()
    target_engine.dispose()


def test_migration_rolls_back_if_existing_record_conflicts(tmp_path):
    source_path = tmp_path / "source.db"
    target_path = tmp_path / "target.db"
    source_engine = create_engine(_database_url(source_path))
    target_engine = create_engine(_database_url(target_path))
    Base.metadata.create_all(source_engine)
    Base.metadata.create_all(target_engine)

    with Session(source_engine) as source:
        source.add_all(
            [
                DoctorContactListing(
                    source_index=0,
                    doctor_name="Dr One",
                    specialist="Cardiology",
                    address="Clinic One",
                    phone_number="03000000001",
                ),
                DoctorContactListing(
                    source_index=1,
                    doctor_name="Dr Two",
                    specialist="Neurology",
                    address="Clinic Two",
                    phone_number="03000000002",
                ),
            ]
        )
        source.commit()

    with Session(target_engine) as target:
        target.add(
            DoctorContactListing(
                source_index=1,
                doctor_name="Different Doctor",
                specialist="Neurology",
                address="Different Clinic",
                phone_number="03000000003",
            )
        )
        target.commit()

    try:
        migrate(_database_url(source_path), _database_url(target_path))
    except RuntimeError as error:
        assert "table 'doctor_contact_listings'" in str(error)
    else:
        raise AssertionError("Expected conflicting records to abort migration.")

    with Session(target_engine) as target:
        assert target.query(DoctorContactListing).count() == 1

    source_engine.dispose()
    target_engine.dispose()
