"""Many single-route capacity problems in one call, read column-wise.

``allocate_capacity_many`` crosses into the Rust core once for the whole batch, solves the rows in parallel and
returns a :class:`CapacityBatch`. Its ``status_codes``, ``recovered`` and ``unmet`` are zero-copy
:class:`memoryview` columns over the core's output: no Python object is built per number until you index one.

Row ``i`` stands for the model and scenario :meth:`CapacityBatch.documents` returns. With ``seal=True`` (the
default) every row also carries its sealed ``samya.allocation-result/1``, byte-identical to what
:func:`samya.allocate_capacity` returns for those documents. ``seal=False`` is the explicitly unsealed bulk mode:
no digest is computed; :meth:`CapacityBatch.result` still seals any single row on request.
"""

from __future__ import annotations

import array
import bisect
import itertools
import json
import sys
from collections.abc import Sequence
from typing import Any, TypeAlias

from samya import _native
from samya._bridge import call_sealed_text
from samya._common import converted, encode_json
from samya.capacity import (
    AllocationResult,
    AllocationStatus,
    CapacityModel,
    OutageScenario,
    Resource,
    Route,
    allocate_capacity,
)
from samya.errors import error_from_payload

__all__ = ["NULL", "CapacityBatch", "allocate_capacity_many"]

#: Value of an unknown quantity in a packed column.
NULL = -1

#: Columns may be lists (``None`` for unknown), packed little-endian int64 ``bytes``, or ``array('q')``.
# String aliases: ``array.array[int]`` is not subscriptable at runtime before Python 3.12.
IntColumn: TypeAlias = "Sequence[int | None] | bytes | bytearray | memoryview | array.array[int]"
BoolColumn: TypeAlias = "Sequence[bool] | bytes | bytearray"

_CODES = (AllocationStatus.COMPLETE, AllocationStatus.PARTIAL, AllocationStatus.UNKNOWN)


def _int_column(col: Any) -> bytes | list[Any]:
    if isinstance(col, bytes):
        return col
    if isinstance(col, array.array) and col.typecode == "q":
        if sys.byteorder == "little":
            return col.tobytes()
        swapped = array.array("q", col)  # pragma: no cover - big-endian hosts only
        swapped.byteswap()  # pragma: no cover
        return swapped.tobytes()  # pragma: no cover
    if isinstance(col, (bytearray, memoryview)):
        return bytes(col)
    return col if isinstance(col, list) else list(col)


def _bool_column(col: Any) -> bytes | list[Any]:
    if isinstance(col, (bytes, bytearray)):
        return bytes(col)
    return col if isinstance(col, list) else list(col)


def _ints(raw: bytes, code: str) -> memoryview[int]:
    view: memoryview[int] = memoryview(raw).cast(code)  # type: ignore[call-overload]
    if sys.byteorder == "little":
        return view
    swapped = array.array(code, raw)  # pragma: no cover - big-endian hosts only
    swapped.byteswap()  # pragma: no cover
    return memoryview(swapped)  # pragma: no cover


def _unpack(col: bytes | list[Any], i: int) -> Any:
    if isinstance(col, bytes):
        return int.from_bytes(col[8 * i : 8 * i + 8], "little", signed=True)
    return col[i]


class CapacityBatch:
    """Column-wise results of :func:`allocate_capacity_many`."""

    def __init__(
        self,
        header: dict[str, Any],
        columns: tuple[bytes, bytes, bytes],
        sealed: tuple[list[bytes] | bytes, bytes] | None,
        inputs: dict[str, Any],
    ) -> None:
        self.header = header
        self.status_codes: memoryview = memoryview(columns[0])
        """Status code per row (index into :attr:`STATUS`)."""
        self.recovered: memoryview = _ints(columns[1], "q")
        """Recovered per row; ``-1`` when unknown."""
        self.unmet: memoryview = _ints(columns[2], "q")
        """Unmet per row; ``-1`` when unknown."""
        self._status_raw = columns[0]
        # The sealed text comes in pieces of whole rows (so it never exists twice while crossing from the core);
        # ``_starts`` holds each piece's first byte offset in the concatenation.
        pieces: list[bytes] | None = None
        if sealed is not None:
            pieces = [sealed[0]] if isinstance(sealed[0], bytes) else sealed[0]
        self._sealed = pieces
        self._starts: list[int] = (
            list(itertools.accumulate((len(p) for p in pieces[:-1]), initial=0)) if pieces else []
        )
        self._offsets = _ints(sealed[1], "Q") if sealed else None
        self._inputs = inputs

    #: Status of each code in :attr:`status_codes`.
    STATUS = _CODES

    def __len__(self) -> int:
        return len(self.status_codes)

    @property
    def sealed(self) -> bool:
        """True when every row's sealed result was produced in the batch call."""
        return self._sealed is not None

    def status(self, i: int) -> AllocationStatus:
        return _CODES[self.status_codes[i]]

    def recovered_at(self, i: int) -> int | None:
        v = int(self.recovered[i])
        return None if v == NULL else v

    def unmet_at(self, i: int) -> int | None:
        v = int(self.unmet[i])
        return None if v == NULL else v

    def counts(self) -> dict[AllocationStatus, int]:
        """Rows per status."""
        return {s: self._status_raw.count(k) for k, s in enumerate(_CODES)}

    def row(self, i: int) -> dict[str, Any]:
        """The conformance projection of row ``i``: ``{"status", "recovered", "unmet"}``."""
        return {
            "status": self.status(i).value,
            "recovered": self.recovered_at(i),
            "unmet": self.unmet_at(i),
        }

    def documents(self, i: int) -> tuple[CapacityModel, OutageScenario]:
        """The model and scenario that row ``i`` stands for."""
        if not 0 <= i < len(self):
            raise IndexError(i)
        inp = self._inputs
        cols = inp["columns"]

        def q(name: str) -> int | None:
            v = _unpack(cols[name], i)
            return None if v is None or v == NULL else int(v)

        if cols["shared_headroom"] is None:
            modeled = False
        elif cols["shared_modeled"] is None:
            modeled = True
        else:
            modeled = bool(cols["shared_modeled"][i])
        opts = inp["options"]
        if modeled:
            route = Route("fallback", q("capacity"), q("used"), resources=("shared",))
            resources: tuple[Resource, ...] = (Resource("shared", q("shared_headroom")),)
        else:
            route = Route("fallback", q("capacity"), q("used"))
            resources = ()
        model = CapacityModel(opts["model_id"], opts["unit"], (route,), resources)
        scenario = OutageScenario(
            scenario_id=f"{opts['scenario_prefix']}{i}",
            demand=int(_unpack(cols["demand"], i)),
            unit=opts["unit"],
            fallback_routes=("fallback",),
            eligibility={"fallback": bool(cols["eligible"][i])},
        )
        return model, scenario

    def sealed_json(self, i: int) -> str:
        """Row ``i``'s sealed result as canonical JSON text (sealed now if the batch was unsealed)."""
        if self._sealed is not None and self._offsets is not None:
            start, end = self._offsets[i], self._offsets[i + 1]
            k = bisect.bisect_right(self._starts, start) - 1
            base = self._starts[k]
            return self._sealed[k][start - base : end - base].decode("ascii")
        model, scenario = self.documents(i)
        return call_sealed_text(
            "allocate_capacity", {"model": model.to_dict(), "scenario": scenario.to_dict()}
        )

    def result(self, i: int) -> AllocationResult:
        """Row ``i`` as a full :class:`~samya.AllocationResult`."""
        if self._sealed is not None and self._offsets is not None:
            return AllocationResult._from_owned(json.loads(self.sealed_json(i)))
        return allocate_capacity(*self.documents(i))


def allocate_capacity_many(
    demand: IntColumn,
    capacity: IntColumn,
    used: IntColumn,
    eligible: BoolColumn,
    shared_headroom: IntColumn | None = None,
    shared_modeled: BoolColumn | None = None,
    *,
    unit: str = "reads/min",
    model_id: str = "capacity-batch",
    scenario_prefix: str = "row-",
    seal: bool = True,
) -> CapacityBatch:
    """Allocate many independent single-route problems in one call.

    Each column holds one value per row. ``None`` (or ``-1`` in packed columns) is unknown; ``demand`` is never
    unknown. ``shared_headroom`` models one shared resource per row; ``shared_modeled`` says per row whether it
    is modeled at all (default: every row, when ``shared_headroom`` is given). Invalid input anywhere raises
    :class:`~samya.ValidationError` naming the first offending row.
    """
    demand_col = converted("columns/demand", lambda: _int_column(demand))
    capacity_col = converted("columns/capacity", lambda: _int_column(capacity))
    used_col = converted("columns/used", lambda: _int_column(used))
    eligible_col = converted("columns/eligible", lambda: _bool_column(eligible))
    headroom_col = (
        None
        if shared_headroom is None
        else converted("columns/shared_headroom", lambda: _int_column(shared_headroom))
    )
    modeled_col = (
        None
        if shared_modeled is None
        else converted("columns/shared_modeled", lambda: _bool_column(shared_modeled))
    )
    cols: dict[str, bytes | list[Any] | None] = {
        "demand": demand_col,
        "capacity": capacity_col,
        "used": used_col,
        "eligible": eligible_col,
        "shared_headroom": headroom_col,
        "shared_modeled": modeled_col,
    }
    options = {
        "unit": unit,
        "model_id": model_id,
        "scenario_prefix": scenario_prefix,
        "seal": seal,
    }
    envelope, status, recovered, unmet, sealed, offsets = _native.capacity_batch(
        demand_col,
        capacity_col,
        used_col,
        eligible_col,
        headroom_col,
        modeled_col,
        encode_json(options),
    )
    env = json.loads(envelope)
    if env.get("ok") is not True:
        raise error_from_payload(env.get("error") or {})
    if (
        status is None or recovered is None or unmet is None
    ):  # pragma: no cover - the native call fills them
        raise RuntimeError("capacity_batch returned no columns")
    packed = (sealed, offsets) if sealed is not None and offsets is not None else None
    return CapacityBatch(
        env["result"], (status, recovered, unmet), packed, {"columns": cols, "options": options}
    )
