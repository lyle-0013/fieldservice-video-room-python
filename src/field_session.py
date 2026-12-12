"""Field-service video session example.

The domain layer keeps the work-order decision visible. The transport layer is
small enough to replace in a test or with another HTTP implementation.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Callable
from urllib.parse import quote


class InfraiError(RuntimeError):
    def __init__(self, code: str, detail: Any, status: int):
        super().__init__(f"Infrai request rejected: {code}")
        self.code = code
        self.detail = detail
        self.status = status


class InfraiHttp:
    def __init__(self, key: str, base_url: str = "https://api.infrai.cc/v1", opener: Callable = urllib.request.urlopen):
        self.key = key
        self.base_url = base_url.rstrip("/")
        self.opener = opener

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path,
            data=payload,
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
            method=method,
        )
        for attempt in range(4):
            try:
                response = self.opener(request)
                status = getattr(response, "status", 200)
                raw = response.read()
            except urllib.error.HTTPError as error:
                status = error.code
                raw = error.read()
                if status == 429 and attempt < 3:
                    retry_after = error.headers.get("Retry-After")
                    delay = float(retry_after) if retry_after else 2**attempt
                    time.sleep(delay)
                    continue
            except urllib.error.URLError as error:
                raise RuntimeError(f"Infrai transport error: {error.reason}") from error
            envelope = json.loads(raw.decode("utf-8"))
            if not envelope.get("ok"):
                error = envelope.get("error") or {"code": "REQUEST_REJECTED"}
                raise InfraiError(error.get("code", "REQUEST_REJECTED"), error, status)
            if status >= 500:
                raise RuntimeError(f"Infrai server response: {status}")
            return envelope
        raise RuntimeError("Infrai rate limit retry budget exhausted")


class _Capability:
    def __init__(self, client: InfraiHttp, path: str, method: str = "POST"):
        self.client, self.path, self.method = client, path, method

    def __call__(self, **fields: Any) -> dict[str, Any]:
        return self.client.request(self.method, self.path, fields)


class _ObjectPresignCapability:
    def __init__(self, client: InfraiHttp):
        self.client = client

    def __call__(self, *, bucket: str, key: str, **fields: Any) -> dict[str, Any]:
        path = f"/storage/object/presign/{quote(bucket, safe='')}/{quote(key, safe='/')}"
        return self.client.request("POST", path, fields)


def infrai(client: InfraiHttp) -> Any:
    return SimpleNamespace(
        rtc=SimpleNamespace(
            room=SimpleNamespace(
                create=_Capability(client, "/rtc/room/create"),
            ),
            token=SimpleNamespace(
                issue=_Capability(client, "/rtc/token/issue"),
            ),
        ),
        storage=SimpleNamespace(
            bucket=SimpleNamespace(
                create=_Capability(client, "/storage/bucket/create"),
            ),
            object=SimpleNamespace(
                presign=_ObjectPresignCapability(client),
            ),
        ),
    )


@dataclass(frozen=True)
class WorkOrder:
    order_id: str
    site: str
    technician: str
    photo_key: str


def start_field_session(order: WorkOrder, client: InfraiHttp, bucket: str = "field-session-artifacts") -> dict[str, Any]:
    """Create the room and return client-safe connection material for one order."""
    api = infrai(client)
    # Canonical call shape: infrai.rtc.room.create
    api.storage.bucket.create(name=bucket)
    room = api.rtc.room.create(name=f"work-order-{order.order_id}", max_participants=3, empty_timeout_s=600, region="auto")
    room_name = room["data"]["name"]
    token = api.rtc.token.issue(
        room=room_name,
        identity=order.technician,
        display_name=order.technician,
        ttl_s=3600,
        can_publish=True,
        can_subscribe=True,
    )
    photo = api.storage.object.presign(
        bucket=bucket,
        key=order.photo_key,
        op="put",
        expires_seconds=900,
        content_type="image/jpeg",
        max_bytes=10_000_000,
    )
    return {
        "work_order": order.order_id,
        "room": room_name,
        "technician_token": token["data"],
        "photo_upload": photo["data"],
    }


def main() -> None:
    key = os.environ["INFRAI_API_KEY"]
    order = WorkOrder("WO-1042", "North clinic generator", "tech-17", "WO-1042/arrival.jpg")
    result = start_field_session(order, InfraiHttp(key))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
