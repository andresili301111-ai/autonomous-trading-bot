from io import BytesIO

import pytest

from autotrader.storage.b2 import B2ObjectStore


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, *, Bucket, Key, Body, ContentType):
        self.objects[(Bucket, Key)] = (Body, ContentType)

    def get_object(self, *, Bucket, Key):
        return {"Body": BytesIO(self.objects[(Bucket, Key)][0])}

    def delete_object(self, *, Bucket, Key):
        self.objects.pop((Bucket, Key), None)


def test_b2_smoke_test_uploads_reads_and_deletes_temporary_object():
    client = FakeS3()
    store = B2ObjectStore(
        endpoint="https://s3.us-east-005.backblazeb2.com",
        bucket="autonomous-trading-data",
        key_id="test-key-id",
        application_key="test-application-key",
        client=client,
    )

    key = store.smoke_test()

    assert key.startswith("healthchecks/")
    assert client.objects == {}


def test_b2_rejects_non_https_endpoint():
    with pytest.raises(ValueError, match="HTTPS"):
        B2ObjectStore(
            endpoint="http://s3.us-east-005.backblazeb2.com",
            bucket="bucket",
            key_id="id",
            application_key="secret",
            client=FakeS3(),
        )


@pytest.mark.parametrize("key", ["", "/absolute.txt", "../escape.txt", "a/../b.txt", "a//b.txt"])
def test_b2_rejects_unsafe_object_keys(key):
    store = B2ObjectStore(
        endpoint="https://s3.us-east-005.backblazeb2.com",
        bucket="autonomous-trading-data",
        key_id="test-key-id",
        application_key="test-application-key",
        client=FakeS3(),
    )
    with pytest.raises(ValueError, match="Object key"):
        store.put_bytes(key, b"test")


def test_b2_from_env_requires_all_four_values(monkeypatch):
    monkeypatch.setenv("B2_ENDPOINT", "https://s3.us-east-005.backblazeb2.com")
    monkeypatch.setenv("B2_BUCKET", "autonomous-trading-data")
    monkeypatch.setenv("B2_KEY_ID", "test-key-id")
    monkeypatch.delenv("B2_APPLICATION_KEY", raising=False)

    with pytest.raises(ValueError, match="B2_APPLICATION_KEY"):
        B2ObjectStore.from_env(client=FakeS3())


def test_b2_from_env_reports_unconfigured_when_all_values_absent(monkeypatch):
    for name in ("B2_ENDPOINT", "B2_BUCKET", "B2_KEY_ID", "B2_APPLICATION_KEY"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(RuntimeError, match="not configured"):
        B2ObjectStore.from_env(client=FakeS3())
