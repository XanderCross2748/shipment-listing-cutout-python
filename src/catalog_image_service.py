"""Prepare a storefront shipment image for a logistics product listing."""

from __future__ import annotations

import base64
import json
import os
import time
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

CAPABILITY = "image.background_remove"


class InfraiError(RuntimeError):
    def __init__(self, code: str, detail: Any, status: int):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.status = status
        self.detail = detail


class InfraiClient:
    def __init__(self, api_key: str, base_url: str = "https://api.infrai.cc"):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = None if body is None else json.dumps(body).encode("utf-8")
        request = Request(
            self.base_url + path,
            data=payload,
            method=method,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        for attempt in range(4):
            try:
                with urlopen(request, timeout=30) as response:
                    status = response.status
                    raw = response.read()
            except HTTPError as error:
                status = error.code
                raw = error.read()
                if status >= 500:
                    if attempt == 3:
                        raise InfraiError("transport_error", "server response", status)
                    time.sleep(2**attempt)
                    continue
                if status == 429:
                    if attempt == 3:
                        raise InfraiError("rate_limited", "retry budget exhausted", status)
                    delay = int(error.headers.get("Retry-After", 2**attempt))
                    time.sleep(delay)
                    continue
            except URLError as error:
                if attempt == 3:
                    raise InfraiError("transport_error", str(error.reason), 0)
                time.sleep(2**attempt)
                continue

            envelope = json.loads(raw.decode("utf-8"))
            if not envelope.get("ok"):
                error = envelope.get("error", {})
                raise InfraiError(error.get("code", "request_rejected"), error, status)
            return envelope
        raise InfraiError("transport_error", "request did not complete", 0)

    def create_bucket(self, name: str) -> dict[str, Any]:
        return self.request("POST", "/v1/storage/bucket/create", {"name": name})

    def upload_image(self, image_bytes: bytes, filename: str) -> dict[str, Any]:
        return self.request("POST", "/v1/image/upload", {
            "file": base64.b64encode(image_bytes).decode("ascii"),
            "filename": filename,
        })

    def remove_background(self, image: str, image_format: str = "png") -> dict[str, Any]:
        return self.request("POST", "/v1/image/background_remove", {"image": {"base64": image}, "format": image_format})

    def signed_object_url(self, bucket: str, key: str) -> str:
        return self.presign_object(bucket, key, "get", 900).get("url", "")

    def presign_object(self, bucket: str, key: str, operation: str, expires_seconds: int) -> dict[str, Any]:
        path = f"/v1/storage/object/presign/{quote(bucket, safe='')}/{quote(key, safe='')}"
        result = self.request("POST", path, {"op": operation, "expires_seconds": expires_seconds})
        return result.get("data", {})

    def upload_object(self, bucket: str, key: str, content: bytes, content_type: str) -> None:
        presigned = self.presign_object(bucket, key, "put", 900)
        request = Request(
            str(presigned["url"]),
            data=content,
            method="PUT",
            headers={"Content-Type": content_type},
        )
        with urlopen(request, timeout=30):
            pass

    def delete_object(self, bucket: str, key: str) -> dict[str, Any]:
        path = f"/v1/storage/object/delete/{quote(bucket, safe='')}/{quote(key, safe='')}"
        return self.request("DELETE", path)

    def delete_bucket(self, bucket: str) -> dict[str, Any]:
        path = f"/v1/storage/bucket/delete/{quote(bucket, safe='')}"
        return self.request("DELETE", path)


@dataclass(frozen=True)
class ListingImage:
    shipment_id: str
    filename: str
    image_id: str
    download_url: str
    ready: bool


def listing_decision(background_removed: bool, proof_of_delivery_attached: bool) -> str:
    """Keep shipment evidence separate from the catalog decision."""
    if background_removed and proof_of_delivery_attached:
        return "ready_for_listing"
    return "hold_for_review"


def prepare_listing_image(
    client: InfraiClient,
    shipment_id: str,
    image_bytes: bytes,
    filename: str,
    proof_of_delivery_attached: bool,
    bucket: str = "storefront-shipment-images",
) -> ListingImage:
    client.create_bucket(bucket)
    client.upload_image(image_bytes, filename)
    image_data = base64.b64encode(image_bytes).decode("ascii")
    removed = client.remove_background(image_data)
    removed_data = removed.get("data", {})
    cutout_id = str(removed_data.get("image_id", ""))
    image_url = str(removed_data.get("url", ""))
    if not image_url.startswith("data:") or "," not in image_url:
        raise InfraiError("invalid_response", "background removal did not return image data", 200)
    metadata, encoded = image_url.split(",", 1)
    content_type = metadata[5:].split(";", 1)[0]
    self_key = f"{shipment_id}/{filename}"
    client.upload_object(bucket, self_key, base64.b64decode(encoded), content_type)
    url = client.signed_object_url(bucket, self_key)
    ready = listing_decision(bool(cutout_id), proof_of_delivery_attached) == "ready_for_listing"
    return ListingImage(shipment_id, filename, cutout_id, url, ready)


def client_from_environment() -> InfraiClient:
    key = os.environ.get("INFRAI_API_KEY")
    if not key:
        raise RuntimeError("Set INFRAI_API_KEY before running the example.")
    return InfraiClient(key)


if __name__ == "__main__":
    print("Use prepare_listing_image() from a shipment ingestion job.")
