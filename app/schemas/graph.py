"""Request bodies of the graph helpers (POST …/graph/…). The responses are built as plain JSON."""

from typing import Literal, Optional, Union

from pydantic import Field, model_validator

from app.schemas.common import AppBaseModel
from app.schemas.enums import ElementType, RelationshipType

Layer = Literal[
    "Strategy", "Business", "Application", "Technology", "Physical", "Motivation",
    "ImplementationMigration", "Other",
]
Direction = Literal["both", "out", "in"]
Fields = Literal["summary", "full"]
Include = Literal["degree", "filtered"]
PropertyOp = Literal["eq", "ne", "contains", "gt", "lt", "exists", "missing"]

# The most ids a request may name in one list.
MAX_IDS = 1000


class NestingRequest(AppBaseModel):
    types: list[Literal["Composition", "Aggregation", "Assignment"]] = Field(
        default=["Composition", "Aggregation"], min_length=1
    )
    # Only elements of these types contain others, e.g. ["Grouping"] (BL-44, 2.9.0). None: any type.
    container_types: Optional[list[ElementType]] = Field(default=None, min_length=1)


class PropertyFilter(AppBaseModel):
    """
    A condition on a property of an element, as the `property`,
    `propertyValue` and `propertyOp` parameters of the lists (BL-22).
    Without `op`: `exists` when no value is given, else `eq`.
    """

    name: str = Field(min_length=1)
    op: Optional[PropertyOp] = None
    value: Optional[str] = None

    @model_validator(mode="after")
    def _op_and_value(self):
        if self.op is None:
            self.op = "exists" if self.value is None else "eq"
        if self.op not in ("exists", "missing") and self.value is None:
            raise ValueError(f"a value is needed for op {self.op}")
        return self


# 3.29.0: `properties`, conditions on properties in groups: an element meets them when it meets every condition of
# at least one group (OR of ANDs), as the search's `properties`. Together with `property`, both must hold.
PROPERTY_GROUPS_MAX = 20
PropertyGroups = Optional[list[list[PropertyFilter]]]


def properties_field():
    return Field(None, min_length=1, max_length=PROPERTY_GROUPS_MAX,
                 description="Groups of property conditions: an element meets them when it meets every condition of "
                             "at least one group (3.29.0)")


class HiddenRelationship(AppBaseModel):
    """
    3.13.0: a rule of the diagram filter: relationships of `type` from an element of `sourceType` to one of
    `targetType` are left out. A field not given matches any; `Relationship` as an end type matches an end
    that is a relationship. At least one field.
    """

    type: Optional[RelationshipType] = None
    source_type: Optional[Union[ElementType, Literal["Relationship"]]] = None
    target_type: Optional[Union[ElementType, Literal["Relationship"]]] = None

    @model_validator(mode="after")
    def _something(self):
        if self.type is None and self.source_type is None and self.target_type is None:
            raise ValueError("give at least one of type, sourceType and targetType")
        return self


HIDE_RELATIONSHIPS_MAX = 100


class NeighbourhoodRequest(AppBaseModel):
    seeds: list[int] = Field(min_length=1, max_length=MAX_IDS)
    depth: int = Field(1, ge=0, le=5)
    direction: Direction = "both"
    # 3.24.0: the relationship types the walk follows against / along their direction, at every step
    # (None: every type). They narrow the walk only; what is drawn among the elements reached is not narrowed.
    incoming_types: Optional[list[RelationshipType]] = None
    outgoing_types: Optional[list[RelationshipType]] = None
    relationship_types: Optional[list[RelationshipType]] = None
    hide_relationships: list[HiddenRelationship] = Field(default=[], max_length=HIDE_RELATIONSHIPS_MAX)
    element_types: Optional[list[ElementType]] = None
    layers: Optional[list[Layer]] = None
    property: Optional[PropertyFilter] = None
    properties: PropertyGroups = properties_field()
    fields: Fields = "summary"
    include: list[Include] = []
    nesting: Optional[NestingRequest] = None

    @model_validator(mode="after")
    def _types_of_a_direction_walked(self):
        if self.incoming_types is not None and self.direction == "out":
            raise ValueError("incomingTypes needs direction 'both' or 'in'")
        if self.outgoing_types is not None and self.direction == "in":
            raise ValueError("outgoingTypes needs direction 'both' or 'out'")
        return self


# The ways a subgraph request can name its set of elements.
SUBGRAPH_SETS = (
    "element_ids", "folder_id", "element_type", "view_id", "layer", "relationship_type", "on_relationships", "all_elements",
)


class SubgraphRequest(AppBaseModel):
    # Exactly one of these names the set of elements.
    element_ids: Optional[list[int]] = None
    folder_id: Optional[int] = None
    element_type: Optional[ElementType] = None
    view_id: Optional[int] = None
    layer: Optional[Layer] = None
    # The elements at the ends of every relationship of this type; only that type is returned.
    relationship_type: Optional[RelationshipType] = None
    # The elements at the ends of every relationship that ends on a relationship.
    on_relationships: Optional[Literal[True]] = None
    # 3.20.0: every element of the model (a diagram of the whole model).
    all_elements: Optional[Literal[True]] = None
    # Filters: they narrow the set and the relationships.
    relationship_types: Optional[list[RelationshipType]] = None
    hide_relationships: list[HiddenRelationship] = Field(default=[], max_length=HIDE_RELATIONSHIPS_MAX)
    element_types: Optional[list[ElementType]] = None
    layers: Optional[list[Layer]] = None
    property: Optional[PropertyFilter] = None
    properties: PropertyGroups = properties_field()
    exclude_relationship_ids: list[int] = Field(default=[], max_length=MAX_IDS)
    fields: Fields = "summary"
    include: list[Include] = []
    nesting: Optional[NestingRequest] = None

    @model_validator(mode="after")
    def _exactly_one_set(self):
        given = [name for name in SUBGRAPH_SETS if getattr(self, name) is not None]
        if len(given) != 1:
            raise ValueError(
                "exactly one of elementIds, folderId, elementType, viewId, layer, relationshipType, "
                "onRelationships and allElements must be given"
            )
        return self


class ImpactRequest(AppBaseModel):
    start: list[int] = Field(min_length=1, max_length=MAX_IDS)
    direction: Literal["impact", "dependencies"] = "impact"
    relationship_types: Optional[list[RelationshipType]] = None
    max_depth: int = Field(5, ge=1, le=10)
    propagation: Optional[dict[RelationshipType, Direction]] = None
    element_types: Optional[list[ElementType]] = None
    layers: Optional[list[Layer]] = None
    property: Optional[PropertyFilter] = None
    properties: PropertyGroups = properties_field()
    # `relationships`: also return the relationships to draw between the start and the reached elements.
    include: list[Literal["relationships"]] = []
    fields: Fields = "summary"
    nesting: Optional[NestingRequest] = None
    # The field separator of the CSV answer (Accept: text/csv; BL-48, 3.2.0): ";" for Excel with
    # regional settings that use the comma as the decimal mark.
    csv_delimiter: Literal[",", ";"] = ","


class ExpansionCountsRequest(AppBaseModel):
    element_ids: list[int] = Field(min_length=1, max_length=MAX_IDS)
    visible_ids: list[int] = []
    direction: Direction = "both"
    relationship_types: Optional[list[RelationshipType]] = None
    hide_relationships: list[HiddenRelationship] = Field(default=[], max_length=HIDE_RELATIONSHIPS_MAX)
    element_types: Optional[list[ElementType]] = None
    layers: Optional[list[Layer]] = None
    property: Optional[PropertyFilter] = None
    properties: PropertyGroups = properties_field()
    by_type: bool = True


class ResolveRequest(AppBaseModel):
    """
    BL-35: XMI identifiers to turn into ids (POST …/resolve). BL-40: folders by
    their path of labels from the top, for folders without an identifier.
    """

    xmi_identifiers: list[str] = Field(default=[], max_length=MAX_IDS)
    folder_paths: list[list[str]] = Field(default=[], max_length=MAX_IDS)

    @model_validator(mode="after")
    def _something_to_resolve(self):
        if not self.xmi_identifiers and not self.folder_paths:
            raise ValueError("Give xmiIdentifiers, folderPaths or both.")
        if any(not path for path in self.folder_paths):
            raise ValueError("A folder path names at least one folder.")
        return self


# ---------------------------------------------------------------------------
# HLP-11, HLP-12 (3.6.0): the report helpers. API_IMPROVEMENTS_2.md specifies them.
# ---------------------------------------------------------------------------

class ElementSet(AppBaseModel):
    """
    A set of elements: one selector (elementIds, elementType, layer, folderId, viewId) names it;
    elementTypes and property narrow it, and elementTypes alone is a selector too. Junctions are
    never members.
    """

    element_ids: Optional[list[int]] = Field(default=None, min_length=1)
    element_type: Optional[ElementType] = None
    layer: Optional[Layer] = None
    folder_id: Optional[int] = None
    view_id: Optional[int] = None
    element_types: Optional[list[ElementType]] = Field(default=None, min_length=1)
    property: Optional[PropertyFilter] = None
    properties: PropertyGroups = properties_field()

    @model_validator(mode="after")
    def _one_selector(self):
        given = [n for n in ("element_ids", "element_type", "layer", "folder_id", "view_id") if getattr(self, n) is not None]
        if len(given) > 1 or (not given and self.element_types is None):
            raise ValueError("exactly one of elementIds, elementType, layer, folderId and viewId must be given "
                             "(or elementTypes alone)")
        return self


StepDirection = Literal["out", "in", "any"]


class MatrixStep(AppBaseModel):
    types: Optional[list[RelationshipType]] = None
    direction: StepDirection = "any"


class MatrixVia(AppBaseModel):
    """Form 1: `types` and `direction` (direct). Form 2: `path`, 1 to 3 steps, and `intermediateTypes`."""

    types: Optional[list[RelationshipType]] = None
    direction: StepDirection = "any"
    path: Optional[list[MatrixStep]] = Field(default=None, min_length=1, max_length=3)
    intermediate_types: Optional[list[Optional[list[ElementType]]]] = None

    @model_validator(mode="after")
    def _intermediates_fit(self):
        if self.intermediate_types is not None:
            if self.path is None or len(self.intermediate_types) != len(self.path) - 1:
                raise ValueError("intermediateTypes needs a path and one entry per intermediate position (steps - 1)")
        return self


class MatrixRequest(AppBaseModel):
    rows: ElementSet
    columns: ElementSet
    via: MatrixVia = MatrixVia()
    include_empty: bool = False
    details: bool = True
    sort: Literal["name", "id", "count"] = "name"
    # With Accept: text/csv
    csv_labels: Literal["name", "name+type", "xmi"] = "name"
    csv_layout: Literal["grid", "list"] = "grid"
    csv_delimiter: Literal[",", ";"] = ","


class HierarchyRule(AppBaseModel):
    type: RelationshipType
    # out: the source is the parent; in: the target is the parent
    direction: Literal["out", "in"] = "out"


class HierarchyRequest(AppBaseModel):
    roots: ElementSet
    nesting: list[HierarchyRule] = Field(
        default=[HierarchyRule(type=RelationshipType.Composition), HierarchyRule(type=RelationshipType.Aggregation)],
        min_length=1,
    )
    child_types: Optional[list[ElementType]] = Field(default=None, min_length=1)
    max_depth: int = Field(3, ge=1, le=10)
    top_level_only: bool = True
    properties: list[str] = []
    lang: Optional[str] = None
    counts: bool = True
