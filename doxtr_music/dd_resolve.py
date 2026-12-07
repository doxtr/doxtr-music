"""Resolve ``dd:`` color expressions and WCAG contrast via doxtr-theme-core.

doxtr-music typography ``color`` / ``background`` values may be **static**
(``#rrggbb`` / an xcolor name) or a **``dd:`` expression** that derives a color
from the active theme's semantic palette (e.g. ``dd:primary``,
``dd:secondary:darken:30``, ``dd:primary:contrast:fg:page``). Resolving a ``dd:``
expression requires ``doxtr-theme-core`` / ``doxtr-pdf-layout-core`` (it owns
the palette + the resolver). When the theme is **not installed** and a ``dd:``
value is present we raise a clear, actionable error — there is deliberately no
silent fallback.

This module performs **lazy, function-local** imports of ``doxtr_theme_core``
and ``doxtr_pdf_layout_core`` (never at module top level). It is intentionally
separate from :mod:`doxtr_music.theme_interop`, which is contractually
import-free (it detects the theme via config attributes, never an import).
"""

from __future__ import annotations

from sphinx.errors import ExtensionError
from sphinx.util import logging

from .a11y import parse_hex_color, relative_luminance, wcag_contrast_ratio
from .typography import ATTRS

logger = logging.getLogger(__name__)

__all__ = [
    "DD_PREFIX",
    "has_dd_expression",
    "resolve_dd_value",
    "resolve_dd_color",
    "resolve_dd_in_typography",
    "fill_lyrics_body_color",
    "ensure_contrast",
    "contrast_fix_typography",
    "theme_body_text_color",
    "theme_page_background",
    "wcag_check_theme_palette",
    "resolve_dual_theme_palettes",
]

#: The color-expression prefix (doxtr-theme-core's ``dd:`` DSL).
DD_PREFIX = "dd:"

#: A short, correct example set for the error message.
_DD_ERROR_HINT = (
    "A 'dd:' color expression derives a color from the active "
    "doxtr-pdf-layout-core semantic palette. It requires the theme to be "
    "installed. Either:\n"
    "  1. install the theme:  pip install doxtr-pdf-layout-core\n"
    "  2. or use a static color value instead, e.g. a hex color '#1a3d7a' "
    "(or '#f0a860') or a known xcolor name like 'blue'."
)

_FALSY_STRINGS = frozenset({"false", "0", "none", "no", ""})
_DARK_LUMINANCE_THRESHOLD = 0.35


def _is_hex_color(value) -> bool:
    """True when ``value`` is a ``#``-prefixed hex color parseable as RGB."""
    return (
        isinstance(value, str)
        and value.strip().startswith("#")
        and parse_hex_color(value) is not None
    )


def _coerce_bool(value, *, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return bool(value)
    return str(value).strip().lower() not in _FALSY_STRINGS


def _wcag_settings(config) -> tuple[float, bool]:
    """Return ``(wcag_level, color_debug)`` from config with AA 4.5 fallback."""
    if config is None:
        return 4.5, False
    raw_wcag = (
        getattr(config, "_doxtr_resolved_wcag_level", None)
        or getattr(config, "doxtr_wcag_level", None)
        or 4.5
    )
    try:
        wcag_level = float(raw_wcag)
    except (TypeError, ValueError):
        wcag_level = 4.5
    return wcag_level, bool(getattr(config, "doxtr_wcag_color_debug", False))


def _is_dark_config(config) -> bool:
    """True when *config* selects dark mode via ``doxtr_color_scheme`` or ``doxtr_dark_mode``."""
    if config is None:
        return False
    scheme = str(getattr(config, "doxtr_color_scheme", "auto") or "auto").strip().lower()
    if scheme == "dark":
        return True
    if scheme == "light":
        return False
    return _coerce_bool(getattr(config, "doxtr_dark_mode", False), default=False)


def _is_dark_page(page_hex) -> bool:
    if not _is_hex_color(page_hex):
        return False
    from .a11y import relative_luminance

    lum = relative_luminance(page_hex)
    return lum is not None and lum < _DARK_LUMINANCE_THRESHOLD


def _has_active_theme(config) -> bool:
    """True when *config* reflects an active Doxtr theme/palette (no import)."""
    if config is None:
        return False
    for attr in (
        "doxtr_active_semantic_palette",
        "doxtr_resolved_semantic_palette",
        "doxtr_dark_semantic_palette",
        "doxtr_theme_defaults",
        "doxtr_music_theme_background_resolved",
    ):
        if getattr(config, attr, None):
            return True
    return False


def has_dd_expression(typography) -> bool:
    """True if any ``color``/``background`` cell in ``typography`` is a ``dd:`` expr."""
    if not isinstance(typography, dict):
        return False
    for cell in typography.values():
        if not isinstance(cell, dict):
            continue
        for attr in ("color", "background"):
            value = cell.get(attr)
            if isinstance(value, str) and value.strip().startswith(DD_PREFIX):
                return True
    return False


def _theme_resolver():
    """Return ``(resolve_color, palette)`` from theme-core, or ``None``.

    Lazy import (only reached when a ``dd:`` value is present). Returns ``None``
    when neither ``doxtr_theme_core`` nor ``doxtr_pdf_layout_core`` is installed.
    """
    try:
        from doxtr_theme_core import DOXTR_SEMANTIC_PALETTE, resolve_color
    except Exception:
        try:
            from doxtr_pdf_layout_core.core_config import DOXTR_SEMANTIC_PALETTE
            from doxtr_pdf_layout_core.utils import resolve_color
        except Exception:  # pragma: no cover - theme absent / import error
            return None
    base = dict(DOXTR_SEMANTIC_PALETTE) if isinstance(DOXTR_SEMANTIC_PALETTE, dict) else {}
    return resolve_color, base


def _theme_invert_fn():
    """Lazy lookup for theme-core's ``hex_dark_invert`` helper, or ``None``."""
    try:
        from doxtr_theme_core import hex_dark_invert

        return hex_dark_invert
    except Exception:
        try:
            from doxtr_pdf_layout_core import hex_dark_invert

            return hex_dark_invert
        except Exception:  # pragma: no cover - theme absent
            return None


def _dark_context(config):
    """Return theme-core's dark-mode context bundle, or ``None`` (theme absent).

    Lazy, defensive import. The bundle (``get_dark_mode_context``) tells us
    whether the build is genuinely dark, the resolved **dark palette**, the dark
    body ``text_color`` and an ``invert_color`` callable — the theme's own
    helpers, so doxtr-music colors transform for dark mode exactly like the rest
    of the document.
    """
    if config is None:
        return None
    try:
        from doxtr_theme_core import get_dark_mode_context
    except Exception:
        try:
            from doxtr_pdf_layout_core import get_dark_mode_context
        except Exception:  # pragma: no cover - theme absent
            return None
    try:
        return get_dark_mode_context(config)
    except Exception:  # pragma: no cover - defensive
        return None


def resolve_dual_theme_palettes(config):
    """Return ``(light_palette, dark_palette, wcag_level, color_debug, scheme)`` or ``None``.

    Delegates to :func:`doxtr_theme_core.resolve_theme_palettes` lazily when an
    active theme is present; falls back to config-supplied light/dark palettes
    when ``doxtr-theme-core`` is absent, returning ``None`` cleanly when no
    theme is configured.
    """
    if not _has_active_theme(config):
        return None
    try:
        from doxtr_theme_core import resolve_theme_palettes
        _spec, light_pal, dark_pal, wcag_level, color_debug, scheme = resolve_theme_palettes(
            config
        )
        return light_pal, dark_pal, wcag_level, color_debug, scheme
    except Exception:
        light_pal = _merged_palette({}, config, mode="light")
        dark_pal = _merged_palette({}, config, mode="dark")
        if not light_pal or not dark_pal:
            return None
        wcag_level, color_debug = _wcag_settings(config)
        scheme = str(getattr(config, "doxtr_color_scheme", "auto") or "auto").strip().lower()
        return light_pal, dark_pal, wcag_level, color_debug, scheme


def _merged_palette(base_palette, config, *, mode=None):
    """Merge light/dark theme defaults and user semantic palette overrides over *base_palette*."""
    palette = dict(base_palette)
    want_dark = (mode == "dark") if mode is not None else _is_dark_config(config)

    def _merge_str_dict(src):
        if isinstance(src, dict):
            palette.update(
                {k: v for k, v in src.items() if k != "dark" and isinstance(v, str)}
            )

    # 1. Resolved palette published by doxtr_theme_core (light tier)
    resolved_pal = getattr(config, "doxtr_resolved_semantic_palette", None) if config else None
    _merge_str_dict(resolved_pal)

    # 2. Brand / theme defaults light tier
    theme_defaults = getattr(config, "doxtr_theme_defaults", None) if config else None
    td_pal = theme_defaults.get("semantic_palette") if isinstance(theme_defaults, dict) else None
    _merge_str_dict(td_pal)

    # 3. User light semantic palette overrides
    user_pal = getattr(config, "doxtr_semantic_palette", None) if config else None
    _merge_str_dict(user_pal)

    if want_dark:
        # Build dark palette in precedence: computed/resolved dark -> theme dark -> user dark -> active dark
        dark_overrides: dict = {}
        if isinstance(td_pal, dict) and isinstance(td_pal.get("dark"), dict):
            dark_overrides.update({k: v for k, v in td_pal["dark"].items() if isinstance(v, str)})
        if isinstance(user_pal, dict) and isinstance(user_pal.get("dark"), dict):
            dark_overrides.update(
                {k: v for k, v in user_pal["dark"].items() if isinstance(v, str)}
            )
        dark_extra = getattr(config, "doxtr_dark_semantic_palette", None) if config else None
        if isinstance(dark_extra, dict) and dark_extra:
            _merge_str_dict(dark_extra)
        elif isinstance(resolved_pal, dict) and isinstance(resolved_pal.get("dark"), dict):
            _merge_str_dict(resolved_pal["dark"])
        else:
            try:
                from doxtr_theme_core import compute_dark_palette

                strategy = str(
                    getattr(config, "doxtr_dark_mode_strategy", "auto") or "auto"
                )
                palette = compute_dark_palette(palette, dark_overrides, strategy=strategy)
            except Exception:
                _merge_str_dict(dark_overrides)
                palette.setdefault("page", "#242424")
        if dark_overrides and (
            isinstance(dark_extra, dict)
            or (isinstance(resolved_pal, dict) and isinstance(resolved_pal.get("dark"), dict))
        ):
            _merge_str_dict(dark_overrides)

    # 4. If evaluating the active build mode, honor any finalized active palette
    if mode is None and config is not None:
        active_pal = getattr(config, "doxtr_active_semantic_palette", None)
        if isinstance(active_pal, dict) and active_pal:
            if not want_dark or _is_dark_page(active_pal.get("page")) or (
                getattr(config, "doxtr_dark_mode_strategy_resolved", None) == "passthrough"
            ):
                _merge_str_dict(active_pal)

    return palette


def theme_page_background(config, *, mode=None):
    """Return the active (or requested light/dark) theme page hex, or ``None``."""
    if not _has_active_theme(config):
        return None
    want_dark = (mode == "dark") if mode is not None else _is_dark_config(config)

    if mode is None:
        dark = _dark_context(config)
        if dark and dark.get("active") and _is_hex_color(dark.get("page_color")):
            return str(dark["page_color"]).strip()
        active_pal = getattr(config, "doxtr_active_semantic_palette", None)
        if isinstance(active_pal, dict) and _is_hex_color(active_pal.get("page")):
            return str(active_pal["page"]).strip()
        resolved_bg = getattr(config, "doxtr_music_theme_background_resolved", None)
        if _is_hex_color(resolved_bg):
            return str(resolved_bg).strip()

    td = getattr(config, "doxtr_theme_defaults", None)
    td_pal = td.get("semantic_palette") if isinstance(td, dict) else None
    resolved_pal = getattr(config, "doxtr_resolved_semantic_palette", None)

    if want_dark:
        for cand in (
            (resolved_pal.get("dark") or {}).get("page")
            if isinstance(resolved_pal, dict) and isinstance(resolved_pal.get("dark"), dict)
            else None,
            (getattr(config, "doxtr_dark_semantic_palette", None) or {}).get("page")
            if isinstance(getattr(config, "doxtr_dark_semantic_palette", None), dict)
            else None,
            (td_pal.get("dark") or {}).get("page")
            if isinstance(td_pal, dict) and isinstance(td_pal.get("dark"), dict)
            else None,
            getattr(config, "doxtr_dark_page_color", None),
        ):
            if _is_hex_color(cand):
                return str(cand).strip()
        # Dual-mode resolve_theme_palettes handles auto dark computation
        dual = resolve_dual_theme_palettes(config)
        if dual and _is_hex_color(dual[1].get("page")):
            return str(dual[1]["page"]).strip()
        return None

    for cand in (
        resolved_pal.get("page") if isinstance(resolved_pal, dict) else None,
        td_pal.get("page") if isinstance(td_pal, dict) else None,
        td.get("page_background") if isinstance(td, dict) else None,
    ):
        if _is_hex_color(cand):
            return str(cand).strip()
    dual = resolve_dual_theme_palettes(config)
    if dual and _is_hex_color(dual[0].get("page")):
        return str(dual[0]["page"]).strip()
    return None


def wcag_check_theme_palette(palette: dict, config=None, *, is_dark=None) -> dict:
    """Enforce WCAG contrast ONLY on keys already present in *palette*.

    Unlike :func:`doxtr_theme_core.resolve_wcag_palette`, this never backfills
    absent keys (preserving minimal 3-key test stubs and conservative mapping).
    """
    if not isinstance(palette, dict) or not palette:
        return {}
    out = dict(palette)
    present_bgs = tuple(
        k
        for k in ("page", "surface", "surface_alt")
        if _is_hex_color(out.get(k))
    )
    if not present_bgs:
        return out

    wcag_level, color_debug = _wcag_settings(config)
    fg_keys = (
        "primary",
        "secondary",
        "info",
        "success",
        "warning",
        "danger",
        "accent",
        "link",
        "text",
        "text_muted",
        "heading",
        "title",
        "body",
        "foreground",
    )
    present_fgs = tuple(k for k in fg_keys if _is_hex_color(out.get(k)))
    if not present_fgs:
        return out

    try:
        from doxtr_theme_core import ensure_palette_wcag

        return ensure_palette_wcag(
            out,
            wcag_level=wcag_level,
            background_keys=present_bgs,
            foreground_keys=present_fgs,
            color_debug=color_debug,
        )
    except Exception:
        page_bg = out[present_bgs[0]]
        for fk in present_fgs:
            out[fk] = ensure_contrast(out[fk], page_bg, config, wcag_level=wcag_level)
        return out


def resolve_dd_value(value, palette, resolve_color):
    """Resolve one ``dd:`` (or static) color ``value`` to a hex string.

    Static values (no ``dd:`` prefix) pass through unchanged. A ``dd:`` value is
    resolved via theme-core's :func:`resolve_color` against ``palette``.
    """
    if not isinstance(value, str) or not value.strip().startswith(DD_PREFIX):
        return value
    page_bg = palette.get("page", "#FFFFFF")
    # section/dict/config args are only needed for cross-section ``dd:this:``
    # references, which doxtr-music values never use — pass empty contexts.
    return resolve_color(
        value.strip(), palette, page_bg, "doxtr_music", {}, {}, {}, {}
    )


def _dark_transform_state(config, *, mode=None):
    """Return ``(dark_active, invert_fn, dark_palette)`` for *config* and *mode*."""
    if mode is None:
        dark = _dark_context(config)
        dark_active = bool(dark and dark.get("active"))
        invert = dark.get("invert_color") if dark_active else None
        dark_pal = dark.get("palette") if dark_active else None
        return dark_active, invert, dark_pal

    if str(mode).strip().lower() != "dark":
        return False, None, None

    raw_strategy = str(
        getattr(config, "doxtr_dark_mode_strategy_resolved", None)
        or getattr(config, "doxtr_dark_mode_strategy", "auto")
        or "auto"
    ).strip().lower()
    dark_page = theme_page_background(config, mode="dark")
    if raw_strategy == "passthrough" or (
        raw_strategy == "auto" and dark_page is not None and not _is_dark_page(dark_page)
    ):
        return False, None, None

    invert = _theme_invert_fn()
    return True, invert, None


def _build_color_transformer(config, *, context_label, mode=None):
    r"""Return ``(transform(value, *, is_foreground=True), dark_active)``.

    The returned callable resolves a ``dd:`` expression against the theme's
    semantic palette (the **dark** palette in dark mode), soft-inverts static hex
    colors in dark mode via theme-core's ``invert_color``, and enforces WCAG
    contrast for foreground colors against the active mode's page background.
    """
    dark_active, invert, dark_pal_override = _dark_transform_state(config, mode=mode)
    page_bg_hint = theme_page_background(config, mode=mode)
    state = {"palette": None, "resolve_color": None, "ready": False}

    def _ensure_resolver():
        if state["ready"]:
            return
        state["ready"] = True
        resolver = _theme_resolver()
        if resolver is None:
            raise ExtensionError(
                "[doxtr-music] A 'dd:' color expression was used in %s but "
                "doxtr-pdf-layout-core is not installed.\n%s"
                % (context_label, _DD_ERROR_HINT)
            )
        resolve_color, base_palette = resolver
        palette = _merged_palette(base_palette, config, mode=mode)
        if dark_active and isinstance(dark_pal_override, dict) and mode is None:
            # Prefer active adapted dark palette if available, else dark_ctx palette.
            active_pal = getattr(config, "doxtr_active_semantic_palette", None)
            if isinstance(active_pal, dict) and active_pal and _is_dark_page(active_pal.get("page")):
                for k, v in active_pal.items():
                    if k != "dark" and isinstance(v, str):
                        palette.setdefault(k, v)
            else:
                for k, v in dark_pal_override.items():
                    if k != "dark" and isinstance(v, str):
                        palette.setdefault(k, v)
        state["palette"] = palette
        state["resolve_color"] = resolve_color

    def _transform(value, *, is_foreground: bool = True):
        if not isinstance(value, str) or not value.strip():
            return value
        v = value.strip()
        if v.startswith(DD_PREFIX):
            _ensure_resolver()
            resolved = resolve_dd_value(v, state["palette"], state["resolve_color"])
            if is_foreground and _is_hex_color(resolved):
                eff_bg = page_bg_hint or state["palette"].get("page")
                if _is_hex_color(eff_bg):
                    resolved = ensure_contrast(resolved, eff_bg, config)
            return resolved
        # Static color: soft-invert a hex value for dark mode; leave names alone.
        if dark_active and v.startswith("#"):
            base_dark = (invert(v) or v) if invert is not None else v
            if is_foreground and _is_hex_color(page_bg_hint):
                base_dark = ensure_contrast(base_dark, page_bg_hint, config)
            return base_dark
        return value

    return _transform, dark_active


def resolve_dd_color(
    value,
    config,
    *,
    context_label="a doxtr-music color",
    mode=None,
    is_foreground: bool = True,
):
    """Resolve/transform ONE color value (``dd:`` or static) for the active/requested mode.

    Used for colors that are not part of the typography dict — e.g. multi-singer
    colors. A ``dd:`` expression resolves against the theme palette (dark in a
    dark build); a static hex color is soft-inverted in dark mode and checked
    for WCAG contrast against the page background; xcolor names pass through.
    A ``dd:`` value without the theme raises an actionable error.
    """
    if not isinstance(value, str) or not value.strip():
        return value
    transform, _ = _build_color_transformer(
        config, context_label=context_label, mode=mode
    )
    return transform(value, is_foreground=is_foreground)


def resolve_dd_in_typography(typography, config, *, mode=None):
    """Return ``typography`` with ``dd:`` resolved + dark-mode color transform.

    Three things happen to ``color``/``background`` values:

    * A ``dd:`` expression is resolved against the theme's semantic palette —
      the **dark** palette when dark mode is active, so a ``dd:primary`` chord
      uses the dark-adjusted brand color (exactly like the rest of the themed
      document). ``dd:`` used without the theme installed → an actionable error.
    * A **static hex** color is soft-inverted for dark mode via theme-core's
      ``invert_color`` helper and foregrounds are WCAG-checked against the dark
      page background.
    * In light mode with no theme and no ``dd:`` values, this is a no-op.

    A shallow copy is returned; the input is never mutated.
    """
    dark_active, _, _ = _dark_transform_state(config, mode=mode)
    needs_dd = has_dd_expression(typography)

    if mode is None and not needs_dd and not dark_active:
        return typography
    if not typography:
        return typography

    transform, _ = _build_color_transformer(
        config,
        context_label="doxtr_music_typography (or a per-song option)",
        mode=mode,
    )

    resolved: dict = {}
    for element, cell in typography.items():
        if not isinstance(cell, dict):
            resolved[element] = cell
            continue
        new_cell = dict(cell)
        for attr in ("color", "background"):
            if attr in new_cell and new_cell[attr] is not None:
                new_cell[attr] = transform(
                    new_cell[attr], is_foreground=(attr == "color")
                )
        resolved[element] = new_cell
    return resolved


def fill_lyrics_body_color(typography, config, *, mode=None):
    """Fill an unset lyrics color with the theme's dark body-text color (dark only).

    When the theme is active AND the target mode is genuinely dark (so the
    document body text is no longer the default black), an unset lyrics color is
    filled with the document's dark body-text color so lyrics match the
    surrounding body text in HTML/EPUB as well as PDF.
    """
    want_dark = (mode == "dark") if mode is not None else bool(
        (_dark_context(config) or {}).get("active")
    )
    if not want_dark:
        return typography
    body_color = theme_body_text_color(config, mode=mode or "dark")
    if not body_color:
        return typography
    lyric_cell = dict(typography.get("lyrics") or {})
    if lyric_cell.get("color"):
        return typography
    lyric_cell["color"] = body_color
    out = dict(typography)
    out["lyrics"] = lyric_cell
    return out


def theme_body_text_color(config, *, mode=None):
    """Return the document's body text color from the active theme, or ``None``.

    In active/requested dark mode returns ``config.doxtr_dark_text_color`` (PDF)
    or the WCAG-checked dark palette's ``text`` color (HTML/EPUB) or ``#DBDBDB``.
    When ``mode is None`` and light mode is active, mirrors PDF core's ``#000000``
    contract when theme-core is installed (and returns the brand light text when
    ``mode="light"`` is explicitly requested). Returns ``None`` when no theme
    is installed/active.
    """
    if mode is None:
        dark = _dark_context(config)
        if dark is None:
            return None
        if dark.get("active"):
            return dark.get("text_color") or "#DBDBDB"
        return "#000000"

    if str(mode).strip().lower() == "dark":
        dark_text = getattr(config, "doxtr_dark_text_color", None)
        if _is_hex_color(dark_text):
            return str(dark_text).strip()
        dual = resolve_dual_theme_palettes(config)
        if dual and _is_hex_color(dual[1].get("text")):
            return str(dual[1]["text"]).strip()
        if _has_active_theme(config):
            return "#DBDBDB"
        return None

    # Explicit light mode
    dual = resolve_dual_theme_palettes(config)
    if dual and _is_hex_color(dual[0].get("text")):
        return str(dual[0]["text"]).strip()
    td = getattr(config, "doxtr_theme_defaults", None)
    if isinstance(td, dict) and td:
        pal = td.get("semantic_palette")
        if isinstance(pal, dict) and _is_hex_color(pal.get("text")):
            return str(pal["text"]).strip()
        return "#000000"
    return None


def _fallback_ensure_contrast_fg(fg: str, bg: str, wcag_level: float) -> str:
    """Standalone WCAG contrast adjustment when theme-core is absent."""
    ratio = wcag_contrast_ratio(fg, bg)
    if ratio is not None and ratio >= wcag_level:
        return fg
    rgb_fg = parse_hex_color(fg)
    bg_lum = relative_luminance(bg)
    if rgb_fg is None or bg_lum is None:
        return fg
    target = (255, 255, 255) if bg_lum < 0.17912 else (0, 0, 0)
    lo, hi = 0.0, 1.0
    best = fg
    for _ in range(14):
        mid = (lo + hi) * 0.5
        cand = "#{:02X}{:02X}{:02X}".format(
            round(rgb_fg[0] + (target[0] - rgb_fg[0]) * mid),
            round(rgb_fg[1] + (target[1] - rgb_fg[1]) * mid),
            round(rgb_fg[2] + (target[2] - rgb_fg[2]) * mid),
        )
        cand_ratio = wcag_contrast_ratio(cand, bg) or 0.0
        if cand_ratio >= wcag_level:
            best = cand
            hi = mid
        else:
            lo = mid
    if (wcag_contrast_ratio(best, bg) or 0.0) >= wcag_level:
        return best
    return "#{:02X}{:02X}{:02X}".format(*target)


def ensure_contrast(foreground, background, config=None, *, wcag_level=None):
    """Adjust ``foreground`` to meet WCAG contrast against ``background``.

    Delegates lazily to :func:`doxtr_theme_core.ensure_contrast_fg` (or
    :func:`doxtr_theme_core.get_highest_contrast_color`) honoring
    ``config.doxtr_wcag_level``. Falls back to a standalone WCAG 2.1 blend
    when theme-core is absent. Non-hex values pass through unchanged. Never raises.
    """
    if not (isinstance(foreground, str) and foreground.strip().startswith("#")):
        return foreground
    if not (isinstance(background, str) and background.strip().startswith("#")):
        return foreground
    eff_wcag, eff_debug = _wcag_settings(config)
    if wcag_level is not None:
        eff_wcag = float(wcag_level)
    fg = foreground.strip()
    bg = background.strip()
    try:
        from doxtr_theme_core import ensure_contrast_fg

        fixed = ensure_contrast_fg(
            fg, bg, wcag_level=eff_wcag, color_debug=eff_debug
        )
        return fixed or foreground
    except Exception:
        pass
    try:
        from doxtr_pdf_layout_core.utils import get_highest_contrast_color

        fixed = get_highest_contrast_color(
            fg, bg, target="foreground", wcag_level=eff_wcag, color_debug=eff_debug
        )
        return fixed or foreground
    except Exception:  # pragma: no cover - theme absent
        return _fallback_ensure_contrast_fg(fg, bg, eff_wcag)


def _parent_element_for(element: str) -> str | None:
    if element.startswith("section-") and element.endswith("-title") and element != "section-title":
        return "section-title"
    if element.startswith("section-") and element.endswith("-body") and element != "section-body":
        return "section-body"
    if element.startswith("meta-"):
        return "metadata"
    return None


def _inherited_fg_for(element: str, typo: dict, default_fg: str) -> str:
    parent = _parent_element_for(element)
    if parent:
        parent_cell = typo.get(parent)
        if isinstance(parent_cell, dict) and parent_cell.get("color"):
            return parent_cell["color"]
    lyric_cell = typo.get("lyrics")
    if isinstance(lyric_cell, dict) and lyric_cell.get("color"):
        return lyric_cell["color"]
    return default_fg


def contrast_fix_typography(typography, config, *, mode=None):
    """Return ``typography`` with WCAG-compliant foreground colors.

    * For any element setting a ``background``, verifies its explicit ``color``
      (or inherited foreground when ``color`` is unset) meets WCAG contrast on
      that background, setting/adjusting ``color`` only if contrast fails.
    * For elements without their own ``background``, when a theme page
      background is known for the active/requested mode, verifies ``color``
      meets WCAG contrast against that page background.

    Shallow-copies only changed cells. Never raises.
    """
    if not isinstance(typography, dict):
        return typography
    page_bg = theme_page_background(config, mode=mode)
    body_fg = theme_body_text_color(config, mode=mode) or "#000000"
    changed = None

    for element, cell in typography.items():
        if not isinstance(cell, dict):
            continue
        color = cell.get("color")
        background = cell.get("background")
        new_color = color
        if background:
            candidate_fg = color or _inherited_fg_for(element, typography, body_fg)
            if _is_hex_color(candidate_fg) and _is_hex_color(background):
                fixed = ensure_contrast(candidate_fg, background, config)
                if color:
                    new_color = fixed
                elif fixed and fixed != candidate_fg:
                    # Only materialize an inherited fix when the inherited text
                    # itself fails WCAG contrast against the cell background.
                    ratio = wcag_contrast_ratio(candidate_fg, background)
                    eff_wcag, _ = _wcag_settings(config)
                    if ratio is None or ratio < eff_wcag:
                        new_color = fixed
        elif color and page_bg and _is_hex_color(color) and _is_hex_color(page_bg):
            new_color = ensure_contrast(color, page_bg, config)

        if new_color != color:
            if changed is None:
                changed = dict(typography)
            new_cell = dict(cell)
            new_cell["color"] = new_color
            changed[element] = new_cell

    return changed if changed is not None else typography
