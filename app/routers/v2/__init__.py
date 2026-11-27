"""
The routers added with API v2: import and export, search, statistics, view
content, the graph and query helpers, linked models, /me. app/main.py
includes them under /api/v2 together with the CRUD routers of app/routers/.
"""

from app.routers.v2 import (
    admin, analysis, auth, changes, events, graph, helpers, history, links, metamodel, models, recipe_scripts, reports,
    search, stats, views,
)

routers = [
    auth.router, models.router, search.router, stats.router, views.router,
    graph.router, helpers.router, links.router, metamodel.router, analysis.router,
    reports.router, changes.router, admin.router, history.router, events.router, recipe_scripts.router,
]
