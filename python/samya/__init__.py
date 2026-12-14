"""SAMYA: Simulation and Analysis of Mesh Yield and Adaptation.

A modeling kernel for equilibrium, fracture and load redistribution in connected systems. It validates a
versioned model, runs a solver on a frozen scenario, and returns a portable result with its assumptions,
event history and SHA-256 digests. All computation happens in the Rust core (``samya._native``); this package
holds typed documents, conversion and the CLI.
"""

from samya._bridge import digest
from samya._common import Solver, SourceRef
from samya._native import __version__

# --- discrete ---
from samya.batch import CapacityBatch, allocate_capacity_many
from samya.bench import (
    AdoptionRule,
    BenchmarkManifest,
    BenchmarkObservations,
    BenchmarkReport,
    Feature,
    UnitObservation,
    UnitOutcome,
    evaluate_benchmark,
)
from samya.capacity import (
    ABSENT,
    Allocation,
    AllocationResult,
    AllocationStatus,
    Bounds,
    CapacityModel,
    Constraint,
    Incidence,
    LatencyComponent,
    LimitingConstraint,
    Measurement,
    MissingInput,
    OutageScenario,
    Resource,
    Route,
    RouteReport,
    SearchStats,
    Use,
    Window,
    allocate_capacity,
)
from samya.compare import Comparison, compare
from samya.conformance import run_conformance
from samya.elastic import (
    ElasticDisplay,
    ElasticExperiment,
    ElasticRun,
    display_elastic_run,
    run_elastic_experiment,
)
from samya.errors import (
    SamyaError,
    UnsupportedFeatureError,
    UnsupportedVersionError,
    ValidationError,
)
from samya.geometry import (
    ComponentResult,
    DistanceGraph,
    Edge,
    PersistencePair,
    ThresholdCount,
    ThresholdQuery,
    component_counts,
    component_counts_columns,
)
from samya.logistics import (
    Arc,
    ArcFlow,
    Conservation,
    Delivery,
    Facility,
    LogisticsModel,
    LogisticsResult,
    ShipmentScenario,
    Supply,
    VertexCapacity,
    solve_logistics,
)
from samya.mechanics import (
    BalanceStatus,
    Control,
    ControlMode,
    ElasticModel,
    FractureResult,
    FractureRound,
    FractureState,
    Load,
    LoadScenario,
    Member,
    MemberForce,
    MemberLaw,
    MemberReport,
    MemberState,
    Node,
    NodeState,
    OverloadRule,
    Protocol,
    Record,
    Tolerance,
    Topology,
    Units,
    evaluate_members,
    solve_fracture,
)
from samya.network import (
    EquilibriumResult,
    EquilibriumStatus,
    Lattice,
    LatticeKind,
    NetworkFractureResult,
    NetworkLoad,
    NetworkRound,
    NetworkScenario,
    Prescribed,
    SolverSettings,
    build_lattice,
    solve_equilibrium,
    solve_network_fracture,
)

__all__ = [
    "Allocation",
    "AllocationResult",
    "AllocationStatus",
    "BalanceStatus",
    "CapacityModel",
    "Comparison",
    "Control",
    "ControlMode",
    "ElasticModel",
    "FractureResult",
    "FractureRound",
    "FractureState",
    "LimitingConstraint",
    "Load",
    "LoadScenario",
    "Measurement",
    "Member",
    "MemberForce",
    "MemberLaw",
    "MemberReport",
    "MemberState",
    "MissingInput",
    "Node",
    "NodeState",
    "OutageScenario",
    "OverloadRule",
    "Protocol",
    "Record",
    "Resource",
    "Route",
    "SamyaError",
    "Solver",
    "SourceRef",
    "Tolerance",
    "Topology",
    "Units",
    "UnsupportedFeatureError",
    "UnsupportedVersionError",
    "ValidationError",
    "Window",
    "__version__",
    "allocate_capacity",
    "compare",
    "digest",
    "evaluate_members",
    "run_conformance",
    "solve_fracture",
]

# --- discrete ---
__all__ += [
    "ABSENT",
    "AdoptionRule",
    "Arc",
    "ArcFlow",
    "BenchmarkManifest",
    "BenchmarkObservations",
    "BenchmarkReport",
    "Bounds",
    "CapacityBatch",
    "ComponentResult",
    "Conservation",
    "Constraint",
    "Delivery",
    "DistanceGraph",
    "Edge",
    "Facility",
    "Feature",
    "Incidence",
    "LatencyComponent",
    "LogisticsModel",
    "LogisticsResult",
    "PersistencePair",
    "RouteReport",
    "SearchStats",
    "ShipmentScenario",
    "Supply",
    "ThresholdCount",
    "ThresholdQuery",
    "UnitObservation",
    "UnitOutcome",
    "Use",
    "VertexCapacity",
    "allocate_capacity_many",
    "component_counts",
    "component_counts_columns",
    "evaluate_benchmark",
    "solve_logistics",
]

# --- mechanics ---
__all__ += [
    "ElasticDisplay",
    "ElasticExperiment",
    "ElasticRun",
    "EquilibriumResult",
    "EquilibriumStatus",
    "Lattice",
    "LatticeKind",
    "NetworkFractureResult",
    "NetworkLoad",
    "NetworkRound",
    "NetworkScenario",
    "Prescribed",
    "SolverSettings",
    "build_lattice",
    "display_elastic_run",
    "run_elastic_experiment",
    "solve_equilibrium",
    "solve_network_fracture",
]


def _install_safe_repr() -> None:
    """``repr()`` of every SAMYA dataclass never raises (long integers and fractions are shown by size)."""
    import sys

    from samya._common import install_safe_repr

    install_safe_repr(
        [
            obj
            for name, module in list(sys.modules.items())
            if name == "samya" or name.startswith("samya.")
            for obj in vars(module).values()
            if isinstance(obj, type) and obj.__module__.startswith("samya")
        ]
    )


_install_safe_repr()
