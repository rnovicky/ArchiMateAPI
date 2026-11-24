from app.schemas.common import AppBaseModel
from app.schemas.connection import ConnectionRead
from app.schemas.node import NodeRead
from app.schemas.view import ViewRead


class ViewContent(AppBaseModel):
    """Response for GET …/views/{id}/content: everything needed to draw one view."""

    view: ViewRead
    # The node tree, as GET …/nodes returns it.
    nodes: list[NodeRead] = []
    # Every connection of the view, as the items of GET …/connections.
    connections: list[ConnectionRead] = []
