"""
Unit tests for app.services.comparison_engine.ComparisonEngine.

No mocking or HTTP required. All tests operate on plain dicts
matching the structure returned by the 2D and 3D microservices.
"""
import pytest

from app.services.comparison_engine import ComparisonEngine


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_drawing(
    length=None, width=None, height=None,
    bores=None, hole_features=None,
    part_name=None, material=None, part_number=None,
):
    """Build a minimal 2D drawing data dict."""
    drawing = {}

    envelope = {}
    if length is not None:
        envelope["overall_length_mm"] = length
    if width is not None:
        envelope["overall_width_mm"] = width
    if height is not None:
        envelope["overall_height_mm"] = height
    drawing["part_envelope"] = envelope

    if bores is not None:
        drawing["primary_bores"] = bores

    if hole_features is not None:
        drawing["hole_features"] = hole_features

    meta = {}
    if part_name:
        meta["part_name"] = part_name
    if material:
        meta["material"] = material
    if part_number:
        meta["part_number"] = part_number
    drawing["drawing_metadata"] = meta

    return drawing


def make_model(length=None, width=None, height=None, total_holes=None, size_dist=None):
    """Build a minimal 3D model data dict."""
    model = {}

    bbox = {}
    if length is not None:
        bbox["length"] = length
    if width is not None:
        bbox["width"] = width
    if height is not None:
        bbox["height"] = height
    model["geometry"] = {"bounding_box_mm": bbox}

    holes = {}
    if total_holes is not None:
        holes["total_count"] = total_holes
    if size_dist is not None:
        holes["size_distribution"] = size_dist
    if holes:
        model["holes"] = holes

    return model


# ---------------------------------------------------------------------------
# Envelope comparison
# ---------------------------------------------------------------------------


class TestEnvelopeComparison:
    engine = ComparisonEngine()

    def test_all_pass(self):
        """Tiny deviations — all three dims should pass."""
        d = make_drawing(length=362.0, width=272.0, height=130.0)
        m = make_model(length=362.5, width=272.5, height=130.3)
        result = self.engine.compare(d, m)

        assert result["status"] == "pass"
        assert len(result["envelope"]) == 3
        assert all(c["status"] == "pass" for c in result["envelope"])

    def test_width_mismatch(self):
        """47 mm deviation on width (17.3%) should result in mismatch overall."""
        d = make_drawing(length=362.0, width=272.0, height=130.0)
        m = make_model(length=362.01, width=225.4, height=130.5)
        result = self.engine.compare(d, m)

        assert result["status"] == "mismatch"
        width_entry = next(c for c in result["envelope"] if c["dimension"] == "width")
        assert width_entry["status"] == "mismatch"

    def test_warning(self):
        """8 mm deviation on a 100 mm dimension (8%) → warning."""
        d = make_drawing(length=100.0)
        m = make_model(length=108.0)
        result = self.engine.compare(d, m)

        assert result["status"] == "warning"
        assert result["envelope"][0]["status"] == "warning"

    def test_small_absolute_pass_overrides_pct(self):
        """
        4 mm deviation on a 50 mm dimension is 8% — but since 4mm ≤ 5mm
        tolerance, it should still pass.
        """
        d = make_drawing(length=50.0)
        m = make_model(length=54.0)
        result = self.engine.compare(d, m)

        assert result["envelope"][0]["status"] == "pass"

    def test_missing_one_dimension(self):
        """Missing height on 2D side — only length & width should be compared."""
        d = make_drawing(length=100.0, width=80.0)   # no height
        m = make_model(length=100.0, width=80.0, height=50.0)
        result = self.engine.compare(d, m)

        dims = [c["dimension"] for c in result["envelope"]]
        assert "height" not in dims
        assert len(dims) == 2

    def test_no_envelope_data(self):
        """No 2D or 3D envelope data → status no_data, empty envelope list."""
        result = self.engine.compare({}, {})

        assert result["status"] == "no_data"
        assert result["envelope"] == []


# ---------------------------------------------------------------------------
# Primary bore comparison
# ---------------------------------------------------------------------------


class TestPrimaryBoreComparison:
    engine = ComparisonEngine()

    def test_exact_match_pass(self):
        """Exact diameter match in size_distribution → pass."""
        d = make_drawing(bores=[{"diameter_mm": 163.0, "quantity": 2}])
        m = make_model(size_dist={"163.0": 2, "166.0": 1, "154.0": 3})
        result = self.engine.compare(d, m)

        bore = result["primary_bore"]
        assert bore is not None
        assert bore["status"] == "pass"
        assert bore["2d_diameter_mm"] == 163.0
        assert bore["3d_diameter_mm"] == 163.0
        assert bore["deviation_mm"] == 0.0

    def test_close_match_pass(self):
        """5% deviation within 10% tolerance → pass."""
        d = make_drawing(bores=[{"diameter_mm": 80.0, "quantity": 1}])
        m = make_model(size_dist={"84.0": 1})   # 5% off
        result = self.engine.compare(d, m)

        assert result["primary_bore"]["status"] == "pass"

    def test_bore_mismatch(self):
        """Closest hole is 30% off → mismatch."""
        d = make_drawing(bores=[{"diameter_mm": 100.0, "quantity": 1}])
        m = make_model(size_dist={"70.0": 1})   # 30% off
        result = self.engine.compare(d, m)

        assert result["primary_bore"]["status"] == "mismatch"

    def test_no_primary_bores(self):
        """Empty primary_bores list → None (skip)."""
        d = make_drawing(bores=[])
        m = make_model(size_dist={"50.0": 2})
        result = self.engine.compare(d, m)

        assert result["primary_bore"] is None

    def test_no_3d_size_distribution(self):
        """No size_distribution in 3D → None (skip)."""
        d = make_drawing(bores=[{"diameter_mm": 50.0}])
        m = make_model()   # no holes at all
        result = self.engine.compare(d, m)

        assert result["primary_bore"] is None


# ---------------------------------------------------------------------------
# Hole count comparison
# ---------------------------------------------------------------------------


class TestHoleCountComparison:
    engine = ComparisonEngine()

    def test_pass_small_diff(self):
        """3-hole difference (≤5) → pass."""
        d = make_drawing(hole_features=[{"quantity": 10}])
        m = make_model(total_holes=13)
        result = self.engine.compare(d, m)

        hc = result["hole_count"]
        assert hc is not None
        assert hc["status"] == "pass"
        assert hc["difference"] == 3

    def test_info_large_diff(self):
        """76-hole difference (422%) → info, NOT mismatch."""
        d = make_drawing(hole_features=[
            {"quantity": 10},
            {"quantity": 8},
        ])
        m = make_model(total_holes=94)
        result = self.engine.compare(d, m)

        hc = result["hole_count"]
        assert hc["status"] == "info"
        assert hc["2d_count"] == 18
        assert hc["3d_count"] == 94

    def test_no_hole_data_returns_none(self):
        """No hole data on either side → None."""
        d = make_drawing()   # no hole_features
        m = make_model()     # no total_count
        result = self.engine.compare(d, m)

        assert result["hole_count"] is None


# ---------------------------------------------------------------------------
# Metadata
# ---------------------------------------------------------------------------


class TestMetadata:
    engine = ComparisonEngine()

    def test_metadata_extracted(self):
        d = make_drawing(
            part_name="GL Charge Air Body",
            material="Aluminium BS EN 1706",
            part_number="GL42",
        )
        result = self.engine.compare(d, {})

        meta = result["metadata"]
        assert meta["part_name"] == "GL Charge Air Body"
        assert meta["material"] == "Aluminium BS EN 1706"
        assert meta["part_number"] == "GL42"

    def test_missing_metadata_is_empty_dict(self):
        result = self.engine.compare({}, {})
        assert result["metadata"] == {}


# ---------------------------------------------------------------------------
# Summary & overall status
# ---------------------------------------------------------------------------


class TestSummary:
    engine = ComparisonEngine()

    def test_summary_counts(self):
        d = make_drawing(length=362.0, width=272.0, height=130.0)
        m = make_model(length=362.01, width=225.4, height=130.5)
        result = self.engine.compare(d, m)

        s = result["summary"]
        assert s["dimensions_compared"] == 3
        assert s["pass"] == 2
        assert s["mismatch"] == 1
        assert "mismatch" in s["message"].lower()
        assert "extreme_mismatches" in s   # new field always present

    def test_summary_no_data(self):
        result = self.engine.compare({}, {})
        s = result["summary"]
        assert s["dimensions_compared"] == 0
        assert "insufficient" in s["message"].lower()
        assert s["extreme_mismatches"] == 0

    def test_confidence_high_for_three_dims(self):
        d = make_drawing(length=100.0, width=100.0, height=100.0)
        m = make_model(length=100.0, width=100.0, height=100.0)
        result = self.engine.compare(d, m)
        assert result["summary"]["confidence"] == "high"


# ---------------------------------------------------------------------------
# Axis-agnostic matching
# ---------------------------------------------------------------------------


class TestAxisAgnosticMatching:
    engine = ComparisonEngine()

    def test_rotated_90_degrees_all_pass(self):
        """
        3D model has length and height swapped vs. the 2D drawing.
        Axis-agnostic matching should correctly pair 362↔362, 272↔272, 130↔130
        and produce all-pass despite mismatched axis labels.
        """
        d = make_drawing(length=362.0, width=272.0, height=130.0)
        m = make_model(length=130.0, width=272.0, height=362.0)  # length↔height swapped
        result = self.engine.compare(d, m)

        assert result["status"] == "pass"
        assert len(result["envelope"]) == 3
        assert all(c["status"] == "pass" for c in result["envelope"])

        # At least one cross-axis pair should have been made
        cross_axis = [c for c in result["envelope"] if not c["axis_aligned"]]
        assert len(cross_axis) >= 2  # length↔height and height↔length both cross

    def test_extreme_mismatch_flagged_in_summary(self):
        """
        One 3D dimension is >100% off from any 2D dimension — must appear in
        extreme_mismatches and trigger a CRITICAL summary message.
        """
        d = make_drawing(length=362.0, width=272.0, height=130.0)
        # 3D has a 925mm dimension that can't reasonably map to any 2D value
        m = make_model(length=925.0, width=225.4, height=362.0)
        result = self.engine.compare(d, m)

        s = result["summary"]
        assert s["extreme_mismatches"] >= 1
        assert "CRITICAL" in s["message"]

    def test_axis_aligned_flag_true_when_labels_match(self):
        """axis_aligned=True when the greedy match produces same-axis pairs."""
        d = make_drawing(length=100.0, width=50.0, height=30.0)
        m = make_model(length=101.0, width=50.5, height=30.2)
        result = self.engine.compare(d, m)

        # All pairs should be same-axis (values are distinct so greedy picks correctly)
        assert all(c["axis_aligned"] is True for c in result["envelope"])

    def test_actual_data_scenario(self):
        """
        Reproduces the exact failure case from production data:
          2D: L=362, W=272, H=130
          3D: L=925, W=225, H=362
        Expects: 362↔362 pass, two mismatches, at least one extreme.
        """
        d = make_drawing(length=362.0, width=272.0, height=130.0)
        m = make_model(length=925.3, width=225.4, height=362.0)
        result = self.engine.compare(d, m)

        envelope = result["envelope"]
        assert len(envelope) == 3

        # 362mm (2D length) should find 362mm (3D height) — nearly perfect
        best_match = min(envelope, key=lambda c: c["deviation_mm"])
        assert best_match["status"] == "pass"
        assert best_match["2d_value_mm"] == 362.0
        assert abs(best_match["3d_value_mm"] - 362.0) < 1.0

        # Overall still mismatch because of >100% deviation on remaining dim
        assert result["status"] == "mismatch"
        assert result["summary"]["extreme_mismatches"] >= 1


# ---------------------------------------------------------------------------
# Error robustness
# ---------------------------------------------------------------------------


class TestRobustness:
    engine = ComparisonEngine()

    def test_completely_empty_inputs(self):
        """Fully empty dicts must not raise."""
        result = self.engine.compare({}, {})
        assert "status" in result
        assert result["status"] in ("no_data", "pass", "warning", "mismatch", "error")

    def test_null_envelope_values(self):
        """None values inside part_envelope must be skipped gracefully."""
        d = {"part_envelope": {"overall_length_mm": None, "overall_width_mm": 100.0}}
        m = make_model(length=95.0, width=103.0)
        result = self.engine.compare(d, m)

        dims = [c["dimension"] for c in result["envelope"]]
        assert "length" not in dims   # None was skipped
        assert "width" in dims

    def test_string_numeric_values(self):
        """String-typed numeric values (e.g. from JSON) should be cast to float."""
        d = {"part_envelope": {"overall_length_mm": "200"}}
        m = {"geometry": {"bounding_box_mm": {"length": "201"}}}
        result = self.engine.compare(d, m)

        assert result["envelope"][0]["status"] == "pass"

    def test_real_service_nested_structure(self):
        """
        The 2D service wraps everything inside a 'part_summary' key.
        The engine must unwrap it and compare correctly.
        """
        drawing_2d = {
            "job_id": "abc123",
            "part_summary": {
                "part_envelope": {
                    "overall_length_mm": 362,
                    "overall_width_mm": 272,
                    "overall_height_mm": 130,
                },
                "primary_bores": [
                    {"diameter_mm": 163, "quantity": 2}
                ],
                "hole_features": [
                    {"quantity": 2},
                    {"quantity": 4},
                    {"quantity": 4},
                    {"quantity": 2},
                ],
                "drawing_metadata": {
                    "part_name": "GL Charge Air Body",
                    "material": "Aluminiuim BS EN 1706 EN AC-44100",
                    "part_number": "Patt No. GL42",
                },
            },
        }
        model_3d = make_model(
            length=362.01, width=225.4, height=362.0,
            total_holes=94,
            size_dist={"163.0": 2, "166.0": 1, "146.0": 4, "6.0": 42},
        )

        result = self.engine.compare(drawing_2d, model_3d)

        # Envelope should be populated — previously returned no_data
        assert result["status"] != "no_data"
        assert len(result["envelope"]) == 3

        # The best-matched dimension should be 362mm ↔ 362.0mm → pass
        # (axis-agnostic: could be labeled "length" or "length (2D) ↔ height (3D)")
        best = min(result["envelope"], key=lambda c: c["deviation_mm"])
        assert best["2d_value_mm"] == 362.0
        assert best["status"] == "pass"

        # Metadata should be extracted
        assert result["metadata"]["part_name"] == "GL Charge Air Body"

        # Bore should be compared
        assert result["primary_bore"] is not None
        assert result["primary_bore"]["status"] == "pass"
