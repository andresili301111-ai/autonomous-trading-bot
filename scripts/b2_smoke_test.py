"""Run a harmless B2 upload/read/delete check using environment credentials."""
from autotrader.storage.b2 import B2ObjectStore


def main() -> None:
    store = B2ObjectStore.from_env()
    store.smoke_test()
    print("Backblaze B2 smoke test passed; temporary object was deleted.")


if __name__ == "__main__":
    main()
