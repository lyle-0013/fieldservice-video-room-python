from src.field_session import InfraiHttp, WorkOrder, start_field_session


class Response:
    status = 200

    def __init__(self, data):
        self.data = data

    def read(self):
        return __import__("json").dumps({"ok": True, "data": self.data, "error": None, "metadata": {}}).encode()


def test_field_order_gets_room_token_and_photo_upload(monkeypatch):
    calls = []

    def opener(request):
        calls.append((request.method, request.full_url, __import__("json").loads(request.data or b"{}")))
        if request.full_url.endswith("/rtc/room/create"):
            return Response({"name": "work-order-WO-7"})
        if request.full_url.endswith("/rtc/token/issue"):
            return Response({"token": "client-token"})
        if request.full_url.endswith("/storage/object/presign/field-session-artifacts/WO-7/before.jpg"):
            return Response({"url": "https://upload.example.test/signed"})
        return Response({"created": True})

    result = start_field_session(
        WorkOrder("WO-7", "Dialysis unit", "tech-2", "WO-7/before.jpg"),
        InfraiHttp("from-test", opener=opener),
    )

    assert result["room"] == "work-order-WO-7"
    assert result["technician_token"]["token"] == "client-token"
    assert result["photo_upload"]["url"].endswith("signed")
    assert calls[0][1].endswith("/storage/bucket/create")
    assert calls[2][2]["room"] == "work-order-WO-7"
    assert calls[3][2]["op"] == "put"
    assert "bucket" not in calls[3][2]
    assert "key" not in calls[3][2]
