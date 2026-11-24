"""
ArchiMate XMI enumeration types.
Values mirror the XSD ElementTypeEnum, RelationshipTypeEnum,
AccessTypeEnum, and DataType enums defined in archimate3_Model.xsd.
"""

from enum import Enum


class ElementType(str, Enum):
    # Business layer
    BusinessActor         = "BusinessActor"
    BusinessRole          = "BusinessRole"
    BusinessCollaboration = "BusinessCollaboration"
    BusinessInterface     = "BusinessInterface"
    BusinessProcess       = "BusinessProcess"
    BusinessFunction      = "BusinessFunction"
    BusinessInteraction   = "BusinessInteraction"
    BusinessEvent         = "BusinessEvent"
    BusinessService       = "BusinessService"
    BusinessObject        = "BusinessObject"
    Contract              = "Contract"
    Representation        = "Representation"
    Product               = "Product"
    # Application layer
    ApplicationComponent    = "ApplicationComponent"
    ApplicationCollaboration= "ApplicationCollaboration"
    ApplicationInterface    = "ApplicationInterface"
    ApplicationFunction     = "ApplicationFunction"
    ApplicationInteraction  = "ApplicationInteraction"
    ApplicationProcess      = "ApplicationProcess"
    ApplicationEvent        = "ApplicationEvent"
    ApplicationService      = "ApplicationService"
    DataObject              = "DataObject"
    # Technology layer
    Node                    = "Node"
    Device                  = "Device"
    SystemSoftware          = "SystemSoftware"
    TechnologyCollaboration = "TechnologyCollaboration"
    TechnologyInterface     = "TechnologyInterface"
    Path                    = "Path"
    CommunicationNetwork    = "CommunicationNetwork"
    TechnologyFunction      = "TechnologyFunction"
    TechnologyProcess       = "TechnologyProcess"
    TechnologyInteraction   = "TechnologyInteraction"
    TechnologyEvent         = "TechnologyEvent"
    TechnologyService       = "TechnologyService"
    Artifact                = "Artifact"
    # Physical layer
    Equipment           = "Equipment"
    Facility            = "Facility"
    DistributionNetwork = "DistributionNetwork"
    Material            = "Material"
    # Motivation layer
    Stakeholder = "Stakeholder"
    Driver      = "Driver"
    Assessment  = "Assessment"
    Goal        = "Goal"
    Outcome     = "Outcome"
    Principle   = "Principle"
    Requirement = "Requirement"
    Constraint  = "Constraint"
    Meaning     = "Meaning"
    Value       = "Value"
    # Strategy layer
    Resource       = "Resource"
    Capability     = "Capability"
    CourseOfAction = "CourseOfAction"
    ValueStream    = "ValueStream"
    # Implementation & Migration layer
    WorkPackage         = "WorkPackage"
    Deliverable         = "Deliverable"
    ImplementationEvent = "ImplementationEvent"
    Plateau             = "Plateau"
    Gap                 = "Gap"
    # Composites (cross-layer)
    Grouping = "Grouping"
    Location = "Location"
    # Relationship connectors (stored as elements)
    AndJunction = "AndJunction"
    OrJunction  = "OrJunction"


class RelationshipType(str, Enum):
    Composition    = "Composition"
    Aggregation    = "Aggregation"
    Assignment     = "Assignment"
    Realization    = "Realization"
    Serving        = "Serving"
    Access         = "Access"
    Influence      = "Influence"
    Triggering     = "Triggering"
    Flow           = "Flow"
    Specialization = "Specialization"
    Association    = "Association"


class AccessType(str, Enum):
    """Valid values for the accessType attribute on Access relationships."""
    Access    = "Access"
    Read      = "Read"
    Write     = "Write"
    ReadWrite = "ReadWrite"


class DataType(str, Enum):
    """Valid data types for property definitions."""
    string   = "string"
    boolean  = "boolean"
    currency = "currency"
    date     = "date"
    time     = "time"
    number   = "number"


class NodeType(str, Enum):
    """xsi:type of a <node> on a view."""
    Element   = "Element"
    Container = "Container"
    Label     = "Label"


class ConnectionType(str, Enum):
    """xsi:type of a <connection> on a view."""
    Relationship        = "Relationship"
    NestingRelationship = "NestingRelationship"
    Line                = "Line"
