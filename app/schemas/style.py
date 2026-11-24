"""
Nested Style / RGBColor / Font schemas for Node and Connection, plus helpers
to translate between the nested JSON shape and the flat `line_color_r`,
`fill_color_g`, `font_name`, ... columns stored on the ORM row.

The DB intentionally stores style as flat nullable columns (see
xmi_basic_db_description.md §4 — "sparse nullable columns over
over-engineering"). The nested shape here exists purely as an API-layer
convenience that mirrors the XSD's <style> element structure.
"""

from __future__ import annotations

from typing import Any

from pydantic import Field, field_validator

from app.schemas.common import AppBaseModel


class RGBColor(AppBaseModel):
    r: int
    g: int
    b: int
    a: int | None = None


class Font(AppBaseModel):
    name: str | None = None
    size: float | None = None
    style: str | None = None
    color: RGBColor | None = None


class Style(AppBaseModel):
    line_color: RGBColor | None = None
    fill_color: RGBColor | None = None
    font: Font | None = None
    line_width: int | None = None


class Point(AppBaseModel):
    x: int
    y: int


# ---------------------------------------------------------------------------
# What clients send (BL-2): the value ranges of the XSD. The read models above
# stay without them, so that values stored before 3.5.0 (or imported without
# XSD validation) can still be read.
# ---------------------------------------------------------------------------

class RGBColorIn(RGBColor):
    r: int = Field(ge=0, le=255)
    g: int = Field(ge=0, le=255)
    b: int = Field(ge=0, le=255)
    a: int | None = Field(None, ge=0, le=100, description="Alpha: 0 = transparent, 100 = opaque")


FONT_STYLES = ("plain", "bold", "italic", "underline")


class FontIn(Font):
    # nonNegativeHalfGranularityDecimal: 1 or more, in steps of 0.5
    size: float | None = Field(None, ge=1, multiple_of=0.5)
    color: RGBColorIn | None = None

    @field_validator("style")
    @classmethod
    def _font_style(cls, value: str | None) -> str | None:
        """FontStyleType: a space-separated list of plain, bold, italic and underline."""
        if value is not None:
            unknown = [word for word in value.split() if word not in FONT_STYLES]
            if unknown or not value.split():
                raise ValueError(f"must be words of {', '.join(FONT_STYLES)}, separated by spaces")
        return value


class StyleIn(Style):
    line_color: RGBColorIn | None = None
    fill_color: RGBColorIn | None = None
    font: FontIn | None = None
    line_width: int | None = Field(None, ge=1)


class PointIn(Point):
    x: int = Field(ge=0)
    y: int = Field(ge=0)


_STYLE_COLUMNS = (
    "line_color_r", "line_color_g", "line_color_b", "line_color_a",
    "fill_color_r", "fill_color_g", "fill_color_b", "fill_color_a",
    "font_name", "font_size", "font_style",
    "font_color_r", "font_color_g", "font_color_b", "font_color_a",
    "line_width",
)


def style_from_orm(obj: Any) -> Style | None:
    """Assemble a nested Style from an ORM Node/Connection row's flat columns."""
    if all(getattr(obj, attr, None) is None for attr in _STYLE_COLUMNS):
        return None

    line_color = None
    if obj.line_color_r is not None:
        line_color = RGBColor(
            r=obj.line_color_r, g=obj.line_color_g, b=obj.line_color_b, a=obj.line_color_a
        )

    fill_color = None
    if obj.fill_color_r is not None:
        fill_color = RGBColor(
            r=obj.fill_color_r, g=obj.fill_color_g, b=obj.fill_color_b, a=obj.fill_color_a
        )

    font = None
    if any(
        getattr(obj, attr, None) is not None
        for attr in ("font_name", "font_size", "font_style", "font_color_r")
    ):
        font_color = None
        if obj.font_color_r is not None:
            font_color = RGBColor(
                r=obj.font_color_r, g=obj.font_color_g, b=obj.font_color_b, a=obj.font_color_a
            )
        font = Font(
            name=obj.font_name,
            size=float(obj.font_size) if obj.font_size is not None else None,
            style=obj.font_style,
            color=font_color,
        )

    return Style(line_color=line_color, fill_color=fill_color, font=font, line_width=obj.line_width)


def style_to_columns(style: Style | None) -> dict[str, Any]:
    """
    Flatten a Style payload into a dict of ORM column kwargs. Always returns
    all 16 keys — omitted sub-objects map to None, clearing those columns.
    """
    cols: dict[str, Any] = dict.fromkeys(_STYLE_COLUMNS, None)
    if style is None:
        return cols

    if style.line_color is not None:
        cols["line_color_r"] = style.line_color.r
        cols["line_color_g"] = style.line_color.g
        cols["line_color_b"] = style.line_color.b
        cols["line_color_a"] = style.line_color.a

    if style.fill_color is not None:
        cols["fill_color_r"] = style.fill_color.r
        cols["fill_color_g"] = style.fill_color.g
        cols["fill_color_b"] = style.fill_color.b
        cols["fill_color_a"] = style.fill_color.a

    if style.font is not None:
        cols["font_name"] = style.font.name
        cols["font_size"] = style.font.size
        cols["font_style"] = style.font.style
        if style.font.color is not None:
            cols["font_color_r"] = style.font.color.r
            cols["font_color_g"] = style.font.color.g
            cols["font_color_b"] = style.font.color.b
            cols["font_color_a"] = style.font.color.a

    cols["line_width"] = style.line_width
    return cols
