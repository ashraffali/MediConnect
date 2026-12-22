import os
import uuid

import pytest
from pymongo import MongoClient

from backend.app import app
from backend.config import settings


MONGO_TEST_URI = os.getenv("MONGO_TEST_URI")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not MONGO_TEST_URI, reason="Set MONGO_TEST_URI to run MongoDB workflow tests."),
]


def test_patient_reservation_pharmacy_decision_and_websocket_refresh() -> None:
    from fastapi.testclient import TestClient

    database_name = f"mediconnect_test_{uuid.uuid4().hex}"
    original_database = settings.mongo_database
    original_uri = settings.mongo_uri
    original_seed = settings.seed_demo_data
    settings.mongo_uri = MONGO_TEST_URI or "mongodb://127.0.0.1:27017"
    settings.mongo_database = database_name
    settings.seed_demo_data = True

    try:
        with TestClient(app) as client:
            with MongoClient(MONGO_TEST_URI or "mongodb://127.0.0.1:27017") as mongo_client:
                mongo_database = mongo_client[database_name]
                assert mongo_database.users.index_information()["email_1"]["unique"] is True
                assert mongo_database.medicines.index_information()["medicine_name_normalized"]["key"] == [("name_normalized", 1)]
                assert mongo_database.medicines.index_information()["medicine_generic_normalized"]["key"] == [("generic_name_normalized", 1)]
                assert mongo_database.medicines.index_information()["medicine_strength_normalized"]["key"] == [("strength_normalized", 1)]
                assert mongo_database.inventory.index_information()["pharmacy_id_1_medicine_id_1"]["unique"] is True
                assert mongo_database.pharmacies.index_information()["pharmacy_location_2dsphere"]["key"] == [("location", "2dsphere")]

            patient_login = client.post("/api/auth/login", json={
                "email": "patient@mediconnect.test", "password": "Patient!2026",
            })
            assert patient_login.status_code == 200
            assert client.get("/api/auth/me").json()["user"]["role"] == "patient"
            forbidden_inventory_write = client.post("/api/inventory", json={
                "medicineId": "amoxicillin", "quantity": 20, "price": 8.00, "expiryDate": "2027-11-30",
            })
            assert forbidden_inventory_write.status_code == 403
            data = client.get("/api/data").json()
            assert data["user"]["role"] == "patient"
            assert any(item["id"] == "amoxicillin" for item in data["medicines"])
            search = client.get("/api/medicines", params={"search": "AMOXICILLIN 500 MG"})
            assert search.status_code == 200
            assert search.json()["results"]
            assert search.json()["results"][0]["availability"] == "available"
            nearby = client.get("/api/pharmacies/nearby", params={"lat": 16.5062, "lng": 80.6480})
            assert nearby.status_code == 200
            assert {item["id"] for item in nearby.json()["results"]} >= {"citycare", "green-cross"}
            pharmacy_details = client.get("/api/pharmacies/citycare")
            assert pharmacy_details.status_code == 200
            assert any(item["medicine_id"] == "amoxicillin" for item in pharmacy_details.json()["pharmacy"]["inventory"])
            assert client.get("/api/inventory", params={"medicineId": "amoxicillin"}).json()["results"]

            with client.websocket_connect("/api/ws", headers={"origin": "http://127.0.0.1:5173"}) as websocket:
                request = client.post("/api/requests", json={
                    "pharmacyId": "citycare", "medicineId": "amoxicillin", "quantity": 2,
                })
                assert request.status_code == 201, request.text
                assert request.json()["reservation"]["status"] == "pending"
                assert websocket.receive_json()["type"] == "data_changed"

            pharmacy_login = client.post("/api/auth/login", json={
                "email": "citycare@mediconnect.test", "password": "Pharmacy!2026",
            })
            assert pharmacy_login.status_code == 200
            cross_pharmacy_patch = client.patch("/api/inventory/union-square:amoxil", json={"quantity": 99})
            assert cross_pharmacy_patch.status_code == 404
            created_stock = client.post("/api/inventory", json={
                "medicineId": "amoxil", "quantity": 6, "price": 7.25, "expiryDate": "2027-11-30",
            })
            assert created_stock.status_code == 201, created_stock.text
            patched_stock = client.patch("/api/inventory/citycare:amoxil", json={"quantity": 7})
            assert patched_stock.status_code == 200, patched_stock.text
            removed_stock = client.delete("/api/inventory/citycare:amoxil")
            assert removed_stock.status_code == 204, removed_stock.text
            requests = client.get("/api/data").json()["reservations"]
            reservation = next(item for item in requests if item["status"] == "pending")
            accepted = client.patch(f"/api/reservations/{reservation['id']}/status", json={"status": "accepted"})
            assert accepted.status_code == 200, accepted.text

            client.post("/api/auth/login", json={
                "email": "patient@mediconnect.test", "password": "Patient!2026",
            })
            patient_data = client.get("/api/data").json()
            citycare = next(item for item in patient_data["pharmacies"] if item["id"] == "citycare")
            amoxicillin = next(item for item in citycare["inventory"] if item["medicine_id"] == "amoxicillin")
            assert amoxicillin["quantity"] == 22
            assert amoxicillin["available"] == 22
            assert next(item for item in patient_data["reservations"] if item["id"] == reservation["id"])["status"] == "accepted"
            client.post("/api/auth/logout")
            admin_login = client.post("/api/auth/login", json={
                "email": "admin@mediconnect.test", "password": "MediConnect!2026",
            })
            assert admin_login.status_code == 200
            assert client.get("/api/admin/statistics").status_code == 200
            users = client.get("/api/admin/users").json()["users"]
            assert users and all("password_hash" not in item for item in users)
            created_medicine = client.post("/api/medicines", json={
                "id": "test-catalog-item", "name": "Test Catalog Item", "genericName": "test active",
                "strength": "5 mg", "form": "Tablets", "category": "Test",
            })
            assert created_medicine.status_code == 201, created_medicine.text
    finally:
        settings.mongo_uri = original_uri
        settings.mongo_database = original_database
        settings.seed_demo_data = original_seed
        with MongoClient(MONGO_TEST_URI or "mongodb://127.0.0.1:27017", serverSelectionTimeoutMS=1000) as client:
            client.drop_database(database_name)