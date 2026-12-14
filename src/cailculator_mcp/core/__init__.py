"""
CAILculator core: Cayley-Dickson and Clifford algebra arithmetic and zero divisors.
"""

from .canonical_six import get_canonical_six, get_pattern_metadata
from .bilateral_collapse import verify_bilateral_collapse
from .clifford_element import CliffordElement

__all__ = [
    'get_canonical_six',
    'get_pattern_metadata',
    'verify_bilateral_collapse',
    'CliffordElement',
]
