"""Copy-safe HTML visitors for the doxtr-music node tree (CHUNK-1-4).

Populates ``_VISITORS["html"]`` (the CHUNK-1-2 seam) with real visit/depart
bodies. This module fills the ``"html"`` bucket **only** — it never touches
``_VISITORS["latex"]`` / ``["epub"]`` (owned by CHUNK-2-1/2-2). Registration
stays in :mod:`doxtr_music.nodes`; here we just assign function bodies into the
existing registry, so later chunks add LaTeX/EPUB without editing this file.

Chord DOM contract (LOCKED — inherited by 3-4/4-2/4-3 and EPUB)
--------------------------------------------------------------

A chord is a **real inline element** carrying the chord as *text*, made
non-selectable::

    <span class="doxtr-chord" data-chord="Am" aria-hidden="true">Am</span>

with ``user-select: none`` and absolute positioning (see the CSS). Chords are
NOT rendered via ``::before { content: attr(data-chord) }`` — pseudo-element
content can neither carry the ``aria-label`` CHUNK-4-3 needs nor survive CSS
stripping (EPUB reflow), breaking accessibility + EPUB parity. The real chord
text lets CHUNK-4-3 swap ``aria-hidden`` for ``role="img"`` + ``aria-label`` and
lets CHUNK-3-4 localize the glyph — both without editing this file.
``data-chord`` remains as a redundant static hook (harness marker).

Copy-safety model (LOCKED PERMANENT GATE)
-----------------------------------------

Lyrics are the only *selectable* inline text, in logical DOM order; chord spans
are ``user-select: none`` and DOM-adjacent (never interleaved into lyric text).
``COPY_SAFE_ORDER_HTML``: after stripping every ``.doxtr-chord`` /
``.doxtr-singer`` wrapper from a ``.doxtr-song``, the residual text equals the
concatenated lyric tokens in logical order, and every chord span carries
``user-select:none``. CHUNK-3-4/4-1/4-2/4-3 MUST keep this unchanged.
"""

from __future__ import annotations

from docutils.nodes import SkipNode

from doxtr_music import nodes as _nodes

__all__ = ["register_html_visitors"]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _esc(translator, text):
    """HTML-escape ``text`` using the translator's own encoder."""
    return translator.encode(text)


def _kind_class(kind):
    """Return a safe CSS class fragment for a section kind."""
    if not kind:
        return ""
    safe = "".join(ch for ch in str(kind).lower() if ch.isalnum() or ch in "-_")
    return safe


def _translator_config(translator):
    if translator is None:
        return None
    return getattr(translator, "config", None) or getattr(
        getattr(translator, "builder", None), "config", None
    )


def _norm_style_val(val):
    return val.strip().lower() if isinstance(val, str) else val


def _dual_diff_cells(lcell, dcell, gl_cell, gd_cell, config):
    """Keep only light/dark attrs that differ from global light/dark rules."""
    from doxtr_music.typography import ATTRS

    lc = dict(lcell or {})
    dc = dict(dcell or {})
    gl = gl_cell or {}
    gd = gd_cell or {}
    diff_l = {}
    diff_d = {}
    for attr in ATTRS:
        lv = lc.get(attr)
        dv = dc.get(attr)
        g_lv = gl.get(attr)
        g_dv = gd.get(attr)
        if _norm_style_val(lv) == _norm_style_val(g_lv) and _norm_style_val(dv) == _norm_style_val(g_dv):
            continue
        if attr in ("color", "background") and (lv or dv) and not (lv and dv):
            if attr == "background":
                lv = lv or "transparent"
                dv = dv or "transparent"
            else:
                from doxtr_music.dd_resolve import theme_body_text_color

                lv = lv or g_lv or theme_body_text_color(config, mode="light") or "#111318"
                dv = dv or g_dv or theme_body_text_color(config, mode="dark") or "#F3F1F8"
        if lv is not None:
            diff_l[attr] = lv
        if dv is not None:
            diff_d[attr] = dv
    return diff_l, diff_d


def _style_attr(node, *, epub=False, translator=None, element_name=None):
    """Return a per-song ``style="..."`` attr from the stamped typography, or "".

    Per-song typography is stamped onto the styleable child nodes (CHUNK-4-1's
    ``stamp_typography``) as a plain ``{attr: value}`` dict under the reserved
    ``typography`` node attr. When building dual-mode HTML, compares against the
    injected global `<style>` rules and emits only diffs using ``light-dark()``.
    Singer color overrides typography *color* while preserving font/size.
    """
    from doxtr_music.typography import (
        RESOLVED_DARK_CONFIG_ATTR,
        RESOLVED_LIGHT_CONFIG_ATTR,
        css_declarations,
        css_declarations_dual,
        is_dual_mode_html_config,
    )

    config = _translator_config(translator) if not epub else None
    if config is not None and is_dual_mode_html_config(config):
        lcell = dict(node.get("typography_light") or node.get("typography") or {})
        dcell = dict(node.get("typography_dark") or node.get("typography") or {})
        sl = node.get("singer_color_light") or node.get("singer_color")
        sd = node.get("singer_color_dark") or node.get("singer_color")
        if sl:
            lcell["color"] = sl
        if sd:
            dcell["color"] = sd
        if not lcell and not dcell:
            return ""
        gl_all = getattr(config, RESOLVED_LIGHT_CONFIG_ATTR, None) or {}
        gd_all = getattr(config, RESOLVED_DARK_CONFIG_ATTR, None) or {}
        gl = gl_all.get(element_name) if element_name else {}
        gd = gd_all.get(element_name) if element_name else {}
        diff_l, diff_d = _dual_diff_cells(lcell, dcell, gl, gd, config)
        if not diff_l and not diff_d:
            return ""
        scheme = str(getattr(config, "doxtr_color_scheme", "auto") or "auto").strip().lower()
        default_dark = scheme == "dark" or bool(getattr(config, "doxtr_dark_mode", False))
        decls = css_declarations_dual(diff_l, diff_d, default_dark=default_dark, relative_size=epub)
        return ' style="%s"' % decls if decls else ""

    cell = node.get("typography")
    singer_color = node.get("singer_color")
    if singer_color:
        cell = dict(cell or {})
        cell["color"] = singer_color
    if not cell:
        return ""
    decls = css_declarations(cell, relative_size=epub)
    if not decls:
        return ""
    return ' style="%s"' % decls


def _style_attr_cell(
    cell,
    *,
    epub=False,
    translator=None,
    element_chain=None,
    light_cell=None,
    dark_cell=None,
):
    """Return a ``style="..."`` attr from a resolved ``{attr: value}`` cell, or ""."""
    from doxtr_music.typography import (
        RESOLVED_DARK_CONFIG_ATTR,
        RESOLVED_LIGHT_CONFIG_ATTR,
        css_declarations,
        css_declarations_dual,
        is_dual_mode_html_config,
        resolve_element_cell,
    )

    config = _translator_config(translator) if not epub else None
    if config is not None and is_dual_mode_html_config(config):
        lcell = light_cell if light_cell is not None else cell
        dcell = dark_cell if dark_cell is not None else cell
        if not lcell and not dcell:
            return ""
        gl_all = getattr(config, RESOLVED_LIGHT_CONFIG_ATTR, None) or {}
        gd_all = getattr(config, RESOLVED_DARK_CONFIG_ATTR, None) or {}
        gl = resolve_element_cell(gl_all, element_chain) if element_chain else {}
        gd = resolve_element_cell(gd_all, element_chain) if element_chain else {}
        diff_l, diff_d = _dual_diff_cells(lcell, dcell, gl, gd, config)
        if not diff_l and not diff_d:
            return ""
        scheme = str(getattr(config, "doxtr_color_scheme", "auto") or "auto").strip().lower()
        default_dark = scheme == "dark" or bool(getattr(config, "doxtr_dark_mode", False))
        decls = css_declarations_dual(diff_l, diff_d, default_dark=default_dark, relative_size=epub)
        return ' style="%s"' % decls if decls else ""

    if not cell:
        return ""
    decls = css_declarations(cell, relative_size=epub)
    return ' style="%s"' % decls if decls else ""


#: Song-metadata keys rendered as a visible metadata block (in this order), plus
#: any other author-supplied keys. ``title`` is rendered separately (the song
#: title element); internal ``_``-prefixed keys and ``transpose`` are skipped.
_META_DISPLAY_LABELS = {
    "key": "Key",
    "tempo": "Tempo",
    "capo": "Capo",
    "artist": "Artist",
    "composer": "Composer",
    "album": "Album",
    "year": "Year",
    "time": "Time",
    "subtitle": "Subtitle",
}
_META_SKIP = frozenset({"title", "transpose"})


def _iter_display_meta(meta):
    """Yield ``(key, label, value)`` for each renderable metadata row.

    Skips the title (rendered as the song title), internal ``_``-prefixed keys,
    and control keys (``transpose``). Known keys use a friendly label; unknown
    author keys are title-cased. Preserves a stable, readable order (known keys
    first in ``_META_DISPLAY_LABELS`` order, then any extras alphabetically).
    """
    if not isinstance(meta, dict):
        return
    seen = set()
    for key in _META_DISPLAY_LABELS:
        if key in meta and key not in _META_SKIP:
            value = meta.get(key)
            if isinstance(value, str) and value.strip():
                seen.add(key)
                yield key, _META_DISPLAY_LABELS[key], value.strip()
    for key in sorted(meta):
        if key in seen or key in _META_SKIP or key.startswith("_"):
            continue
        value = meta.get(key)
        if isinstance(value, str) and value.strip():
            yield key, key.replace("_", " ").title(), value.strip()


# ---------------------------------------------------------------------------
# SongNode — <div class="doxtr-song" role="group"> + title element
# ---------------------------------------------------------------------------

def _visit_song(self, node):
    song_id = node["ids"][0] if node.get("ids") else ""
    title_id = node.get("title_id", "")
    meta = node.get("song_meta") or {}
    title = meta.get("title")

    id_attr = ' id="%s"' % self.attval(song_id) if song_id else ""
    dir_attr = ' dir="auto"'  # logical alignment; CHUNK-3-4 may switch to rtl
    # CHUNK-4-3 WCAG: name the group. When the song has a non-empty title we
    # point ``aria-labelledby`` at the title element's id; a titleless song
    # falls back to ``aria-label="Song"`` (never emit aria-labelledby pointing
    # at a missing/empty id). Only the song gets role="group" (singer runs do
    # NOT nest a group — avoids SR group-nesting noise).
    has_title = isinstance(title, str) and bool(title)
    if has_title and title_id:
        group_name_attr = ' aria-labelledby="%s"' % self.attval(title_id)
    else:
        group_name_attr = ' aria-label="Song"'
    self.body.append(
        '<div class="doxtr-song" role="group"%s%s%s>\n'
        % (group_name_attr, id_attr, dir_attr)
    )
    # A title element carrying id=title_id so aria-labelledby has a real target
    # even when the song has no {title} metadata (empty then). Title styling
    # (font/size/color/background) comes from the resolved ``title`` cell.
    resolved_typo = node.get("typography") or {}
    resolved_light = node.get("typography_light") or resolved_typo
    resolved_dark = node.get("typography_dark") or resolved_typo
    title_text = _esc(self, title) if has_title else ""
    title_id_attr = ' id="%s"' % self.attval(title_id) if title_id else ""
    title_style = _style_attr_cell(
        resolved_typo.get("title"),
        translator=self,
        element_chain=("title",),
        light_cell=resolved_light.get("title"),
        dark_cell=resolved_dark.get("title"),
    )
    self.body.append(
        '<p class="doxtr-song-title"%s%s>%s</p>\n'
        % (title_id_attr, title_style, title_text)
    )
    # Song-metadata block: render each renderable metadata row (key/tempo/…)
    # styled by its per-key cell (``meta-<key>`` over the generic ``metadata``).
    _emit_song_meta(self, meta, resolved_typo, resolved_light=resolved_light, resolved_dark=resolved_dark)
    # CHUNK-5-4 html_visit plugin hook: HTML-only custom injection point. The
    # hook(s) append to ``translator.body`` INSIDE a ``.doxtr-hook`` wrapper,
    # which the COPY_SAFE_ORDER_HTML strip removes by construction — so injected
    # markup can never pollute the copyable lyric stream (the strip set includes
    # ``doxtr-hook``). Config-value hook first, then registered hooks; each
    # exception is warned + skipped (never crashes the build). Only emitted when
    # a hook exists, so the wrapper is absent for the common no-hook case.
    _emit_html_visit(self, node)


def _emit_html_visit(self, node):
    """Invoke the ``html_visit`` hooks inside a copy-neutral ``.doxtr-hook`` wrapper.

    HTML-only (this module fills only ``_VISITORS["html"]`` — LaTeX/EPUB never
    fire it). The wrapper is opened only when at least one hook exists so a
    hook-free build emits no extra markup. Copy-safety (LOCKED): the wrapper
    carries ``doxtr-hook``, which the COPY_SAFE_ORDER_HTML strip removes.
    """
    from doxtr_music.hooks import (
        _html_visit_hooks,
        run_html_visit,
    )

    config = getattr(self, "config", None)
    has_config_hook = False
    if config is not None:
        has_config_hook = (
            getattr(config, "doxtr_music_html_visit_resolved", None) is not None
        )
    if not has_config_hook and not _html_visit_hooks:
        return
    self.body.append('<span class="doxtr-hook" aria-hidden="true">')
    run_html_visit(node, self, config)
    self.body.append("</span>")


def _depart_song(self, node):
    self.body.append("</div>\n")


def _emit_song_meta(self, meta, resolved_typo, *, resolved_light=None, resolved_dark=None):
    """Render the visible song-metadata block (key/tempo/…), per-key styled.

    Each row is ``<p class="doxtr-song-meta doxtr-song-meta-<key>">`` with a
    bold ``<span class="doxtr-song-meta-label">`` and the value. The per-key
    typography cell (``meta-<key>`` over the generic ``metadata``) is applied
    inline. No block is emitted when the song has no renderable metadata, so a
    bare song is unchanged. The metadata block is copy-neutral (outside any
    lyric line) and carries no song-chord classes.
    """
    from doxtr_music.typography import meta_element_names, resolve_element_cell

    rows = list(_iter_display_meta(meta))
    if not rows:
        return
    l_typo = resolved_light if resolved_light is not None else resolved_typo
    d_typo = resolved_dark if resolved_dark is not None else resolved_typo
    self.body.append('<dl class="doxtr-song-meta-list">\n')
    for key, label, value in rows:
        chain = meta_element_names(key)
        cell = resolve_element_cell(resolved_typo, chain)
        lcell = resolve_element_cell(l_typo, chain)
        dcell = resolve_element_cell(d_typo, chain)
        style = _style_attr_cell(
            cell,
            translator=self,
            element_chain=chain,
            light_cell=lcell,
            dark_cell=dcell,
        )
        self.body.append(
            '<div class="doxtr-song-meta doxtr-song-meta-%s"%s>'
            '<dt class="doxtr-song-meta-label">%s</dt>'
            '<dd class="doxtr-song-meta-value">%s</dd></div>\n'
            % (self.attval(key), style, _esc(self, label), _esc(self, value))
        )
    self.body.append("</dl>\n")


# ---------------------------------------------------------------------------
# SectionNode — labeled <section>
# ---------------------------------------------------------------------------

def _visit_section(self, node):
    from doxtr_music.typography import section_element_names

    kind = _kind_class(node.get("kind"))
    label = node.get("label") or ""
    cls = "doxtr-section"
    if kind:
        cls += " doxtr-section-%s" % kind
    self.body.append('<section class="%s">\n' % cls)
    title_chain, body_chain = section_element_names(node.get("kind"))
    if label:
        title_cell = node.get("typography_title")
        title_style = _style_attr_cell(
            title_cell,
            translator=self,
            element_chain=title_chain,
            light_cell=node.get("typography_title_light", title_cell),
            dark_cell=node.get("typography_title_dark", title_cell),
        )
        self.body.append(
            '<p class="doxtr-section-label"%s>%s</p>\n'
            % (title_style, _esc(self, label))
        )
    # A body wrapper carries the section-body styling (font/size/color/bg) so it
    # applies to the whole section's lines. Always emitted (even unstyled) so
    # the DOM shape is stable and the global ``section-body`` CSS has a target.
    body_cell = node.get("typography_body")
    body_style = _style_attr_cell(
        body_cell,
        translator=self,
        element_chain=body_chain,
        light_cell=node.get("typography_body_light", body_cell),
        dark_cell=node.get("typography_body_dark", body_cell),
    )
    self.body.append('<div class="doxtr-section-body"%s>\n' % body_style)


def _depart_section(self, node):
    self.body.append("</div>\n")
    self.body.append("</section>\n")


# ---------------------------------------------------------------------------
# LineNode — collect-then-render chord-over-word columns
# ---------------------------------------------------------------------------
#
# A song line stores its chords and lyric words as SEPARATE column-ordered
# streams under a LineNode (or a nested SingerSpanNode): all ChordNodes first,
# then all LyricNodes (see ``build_nodes``). Emitting them in tree order with a
# single ``inset-inline-start: 0`` would pile every chord at the line's left
# edge (they'd all "smush" together). Instead — mirroring the LaTeX/EPUB
# collect-then-render approach — the HTML visitor COLLECTS the line's chords and
# lyric words (with their singer context) into a per-line buffer during child
# visits and RENDERS the whole line in ``_depart_line`` as a flow of stacked
# inline-block COLUMNS: each lyric word is a column, and a chord covering that
# word's logical column sits absolutely-positioned above JUST that word (so the
# chord aligns over the lyric it precedes). Inter-word spacing is reconstructed
# from the column gaps (the CHUNK-1-3 authority; spacing is never stored).
#
# Copy-safety (LOCKED) is preserved: each chord is still a real, non-selectable
# ``.doxtr-chord`` span (``user-select:none`` in CSS), DOM-adjacent to but
# separate from its lyric word, so the COPY_SAFE_ORDER_HTML strip leaves the
# lyric stream in logical order. Singer runs (CHUNK-4-2/4-3) still emit their
# ``.doxtr-singer`` wrapper with the visible non-color cue.


def _visit_line(self, node):
    # Fresh per-line collection buffer. ``items`` is a flat list of collected
    # chords/lyrics in tree order, each tagged with the singer id in effect, so
    # _depart_line can pair chords with words by column and re-wrap singer runs.
    self._dm_html_line = {"items": []}


def _depart_line(self, node):
    buf = getattr(self, "_dm_html_line", None)
    self._dm_html_line = None
    self.body.append('<div class="doxtr-line">')
    if buf is not None:
        self.body.append(_render_html_line_flow(self, buf))
    self.body.append("</div>\n")


def _current_html_singer(self):
    """Return the innermost open singer id for the current line (or ``None``)."""
    stack = getattr(self, "_dm_html_singer_stack", None)
    return stack[-1] if stack else None


def _render_html_line_flow(self, buf):
    """Render one song line as chord-over-word columns, grouped by singer run.

    Walks the line's lyric words in ascending logical ``column`` and emits, for
    each word, a ``.doxtr-col`` inline-block wrapper holding the covering chord
    (an absolutely-positioned ``.doxtr-chord`` span above) and the selectable
    ``.doxtr-lyric`` word below. Chords with no covered word (a chord-only line,
    or a trailing/leading chord that binds to no word) get their own column with
    a non-breaking-space lyric placeholder so the chord still shows. Inter-word
    spacing is reconstructed from column gaps. Adjacent words attributed to the
    same singer are wrapped together in one ``.doxtr-singer`` run (carrying the
    WCAG visible cue + SR label) so copy-safety and the CHUNK-4-2/4-3 markers
    are preserved.
    """
    items = buf.get("items") or []
    chords = [it for it in items if it["kind"] == "chord"]
    lyrics = [it for it in items if it["kind"] == "lyric"]

    # Build the ordered list of columns. Each column is
    # ``(singer, chord_item_or_None, lyric_item_or_None)``.
    columns = _pair_columns(chords, lyrics)
    if not columns:
        return ""
    return _emit_columns(self, columns)


def _pair_columns(chords, lyrics):
    """Pair chords with the lyric word each sits over; return ordered columns.

    A chord binds to the lyric word covering its column (``wcol <= col <
    wcol+len``), else the nearest FOLLOWING word (the ``[G]Amazing`` layout).
    Multiple chords over one word stack into that word's column (rare); a chord
    binding to no word becomes a standalone chord-only column at its position.
    Returns a list of ``(singer, [chord_items], lyric_item_or_None, column)``
    sorted by logical column.
    """
    lyric_sorted = sorted(
        lyrics, key=lambda it: (it["column"] if it["column"] is not None else 0)
    )
    # Map each chord to a target lyric index (or None → standalone column).
    word_chords = {id(w): [] for w in lyric_sorted}
    standalone = []
    for ch in chords:
        col = ch["column"]
        target = None
        if col is not None and lyric_sorted:
            covering = following = None
            for w in lyric_sorted:
                wcol = w["column"]
                if wcol is None:
                    continue
                wlen = max(len(w["text"]), 1)
                if wcol <= col < wcol + wlen:
                    covering = w
                    break
                if wcol >= col and following is None:
                    following = w
            target = covering or following
        if target is not None:
            word_chords[id(target)].append(ch)
        else:
            standalone.append(ch)

    columns = []
    for w in lyric_sorted:
        columns.append(
            (w["singer"], word_chords[id(w)], w,
             w["column"] if w["column"] is not None else 0)
        )
    for ch in standalone:
        columns.append(
            (ch["singer"], [ch], None,
             ch["column"] if ch["column"] is not None else 0)
        )
    columns.sort(key=lambda c: c[3])
    return columns


def _emit_columns(self, columns):
    """Emit the column flow, grouping consecutive same-singer columns.

    Inter-word spacing is reconstructed from the gap between a word's end column
    and the next column's start column: a real space is placed BETWEEN columns
    (as a plain text node, selectable, so the copied lyric stream keeps word
    separation). Singer runs wrap the ``.doxtr-col`` groups.
    """
    out = []
    run_singer = _SENTINEL = object()
    prev_end = None
    for singer, chord_items, lyric_item, column in columns:
        # Open/close singer runs as the attribution changes.
        if singer != run_singer:
            if run_singer is not _SENTINEL and run_singer is not None:
                out.append("</span>")
            run_singer = singer
            if singer is not None:
                out.append(_open_singer_run(self, singer))
        # Inter-word spacing (a plain, selectable space between columns).
        if prev_end is not None:
            gap = column - prev_end
            out.append(" " if gap <= 0 else " " * gap)
        out.append(_emit_column(self, chord_items, lyric_item))
        text = lyric_item["text"] if lyric_item is not None else ""
        prev_end = column + max(len(text), 1)
    if run_singer is not _SENTINEL and run_singer is not None:
        out.append("</span>")
    return "".join(out)


def _open_singer_run(self, singer):
    """Return the opening ``.doxtr-singer`` markup + WCAG cues for a run.

    Mirrors the CHUNK-4-3 singer wrapper: the ``data-singer`` hook, a VISIBLE
    non-color cue (WCAG 1.4.1) and an SR-only label (WCAG 1.3.1/4.1.2), both
    inside the stripped wrapper so the copied lyric stream excludes them.
    """
    from doxtr_music.a11y import (
        VISUALLY_HIDDEN_STYLE,
        singer_sr_label,
        singer_visible_cue,
    )

    parts = ['<span class="doxtr-singer" data-singer="%s">' % self.attval(singer)]
    cue = singer_visible_cue(singer)
    if cue:
        parts.append(
            '<span class="doxtr-singer-cue" aria-hidden="true">%s</span>'
            % _esc(self, cue)
        )
    sr = singer_sr_label(singer)
    if sr:
        parts.append(
            '<span class="doxtr-sr-only" style="%s">%s</span>'
            % (VISUALLY_HIDDEN_STYLE, _esc(self, sr))
        )
    return "".join(parts)


def _emit_column(self, chord_items, lyric_item):
    """Render one chord-over-word column: chord(s) stacked above the lyric word.

    The ``.doxtr-col`` inline-block is the positioning context for its chords
    (the CSS pins ``.doxtr-chord`` to the column's inline start, so a chord sits
    over ITS OWN word rather than the whole line's left edge). A column with no
    lyric word (a chord-only line / unbound chord) uses a non-breaking-space
    placeholder so the column still reserves width for the chord.

    Intra-word chords (e.g. ``[G]chari[D]ot`` — two chords over one word) are
    offset horizontally by the chord's character position INSIDE the word so the
    second chord sits over the syllable it precedes rather than stacking on top
    of the first. The offset is a logical ``inset-inline-start`` in ``ch`` units
    approximated from ``chord.column - word.column``; proportional lyric fonts
    make this approximate (exact intra-word alignment is the monospace EPUB /
    PDF job), but it keeps overlapping chords legible.
    """
    out = ['<span class="doxtr-col">']
    word_col = None
    if lyric_item is not None and lyric_item.get("column") is not None:
        word_col = lyric_item["column"]
    for ch in chord_items:
        offset = None
        ccol = ch.get("column")
        if word_col is not None and ccol is not None and ccol > word_col:
            offset = ccol - word_col
        out.append(_chord_span_html(self, ch["node"], intra_word_offset=offset))
    if lyric_item is not None:
        out.append(_lyric_span_html(self, lyric_item["node"]))
    else:
        # Placeholder so the column has width for the standalone chord; the
        # nbsp is non-selectable to keep the copied lyric stream clean.
        out.append('<span class="doxtr-col-pad" aria-hidden="true">&#160;</span>')
    out.append("</span>")
    return "".join(out)


# ---------------------------------------------------------------------------
# ChordNode — the real, non-selectable chord span (positioned above)
# ---------------------------------------------------------------------------

def _visit_chord(self, node):
    # Effective English chord kept for the ``data-chord`` source-recovery hook.
    # The VISIBLE display string is resolved by the single shared helper
    # (CHUNK-3-4): roman-if-set (replace mode) else localize to the configured
    # chord system. Localization is the last render step, applied to the
    # effective (post-transpose) chord (CHUNK-3-2 contract).
    from docutils.nodes import SkipNode

    from doxtr_music.engine.i18n import resolve_chord_display

    # A ``:chord:`` role (CHUNK-3-5) is ordinary readable prose text, NOT a
    # positioned song chord. It uses the distinct ``.doxtr-chord-inline`` class
    # (no absolute positioning / no ``user-select:none`` / no ``aria-hidden``)
    # so the song-chord CSS never leaks onto prose chords and CHUNK-4-3 need not
    # touch role output. Inline roles are emitted directly (never buffered into
    # a line).
    if node.get("inline_role"):
        chord = node.get("chord", "")
        effective = node.get("transposed") or chord
        display = resolve_chord_display(node, self.config)
        self.body.append(
            '<span class="doxtr-chord-inline" data-chord="%s"%s>%s</span>'
            % (
                self.attval(effective),
                _style_attr(node, translator=self, element_name="chord"),
                _esc(self, display),
            )
        )
        return
    # A song chord: COLLECT it into the current line buffer (rendered in column
    # order, paired with its lyric word, in _depart_line). Skip children.
    buf = getattr(self, "_dm_html_line", None)
    if buf is not None:
        buf["items"].append({
            "kind": "chord",
            "node": node,
            "column": node.get("column"),
            "text": node.get("chord", ""),
            "singer": _current_html_singer(self),
        })
        raise SkipNode
    # Defensive: a song chord outside a LineNode (should not happen) — emit the
    # positioned span directly so nothing is lost.
    self.body.append(_chord_span_html(self, node))


def _chord_span_html(self, node, intra_word_offset=None):
    """Return the positioned, non-selectable ``.doxtr-chord`` span markup.

    The element is a real, non-selectable ``.doxtr-chord`` span so the copy-safe
    DOM order is unaffected. ``data-chord`` keeps the effective English chord so
    tooling/tests can recover the source chord behind a numeral or a localized
    glyph. Per-song typography rides an inline ``style`` (CHUNK-4-1).

    ``intra_word_offset`` (int or ``None``) shifts a chord that sits over a
    later syllable of a multi-chord word by that many ``ch`` from the column's
    inline start (a logical offset, so it flips under ``dir="rtl"``). ``None``
    leaves the chord at the column start (the common one-chord-per-word case).

    CHUNK-4-3 WCAG: ``role="img"`` + ``aria-label`` give an atomic accessible
    name and suppress the redundant visible-text read; DOM proximity to the
    following lyric word means the label is ``Chord: <display>`` only.
    """
    from doxtr_music.a11y import chord_aria_label
    from doxtr_music.engine.i18n import resolve_chord_display

    chord = node.get("chord", "")
    effective = node.get("transposed") or chord
    display = resolve_chord_display(node, self.config)
    inner = _chord_inner_html(self, node, display)
    style = _style_attr(node, translator=self, element_name="chord")
    if intra_word_offset:
        # Merge the intra-word offset into the inline style (logical property).
        decl = "inset-inline-start:%dch" % intra_word_offset
        if style:
            style = style[:-1] + ";" + decl + '"'  # splice before closing quote
        else:
            style = ' style="%s"' % decl
    return (
        '<span class="doxtr-chord" data-chord="%s" role="img" aria-label="%s"%s>'
        '%s</span>'
        % (self.attval(effective), self.attval(chord_aria_label(display)),
           style, inner)
    )


def _chord_inner_html(self, node, display):
    """Return the chord span's inner HTML, styling an alongside numeral part.

    In ``alongside`` mode the numeral segment is wrapped in an inner
    ``<span class="doxtr-roman-inline">`` carrying the resolved ``roman``
    typography (font/size/color) so the numeral can look different from the
    chord.  Newline segments become ``<br>`` (a stacked ``{chord}\n{roman}``
    template).  For ``off``/``replace`` there is a single part, so this is just
    the escaped display text.
    """
    from doxtr_music.engine.i18n import resolve_chord_display_parts

    parts = resolve_chord_display_parts(node, self.config)
    if len(parts) == 1:
        return _esc(self, display)
    roman_cell = node.get("roman_typography")
    roman_style = _style_attr_cell(
        roman_cell,
        translator=self,
        element_chain=("roman",),
        light_cell=node.get("roman_typography_light", roman_cell),
        dark_cell=node.get("roman_typography_dark", roman_cell),
    )
    out = []
    for kind, text in parts:
        if kind == "roman":
            out.append(
                '<span class="doxtr-roman-inline"%s>%s</span>'
                % (roman_style, _esc(self, text))
            )
        else:
            # chord / literal: escape; a newline becomes a <br> for stacking.
            out.append(_esc(self, text).replace("\n", "<br>"))
    return "".join(out)


def _depart_chord(self, node):
    pass  # self-contained inline element


# ---------------------------------------------------------------------------
# LyricNode — inline selectable text (the only copyable content)
# ---------------------------------------------------------------------------

def _visit_lyric(self, node):
    # COLLECT the lyric word into the current line buffer (paired with its chord
    # + reconstructed spacing in _depart_line). Skip children.
    buf = getattr(self, "_dm_html_line", None)
    if buf is not None:
        buf["items"].append({
            "kind": "lyric",
            "node": node,
            "column": node.get("column"),
            "text": node.astext(),
            "singer": _current_html_singer(self),
        })
        raise SkipNode
    # Defensive: a lyric outside a LineNode (should not happen) — emit directly.
    self.body.append(_lyric_span_html(self, node))
    raise SkipNode


def _lyric_span_html(self, node):
    """Return the selectable ``.doxtr-lyric`` span markup (the only copyable text)."""
    return (
        '<span class="doxtr-lyric"%s>%s</span>'
        % (
            _style_attr(node, translator=self, element_name="lyrics"),
            _esc(self, node.astext()),
        )
    )


def _depart_lyric(self, node):  # pragma: no cover - SkipNode short-circuits
    pass


# ---------------------------------------------------------------------------
# SingerSpanNode — transparent wrapper (color added in CHUNK-4-2)
# ---------------------------------------------------------------------------

def _visit_singer(self, node):
    # A singer span is a positional attribution change within a line. Because the
    # line's chords/lyrics are COLLECTED and rendered in _depart_line (paired by
    # column, grouped into singer runs there), the singer visitor only tracks
    # the CURRENT singer id on a small stack so each collected chord/lyric is
    # tagged with its attribution. It emits no inline markup of its own — the
    # ``.doxtr-singer`` wrapper + WCAG cues are emitted by ``_open_singer_run``
    # at render time (copy-safety + CHUNK-4-2/4-3 markers preserved).
    #
    # A singer span outside a LineNode (should not happen) falls back to the
    # legacy inline wrapper so nothing is lost.
    stack = getattr(self, "_dm_html_singer_stack", None)
    if stack is None:
        stack = self._dm_html_singer_stack = []
    stack.append(node.get("singer") or None)
    if getattr(self, "_dm_html_line", None) is None:
        self.body.append(_open_singer_run(self, node.get("singer") or ""))
        node["_dm_html_inline_singer"] = True


def _depart_singer(self, node):
    stack = getattr(self, "_dm_html_singer_stack", None)
    if stack:
        stack.pop()
    if node.get("_dm_html_inline_singer"):
        self.body.append("</span>")


# ---------------------------------------------------------------------------
# RomanNode — a standalone roman numeral (:roman: role / progression cell)
# ---------------------------------------------------------------------------
#
# CHUNK-3-3 owns the RomanNode HTML visitor for all three formats. It renders a
# selectable ``.doxtr-roman`` span holding the numeral (standalone romans ARE
# meaningful text, unlike positioned chord labels). A chord *displayed with* its
# roman is handled by the chord visitor's replace-mode, not this node.


def _visit_roman(self, node):
    from doxtr_music.a11y import roman_aria_label

    numeral = node.get("roman", "")
    # An author-literal ``:roman:`` role is readable prose (a11y-exempt, like the
    # inline ``:chord:`` role): emit a plain selectable span. A musical roman
    # (analysis / progression cell) carries role="img" + aria-label so screen
    # readers announce "Roman numeral: IV" atomically rather than a bare glyph.
    if node.get("inline_role"):
        self.body.append(
            '<span class="doxtr-roman"%s>%s</span>'
            % (
                _style_attr(node, translator=self, element_name="roman"),
                _esc(self, numeral),
            )
        )
        return
    self.body.append(
        '<span class="doxtr-roman" role="img" aria-label="%s"%s>%s</span>'
        % (
            self.attval(roman_aria_label(numeral)),
            _style_attr(node, translator=self, element_name="roman"),
            _esc(self, numeral),
        )
    )


def _depart_roman(self, node):
    pass  # self-contained inline element


# ---------------------------------------------------------------------------
# KeyNode — a standalone key name (:key: role, CHUNK-3-5)
# ---------------------------------------------------------------------------
#
# A key is meaningful, selectable prose text rendered inline as a
# ``.doxtr-key`` span. It is localized as a NOTE NAME (root + optional ``m``
# minor-mode suffix) via ``localize_chord`` so minor keys localize (``Bm``→``Hm``
# in German); a free-text (non-note) key passes through unchanged. No
# ``aria-hidden`` (ordinary readable prose — CHUNK-4-3 exempt).


def _visit_key(self, node):
    from doxtr_music.engine.i18n import resolve_key_display

    key = node.get("key", "")
    display = resolve_key_display(key, self.config)
    self.body.append('<span class="doxtr-key">%s</span>' % _esc(self, display))


def _depart_key(self, node):
    pass  # self-contained inline element


# ---------------------------------------------------------------------------
# ChordProgressionNode grid (CHUNK-4-4) — a semantic <table>, no lyrics
# ---------------------------------------------------------------------------
#
# A progression is a genuine data grid (chords/roman, no chord-over-lyric
# alignment), so it renders as a self-contained semantic ``<table>`` with a
# ``<caption>`` (WCAG data-table semantics, sufficient for a static grid — NOT
# dependent on the song-scoped CHUNK-4-3). Chord cells localize via
# ``localize_chord`` directly (the separate-roman-cell model, distinct from a
# song ``ChordNode.roman`` annotation); a chord cell that also carries a computed
# ``roman`` (``:roman-numerals:`` + ``:key:``) renders the chord then the numeral.


def _visit_progression(self, node):
    self.body.append('<table class="doxtr-progression">')
    self.body.append(
        '<caption class="doxtr-sr-only">Chord progression</caption>'
    )
    self.body.append("<tbody>")


def _depart_progression(self, node):
    self.body.append("</tbody></table>\n")


def _visit_progression_row(self, node):
    self.body.append("<tr>")


def _depart_progression_row(self, node):
    self.body.append("</tr>")


def _visit_progression_cell(self, node):
    from doxtr_music.builders._progression import classify_progression_cell

    result = classify_progression_cell(node, self.config)
    kind = result[0]
    if kind == "chord":
        _, display, roman = result
        self.body.append(
            '<td class="doxtr-progression-cell"><span class="doxtr-chord">'
            '%s</span>' % _esc(self, display)
        )
        if roman:
            from doxtr_music.a11y import roman_aria_label
            self.body.append(
                ' <span class="doxtr-roman" role="img" aria-label="%s">'
                '%s</span>'
                % (self.attval(roman_aria_label(roman)), _esc(self, roman))
            )
        self.body.append("</td>")
        raise SkipNode
    if kind == "roman":
        from doxtr_music.a11y import roman_aria_label

        numeral = result[1]
        self.body.append(
            '<td class="doxtr-progression-cell"><span class="doxtr-roman" '
            'role="img" aria-label="%s">%s</span></td>'
            % (self.attval(roman_aria_label(numeral)), _esc(self, numeral))
        )
        raise SkipNode
    # empty / spacer (or literal passthrough Text): emit the cell + any text.
    text = result[1]
    self.body.append(
        '<td class="doxtr-progression-cell">%s</td>' % _esc(self, text)
    )
    raise SkipNode


def _depart_progression_cell(self, node):  # pragma: no cover - SkipNode
    pass


# ---------------------------------------------------------------------------
# Registration into the _VISITORS["html"] seam
# ---------------------------------------------------------------------------

def register_html_visitors():
    """Assign the real HTML visitor bodies into ``_VISITORS["html"]``.

    Called from :func:`doxtr_music.setup`. Overwrites the CHUNK-1-2 placeholder
    no-op HTML visitors with the real copy-safe renderers. Never touches the
    ``latex``/``epub`` buckets.
    """
    html = _nodes._VISITORS["html"]
    html[_nodes.SongNode] = (_visit_song, _depart_song)
    html[_nodes.SectionNode] = (_visit_section, _depart_section)
    html[_nodes.LineNode] = (_visit_line, _depart_line)
    html[_nodes.ChordNode] = (_visit_chord, _depart_chord)
    html[_nodes.LyricNode] = (_visit_lyric, _depart_lyric)
    html[_nodes.SingerSpanNode] = (_visit_singer, _depart_singer)
    html[_nodes.RomanNode] = (_visit_roman, _depart_roman)
    # CHUNK-3-5 adds ONLY the new KeyNode visitor by plain dict assignment
    # (RomanNode is owned by CHUNK-3-3 above; ChordNode reuses its existing
    # visitor with the inline_role branch). No add_node(override=True).
    html[_nodes.KeyNode] = (_visit_key, _depart_key)
    # CHUNK-4-4 adds the progression grid nodes by plain dict assignment.
    html[_nodes.ChordProgressionNode] = (_visit_progression, _depart_progression)
    html[_nodes.ProgressionRowNode] = (
        _visit_progression_row, _depart_progression_row)
    html[_nodes.ProgressionCellNode] = (
        _visit_progression_cell, _depart_progression_cell)
