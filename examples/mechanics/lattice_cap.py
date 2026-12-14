"""A generated lattice over the size cap is refused before any work starts.

A triangulated lattice of 500 by 500 nodes would expand to far more than 580,400 bonds (about 2 GiB of working memory).

    python lattice_cap.py
"""

import samya

big = samya.Lattice(
    "too-big", samya.LatticeKind.TRIANGULATED, 500, 500, stiffness=100.0, supports="perimeter"
)
try:
    samya.build_lattice(big)
except samya.ValidationError as err:
    print(err.code, err.path)
    print(err.message)
