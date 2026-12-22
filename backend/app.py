import asyncio
import csv
import io
import logging
import smtplib
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlparse

import jwt
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pymongo import ASCENDING, DESCENDING, AsyncMongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError
from pymongo.server_api import ServerApi

from backend.config import settings
from backend.realtime import manager
from backend.schemas import (
    AvailabilityRequestCreate,
    FraudReportStatus,
    FraudVerificationCreate,
    IssueCreate,
    IssueStatus,
    InventoryPatch,
    InventoryUpdate,
    LoginBody,
    MedicineCreate,
    PatientStatus,
    PharmacyProfileUpdate,
    PharmacyVerification,
    RegisterBody,
    ReservationCreate,
    StatusUpdate,
    TransferCreate,
)
from backend.security import create_access_token, decode_access_token, hash_password, verify_password

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("mediconnect")
COOKIE_NAME = "gm_session"
DEMO_PASSWORDS = {
    "admin@mediconnect.test": "MediConnect!2026",
    "patient@mediconnect.test": "Patient!2026",
}
def today_iso() -> str:
    return date.today().isoformat()

MEDICINE_SEEDS = [
    {"_id": "amoxicillin", "name": "Amoxicillin", "name_normalized": "amoxicillin", "generic_name": "amoxicillin", "generic_name_normalized": "amoxicillin", "strength": "500 mg", "strength_normalized": "500 mg", "form": "Capsules", "category": "Antibiotic", "aliases": ["amoxil"]},
    {"_id": "amoxil", "name": "Amoxil", "name_normalized": "amoxil", "generic_name": "amoxicillin", "generic_name_normalized": "amoxicillin", "strength": "500 mg", "strength_normalized": "500 mg", "form": "Capsules", "category": "Antibiotic", "aliases": ["amoxicillin"]},
    {"_id": "ibuprofen", "name": "Ibuprofen", "name_normalized": "ibuprofen", "generic_name": "ibuprofen", "generic_name_normalized": "ibuprofen", "strength": "200 mg", "strength_normalized": "200 mg", "form": "Tablets", "category": "Pain relief", "aliases": ["advil"]},
    {"_id": "advil", "name": "Advil", "name_normalized": "advil", "generic_name": "ibuprofen", "generic_name_normalized": "ibuprofen", "strength": "200 mg", "strength_normalized": "200 mg", "form": "Tablets", "category": "Pain relief", "aliases": ["ibuprofen"]},
    {"_id": "atorvastatin", "name": "Atorvastatin", "name_normalized": "atorvastatin", "generic_name": "atorvastatin", "generic_name_normalized": "atorvastatin", "strength": "20 mg", "strength_normalized": "20 mg", "form": "Tablets", "category": "Cholesterol", "aliases": []},
    {"_id": "cetirizine", "name": "Cetirizine", "name_normalized": "cetirizine", "generic_name": "cetirizine", "generic_name_normalized": "cetirizine", "strength": "10 mg", "strength_normalized": "10 mg", "form": "Tablets", "category": "Allergy relief", "aliases": []},
]

PHARMACY_SEEDS = [
    {"_id": "citycare", "name": "CityCare Pharmacy", "email": "citycare@mediconnect.test", "address": "MG Road, Benz Circle, Vijayawada, Andhra Pradesh 520010", "phone": "+91 866 248 5141", "lat": 16.5062, "lng": 80.6480, "hours": "Open until 9:00 PM", "license": "AP-TG-DEMO-1028"},
    {"_id": "green-cross", "name": "Green Cross Pharmacy", "email": "greencross@mediconnect.test", "address": "Governorpet, Vijayawada, Andhra Pradesh 520002", "phone": "+91 866 247 5182", "lat": 16.5193, "lng": 80.6305, "hours": "Open until 8:00 PM", "license": "AP-TG-DEMO-2028"},
    {"_id": "orchard", "name": "Orchard Street Pharmacy", "email": "orchard@mediconnect.test", "address": "Kothapeta, Guntur, Andhra Pradesh 522001", "phone": "+91 863 222 5133", "lat": 16.3142, "lng": 80.4357, "hours": "Open until 7:30 PM", "license": "AP-TG-DEMO-3028"},
    {"_id": "union-square", "name": "Union Square Medicals", "email": "union@mediconnect.test", "address": "Ponnur Road, Tenali, Andhra Pradesh 522201", "phone": "+91 8644 225164", "lat": 16.2424, "lng": 80.6450, "hours": "Open 24 hours", "license": "AP-TG-DEMO-4028"},
]

STOCK_SEEDS = {
    "citycare": [24, 4, 48, 0, 12, 32],
    "green-cross": [8, 0, 26, 9, 7, 0],
    "orchard": [16, 3, 65, 18, 0, 18],
    "union-square": [5, 0, 0, 14, 22, 42],
}
PRICE_SEEDS = {
    "citycare": [120, 125, 50, 25, 250, 80],
    "green-cross": [95, 105, 45, 30, 210, 65],
    "orchard": [130, 135, 48, 28, 245, 75],
    "union-square": [115, 120, 42, 32, 220, 60],
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_search_value(value: str) -> str:
    return " ".join(value.lower().split())


def normalize_fraud_value(item_type: str, value: str) -> str:
    if item_type == "url":
        parsed = urlparse(value if "://" in value else f"https://{value}")
        return (parsed.hostname or value.strip()).lower()
    if item_type == "phone":
        digits = "".join(character for character in value if character.isdigit())
        return digits[-10:] if len(digits) >= 10 else digits
    return " ".join(value.lower().split())


def fraud_risk_assessment(item_type: str, value: str) -> dict[str, Any]:
    if item_type == "url":
        parsed = urlparse(value if "://" in value else f"https://{value}")
        host = (parsed.hostname or "").lower()
        risk = 10
        reasons = []
        if parsed.scheme != "https":
            risk += 35
            reasons.append("The link does not use HTTPS.")
        if any(marker in host for marker in ("login-", "-login", "verify-", "secure-", "reward")):
            risk += 25
            reasons.append("The domain contains suspicious account or reward keywords.")
        if len(host.split(".")) > 4:
            risk += 15
            reasons.append("The domain has an unusually deep subdomain structure.")
        if " " in value:
            risk += 20
            reasons.append("The link contains unexpected whitespace.")
        return {"score": min(risk, 100), "level": "high" if risk >= 60 else "medium" if risk >= 35 else "low", "reasons": reasons or ["No obvious URL-format warning was detected."]}
    if item_type == "phone":
        digits = "".join(character for character in value if character.isdigit())
        risk = 0 if len(digits) == 10 and digits.startswith(("6", "7", "8", "9")) else 45
        reasons = [] if risk == 0 else ["The phone number is not in a recognizable Indian 10-digit mobile format."]
        return {"score": risk, "level": "low" if risk < 35 else "medium", "reasons": reasons or ["No basic phone-format warning was detected."]}
    risk = 25
    return {"score": risk, "level": "medium", "reasons": ["Payment requests should be checked against the recipient's official UPI ID or verified account."]}


def prefix_range(value: str) -> dict[str, str]:
    return {"$gte": value, "$lt": f"{value}\uffff"}


def public_user(user: dict[str, Any], pharmacy: dict[str, Any] | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "id": user["_id"],
        "name": user["name"],
        "email": user["email"],
        "role": user["role"],
        "created_at": user["created_at"],
        "active": bool(user.get("active", True)),
    }
    if user["role"] == "pharmacy":
        result["pharmacy_id"] = pharmacy["_id"] if pharmacy else None
        result["verified"] = bool(pharmacy and pharmacy.get("verified"))
    return result


def distance_miles(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    from math import atan2, cos, radians, sin, sqrt

    lat_delta = radians(lat2 - lat1)
    lng_delta = radians(lng2 - lng1)
    value = sin(lat_delta / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(lng_delta / 2) ** 2
    return 3958.8 * 2 * atan2(sqrt(value), sqrt(1 - value))


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    return distance_miles(lat1, lng1, lat2, lng2) * 1.609344


async def ensure_indexes(db: Any) -> None:
    await db.medicines.update_many(
        {"$or": [{"name_normalized": {"$exists": False}}, {"generic_name_normalized": {"$exists": False}}, {"strength_normalized": {"$exists": False}}]},
        [{"$set": {
            "name_normalized": {"$toLower": {"$trim": {"input": "$name"}}},
            "generic_name_normalized": {"$toLower": {"$trim": {"input": "$generic_name"}}},
            "strength_normalized": {"$toLower": {"$trim": {"input": "$strength"}}},
        }}],
    )
    await db.pharmacies.update_many(
        {"location": {"$exists": False}, "lat": {"$type": "number"}, "lng": {"$type": "number"}},
        [{"$set": {"location": {"type": "Point", "coordinates": ["$lng", "$lat"]}}}],
    )
    await db.users.create_index([("email", ASCENDING)], unique=True)
    await db.medicines.create_index([("name_normalized", ASCENDING)], name="medicine_name_normalized")
    await db.medicines.create_index([("generic_name_normalized", ASCENDING)], name="medicine_generic_normalized")
    await db.medicines.create_index([("strength_normalized", ASCENDING)], name="medicine_strength_normalized")
    await db.pharmacies.create_index([("owner_id", ASCENDING)], unique=True)
    await db.pharmacies.create_index([("location", "2dsphere")], name="pharmacy_location_2dsphere")
    await db.inventory.create_index([("pharmacy_id", ASCENDING), ("medicine_id", ASCENDING)], unique=True)
    await db.inventory.create_index([("medicine_id", ASCENDING), ("quantity", ASCENDING)])
    await db.reservations.create_index([("patient_id", ASCENDING), ("created_at", DESCENDING)])
    await db.reservations.create_index([("pharmacy_id", ASCENDING), ("status", ASCENDING)])
    await db.availability_requests.create_index([("pharmacy_id", ASCENDING), ("status", ASCENDING)])
    await db.availability_requests.create_index([("patient_id", ASCENDING), ("created_at", DESCENDING)])
    await db.fraud_reports.create_index([("normalized_value", ASCENDING), ("status", ASCENDING)])
    await db.fraud_reports.create_index([("reporter_id", ASCENDING), ("created_at", DESCENDING)])
    await db.notifications.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])
    await db.activity.create_index([("created_at", DESCENDING)])
    await db.issues.create_index([("status", ASCENDING), ("created_at", DESCENDING)])


async def seed_demo_data(db: Any) -> None:
    if await db.medicines.count_documents({}) == 0:
        await db.medicines.insert_many(MEDICINE_SEEDS)
    if await db.users.count_documents({"email": "admin@mediconnect.test"}) == 0:
        await db.users.insert_one({
            "_id": str(uuid.uuid4()), "name": "MediConnect Admin", "email": "admin@mediconnect.test",
            "password_hash": hash_password("MediConnect!2026"), "role": "admin", "active": True,
            "created_at": now_iso(),
        })
    patient = await db.users.find_one({"email": "patient@mediconnect.test"})
    if not patient:
        patient = {
            "_id": str(uuid.uuid4()), "name": "Jamie Davis", "email": "patient@mediconnect.test",
            "password_hash": hash_password("Patient!2026"), "role": "patient", "active": True,
            "created_at": now_iso(),
        }
        await db.users.insert_one(patient)

    for pharmacy_index, pharmacy_seed in enumerate(PHARMACY_SEEDS):
        pharmacy = await db.pharmacies.find_one({"_id": pharmacy_seed["_id"]})
        if not pharmacy:
            owner_id = str(uuid.uuid4())
            owner_email = pharmacy_seed["email"]
            await db.users.insert_one({
                "_id": owner_id, "name": f"{pharmacy_seed['name']} Manager", "email": owner_email,
                "password_hash": hash_password("Pharmacy!2026"), "role": "pharmacy", "active": True,
                "created_at": now_iso(),
            })
            pharmacy = {
                **pharmacy_seed,
                "owner_id": owner_id,
                "verified": True,
                "location": {"type": "Point", "coordinates": [pharmacy_seed["lng"], pharmacy_seed["lat"]]},
                "updated_at": now_iso(),
            }
            await db.pharmacies.insert_one(pharmacy)
        else:
            await db.pharmacies.update_one(
                {"_id": pharmacy_seed["_id"]},
                {"$set": {
                    "name": pharmacy_seed["name"],
                    "address": pharmacy_seed["address"],
                    "phone": pharmacy_seed["phone"],
                    "lat": pharmacy_seed["lat"],
                    "lng": pharmacy_seed["lng"],
                    "hours": pharmacy_seed["hours"],
                    "license": pharmacy_seed["license"],
                    "location": {"type": "Point", "coordinates": [pharmacy_seed["lng"], pharmacy_seed["lat"]]},
                    "updated_at": now_iso(),
                }},
            )
        for medicine_index, medicine in enumerate(MEDICINE_SEEDS):
            key = {"pharmacy_id": pharmacy_seed["_id"], "medicine_id": medicine["_id"]}
            existing_stock = await db.inventory.find_one(key)
            if not existing_stock:
                await db.inventory.insert_one({
                    "_id": f"{pharmacy_seed['_id']}:{medicine['_id']}",
                    **key,
                    "quantity": STOCK_SEEDS[pharmacy_seed["_id"]][medicine_index],
                    "reserved": 0,
                    "price": PRICE_SEEDS[pharmacy_seed["_id"]][medicine_index],
                    "expiry_date": "2027-01-15" if medicine_index == 0 and pharmacy_index == 0 else "2027-11-30",
                    "updated_at": now_iso(),
                })
            else:
                await db.inventory.update_one(
                    key,
                    {"$set": {
                        "price": PRICE_SEEDS[pharmacy_seed["_id"]][medicine_index],
                        "updated_at": now_iso(),
                    }},
                )


@asynccontextmanager
async def lifespan(application: FastAPI):
    settings.validate_deployment_settings()
    client = AsyncMongoClient(
        settings.mongo_uri,
        server_api=ServerApi("1"),
        serverSelectionTimeoutMS=5000,
    )
    application.state.mongo_client = client
    application.state.db = client[settings.mongo_database]
    try:
        await client.admin.command("ping")
        await ensure_indexes(application.state.db)
        if settings.seed_demo_data:
            await seed_demo_data(application.state.db)
        logger.info("Connected to MongoDB database %s", settings.mongo_database)
        yield
    finally:
        await client.close()


app = FastAPI(
    title="MediConnect API",
    description="Secure medicine availability and pharmacy coordination service.",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)


def get_db(request: Request) -> Any:
    return request.app.state.db


async def get_optional_user(request: Request, db: Any = Depends(get_db)) -> dict[str, Any] | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    payload = decode_access_token(token)
    if not payload:
        return None
    user = await db.users.find_one({"_id": payload.get("sub"), "active": {"$ne": False}})
    if not user:
        return None
    pharmacy = await db.pharmacies.find_one({"owner_id": user["_id"]}) if user["role"] == "pharmacy" else None
    return public_user(user, pharmacy)


async def require_user(user: dict[str, Any] | None = Depends(get_optional_user)) -> dict[str, Any]:
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in to continue.")
    return user


def allow_roles(*roles: str):
    async def dependency(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        if user["role"] not in roles:
            raise HTTPException(status_code=403, detail="You do not have permission to do that.")
        return user

    return dependency


async def verified_pharmacy(user: dict[str, Any] = Depends(allow_roles("pharmacy"))) -> dict[str, Any]:
    if not user.get("verified"):
        raise HTTPException(status_code=403, detail="Your pharmacy account is awaiting admin verification.")
    return user


async def notify(
    db: Any,
    user_id: str,
    notification_type: str,
    title: str,
    message: str,
) -> None:
    created_at = now_iso()
    await db.notifications.insert_one({
        "_id": str(uuid.uuid4()), "user_id": user_id, "type": notification_type,
        "title": title, "message": message, "read": False, "created_at": created_at,
    })
    await manager.broadcast({"type": "data_changed", "event": notification_type}, user_id=user_id)
    if settings.smtp_host:
        account = await db.users.find_one({"_id": user_id}, {"email": 1})
        if account:
            try:
                await asyncio.to_thread(send_email, account["email"], title, message)
            except Exception:
                logger.exception("Email notification could not be sent")


def send_email(recipient: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.starttls()
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)


async def notify_admins(db: Any, title: str, message: str, notification_type: str = "admin") -> None:
    async for administrator in db.users.find({"role": "admin", "active": {"$ne": False}}, {"_id": 1}):
        await notify(db, administrator["_id"], notification_type, title, message)


async def inventory_for(db: Any, pharmacy_id: str) -> list[dict[str, Any]]:
    rows = await db.inventory.find({"pharmacy_id": pharmacy_id}).to_list(length=500)
    medicine_ids = [row["medicine_id"] for row in rows]
    medicines = await db.medicines.find({"_id": {"$in": medicine_ids}}).to_list(length=500)
    medicine_by_id = {medicine["_id"]: medicine for medicine in medicines}
    result: list[dict[str, Any]] = []
    today = today_iso()
    for row in rows:
        medicine = medicine_by_id.get(row["medicine_id"], {})
        expired = row.get("expiry_date", "") < today
        available = max(0, row.get("quantity", 0) - row.get("reserved", 0))
        result.append({
            **row,
            "medicine_name": medicine.get("name", row["medicine_id"]),
            "generic_name": medicine.get("generic_name", row["medicine_id"]),
            "strength": medicine.get("strength", ""),
            "form": medicine.get("form", ""),
            "available": 0 if expired else available,
            "expired": expired,
        })
    result.sort(key=lambda item: item["medicine_name"].lower())
    return result


async def pharmacy_list(db: Any, user: dict[str, Any] | None, lat: float, lng: float) -> list[dict[str, Any]]:
    query: dict[str, Any] = {"verified": True}
    if user and user["role"] == "admin":
        query = {}
    elif user and user["role"] == "pharmacy":
        query = {"$or": [{"verified": True}, {"_id": user.get("pharmacy_id")}]}
    rows = await db.pharmacies.find(query).to_list(length=1000)
    result = []
    for pharmacy in rows:
        is_owner = user and user["role"] == "pharmacy" and user.get("pharmacy_id") == pharmacy["_id"]
        entry = {
            "id": pharmacy["_id"],
            "name": pharmacy["name"],
            "address": pharmacy["address"],
            "phone": pharmacy["phone"],
            "lat": pharmacy["lat"],
            "lng": pharmacy["lng"],
            "hours": pharmacy.get("hours", "Hours not provided"),
            "updated_at": pharmacy.get("updated_at"),
            "verified": bool(pharmacy.get("verified")),
            "distance": distance_km(lat, lng, pharmacy["lat"], pharmacy["lng"]),
            "inventory": await inventory_for(db, pharmacy["_id"]),
        }
        if is_owner:
            entry["license"] = pharmacy.get("license", "")
        result.append(entry)
    result.sort(key=lambda item: (not item["verified"], item["distance"]))
    return result


def public_medicine(medicine: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": medicine["_id"],
        "name": medicine["name"],
        "generic_name": medicine["generic_name"],
        "strength": medicine["strength"],
        "form": medicine["form"],
        "category": medicine.get("category", "Other"),
        "aliases": medicine.get("aliases", []),
    }


async def medicine_availability_results(
    db: Any,
    medicines: list[dict[str, Any]],
    lat: float,
    lng: float,
    include_unavailable: bool,
) -> list[dict[str, Any]]:
    if not medicines:
        return []
    medicine_ids = [medicine["_id"] for medicine in medicines]
    pharmacy_rows = await db.pharmacies.find({"verified": True}).to_list(length=2000)
    pharmacy_by_id = {pharmacy["_id"]: pharmacy for pharmacy in pharmacy_rows}
    if not pharmacy_by_id:
        return []
    inventory_rows = await db.inventory.find({
        "medicine_id": {"$in": medicine_ids},
        "pharmacy_id": {"$in": list(pharmacy_by_id)},
    }).to_list(length=10000)
    medicine_by_id = {medicine["_id"]: medicine for medicine in medicines}
    today = today_iso()
    results = []
    for stock in inventory_rows:
        pharmacy = pharmacy_by_id[stock["pharmacy_id"]]
        medicine = medicine_by_id[stock["medicine_id"]]
        expired = stock.get("expiry_date", "") < today
        available = 0 if expired else max(0, stock.get("quantity", 0) - stock.get("reserved", 0))
        if not include_unavailable and available == 0:
            continue
        results.append({
            "id": stock["_id"],
            "medicine_id": medicine["_id"],
            "medicine_name": medicine["name"],
            "generic_name": medicine["generic_name"],
            "strength": medicine["strength"],
            "pharmacy_id": pharmacy["_id"],
            "pharmacy_name": pharmacy["name"],
            "address": pharmacy["address"],
            "phone": pharmacy["phone"],
            "quantity": available,
            "price": stock["price"],
            "availability": "available" if available else "unavailable",
            "last_updated": stock["updated_at"],
            "distance": distance_km(lat, lng, pharmacy["lat"], pharmacy["lng"]),
        })
    results.sort(key=lambda item: (item["distance"], item["price"]))
    return results


async def inventory_results(db: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pharmacy_ids = list({row["pharmacy_id"] for row in rows})
    medicine_ids = list({row["medicine_id"] for row in rows})
    pharmacies = await db.pharmacies.find({"_id": {"$in": pharmacy_ids}}).to_list(length=2000) if pharmacy_ids else []
    medicines = await db.medicines.find({"_id": {"$in": medicine_ids}}).to_list(length=2000) if medicine_ids else []
    pharmacy_by_id = {row["_id"]: row for row in pharmacies}
    medicine_by_id = {row["_id"]: row for row in medicines}
    today = today_iso()
    output = []
    for row in rows:
        pharmacy = pharmacy_by_id.get(row["pharmacy_id"])
        medicine = medicine_by_id.get(row["medicine_id"])
        if not pharmacy or not pharmacy.get("verified") or not medicine:
            continue
        expired = row.get("expiry_date", "") < today
        available = 0 if expired else max(0, row.get("quantity", 0) - row.get("reserved", 0))
        output.append({
            "id": row["_id"],
            "pharmacy_id": pharmacy["_id"],
            "pharmacy_name": pharmacy["name"],
            "medicine_id": medicine["_id"],
            "medicine_name": medicine["name"],
            "generic_name": medicine["generic_name"],
            "strength": medicine["strength"],
            "form": medicine["form"],
            "quantity": row.get("quantity", 0),
            "available": available,
            "price": row["price"],
            "expiry_date": row.get("expiry_date"),
            "availability": "available" if available else "unavailable",
            "last_updated": row.get("updated_at"),
        })
    return output


async def availability_request_list(db: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pharmacy_ids = list({row["pharmacy_id"] for row in rows})
    medicine_ids = list({row["medicine_id"] for row in rows})
    patient_ids = list({row["patient_id"] for row in rows})
    pharmacies = await db.pharmacies.find({"_id": {"$in": pharmacy_ids}}).to_list(length=1000) if pharmacy_ids else []
    medicines = await db.medicines.find({"_id": {"$in": medicine_ids}}).to_list(length=1000) if medicine_ids else []
    patients = await db.users.find({"_id": {"$in": patient_ids}}).to_list(length=1000) if patient_ids else []
    pharmacy_by_id = {item["_id"]: item for item in pharmacies}
    medicine_by_id = {item["_id"]: item for item in medicines}
    patient_by_id = {item["_id"]: item for item in patients}
    return [{
        **row,
        "id": row["_id"],
        "medicine_name": medicine_by_id.get(row["medicine_id"], {}).get("name", "Medicine"),
        "strength": medicine_by_id.get(row["medicine_id"], {}).get("strength", ""),
        "pharmacy_name": pharmacy_by_id.get(row["pharmacy_id"], {}).get("name", "Pharmacy"),
        "patient_name": patient_by_id.get(row["patient_id"], {}).get("name", "Patient"),
        "patient_email": patient_by_id.get(row["patient_id"], {}).get("email", ""),
    } for row in rows]


async def reservation_list(db: Any, user: dict[str, Any]) -> list[dict[str, Any]]:
    if user["role"] == "admin":
        cursor = db.reservations.find({}).sort("created_at", DESCENDING)
    elif user["role"] == "pharmacy":
        cursor = db.reservations.find({"pharmacy_id": user.get("pharmacy_id")}).sort("created_at", DESCENDING)
    else:
        cursor = db.reservations.find({"patient_id": user["id"]}).sort("created_at", DESCENDING)
    rows = await cursor.to_list(length=1000)
    pharmacy_ids = list({row["pharmacy_id"] for row in rows})
    medicine_ids = list({row["medicine_id"] for row in rows})
    patient_ids = list({row["patient_id"] for row in rows})
    pharmacies = await db.pharmacies.find({"_id": {"$in": pharmacy_ids}}).to_list(length=1000) if pharmacy_ids else []
    medicines = await db.medicines.find({"_id": {"$in": medicine_ids}}).to_list(length=1000) if medicine_ids else []
    patients = await db.users.find({"_id": {"$in": patient_ids}}).to_list(length=1000) if patient_ids else []
    pharmacy_by_id = {item["_id"]: item for item in pharmacies}
    medicine_by_id = {item["_id"]: item for item in medicines}
    patient_by_id = {item["_id"]: item for item in patients}
    return [
        {
            **row,
            "id": row["_id"],
            "medicine_name": medicine_by_id.get(row["medicine_id"], {}).get("name", "Medicine"),
            "generic_name": medicine_by_id.get(row["medicine_id"], {}).get("generic_name", ""),
            "strength": medicine_by_id.get(row["medicine_id"], {}).get("strength", ""),
            "pharmacy_name": pharmacy_by_id.get(row["pharmacy_id"], {}).get("name", "Pharmacy"),
            "pharmacy_address": pharmacy_by_id.get(row["pharmacy_id"], {}).get("address", ""),
            "patient_name": patient_by_id.get(row["patient_id"], {}).get("name", "Patient"),
            "patient_email": patient_by_id.get(row["patient_id"], {}).get("email", ""),
        }
        for row in rows
    ]


async def transfer_list(db: Any, pharmacy_id: str) -> list[dict[str, Any]]:
    rows = await db.transfers.find({"$or": [{"from_pharmacy_id": pharmacy_id}, {"to_pharmacy_id": pharmacy_id}]}).sort("created_at", DESCENDING).to_list(length=1000)
    pharmacy_ids = list({value for row in rows for value in (row["from_pharmacy_id"], row["to_pharmacy_id"])})
    medicine_ids = list({row["medicine_id"] for row in rows})
    pharmacies = await db.pharmacies.find({"_id": {"$in": pharmacy_ids}}).to_list(length=1000) if pharmacy_ids else []
    medicines = await db.medicines.find({"_id": {"$in": medicine_ids}}).to_list(length=1000) if medicine_ids else []
    pharmacy_by_id = {row["_id"]: row for row in pharmacies}
    medicine_by_id = {row["_id"]: row for row in medicines}
    return [{
        **row,
        "id": row["_id"],
        "medicine_name": medicine_by_id.get(row["medicine_id"], {}).get("name", "Medicine"),
        "generic_name": medicine_by_id.get(row["medicine_id"], {}).get("generic_name", ""),
        "from_name": pharmacy_by_id.get(row["from_pharmacy_id"], {}).get("name", "Pharmacy"),
        "to_name": pharmacy_by_id.get(row["to_pharmacy_id"], {}).get("name", "Pharmacy"),
    } for row in rows]


def set_session_cookie(response: Response, user_id: str, role: str) -> None:
    token = create_access_token(user_id, role)
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.jwt_expiry_minutes * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


@app.get("/api/health")
async def health(db: Any = Depends(get_db)) -> dict[str, Any]:
    await db.command("ping")
    return {"ok": True, "database": "mongodb"}


@app.post("/api/auth/register", status_code=201)
async def register(body: RegisterBody, response: Response, db: Any = Depends(get_db)) -> dict[str, Any]:
    if body.role == "pharmacy" and not all((body.pharmacy_name, body.address, body.phone, body.license)):
        raise HTTPException(status_code=400, detail="Pharmacy name, address, contact number, and registration/license number are required.")
    user_id = str(uuid.uuid4())
    user = {
        "_id": user_id,
        "name": body.name,
        "email": body.email,
        "password_hash": hash_password(body.password),
        "role": body.role,
        "active": True,
        "created_at": now_iso(),
    }
    try:
        await db.users.insert_one(user)
    except DuplicateKeyError as error:
        raise HTTPException(status_code=409, detail="An account already uses that email.") from error
    pharmacy = None
    if body.role == "pharmacy":
        latitude = body.lat if body.lat is not None else 16.5062
        longitude = body.lng if body.lng is not None else 80.6480
        pharmacy = {
            "_id": str(uuid.uuid4()),
            "owner_id": user_id,
            "name": body.pharmacy_name,
            "address": body.address,
            "phone": body.phone,
            "lat": latitude,
            "lng": longitude,
            "location": {"type": "Point", "coordinates": [longitude, latitude]},
            "hours": body.hours or "Hours not provided",
            "license": body.license,
            "verified": False,
            "updated_at": now_iso(),
        }
        await db.pharmacies.insert_one(pharmacy)
        await notify_admins(db, "Pharmacy verification needed", f"{pharmacy['name']} submitted a registration for review.", "verification")
    set_session_cookie(response, user_id, body.role)
    await manager.broadcast({"type": "data_changed", "event": "registration"})
    return {"user": public_user(user, pharmacy)}


@app.post("/api/auth/login")
async def login(body: LoginBody, response: Response, db: Any = Depends(get_db)) -> dict[str, Any]:
    user = await db.users.find_one({"email": body.email})
    if not user or not user.get("active", True) or not verify_password(body.password, user.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    pharmacy = await db.pharmacies.find_one({"owner_id": user["_id"]}) if user["role"] == "pharmacy" else None
    set_session_cookie(response, user["_id"], user["role"])
    return {"user": public_user(user, pharmacy)}


@app.post("/api/auth/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, secure=settings.cookie_secure, samesite="lax")
    return {"ok": True}


@app.get("/api/auth/me")
async def auth_me(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
    return {"user": user}


@app.get("/api/medicines")
async def list_medicines(
    search: str | None = Query(default=None, max_length=140),
    lat: float = 16.5062,
    lng: float = 80.6480,
    include_unavailable: bool = False,
    sort_by: str = Query(default="distance", pattern="^(distance|price)$"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    medicine_query: dict[str, Any] = {}
    normalized_query = normalize_search_value(search) if search else ""
    if normalized_query:
        first_token = normalized_query.split(" ", 1)[0]
        medicine_query = {"$or": [
            {"name_normalized": prefix_range(first_token)},
            {"generic_name_normalized": prefix_range(first_token)},
            {"strength_normalized": prefix_range(first_token)},
        ]}
    medicine_rows = await db.medicines.find(medicine_query).sort([("generic_name_normalized", ASCENDING), ("name_normalized", ASCENDING)]).limit(limit).to_list(length=limit)
    if normalized_query:
        medicine_rows = [
            medicine for medicine in medicine_rows
            if normalized_query in normalize_search_value(" ".join([
                medicine.get("name", ""), medicine.get("generic_name", ""), medicine.get("strength", ""),
                medicine.get("form", ""), " ".join(medicine.get("aliases", [])),
            ]))
        ]
    results = await medicine_availability_results(db, medicine_rows, lat, lng, include_unavailable)
    if sort_by == "price":
        results.sort(key=lambda item: (item["price"], item["distance"]))
    return {"results": results, "medicines": [public_medicine(medicine) for medicine in medicine_rows]}


@app.get("/api/medicines/{medicine_id}")
async def get_medicine(
    medicine_id: str,
    lat: float = 16.5062,
    lng: float = 80.6480,
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    medicine = await db.medicines.find_one({"_id": medicine_id})
    if not medicine:
        raise HTTPException(status_code=404, detail="Medicine not found.")
    results = await medicine_availability_results(db, [medicine], lat, lng, include_unavailable=True)
    return {"medicine": public_medicine(medicine), "results": results}


@app.get("/api/pharmacies")
async def list_pharmacies(
    lat: float = 16.5062,
    lng: float = 80.6480,
    search: str | None = Query(default=None, max_length=140),
    user: dict[str, Any] | None = Depends(get_optional_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    pharmacies = await pharmacy_list(db, user, lat, lng)
    if search:
        normalized_query = normalize_search_value(search)
        pharmacies = [item for item in pharmacies if normalized_query in normalize_search_value(item["name"])]
    return {"results": pharmacies}


@app.get("/api/pharmacies/nearby")
async def nearby_pharmacies(
    lat: float = Query(ge=-90, le=90),
    lng: float = Query(ge=-180, le=180),
    max_distance_km: float = Query(default=25, gt=0, le=250),
    user: dict[str, Any] | None = Depends(get_optional_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    access_filter: dict[str, Any] = {"verified": True}
    if user and user["role"] == "admin":
        access_filter = {}
    elif user and user["role"] == "pharmacy":
        access_filter = {"$or": [{"verified": True}, {"_id": user.get("pharmacy_id")}]}
    geo_filter = {"location": {"$near": {
        "$geometry": {"type": "Point", "coordinates": [lng, lat]},
        "$maxDistance": max_distance_km * 1000,
    }}}
    query = {"$and": [access_filter, geo_filter]} if access_filter else geo_filter
    nearby_rows = await db.pharmacies.find(query).limit(500).to_list(length=500)
    nearby_ids = {row["_id"] for row in nearby_rows}
    pharmacies = await pharmacy_list(db, user, lat, lng)
    return {"results": [item for item in pharmacies if item["id"] in nearby_ids]}


@app.get("/api/pharmacies/{pharmacy_id}")
async def get_pharmacy(
    pharmacy_id: str,
    user: dict[str, Any] | None = Depends(get_optional_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    pharmacy = await db.pharmacies.find_one({"_id": pharmacy_id})
    owns_profile = user and user["role"] == "pharmacy" and user.get("pharmacy_id") == pharmacy_id
    is_admin = user and user["role"] == "admin"
    if not pharmacy or (not pharmacy.get("verified") and not owns_profile and not is_admin):
        raise HTTPException(status_code=404, detail="Pharmacy not found.")
    inventory = await inventory_for(db, pharmacy_id)
    details = {
        "id": pharmacy["_id"],
        "name": pharmacy["name"],
        "address": pharmacy["address"],
        "phone": pharmacy["phone"],
        "lat": pharmacy["lat"],
        "lng": pharmacy["lng"],
        "hours": pharmacy.get("hours", "Hours not provided"),
        "verified": bool(pharmacy.get("verified")),
        "updated_at": pharmacy.get("updated_at"),
        "inventory": inventory,
    }
    if owns_profile or is_admin:
        details["license"] = pharmacy.get("license", "")
    return {"pharmacy": details}


@app.get("/api/inventory")
async def list_inventory(
    medicine_id: str | None = Query(default=None, alias="medicineId"),
    pharmacy_id: str | None = Query(default=None, alias="pharmacyId"),
    limit: int = Query(default=500, ge=1, le=5000),
    user: dict[str, Any] | None = Depends(get_optional_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    query: dict[str, Any] = {}
    if medicine_id:
        query["medicine_id"] = medicine_id
    if user and user["role"] == "pharmacy":
        if not user.get("verified"):
            raise HTTPException(status_code=403, detail="Your pharmacy account is awaiting admin verification.")
        if pharmacy_id and pharmacy_id != user["pharmacy_id"]:
            raise HTTPException(status_code=403, detail="Pharmacies may only view their own inventory.")
        query["pharmacy_id"] = user["pharmacy_id"]
    elif pharmacy_id:
        query["pharmacy_id"] = pharmacy_id
    rows = await db.inventory.find(query).sort("updated_at", DESCENDING).limit(limit).to_list(length=limit)
    return {"results": await inventory_results(db, rows)}


@app.get("/api/data")
async def get_platform_data(
    lat: float = 16.5062,
    lng: float = 80.6480,
    user: dict[str, Any] | None = Depends(get_optional_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    medicines = await db.medicines.find({}).sort([("generic_name", ASCENDING), ("name", ASCENDING)]).to_list(length=1000)
    medicines = [{**medicine, "id": medicine["_id"]} for medicine in medicines]
    pharmacies = await pharmacy_list(db, user, lat, lng)
    reservations = await reservation_list(db, user) if user else []
    notifications = []
    inventory = []
    transfers = []
    issues = []
    availability_requests = []
    if user:
        notifications = await db.notifications.find({"user_id": user["id"]}).sort("created_at", DESCENDING).limit(100).to_list(length=100)
        notifications = [{**item, "id": item["_id"]} for item in notifications]
        issues = await db.issues.find({"reporter_id": user["id"]}).sort("created_at", DESCENDING).limit(100).to_list(length=100)
        if user["role"] == "pharmacy":
            inventory = await inventory_for(db, user["pharmacy_id"])
            transfers = await transfer_list(db, user["pharmacy_id"])
            availability_rows = await db.availability_requests.find({"pharmacy_id": user["pharmacy_id"]}).sort("created_at", DESCENDING).limit(100).to_list(length=100)
            availability_requests = await availability_request_list(db, availability_rows)
        elif user["role"] == "patient":
            availability_rows = await db.availability_requests.find({"patient_id": user["id"]}).sort("created_at", DESCENDING).limit(100).to_list(length=100)
            availability_requests = await availability_request_list(db, availability_rows)
    return {
        "user": user,
        "medicines": medicines,
        "pharmacies": pharmacies,
        "reservations": reservations,
        "notifications": notifications,
        "transfers": transfers,
        "inventory": inventory,
        "issues": issues,
        "availability_requests": availability_requests,
    }


@app.get("/api/notifications")
async def get_notifications(user: dict[str, Any] = Depends(require_user), db: Any = Depends(get_db)) -> dict[str, Any]:
    rows = await db.notifications.find({"user_id": user["id"]}).sort("created_at", DESCENDING).limit(100).to_list(length=100)
    return {"notifications": [{**row, "id": row["_id"]} for row in rows]}


@app.patch("/api/notifications/read")
async def mark_notifications_read(user: dict[str, Any] = Depends(require_user), db: Any = Depends(get_db)) -> dict[str, bool]:
    await db.notifications.update_many({"user_id": user["id"], "read": False}, {"$set": {"read": True}})
    return {"ok": True}


@app.post("/api/fraud/verify")
async def verify_fraud_item(
    body: FraudVerificationCreate,
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    normalized = normalize_fraud_value(body.item_type, body.value)
    assessment = fraud_risk_assessment(body.item_type, body.value)
    reports = await db.fraud_reports.find({"normalized_value": normalized}).sort("created_at", DESCENDING).limit(100).to_list(length=100)
    confirmed = sum(1 for report in reports if report.get("status") == "confirmed")
    pending = sum(1 for report in reports if report.get("status") == "pending")
    community_score = min(100, (confirmed * 25) + (pending * 8))
    score = min(100, assessment["score"] + community_score)
    level = "high" if score >= 60 or confirmed >= 2 else "medium" if score >= 35 or confirmed == 1 else "low"
    return {
        "itemType": body.item_type,
        "value": body.value.strip(),
        "riskScore": score,
        "riskLevel": level,
        "confirmedReports": confirmed,
        "pendingReports": pending,
        "reasons": assessment["reasons"] + ([f"{confirmed} moderator-confirmed community report(s) found."] if confirmed else []),
        "recommendation": "Do not proceed. Verify through an official app or trusted source." if level == "high" else "Proceed cautiously and verify the recipient or destination." if level == "medium" else "No strong warning was found, but remain cautious.",
    }


@app.post("/api/fraud/reports", status_code=201)
async def create_fraud_report(
    body: FraudVerificationCreate,
    user: dict[str, Any] = Depends(require_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    normalized = normalize_fraud_value(body.item_type, body.value)
    report_id = str(uuid.uuid4())
    now = now_iso()
    await db.fraud_reports.insert_one({
        "_id": report_id,
        "item_type": body.item_type,
        "value": body.value.strip(),
        "normalized_value": normalized,
        "description": body.description,
        "reporter_id": user["id"],
        "status": "pending",
        "created_at": now,
        "updated_at": now,
    })
    await notify(db, user["id"], "fraud_report", "Fraud report submitted", "Your report is pending moderator verification.")
    return {"report": {"id": report_id, "status": "pending", "createdAt": now}}


@app.get("/api/admin/fraud-reports")
async def list_fraud_reports(
    user: dict[str, Any] = Depends(allow_roles("admin")),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    rows = await db.fraud_reports.find({}).sort("created_at", DESCENDING).limit(500).to_list(length=500)
    reporter_ids = list({row["reporter_id"] for row in rows})
    reporters = await db.users.find({"_id": {"$in": reporter_ids}}).to_list(length=1000) if reporter_ids else []
    reporter_by_id = {reporter["_id"]: reporter for reporter in reporters}
    return {"reports": [{
        **row,
        "id": row["_id"],
        "reporter_name": reporter_by_id.get(row["reporter_id"], {}).get("name", "User"),
        "reporter_email": reporter_by_id.get(row["reporter_id"], {}).get("email", ""),
    } for row in rows]}


@app.patch("/api/admin/fraud-reports/{report_id}/status")
async def update_fraud_report_status(
    report_id: str,
    body: FraudReportStatus,
    user: dict[str, Any] = Depends(allow_roles("admin")),
    db: Any = Depends(get_db),
) -> dict[str, bool]:
    report = await db.fraud_reports.find_one_and_update(
        {"_id": report_id},
        {"$set": {"status": body.status, "moderator_id": user["id"], "updated_at": now_iso()}},
        return_document=ReturnDocument.AFTER,
    )
    if not report:
        raise HTTPException(status_code=404, detail="Fraud report not found.")
    await notify(db, report["reporter_id"], "fraud_report_status", "Fraud report reviewed", f"Your report was marked {body.status}.")
    return {"ok": True}


@app.post("/api/chatbot")
async def fraud_chatbot(
    body: dict[str, str],
) -> dict[str, Any]:
    message = (body.get("message") or "").strip().lower()
    language = (body.get("language") or "en").lower()
    responses = {
        "en": {
            "link": "For a suspicious link, do not open or forward it. Verify the domain through the official website or app.",
            "phone": "For a suspicious phone number, block unknown callers and verify the number through an official customer-care channel.",
            "payment": "Before paying, verify the UPI ID, beneficiary name and reason through a trusted contact or official institution.",
        },
        "hi": {
            "link": "संदिग्ध लिंक को खोलें या फॉरवर्ड न करें। आधिकारिक वेबसाइट या ऐप से डोमेन की पुष्टि करें।",
            "phone": "संदिग्ध फोन नंबर को आधिकारिक ग्राहक सेवा चैनल से सत्यापित करें और अज्ञात कॉल रोकें।",
            "payment": "भुगतान से पहले UPI ID, लाभार्थी का नाम और कारण को आधिकारिक स्रोत से सत्यापित करें।",
        },
        "te": {
            "link": "అనుమానాస్పద లింక్‌ను తెరవవద్దు లేదా ఫార్వర్డ్ చేయవద్దు. అధికారిక వెబ్‌సైట్ లేదా యాప్ ద్వారా డొమైన్‌ను నిర్ధారించండి.",
            "phone": "అనుమానాస్పద ఫోన్ నంబర్‌ను అధికారిక కస్టమర్ సేవ ద్వారా నిర్ధారించండి.",
            "payment": "చెల్లించడానికి ముందు UPI ID, ప్రయోజనదారు పేరు మరియు కారణాన్ని అధికారిక వనరు ద్వారా నిర్ధారించండి.",
        },
    }
    selected = responses.get(language, responses["en"])
    if "upi" in message or "payment" in message or "pay" in message:
        answer = selected["payment"]
    elif "phone" in message or "call" in message or "number" in message or "ఫోన్" in message or "फ़ोन" in message:
        answer = selected["phone"]
    else:
        answer = selected["link"]
    return {"reply": answer, "language": language if language in responses else "en"}


@app.post("/api/requests", status_code=201)
@app.post("/api/reservations", status_code=201)
async def create_reservation(
    body: ReservationCreate,
    user: dict[str, Any] = Depends(allow_roles("patient")),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    pharmacy = await db.pharmacies.find_one({"_id": body.pharmacy_id, "verified": True})
    medicine = await db.medicines.find_one({"_id": body.medicine_id})
    if not pharmacy or not medicine:
        raise HTTPException(status_code=400, detail="Choose a valid verified pharmacy and medicine.")
    today = today_iso()
    stock = await db.inventory.find_one_and_update(
        {
            "pharmacy_id": pharmacy["_id"],
            "medicine_id": medicine["_id"],
            "expiry_date": {"$gte": today},
            "$expr": {"$gte": [{"$subtract": ["$quantity", {"$ifNull": ["$reserved", 0]}]}, body.quantity]},
        },
        {"$inc": {"reserved": body.quantity}},
        return_document=ReturnDocument.AFTER,
    )
    if not stock:
        raise HTTPException(status_code=409, detail="There is not enough unexpired stock available for that quantity.")
    reservation_id = str(uuid.uuid4())
    now = now_iso()
    try:
        await db.reservations.insert_one({
            "_id": reservation_id, "patient_id": user["id"], "pharmacy_id": pharmacy["_id"],
            "medicine_id": medicine["_id"], "quantity": body.quantity, "status": "pending",
            "created_at": now, "updated_at": now,
        })
    except Exception:
        await db.inventory.update_one({"_id": stock["_id"]}, {"$inc": {"reserved": -body.quantity}})
        raise
    await notify(db, pharmacy["owner_id"], "reservation", "New reservation request", f"{user['name']} requested {body.quantity} × {medicine['name']} {medicine['strength']}.")
    await notify(db, user["id"], "reservation", "Request sent to pharmacy", f"{pharmacy['name']} will confirm your {medicine['name']} request.")
    await manager.broadcast(
        {"type": "data_changed", "event": "reservation", "medicineId": medicine["_id"], "pharmacyId": pharmacy["_id"], "updatedAt": now},
        medicine_id=medicine["_id"], pharmacy_id=pharmacy["_id"],
    )
    item = next((row for row in await reservation_list(db, user) if row["_id"] == reservation_id), None)
    return {"reservation": {**(item or {}), "id": reservation_id}}


@app.patch("/api/reservations/{reservation_id}/status")
async def update_reservation_status(
    reservation_id: str,
    body: StatusUpdate,
    user: dict[str, Any] = Depends(verified_pharmacy),
    db: Any = Depends(get_db),
) -> dict[str, bool]:
    query = {"_id": reservation_id, "pharmacy_id": user["pharmacy_id"], "status": "pending"}
    reservation = await db.reservations.find_one(query)
    if not reservation:
        exists = await db.reservations.find_one({"_id": reservation_id, "pharmacy_id": user["pharmacy_id"]})
        if not exists:
            raise HTTPException(status_code=404, detail="Reservation not found for this pharmacy.")
        raise HTTPException(status_code=409, detail="This request has already been handled.")
    claimed = await db.reservations.update_one(query, {"$set": {"status": body.status, "updated_at": now_iso()}})
    if claimed.modified_count != 1:
        raise HTTPException(status_code=409, detail="This request has already been handled.")
    stock_query = {"pharmacy_id": reservation["pharmacy_id"], "medicine_id": reservation["medicine_id"]}
    if body.status == "accepted":
        changed = await db.inventory.update_one(
            {**stock_query, "quantity": {"$gte": reservation["quantity"]}, "reserved": {"$gte": reservation["quantity"]}, "expiry_date": {"$gte": today_iso()}},
            {"$inc": {"quantity": -reservation["quantity"], "reserved": -reservation["quantity"]}, "$set": {"updated_at": now_iso()}},
        )
        if changed.modified_count != 1:
            await db.reservations.update_one({"_id": reservation_id, "status": body.status}, {"$set": {"status": "pending", "updated_at": now_iso()}})
            raise HTTPException(status_code=409, detail="Stock changed before this request could be accepted.")
        await db.activity.insert_one({
            "_id": str(uuid.uuid4()), "pharmacy_id": reservation["pharmacy_id"],
            "medicine_id": reservation["medicine_id"], "action": "reservation_fulfilled",
            "quantity": -reservation["quantity"], "created_at": now_iso(),
        })
    else:
        await db.inventory.update_one(stock_query, {"$inc": {"reserved": -reservation["quantity"]}, "$set": {"updated_at": now_iso()}})
    medicine = await db.medicines.find_one({"_id": reservation["medicine_id"]})
    pharmacy = await db.pharmacies.find_one({"_id": reservation["pharmacy_id"]})
    await notify(db, reservation["patient_id"], f"reservation_{body.status}", f"Reservation {body.status}", f"{medicine['name']} {medicine['strength']} at {pharmacy['name']} was {body.status}.")
    await manager.broadcast(
        {"type": "data_changed", "event": "reservation-status", "medicineId": reservation["medicine_id"], "pharmacyId": reservation["pharmacy_id"], "updatedAt": now_iso()},
        medicine_id=reservation["medicine_id"], pharmacy_id=reservation["pharmacy_id"],
    )
    return {"ok": True}


@app.post("/api/availability-requests", status_code=201)
async def create_availability_request(
    body: AvailabilityRequestCreate,
    user: dict[str, Any] = Depends(allow_roles("patient")),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    pharmacy = await db.pharmacies.find_one({"_id": body.pharmacy_id, "verified": True})
    medicine = await db.medicines.find_one({"_id": body.medicine_id})
    if not pharmacy or not medicine:
        raise HTTPException(status_code=400, detail="Choose a valid verified pharmacy and medicine.")
    existing = await db.availability_requests.find_one({
        "patient_id": user["id"],
        "pharmacy_id": pharmacy["_id"],
        "medicine_id": medicine["_id"],
        "status": "open",
    })
    if existing:
        raise HTTPException(status_code=409, detail="You already submitted an availability request for this medicine.")
    request_id = str(uuid.uuid4())
    now = now_iso()
    await db.availability_requests.insert_one({
        "_id": request_id,
        "patient_id": user["id"],
        "pharmacy_id": pharmacy["_id"],
        "medicine_id": medicine["_id"],
        "note": body.note,
        "status": "open",
        "created_at": now,
        "updated_at": now,
    })
    await notify(
        db,
        pharmacy["owner_id"],
        "availability_request",
        "New availability request",
        f"{user['name']} requested availability for {medicine['name']} {medicine['strength']}.",
    )
    await manager.broadcast(
        {"type": "data_changed", "event": "availability-request", "medicineId": medicine["_id"], "pharmacyId": pharmacy["_id"], "updatedAt": now},
        medicine_id=medicine["_id"], pharmacy_id=pharmacy["_id"],
    )
    return {
        "request": {
            "id": request_id,
            "medicine_name": medicine["name"],
            "strength": medicine["strength"],
            "pharmacy_name": pharmacy["name"],
            "status": "open",
            "created_at": now,
        }
    }


@app.patch("/api/availability-requests/{request_id}/status")
async def update_availability_request_status(
    request_id: str,
    status: str,
    user: dict[str, Any] = Depends(verified_pharmacy),
    db: Any = Depends(get_db),
) -> dict[str, bool]:
    if status not in {"fulfilled", "dismissed"}:
        raise HTTPException(status_code=422, detail="Status must be fulfilled or dismissed.")
    row = await db.availability_requests.find_one({
        "_id": request_id,
        "pharmacy_id": user["pharmacy_id"],
        "status": "open",
    })
    if not row:
        raise HTTPException(status_code=404, detail="Availability request not found.")
    now = now_iso()
    await db.availability_requests.update_one(
        {"_id": request_id},
        {"$set": {"status": status, "updated_at": now}},
    )
    medicine = await db.medicines.find_one({"_id": row["medicine_id"]})
    await notify(
        db,
        row["patient_id"],
        "availability_request_status",
        "Availability request updated",
        f"Your request for {medicine['name']} {medicine['strength']} was marked {status}.",
    )
    await manager.broadcast(
        {"type": "data_changed", "event": "availability-request-status", "medicineId": row["medicine_id"], "pharmacyId": user["pharmacy_id"], "updatedAt": now},
        medicine_id=row["medicine_id"], pharmacy_id=user["pharmacy_id"],
    )
    return {"ok": True}


@app.post("/api/inventory", status_code=201)
@app.put("/api/inventory")
async def update_inventory(
    body: InventoryUpdate,
    user: dict[str, Any] = Depends(verified_pharmacy),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    medicine = await db.medicines.find_one({"_id": body.medicine_id})
    if not medicine:
        raise HTTPException(status_code=400, detail="Choose a medicine in the platform catalog.")
    try:
        expiry = date.fromisoformat(body.expiry_date)
    except ValueError as error:
        raise HTTPException(status_code=400, detail="Enter a valid expiry date.") from error
    key = {"pharmacy_id": user["pharmacy_id"], "medicine_id": body.medicine_id}
    existing = await db.inventory.find_one(key)
    if existing and body.quantity < existing.get("reserved", 0):
        raise HTTPException(status_code=409, detail="Quantity cannot be lower than stock already reserved for patients.")
    now = now_iso()
    await db.inventory.update_one(
        key,
        {
            "$set": {"quantity": body.quantity, "price": body.price, "expiry_date": expiry.isoformat(), "updated_at": now},
            "$setOnInsert": {"_id": f"{user['pharmacy_id']}:{body.medicine_id}", "reserved": 0},
        },
        upsert=True,
    )
    await db.activity.insert_one({
        "_id": str(uuid.uuid4()), "pharmacy_id": user["pharmacy_id"], "medicine_id": body.medicine_id,
        "action": "stock_updated", "quantity": body.quantity, "created_at": now,
    })
    if body.quantity <= 5:
        kind = "out_of_stock" if body.quantity == 0 else "low_stock"
        title = "Medicine out of stock" if body.quantity == 0 else "Low stock alert"
        await notify(db, user["id"], kind, title, f"{medicine['name']} {medicine['strength']}: {body.quantity} remaining.")
    patient_ids = await db.reservations.distinct("patient_id", {"medicine_id": body.medicine_id})
    for patient_id in patient_ids:
        if body.quantity == 0:
            await notify(db, patient_id, "out_of_stock", "Medicine is out of stock", f"{medicine['name']} is currently unavailable at {user['name']}.")
        elif body.quantity > 0:
            await notify(db, patient_id, "availability", "Stock availability updated", f"{medicine['name']} now has {body.quantity} in stock at {user['name']}.")
    await manager.broadcast(
        {"type": "data_changed", "event": "inventory", "medicineId": body.medicine_id, "pharmacyId": user["pharmacy_id"], "updatedAt": now},
        medicine_id=body.medicine_id, pharmacy_id=user["pharmacy_id"],
    )
    return {"inventory": await inventory_for(db, user["pharmacy_id"])}


@app.patch("/api/inventory/{inventory_id}")
async def patch_inventory(
    inventory_id: str,
    body: InventoryPatch,
    user: dict[str, Any] = Depends(verified_pharmacy),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    existing = await db.inventory.find_one({"_id": inventory_id, "pharmacy_id": user["pharmacy_id"]})
    if not existing:
        raise HTTPException(status_code=404, detail="Inventory listing not found for this pharmacy.")
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="Provide at least one stock, price, or expiry field to update.")
    values = {
        "medicineId": existing["medicine_id"],
        "quantity": changes.get("quantity", existing["quantity"]),
        "price": changes.get("price", existing["price"]),
        "expiryDate": changes.get("expiry_date", existing["expiry_date"]),
    }
    return await update_inventory(InventoryUpdate.model_validate(values), user, db)


@app.delete("/api/inventory/{inventory_id}", status_code=204)
async def delete_inventory(
    inventory_id: str,
    user: dict[str, Any] = Depends(verified_pharmacy),
    db: Any = Depends(get_db),
) -> Response:
    listing = await db.inventory.find_one({"_id": inventory_id, "pharmacy_id": user["pharmacy_id"]})
    if not listing:
        raise HTTPException(status_code=404, detail="Inventory listing not found for this pharmacy.")
    if listing.get("reserved", 0) > 0:
        raise HTTPException(status_code=409, detail="Resolve pending patient requests before removing this listing.")
    removed = await db.inventory.delete_one({
        "_id": inventory_id, "pharmacy_id": user["pharmacy_id"], "reserved": 0,
    })
    if removed.deleted_count != 1:
        raise HTTPException(status_code=409, detail="Inventory changed while removing this listing. Refresh and retry.")
    await db.activity.insert_one({
        "_id": str(uuid.uuid4()), "pharmacy_id": user["pharmacy_id"],
        "medicine_id": listing["medicine_id"], "action": "inventory_removed",
        "quantity": -listing.get("quantity", 0), "created_at": now_iso(),
    })
    removed_at = now_iso()
    await manager.broadcast(
        {"type": "data_changed", "event": "inventory-removed", "medicineId": listing["medicine_id"], "pharmacyId": user["pharmacy_id"], "updatedAt": removed_at},
        medicine_id=listing["medicine_id"], pharmacy_id=user["pharmacy_id"],
    )
    return Response(status_code=204)


@app.put("/api/pharmacy/profile")
async def update_pharmacy_profile(
    body: PharmacyProfileUpdate,
    user: dict[str, Any] = Depends(allow_roles("pharmacy")),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = body.model_dump()
    profile["location"] = {"type": "Point", "coordinates": [body.lng, body.lat]}
    pharmacy = await db.pharmacies.find_one_and_update(
        {"_id": user.get("pharmacy_id"), "owner_id": user["id"]},
        {"$set": {**profile, "updated_at": now_iso()}},
        return_document=ReturnDocument.AFTER,
    )
    if not pharmacy:
        raise HTTPException(status_code=404, detail="Pharmacy profile not found.")
    await manager.broadcast({"type": "data_changed", "event": "pharmacy-profile"})
    return {"ok": True}


@app.post("/api/transfers", status_code=201)
async def create_transfer(
    body: TransferCreate,
    user: dict[str, Any] = Depends(verified_pharmacy),
    db: Any = Depends(get_db),
) -> dict[str, str]:
    donor = await db.pharmacies.find_one({"_id": body.donor_id, "verified": True})
    medicine = await db.medicines.find_one({"_id": body.medicine_id})
    if not donor or donor["_id"] == user["pharmacy_id"] or not medicine:
        raise HTTPException(status_code=400, detail="Choose another verified pharmacy and a valid medicine.")
    stock = await db.inventory.find_one_and_update(
        {
            "pharmacy_id": donor["_id"], "medicine_id": medicine["_id"], "expiry_date": {"$gte": today_iso()},
            "$expr": {"$gte": [{"$subtract": ["$quantity", {"$ifNull": ["$reserved", 0]}]}, body.quantity]},
        },
        {"$inc": {"reserved": body.quantity}},
        return_document=ReturnDocument.AFTER,
    )
    if not stock:
        raise HTTPException(status_code=409, detail="That pharmacy does not have enough unexpired stock available.")
    transfer_id = str(uuid.uuid4())
    now = now_iso()
    await db.transfers.insert_one({
        "_id": transfer_id, "from_pharmacy_id": user["pharmacy_id"], "to_pharmacy_id": donor["_id"],
        "medicine_id": medicine["_id"], "quantity": body.quantity, "status": "pending",
        "expiry_date": stock["expiry_date"], "created_at": now, "updated_at": now,
    })
    await notify(db, donor["owner_id"], "transfer", "Stock transfer request", f"{user['name']} requested {body.quantity} × {medicine['name']}.")
    message = {"type": "data_changed", "event": "transfer", "medicineId": medicine["_id"], "updatedAt": now}
    await manager.broadcast(message, medicine_id=medicine["_id"], pharmacy_id=donor["_id"])
    await manager.broadcast(message, pharmacy_id=user["pharmacy_id"])
    return {"id": transfer_id}


@app.patch("/api/transfers/{transfer_id}/status")
async def update_transfer_status(
    transfer_id: str,
    body: StatusUpdate,
    user: dict[str, Any] = Depends(verified_pharmacy),
    db: Any = Depends(get_db),
) -> dict[str, bool]:
    query = {"_id": transfer_id, "to_pharmacy_id": user["pharmacy_id"], "status": "pending"}
    transfer = await db.transfers.find_one(query)
    if not transfer:
        exists = await db.transfers.find_one({"_id": transfer_id, "to_pharmacy_id": user["pharmacy_id"]})
        if not exists:
            raise HTTPException(status_code=404, detail="Transfer request not found for this pharmacy.")
        raise HTTPException(status_code=409, detail="This transfer has already been handled.")
    claimed = await db.transfers.update_one(query, {"$set": {"status": body.status, "updated_at": now_iso()}})
    if claimed.modified_count != 1:
        raise HTTPException(status_code=409, detail="This transfer has already been handled.")
    donor_key = {"pharmacy_id": transfer["to_pharmacy_id"], "medicine_id": transfer["medicine_id"]}
    if body.status == "accepted":
        donor_stock = await db.inventory.find_one_and_update(
            {**donor_key, "quantity": {"$gte": transfer["quantity"]}, "reserved": {"$gte": transfer["quantity"]}, "expiry_date": {"$gte": today_iso()}},
            {"$inc": {"quantity": -transfer["quantity"], "reserved": -transfer["quantity"]}, "$set": {"updated_at": now_iso()}},
            return_document=ReturnDocument.AFTER,
        )
        if not donor_stock:
            await db.transfers.update_one({"_id": transfer_id, "status": body.status}, {"$set": {"status": "pending", "updated_at": now_iso()}})
            raise HTTPException(status_code=409, detail="Stock changed before this transfer could be accepted.")
        recipient_key = {"pharmacy_id": transfer["from_pharmacy_id"], "medicine_id": transfer["medicine_id"]}
        recipient_stock = await db.inventory.find_one(recipient_key)
        expiry_date = min(recipient_stock["expiry_date"], donor_stock["expiry_date"]) if recipient_stock else donor_stock["expiry_date"]
        await db.inventory.update_one(
            recipient_key,
            {
                "$inc": {"quantity": transfer["quantity"]},
                "$set": {"price": donor_stock["price"], "expiry_date": expiry_date, "updated_at": now_iso()},
                "$setOnInsert": {"_id": f"{transfer['from_pharmacy_id']}:{transfer['medicine_id']}", "reserved": 0},
            },
            upsert=True,
        )
        await db.activity.insert_many([
            {"_id": str(uuid.uuid4()), "pharmacy_id": transfer["to_pharmacy_id"], "medicine_id": transfer["medicine_id"], "action": "transfer_sent", "quantity": -transfer["quantity"], "created_at": now_iso()},
            {"_id": str(uuid.uuid4()), "pharmacy_id": transfer["from_pharmacy_id"], "medicine_id": transfer["medicine_id"], "action": "transfer_received", "quantity": transfer["quantity"], "created_at": now_iso()},
        ])
    else:
        await db.inventory.update_one(donor_key, {"$inc": {"reserved": -transfer["quantity"]}, "$set": {"updated_at": now_iso()}})
    medicine = await db.medicines.find_one({"_id": transfer["medicine_id"]})
    requester = await db.pharmacies.find_one({"_id": transfer["from_pharmacy_id"]})
    await notify(db, requester["owner_id"], f"transfer_{body.status}", f"Transfer {body.status}", f"{medicine['name']}: your transfer request was {body.status}.")
    message = {"type": "data_changed", "event": "transfer", "medicineId": transfer["medicine_id"], "updatedAt": now_iso()}
    await manager.broadcast(message, medicine_id=transfer["medicine_id"], pharmacy_id=transfer["from_pharmacy_id"])
    await manager.broadcast(message, pharmacy_id=transfer["to_pharmacy_id"])
    return {"ok": True}


@app.post("/api/issues", status_code=201)
async def create_issue(
    body: IssueCreate,
    user: dict[str, Any] = Depends(require_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    issue = {
        "_id": str(uuid.uuid4()), "reporter_id": user["id"], "reporter_name": user["name"],
        "reporter_email": user["email"], "category": body.category, "subject": body.subject,
        "description": body.description, "status": "open", "created_at": now_iso(), "updated_at": now_iso(),
    }
    await db.issues.insert_one(issue)
    await notify_admins(db, "New platform issue", f"{user['name']}: {body.subject}", "issue")
    return {"issue": {**issue, "id": issue["_id"]}}


@app.get("/api/admin/issues")
async def get_issues(user: dict[str, Any] = Depends(allow_roles("admin")), db: Any = Depends(get_db)) -> dict[str, Any]:
    issues = await db.issues.find({}).sort("created_at", DESCENDING).limit(500).to_list(length=500)
    return {"issues": issues}


@app.post("/api/medicines", status_code=201)
@app.post("/api/admin/medicines", status_code=201)
async def create_medicine(
    body: MedicineCreate,
    user: dict[str, Any] = Depends(allow_roles("admin")),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    medicine = body.model_dump(by_alias=False)
    medicine["_id"] = medicine.pop("id")
    medicine["generic_name"] = medicine["generic_name"].strip().lower()
    medicine["name"] = medicine["name"].strip()
    medicine["name_normalized"] = normalize_search_value(medicine["name"])
    medicine["generic_name_normalized"] = normalize_search_value(medicine["generic_name"])
    medicine["strength_normalized"] = normalize_search_value(medicine["strength"])
    medicine["aliases"] = [alias.strip().lower() for alias in medicine["aliases"] if alias.strip()]
    try:
        await db.medicines.insert_one(medicine)
    except DuplicateKeyError as error:
        raise HTTPException(status_code=409, detail="A medicine already uses that catalog ID.") from error
    await manager.broadcast({"type": "data_changed", "event": "medicine-created"})
    return {**medicine, "id": medicine["_id"]}


@app.patch("/api/admin/issues/{issue_id}/status")
async def update_issue_status(
    issue_id: str,
    body: IssueStatus,
    user: dict[str, Any] = Depends(allow_roles("admin")),
    db: Any = Depends(get_db),
) -> dict[str, bool]:
    issue = await db.issues.find_one_and_update(
        {"_id": issue_id}, {"$set": {"status": body.status, "updated_at": now_iso()}},
        return_document=ReturnDocument.AFTER,
    )
    if not issue:
        raise HTTPException(status_code=404, detail="Reported issue not found.")
    await notify(db, issue["reporter_id"], "issue_status", "Issue status updated", f"{issue['subject']} is now {body.status.replace('_', ' ')}.")
    return {"ok": True}


@app.get("/api/admin/statistics")
@app.get("/api/admin/summary")
async def admin_summary(user: dict[str, Any] = Depends(allow_roles("admin")), db: Any = Depends(get_db)) -> dict[str, Any]:
    patients = await db.users.find({"role": "patient"}).sort("created_at", DESCENDING).to_list(length=5000)
    pharmacies = await db.pharmacies.find({}).sort([("verified", ASCENDING), ("name", ASCENDING)]).to_list(length=1000)
    reservations = await reservation_list(db, user)
    activity = await db.activity.find({}).sort("created_at", DESCENDING).limit(100).to_list(length=100)
    issues = await db.issues.count_documents({"status": {"$ne": "resolved"}})
    inventory_rows = await db.inventory.find({}).to_list(length=10000)
    low_stock = sum(1 for item in inventory_rows if 1 <= item.get("quantity", 0) <= 5)
    out_of_stock = sum(1 for item in inventory_rows if item.get("quantity", 0) == 0)
    demand_counts: dict[str, int] = {}
    for item in reservations:
        medicine_id = item["medicine_id"]
        demand_counts[medicine_id] = demand_counts.get(medicine_id, 0) + 1
    medicine_ids = list(demand_counts)
    demand_medicines = await db.medicines.find({"_id": {"$in": medicine_ids}}).to_list(length=1000) if medicine_ids else []
    demand_lookup = {item["_id"]: item for item in demand_medicines}
    demand = [{
        "id": medicine_id,
        "name": demand_lookup.get(medicine_id, {}).get("name", "Medicine"),
        "generic_name": demand_lookup.get(medicine_id, {}).get("generic_name", ""),
        "strength": demand_lookup.get(medicine_id, {}).get("strength", ""),
        "requests": count,
    } for medicine_id, count in sorted(demand_counts.items(), key=lambda pair: pair[1], reverse=True)[:8]]
    enriched_pharmacies = []
    for pharmacy in pharmacies:
        owner = await db.users.find_one({"_id": pharmacy["owner_id"]})
        stocked = await db.inventory.count_documents({"pharmacy_id": pharmacy["_id"], "quantity": {"$gt": 0}})
        enriched_pharmacies.append({
            **pharmacy,
            "id": pharmacy["_id"],
            "verified": bool(pharmacy.get("verified")),
            "owner_email": owner.get("email", "") if owner else "",
            "owner_name": owner.get("name", "") if owner else "",
            "stocked_medicines": stocked,
        })
    medicine_rows = await db.medicines.find({}).sort("name", ASCENDING).to_list(length=1000)
    medicine_summaries = []
    for medicine in medicine_rows:
        stocked = await db.inventory.find({"medicine_id": medicine["_id"], "quantity": {"$gt": 0}}).to_list(length=10000)
        medicine_summaries.append({
            **medicine,
            "id": medicine["_id"],
            "pharmacies_with_stock": len(stocked),
            "total_stock": sum(item.get("quantity", 0) for item in stocked),
        })
    pharmacy_lookup = {item["_id"]: item for item in pharmacies}
    medicine_lookup = {item["_id"]: item for item in await db.medicines.find({}).to_list(length=1000)}
    enriched_activity = [{
        **item,
        "id": item["_id"],
        "pharmacy_name": pharmacy_lookup.get(item["pharmacy_id"], {}).get("name", "Pharmacy"),
        "medicine_name": medicine_lookup.get(item["medicine_id"], {}).get("name", "Medicine"),
        "strength": medicine_lookup.get(item["medicine_id"], {}).get("strength", ""),
    } for item in activity]
    return {
        "counts": {
            "patients": len(patients),
            "pharmacies": sum(bool(item.get("verified")) for item in pharmacies),
            "pendingPharmacies": sum(not bool(item.get("verified")) for item in pharmacies),
            "lowStock": low_stock,
            "outOfStock": out_of_stock,
            "reservations": await db.reservations.count_documents({}),
            "openIssues": issues,
        },
        "pharmacies": enriched_pharmacies,
        "medicines": medicine_summaries,
        "activity": enriched_activity,
        "demand": demand,
        "patients": [{**{key: item[key] for key in ("_id", "name", "email", "created_at")}, "id": item["_id"], "active": bool(item.get("active", True))} for item in patients],
        "reservations": reservations,
        "issues": await db.issues.find({}).sort("created_at", DESCENDING).limit(100).to_list(length=100),
    }


@app.get("/api/admin/users")
async def admin_users(
    role: str | None = Query(default=None, pattern="^(patient|pharmacy|admin)$"),
    limit: int = Query(default=500, ge=1, le=5000),
    user: dict[str, Any] = Depends(allow_roles("admin")),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    query = {"role": role} if role else {}
    rows = await db.users.find(query).sort("created_at", DESCENDING).limit(limit).to_list(length=limit)
    return {"users": [{
        "id": row["_id"],
        "name": row["name"],
        "email": row["email"],
        "role": row["role"],
        "active": bool(row.get("active", True)),
        "created_at": row["created_at"],
    } for row in rows]}


@app.patch("/api/admin/pharmacies/{pharmacy_id}/verify")
async def update_pharmacy_verification(
    pharmacy_id: str,
    body: PharmacyVerification,
    user: dict[str, Any] = Depends(allow_roles("admin")),
    db: Any = Depends(get_db),
) -> dict[str, bool]:
    pharmacy = await db.pharmacies.find_one_and_update(
        {"_id": pharmacy_id}, {"$set": {"verified": body.verified, "updated_at": now_iso()}},
        return_document=ReturnDocument.AFTER,
    )
    if not pharmacy:
        raise HTTPException(status_code=404, detail="Pharmacy not found.")
    title = "Pharmacy verified" if body.verified else "Verification updated"
    message = "Your pharmacy is verified and can now manage its inventory." if body.verified else "Your pharmacy verification status has changed."
    await notify(db, pharmacy["owner_id"], "verified" if body.verified else "verification", title, message)
    await manager.broadcast({"type": "data_changed", "event": "pharmacy-verification"})
    return {"ok": True}


@app.patch("/api/admin/patients/{patient_id}/status")
async def update_patient_status(
    patient_id: str,
    body: PatientStatus,
    user: dict[str, Any] = Depends(allow_roles("admin")),
    db: Any = Depends(get_db),
) -> dict[str, bool]:
    patient = await db.users.find_one_and_update(
        {"_id": patient_id, "role": "patient"}, {"$set": {"active": body.active}},
        return_document=ReturnDocument.AFTER,
    )
    if not patient:
        raise HTTPException(status_code=404, detail="Patient account not found.")
    message = "Your account access has been restored." if body.active else "Your account has been deactivated. Contact support if you believe this is an error."
    await notify(db, patient_id, "account_status", "Account access updated", message)
    return {"ok": True}


@app.get("/api/admin/report.csv")
async def inventory_report(user: dict[str, Any] = Depends(allow_roles("admin")), db: Any = Depends(get_db)) -> StreamingResponse:
    rows = await db.activity.find({}).sort("created_at", DESCENDING).to_list(length=50000)
    pharmacy_ids = list({item["pharmacy_id"] for item in rows})
    medicine_ids = list({item["medicine_id"] for item in rows})
    pharmacies = await db.pharmacies.find({"_id": {"$in": pharmacy_ids}}).to_list(length=1000) if pharmacy_ids else []
    medicines = await db.medicines.find({"_id": {"$in": medicine_ids}}).to_list(length=1000) if medicine_ids else []
    pharmacy_lookup = {item["_id"]: item.get("name", "") for item in pharmacies}
    medicine_lookup = {item["_id"]: item.get("name", "") for item in medicines}
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["timestamp", "pharmacy", "medicine", "activity", "quantity"])
    for item in rows:
        writer.writerow([item["created_at"], pharmacy_lookup.get(item["pharmacy_id"], ""), medicine_lookup.get(item["medicine_id"], ""), item["action"], item["quantity"]])
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=mediconnect-inventory-report.csv"},
    )


@app.websocket("/api/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    origin = websocket.headers.get("origin")
    if origin and origin not in settings.cors_origin_list:
        await websocket.close(code=4403)
        return
    token = websocket.cookies.get(COOKIE_NAME)
    payload = decode_access_token(token) if token else None
    if not payload:
        await websocket.close(code=4401)
        return
    account = await websocket.app.state.db.users.find_one({"_id": payload.get("sub"), "active": {"$ne": False}})
    if not account:
        await websocket.close(code=4401)
        return
    user_id = account["_id"]
    role = account["role"]
    pharmacy_id = None
    if role == "pharmacy":
        pharmacy = await websocket.app.state.db.pharmacies.find_one({"owner_id": user_id})
        pharmacy_id = pharmacy["_id"] if pharmacy else None
    await manager.connect(websocket, user_id, role, pharmacy_id)
    try:
        while True:
            message = await websocket.receive_json()
            if isinstance(message, dict) and message.get("type") == "subscribe":
                medicine_ids = message.get("medicineIds", [])
                if isinstance(medicine_ids, list):
                    await manager.subscribe_medicines(websocket, medicine_ids)
    except WebSocketDisconnect:
        await manager.disconnect(websocket, user_id)
    except ValueError:
        await manager.disconnect(websocket, user_id)