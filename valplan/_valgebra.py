"""Every valgebra name the package uses, and the recipes it composes from them.

Nothing else in the package imports valgebra: a valgebra release that renames or moves
a name is one file's edit here, and a test holds the boundary. The names come from the
``valgebra`` package, whose ``__all__`` is the supported surface, never from the
extension module underneath it.

valgebra ships the minimal Boolean algebra and leaves the derived forms to be composed;
the ones this package needs are written once, below, as the recipes of valgebra's own
documentation (`docs/guides/algebra.md`, "Composition recipes"). A schema is compiled by
valgebra-jsonschema, so the package composes only what it asks of the sets it is given.
"""

from valgebra import ValidationError, Validator, complement, intersection, nothing

__all__ = [
    "NOT_BOOL",
    "ValidationError",
    "Validator",
    "complement",
    "intersection",
    "nothing",
]

#: Every value but a `bool`, which subclasses `int` and so lies inside a bare `int`.
NOT_BOOL = complement(bool)
