"""Dark-mode and WCAG 2.1 AA verification tests across HTML, LaTeX/PDF, and EPUB.

Covers:
1. Aubergine, Solarized, and Core dark PDF (LaTeX) color emission & WCAG >= 4.5:1
   (defaults, ``dd:`` expressions, per-song overrides, section boxes, highlight
   markers, and multi-singer spans; zero leaked light hexes).
2. Aubergine & Core dual-mode HTML (``light-dark()``, ``@media`` dark, explicit
   ``html[data-color-scheme]``, zero hardcoded single-mode light inline styles,
   shipped ``doxtr_music.css`` zero-specificity ``:where()`` tokens & logical CSS).
3. Aubergine EPUB (``epub-light``, ``epub-dark``, ``epub-auto``) contrast & EPUB3
   CSS safety (no ``light-dark()``, ``:has()``, ``color-mix()``, ``:where()``, or
   ``position:absolute``), plus non-song page selector scoping.
4. ``a11y.check_song_contrast`` element-local background checks and standalone
   fallback when ``doxtr_theme_core`` / ``doxtr_pdf_theme_core`` are unavailable.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import docutils.nodes
import pytest

from doxtr_music import a11y, dd_resolve, nodes as dm_nodes

HAS_THEME_CORE = importlib.util.find_spec("doxtr_theme_core") is not None
HAS_PDF_CORE = importlib.util.find_spec("doxtr_pdf_theme_core") is not None
HAS_HTML_CORE = importlib.util.find_spec("doxtr_html_theme_core") is not None
HAS_EPUB_CORE = importlib.util.find_spec("doxtr_epub_theme_core") is not None
HAS_AUBERGINE = importlib.util.find_spec("doxtr_theme_aubergine") is not None
HAS_SOLARIZED = importlib.util.find_spec("doxtr_theme_solarized") is not None

_LEAKED_AUBERGINE_LIGHT = frozenset(
    {"#111318", "#5B21B6", "#C2410C", "#C0400C", "#FAF8FC", "#B00020", "#1A3D7A"}
)

_SAMPLE_RST = textwrap.dedent(
    """
    Music Dark Mode Test
    ====================

    .. song::

       {title: Default Song}
       {start_of_verse}
       [C]Amazing [G]grace
       {end_of_verse}

       {start_of_highlight}
       [F]Highlighted line
       {end_of_highlight}

       {start_of_chorus}
       {singer: A}
       [Am]Singer A line
       {singer: B}
       [C]Singer B line
       {end_of_chorus}

    .. song::
       :chord-color: #B00020
       :title-color: #5B21B6
       :title-background: dd:primary:lighten:85

       {title: Override Song}
       {start_of_verse}
       [Dm]Custom [G7]chords
       {end_of_verse}
    """
)


def _run_sphinx(tmp_path: Path, builder: str, conf_text: str, rst_text: str = _SAMPLE_RST) -> Path:
    """Build an isolated Sphinx project via subprocess so theme registries never leak."""
    src = tmp_path / "src"
    out = tmp_path / "out"
    dt = tmp_path / "doctrees"
    src.mkdir(parents=True, exist_ok=True)
    (src / "conf.py").write_text(conf_text, encoding="utf-8")
    (src / "index.rst").write_text(rst_text, encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "sphinx", "-q", "-b", builder, str(src), str(out), "-d", str(dt)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"sphinx -b {builder} failed:\n{proc.stderr}\n{proc.stdout}"
    return out


def _ratio(fg: str, bg: str) -> float:
    val = a11y.wcag_contrast_ratio(fg, bg)
    assert val is not None, f"Invalid hex pair {fg!r} / {bg!r}"
    return val


def _extract_tex_colors(tex: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for name, hex6 in re.findall(
        r"\\definecolor\{(dm@[^}]+)\}\{HTML\}\{([0-9A-Fa-f]{6})\}", tex
    ):
        found.setdefault(name, []).append("#" + hex6.upper())
    return found


def _assert_paired_colorbox_contrast(
    tex: str,
    macro_prefix: str,
    *,
    page_bg: str | None = None,
    min_ratio: float = 4.5,
):
    """Verify paired fg/bg colors emitted on section/title boxes meet WCAG contrast."""
    pairs = re.findall(
        rf"\\definecolor\{{{macro_prefix}fg\}}\{{HTML\}}\{{([0-9A-Fa-f]{{6}})\}}\s*"
        rf"\\definecolor\{{{macro_prefix}bg\}}\{{HTML\}}\{{([0-9A-Fa-f]{{6}})\}}",
        tex,
    )
    assert pairs, f"Expected paired {macro_prefix}fg + {macro_prefix}bg to be emitted"
    for fg, bg in pairs:
        assert _ratio("#" + fg, "#" + bg) >= min_ratio
    if page_bg is not None:
        # Unboxed occurrences (fg NOT immediately followed by bg) must contrast on page_bg.
        unpaired = re.sub(
            rf"\\definecolor\{{{macro_prefix}fg\}}\{{HTML\}}\{{[0-9A-Fa-f]{{6}}\}}\s*"
            rf"\\definecolor\{{{macro_prefix}bg\}}\{{HTML\}}\{{[0-9A-Fa-f]{{6}}\}}",
            "",
            tex,
        )
        for fg in re.findall(
            rf"\\definecolor\{{{macro_prefix}fg\}}\{{HTML\}}\{{([0-9A-Fa-f]{{6}})\}}",
            unpaired,
        ):
            assert _ratio("#" + fg, page_bg) >= min_ratio


# ---------------------------------------------------------------------------
# 1. Dark PDF (LaTeX) across Aubergine, Solarized, and Core
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.parametrize(
    ("theme_ext", "page_bg", "extra_typo", "forbid_light_leak"),
    [
        pytest.param(
            "doxtr_theme_aubergine",
            "#111015",
            '{"section-highlight-body": {"background": "dd:warning:lighten:70"}}',
            True,
            marks=pytest.mark.skipif(
                not (HAS_AUBERGINE and HAS_PDF_CORE),
                reason="Aubergine + PDF core required",
            ),
        ),
        pytest.param(
            "doxtr_theme_solarized",
            "#002B36",
            '{"section-highlight-body": {"background": "dd:warning:lighten:70"}}',
            False,
            marks=pytest.mark.skipif(
                not (HAS_SOLARIZED and HAS_PDF_CORE),
                reason="Solarized + PDF core required",
            ),
        ),
        pytest.param(
            "doxtr_pdf_theme_core",
            "#242424",
            (
                '{"title": {"color": "dd:primary"}, '
                '"chord": {"color": "dd:secondary:contrast:fg:page"}, '
                '"section-verse-title": {"background": "dd:primary:lighten:85"}, '
                '"section-highlight-body": {"background": "dd:warning:lighten:70"}}'
            ),
            False,
            marks=pytest.mark.skipif(not HAS_PDF_CORE, reason="PDF core required"),
        ),
    ],
)
def test_dark_latex_themes_wcag_compliant(
    tmp_path: Path,
    theme_ext: str,
    page_bg: str,
    extra_typo: str,
    forbid_light_leak: bool,
):
    conf = (
        'project = "MusicDark"\n'
        'author = "Test"\n'
        f'extensions = [{theme_ext!r}, "doxtr_music"]\n'
        "doxtr_dark_mode = True\n"
        f"doxtr_music_typography = {extra_typo}\n"
        'doxtr_music_singer_colors = {"A": "#1A3D7A", "B": "dd:primary"}\n'
        'latex_documents = [("index", "music.tex", "MusicDark", "Test", "manual")]\n'
    )
    out = _run_sphinx(tmp_path, "latex", conf)
    tex = (out / "music.tex").read_text(encoding="utf-8")
    colors = _extract_tex_colors(tex)

    # Preamble / per-song page-level elements must contrast >= 4.5 on dark page.
    for key in ("dm@titlecolor", "dm@chordcolor", "dm@lyriccolor"):
        assert key in colors, f"Missing {key} in dark LaTeX output"
        for col in colors[key]:
            assert _ratio(col, page_bg) >= 4.5, f"{key}={col} failed on {page_bg}"

    # Section title box (global surface or verse-title bg) & per-song title box.
    _assert_paired_colorbox_contrast(tex, "dm@secversecell", page_bg=page_bg)
    _assert_paired_colorbox_contrast(tex, "dm@titlecell", page_bg=page_bg)

    # Highlight marker \colorbox{dm@wordbg} must pair with readable word chord/lyric colors.
    hl_groups = re.findall(
        r"\\definecolor\{dm@wordbg\}\{HTML\}\{([0-9A-Fa-f]{6})\}\s*"
        r"\\colorbox\{dm@wordbg\}\{\\begingroup ((?:\\definecolor\{dm@word"
        r"(?:chord|lyric)color\}\{HTML\}\{[0-9A-Fa-f]{6}\} ?)+)",
        tex,
    )
    assert hl_groups, "Expected highlight \\colorbox groups in dark LaTeX"
    for bg6, fg_decls in hl_groups:
        wbg = "#" + bg6
        for fg6 in re.findall(r"\{HTML\}\{([0-9A-Fa-f]{6})\}", fg_decls):
            assert _ratio("#" + fg6, wbg) >= 4.5

    # Check word-level chord/lyric colors (incl. singers) on unhighlighted dark page lines.
    unhighlighted = re.sub(
        r"\\definecolor\{dm@wordbg\}\{HTML\}\{[0-9A-Fa-f]{6}\}\s*"
        r"\\colorbox\{dm@wordbg\}\{.*?\\endgroup\s*\}",
        "",
        tex,
    )
    for key in ("dm@wordchordcolor", "dm@wordlyriccolor"):
        found_word_cols = re.findall(
            rf"\\definecolor\{{{key}\}}\{{HTML\}}\{{([0-9A-Fa-f]{{6}})\}}", unhighlighted
        )
        assert found_word_cols, f"Expected {key} definitions in dark LaTeX"
        for col in found_word_cols:
            assert _ratio("#" + col, page_bg) >= 4.5

    if forbid_light_leak:
        all_hexes = {h for vals in colors.values() for h in vals}
        leaked = all_hexes & _LEAKED_AUBERGINE_LIGHT
        assert not leaked, f"Leaked light Aubergine hexes in dark LaTeX: {leaked}"


# ---------------------------------------------------------------------------
# 2. Dual-mode HTML (Aubergine + Core) and CSS contract
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.skipif(
    not (HAS_AUBERGINE and HAS_HTML_CORE and HAS_THEME_CORE),
    reason="Aubergine + HTML core required",
)
def test_aubergine_dual_mode_html_tokens_and_overrides(tmp_path: Path):
    conf = (
        'project = "MusicHTML"\n'
        'author = "Test"\n'
        'extensions = ["doxtr_theme_aubergine", "doxtr_music"]\n'
        'html_theme = "doxtr_aubergine"\n'
        'doxtr_color_scheme = "auto"\n'
        'doxtr_music_typography = {"section-highlight-body": {"background": "dd:warning:lighten:70"}}\n'
        'doxtr_music_singer_colors = {"A": "#1A3D7A", "B": "dd:primary"}\n'
    )
    out = _run_sphinx(tmp_path, "html", conf)
    html = (out / "index.html").read_text(encoding="utf-8")

    style_m = re.search(
        r'<style[^>]*class="doxtr-music-typography"[^>]*>(.*?)</style>',
        html,
        re.DOTALL,
    )
    assert style_m, "Missing global .doxtr-music-typography <style> block"
    css = style_m.group(1)

    for marker in (
        "light-dark(",
        "@media (prefers-color-scheme: dark)",
        'html[data-color-scheme="dark"]',
        'html[data-color-scheme="light"]',
        "#1A1721",  # dark section-title bg
        "#F3F1F8",  # dark text
        "#FB923C",  # dark chord accent
        "#C4B5FD",  # dark title primary
    ):
        assert marker in css, f"Missing {marker!r} in dual-mode HTML <style>"

    # Default songs must not bake single-mode light inline styles onto spans.
    assert 'style="color:#111318"' not in html
    assert 'style="background-color:#FAF8FC"' not in html

    # Highlight spans, per-song overrides, and singer colors emit light-dark(L,D) pairs.
    ld_pairs = re.findall(
        r"(color|background-color):light-dark\((#[0-9A-Fa-f]{6}),(#[0-9A-Fa-f]{6})\)",
        html,
    )
    assert len(ld_pairs) >= 4, f"Expected per-song/singer/highlight light-dark() pairs, got {ld_pairs}"
    # Validate paired inline style="..." attributes on elements
    for style_val in re.findall(r'style="([^"]+)"', html):
        fg_m = re.search(r"(?<![a-z-])color:light-dark\((#[0-9A-Fa-f]{6}),(#[0-9A-Fa-f]{6})\)", style_val)
        bg_m = re.search(r"background-color:light-dark\((#[0-9A-Fa-f]{6}),(#[0-9A-Fa-f]{6})\)", style_val)
        if fg_m:
            l_bg = bg_m.group(1) if bg_m else "#FFFFFF"
            d_bg = bg_m.group(2) if bg_m else "#111015"
            assert _ratio(fg_m.group(1), l_bg) >= 4.5, f"Light fail in {style_val}"
            assert _ratio(fg_m.group(2), d_bg) >= 4.5, f"Dark fail in {style_val}"

    # Shipped CSS defaults & logical properties check.
    shipped_css = (out / "_static" / "doxtr_music.css").read_text(encoding="utf-8")
    assert ":where(.doxtr-song)" in shipped_css
    assert "--dd-" in shipped_css
    assert not re.search(r"(?<![a-z-])(left|right)\s*:", shipped_css)


@pytest.mark.integration
@pytest.mark.skipif(not (HAS_HTML_CORE and HAS_THEME_CORE), reason="HTML core required")
def test_core_dual_mode_html_emits_scheme_rules(tmp_path: Path):
    conf = (
        'project = "CoreHTML"\n'
        'author = "Test"\n'
        'extensions = ["doxtr_theme_core", "doxtr_music"]\n'
        'html_theme = "doxtr_core"\n'
        'doxtr_color_scheme = "auto"\n'
        'doxtr_music_typography = {"chord": {"color": "#C2410C"}}\n'
    )
    out = _run_sphinx(tmp_path, "html", conf)
    html = (out / "index.html").read_text(encoding="utf-8")
    style_m = re.search(
        r'<style[^>]*class="doxtr-music-typography"[^>]*>(.*?)</style>',
        html,
        re.DOTALL,
    )
    assert style_m
    css = style_m.group(1)
    assert "light-dark(" in css
    assert "@media (prefers-color-scheme: dark)" in css
    assert 'html[data-color-scheme="dark"]' in css


# ---------------------------------------------------------------------------
# 3. Aubergine EPUB (light / dark / auto) + selector scoping
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.skipif(
    not (HAS_AUBERGINE and HAS_EPUB_CORE and HAS_THEME_CORE),
    reason="Aubergine + EPUB core required",
)
@pytest.mark.parametrize("scheme", ["light", "dark", "auto"])
def test_aubergine_epub_schemes_and_safety(tmp_path: Path, scheme: str):
    conf = (
        'project = "MusicEPUB"\n'
        'author = "Test"\n'
        'extensions = ["doxtr_theme_aubergine", "doxtr_music"]\n'
        'epub_theme = "doxtr_epub_aubergine"\n'
        f'doxtr_color_scheme = "{scheme}"\n'
        'doxtr_music_typography = {"section-highlight-body": {"background": "dd:warning:lighten:70"}}\n'
    )
    out = _run_sphinx(tmp_path, "epub", conf)
    xhtml = (out / "index.xhtml").read_text(encoding="utf-8")

    # EPUB3 CSS & markup safety contract across all modes.
    for forbidden in ("light-dark(", ":has(", "color-mix(", ":where(", "position:absolute"):
        assert forbidden not in xhtml, f"Forbidden EPUB3 construct {forbidden!r} in {scheme}"

    if scheme == "dark":
        style_m = re.search(
            r'<style[^>]*class="doxtr-music-typography"[^>]*>(.*?)</style>',
            xhtml,
            re.DOTALL,
        )
        assert style_m
        css = style_m.group(1)
        for leaked in ("#111318", "#5B21B6", "#FAF8FC", "#C2410C", "#C0400C"):
            assert leaked not in css.upper(), f"Leaked light color {leaked} in epub-dark"
        # Check every rule's color against its own background-color (if present) or #111015
        for decl_block in re.findall(r"\{([^}]+)\}", css):
            fg_m = re.search(r"(?<![a-z-])color:(#[0-9A-Fa-f]{6})", decl_block, re.I)
            bg_m = re.search(r"background-color:(#[0-9A-Fa-f]{6})", decl_block, re.I)
            if fg_m:
                bg = bg_m.group(1) if bg_m else "#111015"
                assert _ratio(fg_m.group(1), bg) >= 4.5, f"EPUB dark contrast fail: {decl_block}"
    elif scheme == "auto":
        assert "@media (prefers-color-scheme: dark)" in xhtml
        assert "body.dark" in xhtml
        assert "body.doxtr-scheme-dark" in xhtml


@pytest.mark.integration
@pytest.mark.skipif(
    not (HAS_AUBERGINE and HAS_EPUB_CORE and HAS_THEME_CORE),
    reason="Aubergine + EPUB core required",
)
def test_epub_auto_scopes_out_song_selectors_when_only_progression_present(tmp_path: Path):
    rst = textwrap.dedent(
        """
        Grid Only
        =========

        Play :chord:`Am` cleanly.

        .. chord-progression::
           :key: C

           | C | F | G | C |
        """
    )
    conf = (
        'project = "GridEPUB"\n'
        'author = "Test"\n'
        'extensions = ["doxtr_theme_aubergine", "doxtr_music"]\n'
        'epub_theme = "doxtr_epub_aubergine"\n'
        'doxtr_color_scheme = "auto"\n'
    )
    out = _run_sphinx(tmp_path, "epub", conf, rst_text=rst)
    all_xhtml = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in out.glob("*.xhtml"))
    assert "doxtr-line-epub" not in all_xhtml
    assert ".doxtr-chord-inline" in (out / "index.xhtml").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 4. Unit tests: check_song_contrast local backgrounds & standalone fallback
# ---------------------------------------------------------------------------


def test_check_song_contrast_checks_element_local_background():
    song = dm_nodes.SongNode()
    song["typography"] = {
        "title": {"color": "#F8FAFC", "background": "#FFFFFF"},  # ~1.04:1 fail!
        "section-title": {"color": "#111015", "background": "#FAF8FC"},  # pass
    }
    sec = dm_nodes.SectionNode()
    sec["kind"] = "verse"
    sec["typography_title"] = {"color": "#FFFFFF", "background": "#FAF8FC"}  # ~1.05:1 fail!
    sec["typography_body"] = {"color": "#111318", "background": "#F2ECF9"}  # pass
    song.append(sec)

    warnings = []
    flagged = a11y.check_song_contrast(song, warn=warnings.append, background="#FFFFFF")
    flagged_names = {name for name, _ in flagged}
    assert "title" in flagged_names
    assert "section-verse-title" in flagged_names
    assert "section-title" not in flagged_names
    assert "section-verse-body" not in flagged_names
    assert len(warnings) == 2

    # Invert scenario: passing dark box colors yield zero warnings.
    ok_song = dm_nodes.SongNode()
    ok_song["typography"] = {"section-title": {"color": "#F3F1F8", "background": "#1A1721"}}
    sec_ok = dm_nodes.SectionNode()
    sec_ok["kind"] = "chorus"
    sec_ok["typography_title"] = {"color": "#F3F1F8", "background": "#1A1721"}
    ok_song.append(sec_ok)
    ok_warnings = []
    assert a11y.check_song_contrast(ok_song, warn=ok_warnings.append, background="#111015") == []
    assert ok_warnings == []


def test_standalone_fallback_when_theme_core_unavailable(tmp_path: Path, monkeypatch):
    real_import = __import__

    def _blocked(name, *args, **kwargs):
        if name.startswith(("doxtr_theme_core", "doxtr_pdf_theme_core")):
            raise ImportError("simulated standalone environment")
        return real_import(name, *args, **kwargs)

    for mod in list(sys.modules):
        if mod.startswith(("doxtr_theme_core", "doxtr_pdf_theme_core")):
            monkeypatch.setitem(sys.modules, mod, None)
    monkeypatch.setattr("builtins.__import__", _blocked)

    cfg = docutils.nodes.document.__new__(docutils.nodes.document)  # dummy object
    cfg.doxtr_theme_defaults = {}
    assert dd_resolve.ensure_contrast("#B00020", "#FFFFFF", cfg) == "#B00020"
    pal = dd_resolve.wcag_check_theme_palette({"page": "#FFFFFF", "text": "#111318"}, cfg)
    assert pal["text"] == "#111318"
    typo = {"lyrics": {"color": "#111318"}}
    assert dd_resolve.contrast_fix_typography(typo, cfg) is typo

    # Full HTML / LaTeX / EPUB builds with basic themes succeed without theme_core.
    rst = textwrap.dedent(
        """
        Standalone
        ==========

        .. song:: Solo

           [C]Simple [G]song
        """
    )
    conf = (
        'project = "Solo"\nauthor = "Solo"\n'
        'extensions = ["doxtr_music"]\n'
        'doxtr_music_autoload_theme = False\n'
        'html_theme = "basic"\n'
        'latex_documents = [("index", "solo.tex", "Solo", "Solo", "manual")]\n'
    )
    for idx, bld in enumerate(("html", "latex", "epub")):
        out = _run_sphinx(tmp_path / f"b{idx}", bld, conf, rst_text=rst)
        assert list(out.iterdir()), f"Expected output from standalone {bld} build"


# ---------------------------------------------------------------------------
# 5. In-process dual-mode unit coverage (no brand-theme registry imports)
# ---------------------------------------------------------------------------


def _make_dual_cfg(**extra):
    from types import SimpleNamespace

    light_pal = {
        "page": "#FFFFFF",
        "text": "#111318",
        "primary": "#5B21B6",
        "secondary": "#1D4ED8",
        "accent": "#C2410C",
        "warning": "#B45309",
        "surface": "#FAF8FC",
    }
    dark_pal = {
        "page": "#111015",
        "text": "#F3F1F8",
        "primary": "#C4B5FD",
        "secondary": "#60A5FA",
        "accent": "#FB923C",
        "warning": "#FBBF24",
        "surface": "#1A1721",
    }
    defaults = dict(
        html_theme="doxtr_aubergine",
        epub_theme="doxtr_epub_aubergine",
        doxtr_color_scheme="auto",
        doxtr_dark_mode=False,
        doxtr_dark_mode_strategy="auto",
        doxtr_music_theme_interop=True,
        doxtr_music_typography={},
        doxtr_music_singer_colors={},
        doxtr_wcag_level=4.5,
        doxtr_wcag_color_debug=False,
        doxtr_theme_defaults={
            "globals": {"light": {"main_font": "Ubuntu"}, "dark": {"main_font": "Ubuntu"}},
            "semantic_palette": dict(light_pal, dark=dict(dark_pal)),
        },
        doxtr_resolved_semantic_palette=dict(light_pal, dark=dict(dark_pal)),
        doxtr_dark_semantic_palette=dict(dark_pal),
    )
    defaults.update(extra)
    return SimpleNamespace(**defaults)


def test_inprocess_css_declarations_dual_and_global_style_blocks():
    from types import SimpleNamespace

    from doxtr_music import nodes as _nodes
    from doxtr_music import typography as T

    assert T.css_declarations_dual({}, {}) == ""
    same = T.css_declarations_dual(
        {"font": "Ubuntu", "size": "14pt", "color": "#111111"},
        {"font": "Ubuntu", "size": "14pt", "color": "#111111"},
        relative_size=True,
        warn=lambda _m: None,
    )
    assert "font-family:Ubuntu" in same
    assert "light-dark(" not in same

    diff = T.css_declarations_dual(
        {"color": "#5B21B6", "background": "#FAF8FC"},
        {"color": "#C4B5FD"},
        default_dark=True,
    )
    assert "background-color:transparent" in diff
    assert "light-dark(#FAF8FC,transparent)" in diff
    assert "light-dark(#5B21B6,#C4B5FD)" in diff

    light_res = {
        "title": {"color": "#5B21B6", "font": "Ubuntu", "size": "1.2em"},
        "chord": {"color": "#C0400C"},
        "lyrics": {"color": "#111318"},
        "section-title": {"background": "#FAF8FC"},
    }
    dark_res = {
        "title": {"color": "var(--dd-primary)", "font": "Ubuntu", "size": "1.2em"},
        "chord": {"color": "#FB923C"},
        "lyrics": {"color": "#F3F1F8"},
        "section-title": {},
    }
    html_block = T.global_typography_style_block(
        light_res,
        epub=False,
        light_resolved=light_res,
        dark_resolved=dark_res,
        default_dark=False,
    )
    assert "light-dark(#C0400C, #FB923C)" in html_block
    assert "var(--dd-text, currentColor)" in html_block
    assert "transparent" in html_block

    no_song_html = T.global_typography_style_block(
        light_res, epub=False, light_resolved=light_res, dark_resolved=dark_res, song_selectors=False
    )
    assert ".doxtr-chord-inline" in no_song_html
    assert ".doxtr-song-title" not in no_song_html

    epub_block = T.global_typography_style_block(
        light_res, epub=True, light_resolved=light_res, dark_resolved=dark_res
    )
    assert "@media (prefers-color-scheme: dark)" in epub_block
    assert "body.doxtr-scheme-dark" in epub_block
    assert "light-dark(" not in epub_block
    assert T.global_typography_style_block({}, epub=True, light_resolved={}, dark_resolved={}) == ""
    assert T.global_typography_style_block({}, epub=False, light_resolved={}, dark_resolved={}) == ""

    # Exercise add_global_typography_style guards (doctree=None, empty doc, inline doc, dual HTML & EPUB)
    from doxtr_music import theme_interop

    cfg = _make_dual_cfg()
    theme_interop.on_config_inited_theme_interop(None, cfg)
    app_html = SimpleNamespace(config=cfg, builder=SimpleNamespace(name="html"))
    ctx = {}
    T.add_global_typography_style(app_html, "p", "page.html", ctx, None)
    assert "metatags" not in ctx
    empty_doc = docutils.utils.new_document("empty")
    T.add_global_typography_style(app_html, "p", "page.html", ctx, empty_doc)
    assert "metatags" not in ctx

    inline_doc = docutils.utils.new_document("inline")
    inline_doc.append(_nodes.ChordNode("Am", inline=True))
    T.add_global_typography_style(app_html, "p", "page.html", ctx, inline_doc)
    assert ".doxtr-chord-inline" in ctx["metatags"]
    assert ".doxtr-song-title" not in ctx["metatags"]

    song_doc = docutils.utils.new_document("song")
    song_doc.append(_nodes.SongNode())
    for bname in ("html", "epub"):
        bctx = {}
        app_b = SimpleNamespace(config=cfg, builder=SimpleNamespace(name=bname))
        T.add_global_typography_style(app_b, "p", "page.html", bctx, song_doc)
        assert "doxtr-music-typography" in bctx["metatags"]


def test_inprocess_stamp_typography_and_html_dual_style_diff():
    from types import SimpleNamespace

    from doxtr_music import singer, theme_interop, typography as T
    from doxtr_music.builders import html as html_builder
    from doxtr_music.parsers.chordpro import parse_chordpro

    cfg = _make_dual_cfg(
        doxtr_music_singer_colors={"A": "#1A3D7A"},
    )
    theme_interop.on_config_inited_theme_interop(None, cfg)
    resolved_global = getattr(cfg, T.RESOLVED_CONFIG_ATTR)

    toks, meta = parse_chordpro(
        "{title: Test}\n{start_of_verse}\n{singer: A}\n[C]Word\n{end_of_verse}"
    )
    song = dm_nodes.build_nodes(toks, meta, {"typography": {"chord": {"color": "#B00020"}}})
    T.stamp_typography(song, resolved_global, config=cfg)
    singer.stamp_singer_colors(song, cfg)

    translator = SimpleNamespace(builder=SimpleNamespace(config=cfg))
    # Title matches global tier -> dual diff suppresses redundant inline style
    assert html_builder._style_attr_cell(
        song["typography"].get("title"),
        translator=translator,
        element_chain=("title",),
        light_cell=song.get("typography_light", {}).get("title"),
        dark_cell=song.get("typography_dark", {}).get("title"),
    ) == ""

    # Singer/chord differs from global -> emits light-dark(...)
    chord_node = next(song.findall(dm_nodes.ChordNode))
    chord_style = html_builder._style_attr(chord_node, translator=translator, element_name="chord")
    assert "light-dark(" in chord_style

    # Background-only partial diff triggers transparent fallback in _dual_diff_cells
    dl, dd = html_builder._dual_diff_cells(
        {"background": "#FEF3C7"},
        {"color": "#FFFFFF"},
        {},
        {},
        cfg,
    )
    assert dl["background"] == "#FEF3C7" and dd["background"] == "transparent"
    assert dl["color"] == "#111318" and dd["color"] == "#FFFFFF"

    # Exercise _contrast_fix_cell with fallback_fg on low-contrast background
    fixed = T._contrast_fix_cell({"background": "#FAF8FC"}, cfg, fallback_fg="#FFFFFF")
    assert _ratio(fixed["color"], "#FAF8FC") >= 4.5


def test_inprocess_dd_resolve_and_theme_interop_modes():
    cfg = _make_dual_cfg()
    assert dd_resolve.theme_page_background(cfg, mode="light") == "#FFFFFF"
    assert dd_resolve.theme_page_background(cfg, mode="dark") == "#111015"
    assert dd_resolve.theme_body_text_color(cfg, mode="light") == "#111318"
    assert dd_resolve.theme_body_text_color(cfg, mode="dark") == "#F3F1F8"

    dual = dd_resolve.resolve_dual_theme_palettes(cfg)
    assert dual is not None
    lp, dp, wcag, _, _ = dual
    assert lp["page"] == "#FFFFFF" and dp["page"] == "#111015" and wcag == 4.5

    # wcag_check_theme_palette: empty, no bg, and with bg
    assert dd_resolve.wcag_check_theme_palette({}, cfg) == {}
    assert dd_resolve.wcag_check_theme_palette({"primary": "#123456"}, cfg) == {"primary": "#123456"}
    checked = dd_resolve.wcag_check_theme_palette(
        {"page": "#111015", "primary": "#5B21B6", "text": "#111318"}, cfg
    )
    assert _ratio(checked["primary"], "#111015") >= 4.5
    assert _ratio(checked["text"], "#111015") >= 4.5

    # contrast_fix_typography parent inheritance & dark page fg check
    fixed = dd_resolve.contrast_fix_typography(
        {
            "lyrics": {"color": "#111318"},
            "section-title": {"color": "#FFFFFF"},
            "section-verse-title": {"background": "#FAF8FC"},
            "metadata": {"color": "#FFFFFF"},
            "meta-tempo": {"background": "#FAF8FC"},
            "chord": {"color": "#3B1764"},
        },
        cfg,
        mode="dark",
    )
    assert _ratio(fixed["section-verse-title"]["color"], "#FAF8FC") >= 4.5
    assert _ratio(fixed["meta-tempo"]["color"], "#FAF8FC") >= 4.5
    assert _ratio(fixed["chord"]["color"], "#111015") >= 4.5

    # Passthrough dark strategy -> no inversion
    pass_cfg = _make_dual_cfg(
        doxtr_dark_mode_strategy="passthrough",
        doxtr_dark_mode_strategy_resolved="passthrough",
    )
    assert dd_resolve.resolve_dd_color("#1A3D7A", pass_cfg, mode="dark") == "#1A3D7A"

    # theme_interop mode extraction + off-switch + dark string coercion + fonts
    from doxtr_music import theme_interop

    assert theme_interop._is_dark_config(_make_dual_cfg(doxtr_color_scheme="dark")) is True
    assert theme_interop._is_dark_config(_make_dual_cfg(doxtr_color_scheme="light")) is False
    assert theme_interop._is_dark_config(_make_dual_cfg(doxtr_dark_mode="true")) is True
    assert theme_interop._is_dark_config(_make_dual_cfg(doxtr_dark_mode=1)) is True
    assert theme_interop._theme_font_family({"globals": {"main_font": "Georgia"}}) == "Georgia"
    assert (
        theme_interop._theme_font_family(
            {"globals": {"light": {"main_font": "L"}, "dark": {"main_font": "D"}}},
            is_dark=True,
        )
        == "D"
    )
    assert theme_interop._extract_mode_palette(
        _make_dual_cfg(doxtr_active_semantic_palette={"page": "#111015", "text": "#F3F1F8"}),
        cfg.doxtr_theme_defaults,
        mode=None,
    )["page"] == "#111015"
    assert theme_interop._extract_mode_palette(cfg, cfg.doxtr_theme_defaults, mode="light")["page"] == "#FFFFFF"
    assert theme_interop._extract_mode_palette(cfg, cfg.doxtr_theme_defaults, mode="dark")["page"] == "#111015"

    off_cfg = _make_dual_cfg(doxtr_music_theme_interop=False)
    theme_interop.on_config_inited_theme_interop(None, off_cfg)
    assert getattr(off_cfg, theme_interop.RESOLVED_THEME_ATTR) == {}
