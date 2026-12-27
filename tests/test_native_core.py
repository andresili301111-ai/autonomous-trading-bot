from __future__ import annotations

import pytest

from autotrader.native import available, book_imbalance, version


def test_native_extension_is_optional_until_built() -> None:
    if not available():
        with pytest.raises(RuntimeError, match="not built"):
            book_imbalance([1], [1])
        assert version() is None
        return
    assert version() == "0.1.0"
    assert book_imbalance([8, 2], [3, 7]) == pytest.approx(0.0)

