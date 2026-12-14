"""
Hypercomplex elements in two frameworks: Cayley-Dickson (the `hypercomplex` library,
16D to 256D) and positive-signature Clifford algebras (core/clifford_element.py).
Exact zero-divisor search lives in core/zero_divisors.py.
"""

import math
from typing import List

from hypercomplex import Sedenion, Pathion, Chingon, CD128, CD256

__all__ = ['Sedenion', 'Pathion', 'Chingon', 'CD128', 'CD256', 'create_hypercomplex', 'CD_CLASSES']

CD_CLASSES = {16: Sedenion, 32: Pathion, 64: Chingon, 128: CD128, 256: CD256}


def create_hypercomplex(dimension: int, coefficients: List[float], framework: str = "cayley-dickson"):
    """An element of the given dimension (16, 32, 64, 128 or 256) in 'cayley-dickson' or 'clifford'."""
    if framework == "clifford":
        # Imported here: core/__init__ imports bilateral_collapse, which imports this module.
        from .core.clifford_element import CliffordElement
        n = int(math.log2(dimension))
        if 2 ** n != dimension:
            raise ValueError(f"Clifford multivector dimension {dimension} must be a power of 2")
        return CliffordElement(n=n, coeffs=list(coefficients))
    if framework != "cayley-dickson":
        raise ValueError(f"framework must be 'cayley-dickson' or 'clifford', got {framework!r}")
    if dimension not in CD_CLASSES:
        raise ValueError(f"Unsupported dimension {dimension}; use one of {sorted(CD_CLASSES)}.")
    return CD_CLASSES[dimension](*coefficients)
