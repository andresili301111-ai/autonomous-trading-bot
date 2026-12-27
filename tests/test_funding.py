from autotrader.funding import analyze_funding, analyze_funding_series


def test_funding_classifies_extreme_rate_and_side_effect():
    result = analyze_funding(0.03, [0.001, 0.0011, 0.0009], side="LONG")
    assert result.classification == "EXTREME"
    assert result.crowding == "LONGS_PAY"
    assert result.side_effect == "ADVERSE"


def test_series_excludes_current_observation_from_baseline():
    results = analyze_funding_series([0.01, 0.01, 0.01])
    assert [item.sample_count for item in results] == [0, 1, 2]


def test_invalid_side_is_rejected():
    import pytest
    with pytest.raises(ValueError):
        analyze_funding(0.0, [], side="BUY")



def test_funding_does_not_label_missing_or_single_sample_baseline_normal():
    assert analyze_funding(0.01, []).classification == "INSUFFICIENT_HISTORY"
    assert analyze_funding(0.01, [0.001]).classification == "INSUFFICIENT_HISTORY"


def test_funding_rejects_non_finite_thresholds_and_non_string_side():
    import pytest

    with pytest.raises(ValueError, match="thresholds"):
        analyze_funding(0.01, [0.001, 0.002], elevated_z=float("nan"))
    with pytest.raises(ValueError, match="side"):
        analyze_funding(0.01, [0.001, 0.002], side=1)
