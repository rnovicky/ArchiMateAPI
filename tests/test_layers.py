"""The layer of every element type (API_IMPROVEMENTS.md, appendix A)."""

from collections import Counter

from app.schemas.enums import ElementType
from app.services.layers import LAYER_OF, LAYERS, types_in_layers


def test_every_element_type_is_in_exactly_one_layer():
    listed = Counter(t for types in LAYERS.values() for t in types)
    assert set(listed) == set(ElementType)
    assert [t for t, n in listed.items() if n > 1] == []
    assert set(LAYER_OF) == {t.value for t in ElementType}


def test_layer_keys_are_those_of_the_specification():
    assert list(LAYERS) == [
        "Strategy", "Business", "Application", "Technology",
        "Physical", "Motivation", "ImplementationMigration", "Other",
    ]


def test_layer_sizes_are_those_of_the_specification():
    assert {layer: len(types) for layer, types in LAYERS.items()} == {
        "Strategy": 4, "Business": 13, "Application": 9, "Technology": 13,
        "Physical": 4, "Motivation": 10, "ImplementationMigration": 5, "Other": 4,
    }


def test_some_types_by_hand():
    assert LAYER_OF["DataObject"] == "Application"
    assert LAYER_OF["Artifact"] == "Technology"
    assert LAYER_OF["Contract"] == "Business"
    assert LAYER_OF["AndJunction"] == "Other"
    assert LAYER_OF["Gap"] == "ImplementationMigration"


def test_types_in_layers():
    assert types_in_layers(["Physical"]) == {"Equipment", "Facility", "DistributionNetwork", "Material"}
    assert len(types_in_layers(["Physical", "Other"])) == 8
    assert types_in_layers([]) == set()
