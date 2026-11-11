"""Stage 3 of 9: map parsed X12 and directory data to FHIR R4 resources. Entry point: map_to_fhir."""

from src.stage3_map.mapper import map_to_fhir

__all__ = ["map_to_fhir"]
