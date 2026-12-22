import asyncio

from backend.realtime import ConnectionManager


class FakeWebSocket:
    def __init__(self) -> None:
        self.messages = []

    async def accept(self) -> None:
        return None

    async def send_json(self, message) -> None:
        self.messages.append(message)


def test_inventory_event_only_reaches_relevant_subscribers() -> None:
    async def scenario() -> None:
        manager = ConnectionManager()
        amoxicillin_patient = FakeWebSocket()
        ibuprofen_patient = FakeWebSocket()
        citycare_pharmacy = FakeWebSocket()
        admin = FakeWebSocket()

        await manager.connect(amoxicillin_patient, "patient-a", "patient")
        await manager.subscribe_medicines(amoxicillin_patient, ["amoxicillin"])
        await manager.connect(ibuprofen_patient, "patient-b", "patient")
        await manager.subscribe_medicines(ibuprofen_patient, ["ibuprofen"])
        await manager.connect(citycare_pharmacy, "pharmacy-a", "pharmacy", "citycare")
        await manager.connect(admin, "admin-a", "admin")

        await manager.broadcast(
            {"type": "data_changed", "event": "inventory", "medicineId": "amoxicillin"},
            medicine_id="amoxicillin",
            pharmacy_id="citycare",
        )

        assert len(amoxicillin_patient.messages) == 1
        assert len(citycare_pharmacy.messages) == 1
        assert len(admin.messages) == 1
        assert ibuprofen_patient.messages == []

        await manager.disconnect(amoxicillin_patient, "patient-a")
        await manager.disconnect(ibuprofen_patient, "patient-b")
        await manager.disconnect(citycare_pharmacy, "pharmacy-a")
        await manager.disconnect(admin, "admin-a")

    asyncio.run(scenario())