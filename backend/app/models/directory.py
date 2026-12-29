from sqlalchemy import Column, Integer, String

from backend.app.database import Base


class DoctorContactListing(Base):
    __tablename__ = "doctor_contact_listings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source_index = Column(Integer, unique=True, nullable=False, index=True)
    doctor_name = Column(String(150), nullable=False)
    specialist = Column(String(150), nullable=False)
    address = Column(String(255), nullable=False)
    phone_number = Column(String(50), nullable=False)
