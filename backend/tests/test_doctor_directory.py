from pathlib import Path

from openpyxl import Workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.database import Base
from backend.app.models.directory import DoctorContactListing
from backend.import_doctor_directory import read_directory_workbook, upsert_directory_listings


def test_directory_workbook_import_is_repeatable_and_keeps_phone_as_text(tmp_path: Path):
    workbook_path = tmp_path / "doctors.xlsx"
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Sheet1"
    worksheet.append(["Docter Name", "Specialist ", "Address", "Phone Number"])
    worksheet.append(["Dr Example", "Cardiology", "Clinic, Peshawar", "03001234567"])
    workbook.create_sheet("Sheet2")
    workbook.create_sheet("Sheet3")
    workbook.save(workbook_path)

    engine = create_engine("sqlite://")
    Base.metadata.create_all(bind=engine)
    test_session = sessionmaker(bind=engine)()
    try:
        records = read_directory_workbook(workbook_path)
        assert records[0]["phone_number"] == "03001234567"
        assert upsert_directory_listings(test_session, records) == (1, 0)
        test_session.commit()

        records[0]["address"] = "Updated clinic address"
        assert upsert_directory_listings(test_session, records) == (0, 1)
        test_session.commit()

        listing = test_session.query(DoctorContactListing).one()
        assert listing.address == "Updated clinic address"
        assert listing.phone_number == "03001234567"
    finally:
        test_session.close()
        engine.dispose()
