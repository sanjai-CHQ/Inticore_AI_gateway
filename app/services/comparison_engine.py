"""
2D-3D Comparison Engine.

Compares extracted data from a 2D engineering drawing against a 3D CAD model.
Designed to be forgiving: tolerances are generous, missing data is handled
gracefully, and results are informational rather than pass/fail verdicts.
"""
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("comparison_engine")


class ComparisonEngine:
    """Compare a 2D drawing extraction result with a 3D model extraction result."""

    # -----------------------------------------------------------------------
    # Public API
    # -----------------------------------------------------------------------

    def compare(self, drawing_2d: Dict[str, Any], model_3d: Dict[str, Any]) -> Dict[str, Any]:
        """
        Run the full comparison and return a structured result dict.

        Never raises — all exceptions are caught and returned in the result.

        Args:
            drawing_2d: The ``data`` dict from the 2D extractor's FileResult.
            model_3d:   The ``data`` dict from the 3D extractor's FileResult.

        Returns:
            Dict with keys: status, envelope, primary_bore, hole_count,
            metadata, summary.
        """
        logger.info("Starting 2D-3D comparison")
        try:
            # The 2D service nests its fields inside a "part_summary" key.
            # Fall back to the raw dict if that key is absent (e.g. in unit tests).
            drawing_data = drawing_2d.get("part_summary") or drawing_2d

            envelope = self._compare_envelope(drawing_data, model_3d)
            primary_bore = self._compare_primary_bore(drawing_data, model_3d)
            hole_count = self._compare_hole_count(drawing_data, model_3d)
            metadata = self._compare_metadata(drawing_data)
            overall_status = self._determine_overall_status(envelope)
            summary = self._generate_summary(envelope, overall_status)

            logger.info(
                "Comparison complete — envelope dims: %d, bore: %s, overall: %s",
                len(envelope),
                "yes" if primary_bore else "no",
                overall_status,
            )

            return {
                "status": overall_status,
                "envelope": envelope,
                "primary_bore": primary_bore,
                "hole_count": hole_count,
                "metadata": metadata,
                "summary": summary,
            }

        except Exception as exc:  # pylint: disable=broad-except
            logger.error("Comparison error: %s", exc, exc_info=True)
            return {
                "status": "error",
                "error": str(exc),
            }

    # -----------------------------------------------------------------------
    # Private helpers
    # -----------------------------------------------------------------------

    def _compare_envelope(
        self,
        drawing_2d: Dict[str, Any],
        model_3d: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """
        Compare overall bounding-box dimensions using axis-agnostic matching.

        CAD models are often oriented differently in 3D space than engineering
        drawings annotate them. A greedy closest-magnitude algorithm is used:
        each 2D dimension is paired with the closest unmatched 3D dimension,
        regardless of axis labels (length/width/height).

        Tolerance logic (whichever is more forgiving wins):
          - pass         : deviation ≤ 5%  OR ≤ 5 mm
          - warning      : deviation ≤ 10% OR ≤ 10 mm
          - almost_match : deviation ≤ 25% OR ≤ 30 mm  (acceptable, not a failure)
          - mismatch     : exceeds both thresholds above
        """
        envelope_2d = drawing_2d.get("part_envelope") or {}
        bbox_3d = (model_3d.get("geometry") or {}).get("bounding_box_mm") or {}

        # Build labelled dimension lists
        dims_2d: List[Dict[str, Any]] = []
        for label, key in [
            ("length", "overall_length_mm"),
            ("width",  "overall_width_mm"),
            ("height", "overall_height_mm"),
        ]:
            raw = envelope_2d.get(key)
            if raw is None:
                continue
            try:
                value = float(raw)
            except (ValueError, TypeError):
                logger.warning("Invalid 2D %s value: %r — skipping", label, raw)
                continue
            if value <= 0:
                logger.info("Skipping 2D %s — value ≤ 0", label)
                continue
            dims_2d.append({"label": label, "value": value})

        dims_3d: List[Dict[str, Any]] = []
        for label, key in [
            ("length", "length"),
            ("width",  "width"),
            ("height", "height"),
        ]:
            raw = bbox_3d.get(key)
            if raw is None:
                continue
            try:
                value = float(raw)
            except (ValueError, TypeError):
                logger.warning("Invalid 3D %s value: %r — skipping", label, raw)
                continue
            dims_3d.append({"label": label, "value": value})

        if not dims_2d or not dims_3d:
            logger.info(
                "Insufficient dimensions for envelope comparison (2D=%d, 3D=%d)",
                len(dims_2d), len(dims_3d),
            )
            return []

        logger.info(
            "Envelope 2D: %s | 3D: %s",
            [(d["label"], d["value"]) for d in dims_2d],
            [(d["label"], d["value"]) for d in dims_3d],
        )

        # Greedy axis-agnostic matching:
        # For each 2D dimension (in order), pick the closest unmatched 3D dimension.
        available_3d = list(dims_3d)  # mutable copy
        results: List[Dict[str, Any]] = []

        for dim_2d in dims_2d:
            nominal = dim_2d["value"]
            label_2d = dim_2d["label"]

            if not available_3d:
                logger.warning("No 3D dimensions left to match for 2D %s", label_2d)
                break

            # Pick the 3D dimension whose value is numerically closest
            best = min(available_3d, key=lambda d: abs(d["value"] - nominal))
            available_3d.remove(best)

            measured = best["value"]
            label_3d = best["label"]
            axis_match = label_2d == label_3d

            deviation_mm = abs(measured - nominal)
            deviation_pct = abs((measured - nominal) / nominal * 100)

            if deviation_pct <= 5 or deviation_mm <= 5:
                status = "pass"
            elif deviation_pct <= 10 or deviation_mm <= 10:
                status = "warning"
            elif deviation_pct <= 25 or deviation_mm <= 30:
                status = "almost_match"
            else:
                status = "mismatch"

            # Build a human-readable dimension label
            if axis_match:
                dim_label = label_2d
            else:
                dim_label = f"{label_2d} (2D) ↔ {label_3d} (3D)"

            logger.info(
                "Matched: 2D %s (%.2f mm) ↔ 3D %s (%.2f mm) | dev=%.2f mm / %.2f%% → %s",
                label_2d, nominal, label_3d, measured, deviation_mm, deviation_pct, status,
            )

            results.append({
                "dimension": dim_label,
                "2d_value_mm": round(nominal, 4),
                "3d_value_mm": round(measured, 4),
                "deviation_mm": round(deviation_mm, 4),
                "deviation_pct": round(deviation_pct, 4),
                "status": status,
                "axis_aligned": axis_match,
            })

        return results


    def _compare_primary_bore(
        self,
        drawing_2d: Dict[str, Any],
        model_3d: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        Compare the first primary bore diameter from 2D with the closest
        matching hole diameter in the 3D size_distribution.

        Tolerance:
          - pass    : deviation ≤ 10%
          - warning : deviation ≤ 20%
          - mismatch: exceeds 20%
        """
        primary_bores = drawing_2d.get("primary_bores") or []
        if not primary_bores:
            logger.info("No primary bores in 2D — skipping bore comparison")
            return None

        bore_2d_raw = primary_bores[0].get("diameter_mm") if isinstance(primary_bores[0], dict) else None
        if bore_2d_raw is None:
            logger.info("Primary bore missing diameter_mm — skipping")
            return None

        bore_2d = float(bore_2d_raw)

        size_distribution = (model_3d.get("holes") or {}).get("size_distribution") or {}
        if not size_distribution:
            logger.info("No 3D size_distribution — skipping bore comparison")
            return None

        # Find the closest diameter key in size_distribution
        closest_key = min(size_distribution.keys(), key=lambda k: abs(float(k) - bore_2d))
        bore_3d = float(closest_key)

        deviation_mm = abs(bore_3d - bore_2d)
        deviation_pct = abs((bore_3d - bore_2d) / bore_2d * 100) if bore_2d > 0 else 0

        if deviation_pct <= 10:
            status = "pass"
        elif deviation_pct <= 20:
            status = "warning"
        else:
            status = "mismatch"

        logger.info(
            "Primary bore: 2D=%.2f mm, 3D closest=%.2f mm, dev=%.2f mm (%.2f%%) → %s",
            bore_2d, bore_3d, deviation_mm, deviation_pct, status,
        )

        return {
            "2d_diameter_mm": round(bore_2d, 4),
            "3d_diameter_mm": round(bore_3d, 4),
            "deviation_mm": round(deviation_mm, 4),
            "deviation_pct": round(deviation_pct, 4),
            "status": status,
        }

    def _compare_hole_count(
        self,
        drawing_2d: Dict[str, Any],
        model_3d: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        Compare total hole count between 2D annotations and 3D detection.

        Very loose tolerance (3D always over-detects):
          - pass : |diff| ≤ 5  OR diff% ≤ 50%
          - info : exceeds both (expected behaviour — not an error)

        Status is NEVER "mismatch" for hole count.
        """
        hole_features = drawing_2d.get("hole_features") or []
        count_3d_raw = (model_3d.get("holes") or {}).get("total_count")

        if not hole_features and count_3d_raw is None:
            logger.info("No hole data in either source — skipping hole count")
            return None

        count_2d = 0
        for feature in hole_features:
            if isinstance(feature, dict):
                qty = feature.get("quantity") or 0
                count_2d += int(qty)

        count_3d = int(count_3d_raw) if count_3d_raw is not None else 0

        if count_2d == 0 and count_3d == 0:
            return None

        diff = abs(count_3d - count_2d)
        diff_pct = (diff / count_2d * 100) if count_2d > 0 else 0

        status = "pass" if (diff <= 5 or diff_pct <= 50) else "info"

        logger.info(
            "Hole count: 2D=%d, 3D=%d, diff=%d (%.1f%%) → %s",
            count_2d, count_3d, diff, diff_pct, status,
        )

        return {
            "2d_count": count_2d,
            "3d_count": count_3d,
            "difference": diff,
            "status": status,
        }

    def _compare_metadata(self, drawing_2d: Dict[str, Any]) -> Dict[str, Any]:
        """
        Extract display-only metadata from the 2D drawing.
        No comparison is made — 3D models don't carry this information.
        """
        meta = drawing_2d.get("drawing_metadata") or {}
        result: Dict[str, Any] = {}

        for field in ("part_name", "material", "part_number"):
            value = meta.get(field)
            if value is not None:
                result[field] = value

        return result

    def _determine_overall_status(self, envelope: List[Dict[str, Any]]) -> str:
        """
        Determine the overall comparison status from envelope results only.

        Returns: "pass" | "warning" | "almost_match" | "mismatch" | "no_data"
        "almost_match" is treated as acceptable and does NOT escalate to "mismatch".
        """
        if not envelope:
            return "no_data"

        statuses = [comp["status"] for comp in envelope]

        if "mismatch" in statuses:
            return "mismatch"
        if "warning" in statuses:
            return "warning"
        if "almost_match" in statuses:
            return "almost_match"
        return "pass"

    def _generate_summary(
        self,
        envelope: List[Dict[str, Any]],
        overall_status: str,
    ) -> Dict[str, Any]:
        """Build a human-readable summary dict from envelope comparison results."""
        if not envelope:
            return {
                "message": "Insufficient data for dimensional comparison",
                "confidence": "low",
                "dimensions_compared": 0,
                "pass": 0,
                "almost_match": 0,
                "warning": 0,
                "mismatch": 0,
                "extreme_mismatches": 0,
            }

        counts: Dict[str, int] = {"pass": 0, "almost_match": 0, "warning": 0, "mismatch": 0}
        for comp in envelope:
            s = comp["status"]
            if s in counts:
                counts[s] += 1

        # Extreme mismatch = >100% deviation. Typically indicates wrong file,
        # assembly vs single part, or model with extended stock/fixture geometry.
        extreme = [c for c in envelope if c.get("deviation_pct", 0) > 100]

        n = len(envelope)
        confidence = "high" if n >= 3 else ("medium" if n == 2 else "low")

        if extreme:
            dims = ", ".join(c["dimension"] for c in extreme)
            message = (
                f"CRITICAL: Extreme dimensional mismatch in {len(extreme)} dimension(s) "
                f"({dims}). Possible causes: wrong STEP file uploaded, assembly vs single "
                f"part, or model contains extended fixture geometry. Please verify."
            )
        elif overall_status == "mismatch":
            message = (
                f"Dimensional mismatch detected in {counts['mismatch']} dimension(s). "
                f"Review flagged dimensions."
            )
        elif overall_status == "almost_match":
            message = (
                f"{counts['almost_match']} dimension(s) are an almost match — deviation is "
                f"comparably small and within the acceptable tolerance range. No action required."
            )
        elif overall_status == "warning":
            message = (
                f"Minor deviations in {counts['warning']} dimension(s) — within acceptable "
                f"tolerance range but review is recommended."
            )
        else:
            message = (
                f"3D model matches drawing specifications within tolerance "
                f"({n}/{n} dimensions verified)."
            )

        return {
            "message": message,
            "confidence": confidence,
            "dimensions_compared": n,
            "pass": counts["pass"],
            "almost_match": counts["almost_match"],
            "warning": counts["warning"],
            "mismatch": counts["mismatch"],
            "extreme_mismatches": len(extreme),
        }

