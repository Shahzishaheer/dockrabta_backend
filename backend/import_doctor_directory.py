from pathlib import Path
import re
from typing import Any

from openpyxl import load_workbook
from sqlalchemy.orm import Session

from backend.app.config import BASE_DIR
from backend.app.database import Base, SessionLocal, engine
from backend.app.models.directory import DoctorContactListing


WORKBOOK_PATH = BASE_DIR / "Doc list (2).xlsx"


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def read_directory_workbook(path: Path = WORKBOOK_PATH) -> list[dict[str, Any]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if "Sheet1" not in workbook.sheetnames:
            raise ValueError("Workbook must contain a 'Sheet1' worksheet.")

        worksheet = workbook["Sheet1"]
        header_row = next(worksheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
        headers = {
            re.sub(r"\s+", " ", _cell_text(value).lower()): index
            for index, value in enumerate(header_row)
            if value is not None
        }

        def find_column(*names: str) -> int:
            for name in names:
                if name in headers:
                    return headers[name]
            raise ValueError(f"Missing required workbook column: {names[0]}")

        index_column = headers.get("index")
        columns = {
            "doctor_name": find_column("doctor name", "docter name"),
            "specialist": find_column("specialist"),
            "address": find_column("address"),
            "phone_number": find_column("phone number"),
        }
        records = []
        for row_number, row in enumerate(worksheet.iter_rows(min_row=2, values_only=True), start=2):
            values = {key: _cell_text(row[index] if index < len(row) else None) for key, index in columns.items()}
            raw_index = _cell_text(row[index_column]) if index_column is not None and index_column < len(row) else str(row_number - 2)
            if not any(values.values()):
                continue
            try:
                source_index = int(raw_index)
            except ValueError as exc:
                raise ValueError(f"Invalid index in workbook row {row_number}.") from exc
            if str(source_index) != raw_index:
                raise ValueError(f"Index must be a whole number in workbook row {row_number}.")

            for field in ("doctor_name", "specialist", "address", "phone_number"):
                if not values[field]:
                    raise ValueError(f"Missing {field} in workbook row {row_number}.")
            records.append({**values, "source_index": source_index})

        source_indices = [record["source_index"] for record in records]
        if len(source_indices) != len(set(source_indices)):
            raise ValueError("Workbook contains duplicate index values.")
        return records
    finally:
        workbook.close()


def upsert_directory_listings(db: Session, records: list[dict[str, Any]]) -> tuple[int, int]:
    inserted = 0
    updated = 0
    for record in records:
        listing = db.query(DoctorContactListing).filter(
            DoctorContactListing.source_index == record["source_index"]
        ).first()
        if listing is None:
            db.add(DoctorContactListing(**record))
            inserted += 1
            continue

        for field in ("doctor_name", "specialist", "address", "phone_number"):
            setattr(listing, field, record[field])
        updated += 1
    return inserted, updated


def main() -> None:
    records = read_directory_workbook()
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        inserted, updated = upsert_directory_listings(db, records)
        db.commit()
        print(f"Imported {len(records)} listings ({inserted} inserted, {updated} updated).")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
