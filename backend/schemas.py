from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RegisterBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["patient", "pharmacy"] = "patient"
    pharmacy_name: str | None = Field(default=None, alias="pharmacyName", max_length=140)
    address: str | None = Field(default=None, max_length=250)
    phone: str | None = Field(default=None, max_length=32)
    license: str | None = Field(default=None, max_length=100)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    hours: str | None = Field(default=None, max_length=120)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        normalized = value.lower()
        if "@" not in normalized or normalized.startswith("@") or normalized.endswith("@"):
            raise ValueError("Enter a valid email address.")
        return normalized


class LoginBody(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class InventoryUpdate(BaseModel):
    medicine_id: str = Field(alias="medicineId", min_length=1)
    quantity: int = Field(ge=0)
    price: float = Field(ge=0)
    expiry_date: str = Field(alias="expiryDate", pattern=r"^\d{4}-\d{2}-\d{2}$")


class InventoryPatch(BaseModel):
    quantity: int | None = Field(default=None, ge=0)
    price: float | None = Field(default=None, ge=0)
    expiry_date: str | None = Field(default=None, alias="expiryDate", pattern=r"^\d{4}-\d{2}-\d{2}$")


class PharmacyProfileUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=140)
    address: str = Field(min_length=5, max_length=250)
    phone: str = Field(min_length=5, max_length=32)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    hours: str = Field(min_length=2, max_length=120)


class MedicineCreate(BaseModel):
    id: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    name: str = Field(min_length=2, max_length=140)
    generic_name: str = Field(alias="genericName", min_length=2, max_length=140)
    strength: str = Field(min_length=1, max_length=40)
    form: str = Field(min_length=2, max_length=80)
    category: str = Field(min_length=2, max_length=100)
    aliases: list[str] = Field(default_factory=list, max_length=20)


class ReservationCreate(BaseModel):
    pharmacy_id: str = Field(alias="pharmacyId", min_length=1)
    medicine_id: str = Field(alias="medicineId", min_length=1)
    quantity: int = Field(ge=1, le=1000)


class AvailabilityRequestCreate(BaseModel):
    pharmacy_id: str = Field(alias="pharmacyId", min_length=1)
    medicine_id: str = Field(alias="medicineId", min_length=1)
    note: str | None = Field(default=None, max_length=500)


class StatusUpdate(BaseModel):
    status: Literal["accepted", "rejected"]


class TransferCreate(BaseModel):
    donor_id: str = Field(alias="donorId", min_length=1)
    medicine_id: str = Field(alias="medicineId", min_length=1)
    quantity: int = Field(ge=1, le=10000)


class PharmacyVerification(BaseModel):
    verified: bool


class PatientStatus(BaseModel):
    active: bool


class IssueCreate(BaseModel):
    subject: str = Field(min_length=4, max_length=140)
    description: str = Field(min_length=10, max_length=4000)
    category: Literal["availability", "reservation", "account", "pharmacy", "other"] = "other"


class IssueStatus(BaseModel):
    status: Literal["open", "in_review", "resolved"]


class FraudVerificationCreate(BaseModel):
    item_type: Literal["url", "phone", "payment_request"]
    value: str = Field(min_length=3, max_length=500)
    description: str | None = Field(default=None, max_length=2000)


class FraudReportStatus(BaseModel):
    status: Literal["pending", "confirmed", "dismissed"]