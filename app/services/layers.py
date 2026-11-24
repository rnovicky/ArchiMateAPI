"""
The ArchiMate layer of every element type (API_IMPROVEMENTS.md, appendix A).

Used by the model statistics and by the `layers` filter of the search. The
grouping is the one the ArchiMate Browser uses. tests/test_layers.py asserts
that every ElementType is in exactly one layer.
"""

from __future__ import annotations

from typing import Iterable

from app.schemas.enums import ElementType as T

# Layer key -> element types. The keys are case-sensitive and part of the API.
LAYERS: dict[str, tuple[T, ...]] = {
    "Strategy": (T.Resource, T.Capability, T.CourseOfAction, T.ValueStream),
    "Business": (
        T.BusinessActor, T.BusinessRole, T.BusinessCollaboration, T.BusinessInterface,
        T.BusinessProcess, T.BusinessFunction, T.BusinessInteraction, T.BusinessEvent,
        T.BusinessService, T.BusinessObject, T.Contract, T.Representation, T.Product,
    ),
    "Application": (
        T.ApplicationComponent, T.ApplicationCollaboration, T.ApplicationInterface,
        T.ApplicationFunction, T.ApplicationInteraction, T.ApplicationProcess,
        T.ApplicationEvent, T.ApplicationService, T.DataObject,
    ),
    "Technology": (
        T.Node, T.Device, T.SystemSoftware, T.TechnologyCollaboration, T.TechnologyInterface,
        T.Path, T.CommunicationNetwork, T.TechnologyFunction, T.TechnologyProcess,
        T.TechnologyInteraction, T.TechnologyEvent, T.TechnologyService, T.Artifact,
    ),
    "Physical": (T.Equipment, T.Facility, T.DistributionNetwork, T.Material),
    "Motivation": (
        T.Stakeholder, T.Driver, T.Assessment, T.Goal, T.Outcome, T.Principle,
        T.Requirement, T.Constraint, T.Meaning, T.Value,
    ),
    "ImplementationMigration": (T.WorkPackage, T.Deliverable, T.ImplementationEvent, T.Plateau, T.Gap),
    "Other": (T.Grouping, T.Location, T.AndJunction, T.OrJunction),
}

# Layer key -> name for people, as the ArchiMate Browser writes it.
LAYER_LABELS: dict[str, str] = {
    "Strategy": "Strategy", "Business": "Business", "Application": "Application",
    "Technology": "Technology", "Physical": "Physical", "Motivation": "Motivation",
    "ImplementationMigration": "Implementation & Migration", "Other": "Other",
}

# Element type value -> layer key.
LAYER_OF: dict[str, str] = {t.value: layer for layer, types in LAYERS.items() for t in types}


def types_in_layers(layers: Iterable[str]) -> set[str]:
    """The element type values that belong to any of the given layers."""
    return {t.value for layer in layers for t in LAYERS[layer]}
