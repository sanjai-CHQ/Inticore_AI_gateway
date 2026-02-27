"""
Estimation Data Engine.

Combines 2D drawing data, 3D model data, and document data into two clean
flat objects:

  mandatory_data  — part identity + geometry (2D + 3D sourced)
  document_data   — specification / quality requirements (document service sourced)
"""
import logging
from typing import Any, Dict, Optional

logger = logging.getLogger("estimation_engine")


class EstimationEngine:
    """Build mandatory_data and document_data from a matched 2D+3D+document set."""

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def build(
        self,
        drawing_2d: Dict[str, Any],
        model_3d: Dict[str, Any],
        comparison: Optional[Dict[str, Any]] = None,
        document: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Build and return a dict with two keys: mandatory_data and document_data.

        Args:
            drawing_2d  : raw ``data`` dict from the 2D extractor FileResult.
            model_3d    : raw ``data`` dict from the 3D extractor FileResult.
            comparison  : optional comparison_result dict from ComparisonEngine.
            document    : optional raw ``data`` dict from the document extractor FileResult.

        Never raises — exceptions are caught and surfaced in the result.
        """
        logger.info("Building mandatory_data and document_data")
        try:
            # Unwrap the 2D service's part_summary nesting
            ps = drawing_2d.get("part_summary") or drawing_2d

            result = {
                "mandatory_data": self._build_mandatory_data(ps, model_3d, comparison),
                "document_data":  self._build_document_data(document),
            }
            logger.info("Estimation data built successfully")
            return result

        except Exception as exc:  # pylint: disable=broad-except
            logger.error("EstimationEngine error: %s", exc, exc_info=True)
            return {"error": str(exc)}

    # ------------------------------------------------------------------
    # mandatory_data builder
    # ------------------------------------------------------------------

    def _build_mandatory_data(
        self,
        ps: Dict[str, Any],
        model_3d: Dict[str, Any],
        comparison: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        meta     = ps.get("drawing_metadata") or {}
        casting  = ps.get("casting_information") or {}
        envelope = ps.get("part_envelope") or {}
        wt       = ps.get("wall_thickness") or {}
        geo      = (model_3d.get("geometry") or {})
        bbox     = geo.get("bounding_box_mm") or {}
        mfg      = model_3d.get("manufacturing") or {}

        # Resolve full part number from general notes first
        full_pn = None
        for note in (ps.get("general_notes") or []):
            if "full part number" in note.lower():
                full_pn = note.split("Full Part Number")[-1].strip(" -").strip()
                break

        # Resolve machined weight
        weight_raw = meta.get("machined_weight_kg")
        try:
            material_weight = float(weight_raw) if weight_raw is not None else None
        except (ValueError, TypeError):
            material_weight = None

        # Comparison summary logic
        comparison_summary: Dict[str, Any] = {}
        if comparison:
            # Extract detailed envelope comparisons
            env = comparison.get("envelope") or []
            detailed_dimensions = []
            for item in env:
                detailed_dimensions.append({
                    "dimension": item.get("dimension"),
                    "status": item.get("status")
                })
            
            # Extract primary bore status
            pb = comparison.get("primary_bore") or {}
            
            comparison_summary = {
                "detailed_dimensions": detailed_dimensions,
                "primary_bore": {
                    "status": pb.get("status")
                },
                "final_status": comparison.get("status", "unknown")
            }

        return {
            "Part_name":             meta.get("part_name"),
            "Part_number":           full_pn or meta.get("part_number"),
            "drawing-number":        meta.get("drawing_number"),
            "Pattern_number":        casting.get("pattern_number") or meta.get("part_number"),
            "quantity":              None,
            "drawing_date":          meta.get("date"),
            "drawn-by":              meta.get("drawn_by"),
            "material_name":         (meta.get("material") or "").split(" ")[0] or None,
            "material-standard":     meta.get("specification") or None,
            "part-length":           envelope.get("overall_length_mm"),
            "Part-length-tolerance": envelope.get("overall_length_tolerance"),
            "part-width":            envelope.get("overall_width_mm"),
            "part-width-tolerance":  envelope.get("overall_width_tolerance"),
            "part-height":           envelope.get("overall_height_mm"),
            "part-height-tolerance": envelope.get("overall_height_tolerance"),
            "Volume":                self._r(geo.get("volume_mm3"), 2),
            "Surface_area":          self._r(geo.get("surface_area_mm2"), 2),
            "material-weight":       material_weight,
            "is-casting":            casting.get("is_casting", False),
            "wall_thickness":        wt.get("nominal_mm") if wt else None,
            "casting_standard":      casting.get("casting_standard"),
            "machining_process":     mfg.get("suggested_process"),
            "boundingbox-length":    self._r(bbox.get("length")),
            "boundingbox-width":     self._r(bbox.get("width")),
            "boundingbox-height":    self._r(bbox.get("height")),
        }

    # ------------------------------------------------------------------
    # document_data builder
    # ------------------------------------------------------------------

    def _build_document_data(
        self,
        document: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        Build document_data from the document extractor result.
        All fields default to null / false / [] when no document is available.
        """
        d = document or {}

        casting           = d.get("casting") or {}
        material          = d.get("material") or {}
        core              = d.get("core") or {}
        heat_treatment    = d.get("heat_treatment") or {}
        shot_blasting     = d.get("shot_blasting") or {}
        surface_treatment = d.get("surface_treatment") or {}
        machining         = d.get("machining") or {}
        inspection        = d.get("inspection_and_testing") or {}
        rejection         = d.get("rejection") or {}
        production        = d.get("production_volume") or {}
        packing           = d.get("packing") or {}
        inventory         = d.get("inventory") or {}

        return {
            "casting_required":           casting.get("casting_required"),
            "casting_method":             casting.get("casting_method"),
            "number_of_cavities":         casting.get("number_of_cavities"),
            "material_specified":         material.get("material_specified"),
            "material_grade":             material.get("material_grade"),
            "core_required":              core.get("core_required"),
            "core_type":                  core.get("core_type"),
            "core_weight":                core.get("core_weight"),
            "heat_treatment_required":    heat_treatment.get("heat_treatment_required"),
            "heat_treatment_type":        heat_treatment.get("heat_treatment_type"),
            "shot_blasting": {
                "shot_blasting_required": shot_blasting.get("shot_blasting_required"),
            },
            "surface_treatment": {
                "surface_treatment_required": surface_treatment.get("surface_treatment_required") or [],
                "anodizing_type":            surface_treatment.get("anodizing_type"),
                "surface_area_specified":    surface_treatment.get("surface_area_specified", False),
                "other_surface_treatments": surface_treatment.get("other_surface_treatments") or [],
            },
            "machining_required":         machining.get("machining_required"),
            "machining_notes":            machining.get("machining_notes"),
            "tight_tolerance_specified":  machining.get("tight_tolerance_specified"),
            "inspection_and_testing": {
                "inspection_and_testing_required": inspection.get("inspection_and_testing_required") or [],
                "inspection_frequency":           inspection.get("inspection_frequency"),
                "inspection_sampling_percentage": inspection.get("inspection_sampling_percentage"),
                "inspection_100_percent":         inspection.get("inspection_100_percent"),
                "inspection_sampling_details":    inspection.get("inspection_sampling_details") or [],
                "other_methods":                  inspection.get("other_methods") or [],
            },
            "criticality_level":          rejection.get("criticality_level"),
            "batch_size":                 production.get("batch_size"),
            "estimated_annual_usage_eau": production.get("estimated_annual_usage_eau"),
            "packing": {
                "special_packing_required":    packing.get("special_packing_required"),
                "pallet_dimensions_specified": packing.get("pallet_dimensions_specified"),
                "max_pallet_load_kg":          packing.get("max_pallet_load_kg"),
                "export_compliance_required":  packing.get("export_compliance_required"),
                "ispm15_required":             packing.get("ispm15_required"),
                "special_labeling_required":   packing.get("special_labeling_required"),
                "other_methods":               packing.get("other_methods") or [],
            },
            "inventory_holding_months":   inventory.get("inventory_holding_months"),
        }

    # ------------------------------------------------------------------
    # Utility
    # ------------------------------------------------------------------

    @staticmethod
    def _r(value: Any, decimals: int = 4) -> Optional[float]:
        """Safe round — returns None if value is None or non-numeric."""
        if value is None:
            return None
        try:
            return round(float(value), decimals)
        except (ValueError, TypeError):
            return None
