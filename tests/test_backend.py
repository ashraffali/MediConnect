import pytest
from pydantic import ValidationError

from backend.app import app, distance_miles, normalize_search_value, prefix_range
from backend.config import Settings
from backend.schemas import InventoryUpdate, MedicineCreate, RegisterBody
from backend.security import create_access_token, decode_access_token, hash_password, verify_password


def test_distance_is_zero_for_same_coordinates() -> None:
    assert distance_miles(40.7, -74.0, 40.7, -74.0) == 0


def test_distance_between_nearby_locations_is_calculated() -> None:
    distance = distance_miles(40.7156, -74.0087, 40.7228, -73.9981)
    assert 0.6 < distance < 0.8


def test_normalized_search_and_prefix_bounds() -> None:
    assert normalize_search_value("  IBUPROFEN   200 MG ") == "ibuprofen 200 mg"
    assert prefix_range("ibu") == {"$gte": "ibu", "$lt": "ibu\uffff"}


def test_password_hash_is_not_plaintext_and_verifies() -> None:
    password_hash = hash_password("long-test-password")
    assert password_hash != "long-test-password"
    assert verify_password("long-test-password", password_hash)
    assert not verify_password("wrong-password", password_hash)


def test_jwt_contains_user_and_role_and_rejects_tampering() -> None:
    token = create_access_token("patient-123", "patient")
    assert decode_access_token(token)["sub"] == "patient-123"
    assert decode_access_token(token)["role"] == "patient"
    assert decode_access_token(f"{token}tampered") is None


def test_register_accepts_frontend_pharmacy_field_alias() -> None:
    body = RegisterBody.model_validate({
        "name": "Jordan Manager",
        "email": "JORDAN@example.test",
        "password": "valid-password",
        "role": "pharmacy",
        "pharmacyName": "Jordan Pharmacy",
        "address": "12 Main St",
        "phone": "+12125550100",
        "license": "NY-1234",
    })
    assert body.email == "jordan@example.test"
    assert body.pharmacy_name == "Jordan Pharmacy"


def test_inventory_rejects_negative_quantity() -> None:
    with pytest.raises(ValidationError):
        InventoryUpdate.model_validate({
            "medicineId": "ibuprofen", "quantity": -1, "price": 2.5, "expiryDate": "2027-01-01",
        })


def test_medicine_catalog_validates_id_and_generic_name_alias() -> None:
    medicine = MedicineCreate.model_validate({
        "id": "new-medicine",
        "name": "New Medicine",
        "genericName": "new generic",
        "strength": "10 mg",
        "form": "Tablets",
        "category": "General",
    })
    assert medicine.generic_name == "new generic"
    with pytest.raises(ValidationError):
        MedicineCreate.model_validate({
            "id": "Invalid ID",
            "name": "New Medicine",
            "genericName": "new generic",
            "strength": "10 mg",
            "form": "Tablets",
            "category": "General",
        })


def test_production_requires_secure_cookie_and_private_secret() -> None:
    config = Settings(app_env="production", jwt_secret="local-development-secret-change-before-deploying-7b6c1a8e", cookie_secure=False)
    with pytest.raises(ValueError):
        config.validate_deployment_settings()


def test_openapi_exposes_core_rest_workflows() -> None:
    paths = app.openapi()["paths"]
    for path in (
        "/api/auth/register", "/api/auth/login", "/api/auth/me", "/api/data",
        "/api/medicines", "/api/medicines/{medicine_id}", "/api/pharmacies",
        "/api/pharmacies/nearby", "/api/pharmacies/{pharmacy_id}",
        "/api/inventory", "/api/inventory/{inventory_id}",
        "/api/requests", "/api/reservations", "/api/pharmacy/profile",
        "/api/admin/statistics", "/api/admin/users", "/api/admin/summary",
        "/api/admin/medicines", "/api/issues",
        "/api/fraud/verify", "/api/fraud/reports", "/api/admin/fraud-reports",
        "/api/chatbot",
    ):
        assert path in paths


def test_websocket_route_is_registered() -> None:
    assert any(getattr(route, "path", None) == "/api/ws" for route in app.routes)