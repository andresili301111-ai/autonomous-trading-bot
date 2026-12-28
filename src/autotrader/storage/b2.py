"""Small, lazy Backblaze B2 adapter for durable object files.

The adapter does not perform network I/O during construction. Network access only
occurs when an explicit object operation is called.
"""
from __future__ import annotations

import os
from typing import Any
from uuid import uuid4


class B2ObjectStore:
    """S3-compatible object storage client configured for Backblaze B2."""

    def __init__(
        self,
        *,
        endpoint: str,
        bucket: str,
        key_id: str,
        application_key: str,
        region: str = "us-east-005",
        client: Any | None = None,
    ) -> None:
        if not endpoint.startswith("https://"):
            raise ValueError("B2_ENDPOINT must use HTTPS")
        if not all((bucket, key_id, application_key, region)):
            raise ValueError("B2 bucket and credentials must not be empty")
        self.bucket = bucket
        if client is None:
            try:
                import boto3
                from botocore.config import Config
            except ImportError as error:
                raise RuntimeError("Install the server extra to use Backblaze B2") from error
            client = boto3.client(
                "s3",
                endpoint_url=endpoint.rstrip("/"),
                region_name=region,
                aws_access_key_id=key_id,
                aws_secret_access_key=application_key,
                config=Config(
                    signature_version="s3v4",
                    request_checksum_calculation="when_required",
                    response_checksum_validation="when_required",
                    s3={"addressing_style": "path"},
                ),
            )

            # B2's S3 endpoint can return a malformed interim response to
            # botocore's Expect: 100-continue handshake. These objects are
            # deliberately small, so send the body without that handshake.
            def remove_expect_header(request: Any, **_: Any) -> None:
                request.headers.pop("Expect", None)

            client.meta.events.register("before-send.s3.PutObject", remove_expect_header)
        self._client = client

    @classmethod
    def from_env(cls, *, client: Any | None = None) -> B2ObjectStore:
        """Create a client from environment variables without printing credentials."""
        names = ("B2_ENDPOINT", "B2_BUCKET", "B2_KEY_ID", "B2_APPLICATION_KEY")
        values = {name: os.environ.get(name, "").strip() for name in names}
        configured = [bool(value) for value in values.values()]
        if not any(configured):
            raise RuntimeError("Backblaze B2 is not configured")
        if not all(configured):
            missing = ", ".join(name for name, value in values.items() if not value)
            raise ValueError(f"Incomplete Backblaze B2 configuration; missing: {missing}")
        return cls(
            endpoint=values["B2_ENDPOINT"],
            bucket=values["B2_BUCKET"],
            key_id=values["B2_KEY_ID"],
            application_key=values["B2_APPLICATION_KEY"],
            region=os.environ.get("B2_REGION", "us-east-005").strip() or "us-east-005",
            client=client,
        )

    @staticmethod
    def _validate_key(key: str) -> str:
        if not key or key.startswith("/") or any(part in {"", ".", ".."} for part in key.split("/")):
            raise ValueError("Object key must be a non-empty relative path without dot segments")
        return key

    def put_bytes(
        self,
        key: str,
        body: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> None:
        key = self._validate_key(key)
        if not isinstance(body, (bytes, bytearray, memoryview)):
            raise TypeError("Object body must be bytes-like")
        self._client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=bytes(body),
            ContentType=content_type,
        )

    def get_bytes(self, key: str) -> bytes:
        key = self._validate_key(key)
        response = self._client.get_object(Bucket=self.bucket, Key=key)
        stream = response["Body"]
        try:
            return stream.read()
        finally:
            close = getattr(stream, "close", None)
            if close is not None:
                close()

    def delete(self, key: str) -> None:
        key = self._validate_key(key)
        self._client.delete_object(Bucket=self.bucket, Key=key)

    def smoke_test(self) -> str:
        """Upload, read back, verify, and delete one small temporary object."""
        key = f"healthchecks/{uuid4().hex}.txt"
        payload = b"autonomous-trading-bot B2 connectivity check"
        uploaded = False
        try:
            self.put_bytes(key, payload, content_type="text/plain")
            uploaded = True
            if self.get_bytes(key) != payload:
                raise RuntimeError("Backblaze B2 smoke test returned different object bytes")
            return key
        finally:
            if uploaded:
                self.delete(key)
