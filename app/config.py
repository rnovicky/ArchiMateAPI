from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or a .env file."""

    db_url: str = "sqlite:///./archimate.db"
    api_key: str = "change-me-before-use"

    # Optional JSON file with additional API keys and their roles (see app/auth.py).
    api_keys_file: str = ""

    # Absolute or relative (to the working directory) path to the directory that
    # contains archimate3_Diagram.xsd, archimate3_View.xsd, archimate3_Model.xsd,
    # dc.xsd and xml.xsd. Set to empty string to disable XSD validation.
    xsd_dir: str = "./xsd"

    # Upper bound of `limit` on every list endpoint.
    max_page_size: int = Field(1000, ge=1)

    # GET …/views/{id}/content is not paged. A view with more nodes and
    # connections than this is refused there; the paged endpoints still serve it.
    max_view_content_objects: int = Field(20000, ge=1)

    # The graph helpers return at most this many elements; a larger result is
    # cut there and marked "truncated".
    max_graph_elements: int = Field(5000, ge=1)

    # The relationship matrix (HLP-11) stops after finding this many paths and
    # marks its answer "truncated".
    max_matrix_paths: int = Field(100_000, ge=1)

    # What happens to a relationship ArchiMate does not allow between the types of its ends (BL-51,
    # app/services/rules.py): "strict" refuses it everywhere, "strict-writes" refuses it on create and
    # update but keeps it, with a warning, in imports, "lenient" keeps it everywhere, with a warning.
    relationship_rules: Literal["strict", "strict-writes", "lenient"] = "strict-writes"

    # Comma-separated allowed origins; empty turns CORS off.
    cors_origins: str = ""
    cors_max_age: int = Field(600, ge=0)

    # Used by `python -m app` and `archimateapi.bat run`. 127.0.0.1 rather than localhost:
    # on Windows, localhost resolves to ::1 first and each request then waits
    # about 2 s for the IPv6 attempt to fail.
    host: str = "127.0.0.1"
    port: int = Field(8000, ge=0, le=65535)

    # Archi (https://www.archimatetool.com) converts .archimate files to and
    # from the exchange format (BL-42). Empty: C:\Program Files\Archi\Archi.exe
    # when it exists; without Archi, .archimate files and linked models are off.
    archi_path: str = ""
    # Seconds one conversion may take.
    archi_timeout: int = Field(300, ge=10)
    # Folders whose .archimate files a model may be linked to, separated by ";".
    # Empty: linking is off. The API reads the files itself, so keep this narrow.
    linked_files_dirs: str = ""
    # Whether linked models with an interval are updated by the API on their own,
    # and how often (seconds) it looks for one that is due.
    link_scheduler: bool = True
    link_check_seconds: int = Field(60, ge=5)
    # The record of changes (MU-16, 3.11.0): entries older than this many days are deleted, once a
    # day. 0: kept for ever.
    change_log_days: int = Field(0, ge=0)
    # A line per request in the log, with the user, the key's label and the request's id (MU-24).
    request_log: bool = True
    # MU-7 (3.12.0): refuse (428) a PUT or DELETE of an item without If-Match, and an operation of the
    # changes endpoint on an existing item without expectedVersion (unless expectedRevision is given).
    require_if_match: bool = False
    # MU-14 (3.17.0): change events, GET /api/v2/events (server-sent events). EVENTS=false turns them off
    # (404). While anyone listens, the record of changes is read every EVENTS_POLL_SECONDS; a quiet stream
    # gets a comment every EVENTS_KEEPALIVE_SECONDS, so that proxies keep it open. At most
    # EVENT_STREAMS_PER_KEY streams per key and EVENT_STREAMS_MAX in all (503 beyond).
    events: bool = True
    events_poll_seconds: float = Field(1.0, ge=0.05, le=60)
    events_keepalive_seconds: float = Field(25.0, ge=0.1, le=300)
    event_streams_per_key: int = Field(20, ge=1)
    event_streams_max: int = Field(200, ge=1)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    @property
    def linked_dirs(self) -> list[str]:
        return [d.strip() for d in self.linked_files_dirs.split(";") if d.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
