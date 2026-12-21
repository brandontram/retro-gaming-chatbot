from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class IngestReport:
    indexed: list[str] = field(default_factory=list)
    failed_manuals: dict[str, str] = field(default_factory=dict)
    failed_pages: dict[str, list[int]] = field(default_factory=dict)
    ocr_pages: dict[str, list[int]] = field(default_factory=dict)
