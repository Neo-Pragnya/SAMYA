"""SAMYA: Simulation and Analysis of Mesh Yield and Adaptation.

A modeling kernel for equilibrium, fracture and load redistribution in connected systems. It validates a
versioned model, runs a solver on a frozen scenario, and returns a portable result with its assumptions,
event history and SHA-256 digests. All computation happens in the Rust core (``samya._native``); this package
holds typed documents, conversion and the CLI.
"""

from samya._bridge import digest
from samya._common import Solver, SourceRef
from samya._native import __version__
from samya.capacity import (
    Allocation,
    AllocationResult,
    AllocationStatus,
    CapacityModel,
    LimitingConstraint,
    Measurement,
    MissingInput,
    OutageScenario,
    Resource,
    Route,
    Window,
    allocate_capacity,
)
from samya.compare import Comparison, compare
from samya.conformance import run_conformance
from samya.errors import (
    SamyaError,
    UnsupportedFeatureError,
    UnsupportedVersionError,
    ValidationError,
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

# --- mechanics (Stage B) ---
from samya.elastic import (
    ElasticDisplay,
    ElasticExperiment,
    ElasticRun,
    display_elastic_run,
    run_elastic_experiment,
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
