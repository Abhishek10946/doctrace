"""Font statistics used to separate headings from body text.

The body size is the character-weighted modal span size; any size
meaningfully above it forms a descending ladder of heading tiers that maps
directly onto heading levels when explicit numbering is absent.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

_HEADING_MIN_RATIO = 1.12
_HEADING_MIN_DELTA = 1.2
_MAX_TIERS = 4


def _round_half(value: float) -> float:
    return round(value * 2) / 2


@dataclass(slots=True)
class FontProfile:
    """Aggregate font statistics for a document."""

    body_size: float
    heading_sizes: list[float] = field(default_factory=list)  # descending

    def is_heading_size(self, size: float) -> bool:
        size = _round_half(size)
        return size > self.body_size and (
            size >= self.body_size + _HEADING_MIN_DELTA
            or size >= self.body_size * _HEADING_MIN_RATIO
        )

    def level_for_size(self, size: float) -> int:
        """Map a span size to a heading level (1 = largest tier)."""
        size = _round_half(size)
        for idx, tier in enumerate(self.heading_sizes, start=1):
            if size >= tier - 0.25:
                return idx
        return len(self.heading_sizes) + 1 if self.heading_sizes else 1

    def to_dict(self) -> dict[str, object]:
        return {"body_size": self.body_size, "heading_sizes": self.heading_sizes}


def build_font_profile(size_char_counts: Counter[float]) -> FontProfile:
    """Build a :class:`FontProfile` from ``{rounded_size: char_count}``.

    Args:
        size_char_counts: Character counts keyed by half-point-rounded size.

    Returns:
        Profile with the modal body size and up to four heading tiers.
    """
    if not size_char_counts:
        return FontProfile(body_size=10.0)
    body_size, _ = max(size_char_counts.items(), key=lambda kv: (kv[1], -kv[0]))
    profile = FontProfile(body_size=body_size)
    candidates = sorted(
        (s for s in size_char_counts if profile.is_heading_size(s)), reverse=True
    )
    profile.heading_sizes = candidates[:_MAX_TIERS]
    return profile
