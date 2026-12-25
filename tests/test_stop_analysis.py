"""Synthetic arithmetic fixtures only. No physical evidence."""
import pytest

from scripts.analyze_stop_trace import analyze


def trace():
    return [(i / 100, min(i, 10) * 0.001, 0.1 if i < 10 else 0,
             {2: "request", 5: "brake"}.get(i, "")) for i in range(70)]


def test_stop_distances_use_different_origins():
    result = analyze(trace())
    assert result["request_to_peak_m"] == pytest.approx(0.008)
    assert result["brake_to_peak_m"] == pytest.approx(0.005)
    assert result["request_to_brake_s"] == pytest.approx(0.03)
    assert result["provenance"] == "user_supplied_unverified"


@pytest.mark.parametrize("row", [
    (0.01, 0.003, 0.1, ""), (0.03, float("nan"), 0.1, ""),
    (0.03, 0.003, 0.1, "brake"), (0.03, 0.003, 0.1, "request"),
])
def test_bad_clock_measurement_or_duplicate_marker(row):
    data = trace()
    data[3] = row
    with pytest.raises(ValueError):
        analyze(data)


def test_reject_unconfirmed_rest_and_tracker_drift():
    data = trace()
    with pytest.raises(ValueError):
        analyze(data[:40])
    data[-1] = (0.69, 0.085, 0, "")
    with pytest.raises(ValueError):
        analyze(data)
