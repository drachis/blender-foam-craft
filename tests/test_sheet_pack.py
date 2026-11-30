"""Packing pieces onto real stock sheets, and what Blender's packer does.

    python tools/run_tests.py --only sheet_pack

Feature (2026-11-19): foam comes in fixed sheets (24 x 48 in of L200 here),
so the UV layout is packed into sheet-sized regions, one sheet at a time,
with a count and a cost (foamcraft_drachis/foam_stock.py). The packer is
Blender's own `bpy.ops.uv.pack_islands`; the first checks pin down what it
does, since the operator is built on those behaviours:

- scale off keeps pieces true-size and lets what does not fit spill outside
  the target, rather than shrinking or refusing (test_unscaled_overflow);
- margin_method 'ADD' is a margin in UV units round each island, so a gap G
  between pieces is margin G/2 (test_add_margin_is_uv_units);
- udim_source 'CUSTOM_REGION' packs into a rectangle set with
  `uv.custom_region_set`, which takes whole region *pixels* -- so it needs a
  UV editor, and the operator test needs a window.

Fixture: square pieces of a known size, UVs at 1 UV unit = 1 m (the UVs are
the face's own x, y), so the pattern's scale is exactly 1000 mm per UV unit
and every answer is arithmetic.
"""

import sys
import traceback

import bpy
import bmesh

_ADDON = "bl_ext.user_default.foamcraft_drachis"
if bpy.context.object and bpy.context.object.mode != 'OBJECT':
    bpy.ops.object.mode_set(mode='OBJECT')
# Re-enabled rather than purged from sys.modules, so the operator and panel
# this file drives are the edited ones (see tests/test_overlay_gui.py).
try:
    bpy.ops.preferences.addon_disable(module=_ADDON)
except Exception:                                        # noqa: BLE001
    pass
for _name in [n for n in list(sys.modules) if n.startswith(_ADDON)]:
    del sys.modules[_name]
bpy.ops.preferences.addon_enable(module=_ADDON)

import bl_ext.user_default.foamcraft_drachis.foam_stock as stock  # noqa: E402

_GUARD_TOOLS = r"O:\Work\BlenderPlugin\FoamCraft\tools"
if _GUARD_TOOLS not in sys.path:
    sys.path.insert(0, _GUARD_TOOLS)
import sandbox_guard  # noqa: E402

IN = 0.0254   # metres per inch


def _clear():
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    sandbox_guard.clear_scene()
    for collection in (bpy.data.objects, bpy.data.meshes):
        for block in list(collection):
            if block.users == 0:
                collection.remove(block)


def _squares(sides, name="Squares"):
    """One disjoint square per entry of `sides` (metres), in a row, each
    its own UV island with UV = xy in metres."""
    _clear()
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    x0 = 0.0
    for side in sides:
        vs = [bm.verts.new((x0 + dx, dy, 0.0))
              for dx, dy in ((0, 0), (side, 0), (side, side), (0, side))]
        f = bm.faces.new(vs)
        for l in f.loops:
            l[uv].uv = (l.vert.co.x, l.vert.co.y)
        x0 += side + 0.1
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


def _boxes(obj):
    """(min_u, min_v, max_u, max_v) per face, in face order."""
    me = obj.data
    layer = me.uv_layers.active.data
    out = []
    for p in me.polygons:
        us = [layer[i].uv.x for i in p.loop_indices]
        vs = [layer[i].uv.y for i in p.loop_indices]
        out.append((min(us), min(vs), max(us), max(vs)))
    return out


def _pack(obj, **kw):
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.select_all(action='SELECT')
    bpy.ops.uv.pack_islands(**kw)
    bpy.ops.object.mode_set(mode='OBJECT')


def _min_gap(boxes):
    """Smallest clearance between any two boxes (negative = overlap)."""
    best = float("inf")
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            dx = max(b[0] - a[2], a[0] - b[2])
            dy = max(b[1] - a[3], a[1] - b[3])
            best = min(best, max(dx, dy))
    return best


# ---------------------------------------------------------------------------
# Blender's packer

def test_pack_islands_properties():
    """What the redo panel of Pack Islands drives in this Blender.

    Read the way CLAUDE.md says to: get_rna_type, not cls.bl_rna.
    """
    props = {p.identifier: (sorted(e.identifier for e in p.enum_items)
                            if p.type == 'ENUM' else p.type)
             for p in bpy.ops.uv.pack_islands.get_rna_type().properties
             if p.identifier != "rna_type"}
    # What Pack Islands does when nobody sets an option, to compare with what
    # foam_stock passes (shape, rotation, margin) -- asked 2026-11-19.
    defaults = {p.identifier: (p.default if p.type != 'ENUM'
                               else p.default)
                for p in bpy.ops.uv.pack_islands.get_rna_type().properties
                if p.identifier != "rna_type"}
    return {"props": props, "defaults": defaults, "checks": {
        "scale_is_a_switch": props.get("scale") == 'BOOLEAN',
        "can_pack_to_a_custom_region":
            "CUSTOM_REGION" in props.get("udim_source", ()),
        "has_add_margin": "ADD" in props.get("margin_method", ()),
        "rotates_any_angle": "ANY" in props.get("rotate_method", ()),
        "region_is_set_by_an_operator":
            hasattr(bpy.ops.uv, "custom_region_set"),
    }}


def test_unscaled_overflow():
    """Twelve 0.3 m squares, scale off, into the 1 x 1 UV square.

    Nine fit (3 x 3 = 0.9). Measured 2026-11-19: all twelve keep their
    size, nine are inside, and the other three are placed outside it rather
    than shrunk or dropped -- which is what lets the operator fill one sheet
    and send the spill to the next.
    """
    obj = _squares([0.3] * 12)
    _pack(obj, scale=False, rotate=False, margin=0.0)
    boxes = _boxes(obj)
    sizes = {round(b[2] - b[0], 4) for b in boxes}
    inside = sum(1 for b in boxes
                 if b[0] >= -1e-4 and b[1] >= -1e-4
                 and b[2] <= 1 + 1e-4 and b[3] <= 1 + 1e-4)
    return {"inside_unit": inside, "checks": {
        "size_kept": sizes == {0.3},
        "nine_inside": inside == 9,
        "none_overlap": _min_gap(boxes) >= -1e-5,
    }}


def test_add_margin_is_uv_units():
    """margin_method 'ADD', margin m: pieces end up 2m apart and m in from
    the target's edge, in UV units -- measured 0.05 -> 0.1 apart.

    Both bounds: not less than 2m (they would touch after cutting), and not
    much more (the packer would be wasting foam the setting did not ask for).
    """
    obj = _squares([0.2] * 4)
    _pack(obj, scale=False, rotate=False, margin=0.05, margin_method='ADD')
    boxes = _boxes(obj)
    gap = _min_gap(boxes)
    edge = min(min(b[0], b[1]) for b in boxes)
    return {"gap": round(gap, 4), "edge": round(edge, 4), "checks": {
        "gap_is_twice_the_margin": abs(gap - 0.1) < 1e-3,
        "edge_inset_is_the_margin": abs(edge - 0.05) < 1e-3,
    }}


# ---------------------------------------------------------------------------
# foam_stock arithmetic

def test_stock_in_uv_and_sheet_of():
    """A 24 x 48 in sheet at 1000 mm per UV unit is 0.6096 x 1.2192 UV,
    the next one SHEET_SPACING of a width further on."""
    st = stock.stock_in_uv(24 * IN, 48 * IN, 1000.0, 1.0)
    pitch = 24 * IN * (1 + stock.SHEET_SPACING)
    r1 = st.rect(1)
    inside0 = (0.1, 0.1, 0.5, 1.0)
    inside1 = (r1[0] + 0.01, 0.0, r1[2] - 0.01, 1.2)
    straddle = (0.5, 0.1, r1[0] + 0.05, 0.4)
    above = (0.1, 1.1, 0.3, 1.3)
    left = (-0.2, 0.1, -0.1, 0.2)
    use = stock.usage([inside0, inside1, straddle, above, left], st)
    # Unit scale: the same sheet in a scene at 0.01 (centimetres) is a
    # hundredth the length in Blender units, so the same UV size needs the
    # lengths given in those units.
    st_cm = stock.stock_in_uv(24 * IN * 100, 48 * IN * 100, 1000.0, 0.01)
    return {"stock": [round(c, 5) for c in st], "usage": list(use), "checks": {
        "width": abs(st.width - 0.6096) < 1e-9,
        "height": abs(st.height - 1.2192) < 1e-9,
        "pitch": abs(st.pitch - pitch) < 1e-9,
        "on_sheet_0": stock.sheet_of(inside0, st) == 0,
        "on_sheet_1": stock.sheet_of(inside1, st) == 1,
        "straddling_is_on_neither": stock.sheet_of(straddle, st) is None,
        "above_is_off": stock.sheet_of(above, st) is None,
        "left_of_origin_is_off": stock.sheet_of(left, st) is None,
        "two_sheets_three_off": use.count == 2 and use.off_sheet == 3,
        "unit_scale_cancels": abs(st_cm.width - st.width) < 1e-9,
        "no_size_no_stock": stock.stock_in_uv(0.0, 1.0, 1000.0, 1.0) is None,
    }}


class _S:
    """The settings shopping_line reads, without a scene."""
    sheet_width = 24 * IN
    sheet_height = 48 * IN
    foam_grade = 'L200'
    foam_thickness = 0.5 * IN
    sheet_price = 20.50
    tax_rate = 8.0
    currency = "$"


def test_cost_and_shopping_line():
    """The user's numbers: $20.50 a sheet. 3 sheets with 8% tax is
    61.50 + 4.92 = 66.42; the line names the stock the way it is sold."""
    sub, tax, total = stock.cost(3, 20.50, 8.0)
    line = stock.shopping_line(3, _S)
    s0 = type("S0", (_S,), {"sheet_price": 0.0})
    s1 = type("S1", (_S,), {"tax_rate": 0.0})
    metric = type("SM", (_S,), {"sheet_width": 0.6, "sheet_height": 1.2,
                                "foam_thickness": 0.01})
    return {"line": line, "metric": stock.shopping_line(1, metric),
            "checks": {
        "subtotal": abs(sub - 61.50) < 1e-9,
        "tax": abs(tax - 4.92) < 1e-9,
        "total": abs(total - 66.42) < 1e-9,
        "line": line == ("3 sheets of 24 x 48 in L200, 1/2 in; "
                         "about $66.42 with 8% tax"),
        "no_price_no_cost": stock.shopping_line(3, s0)
                            == "3 sheets of 24 x 48 in L200, 1/2 in",
        "no_tax_no_tax_note": stock.shopping_line(1, s1)
                              == "1 sheet of 24 x 48 in L200, 1/2 in; "
                                 "about $20.50",
        "metric_stock_in_cm": stock.shopping_line(1, metric).startswith(
            "1 sheet of 60.0 x 120.0 cm L200, 10.0 mm"),
    }}


def test_attempt_plan():
    """Every rotation choice from the layout as found, then again from the
    best so far, until the count; Rotate Pieces off tries only no rotation.
    And the score: fewest left off, then fewest sheets, then the emptiest
    last sheet."""
    six = stock.plan_attempts(True, 6)
    off3 = stock.plan_attempts(False, 3)
    A = stock.Attempt
    ranked = sorted([A(1, "a", "as found", 2, 0, 0.1),
                     A(2, "b", "as found", 1, 0, 0.9),
                     A(3, "c", "as found", 1, 1, 0.0),
                     A(4, "d", "from best", 1, 0, 0.5)],
                    key=lambda a: a.score())
    return {"six": six, "checks": {
        "variants_then_from_best": [(n, st) for n, _r, _m, st in six] == [
            ("any angle", "as found"), ("90 degree steps", "as found"),
            ("no rotation", "as found"), ("any angle", "from best"),
            ("90 degree steps", "from best"), ("no rotation", "from best")],
        "methods": [(r, m) for _n, r, m, _s in six[:3]]
                   == [(True, 'ANY'), (True, 'CARDINAL'), (False, 'ANY')],
        "rotate_off_never_turns": all(not r for _n, r, _m, _s in off3)
                                  and len(off3) == 3,
        "at_least_one": len(stock.plan_attempts(True, 0)) == 1,
        "score_order": [a.number for a in ranked] == [4, 2, 1, 3],
    }}


def test_sheets_by_area():
    """Lower bound: total piece area over one sheet's, rounded up."""
    return {"checks": {
        "exactly_one": stock.sheets_by_area(0.72, 0.6, 1.2) == 1,
        "just_over_is_two": stock.sheets_by_area(0.7201, 0.6, 1.2) == 2,
        "nothing_is_zero": stock.sheets_by_area(0.0, 0.6, 1.2) == 0,
        "no_sheet_is_zero": stock.sheets_by_area(1.0, 0.0, 1.2) == 0,
    }}


# ---------------------------------------------------------------------------
# The operator, in a UV editor

def _uv_editor():
    screen = bpy.context.window.screen
    area = max((a for a in screen.areas
                if a.type not in {'PROPERTIES', 'OUTLINER'}),
               key=lambda a: a.width * a.height)
    area.type = 'IMAGE_EDITOR'
    area.ui_type = 'UV'
    region = next(r for r in area.regions if r.type == 'WINDOW')
    return area, region


def _run_pack(obj, width, height, gap, rotate):
    s = bpy.context.scene.foamcraft_drachis
    s.sheet_width, s.sheet_height = width, height
    s.piece_gap, s.stock_rotate = gap, rotate
    area, region = _uv_editor()
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode='EDIT')
    # A selection to put back: the first face only.
    bm = bmesh.from_edit_mesh(obj.data)
    for f in bm.faces:
        f.select_set(f.index == 0)
    bmesh.update_edit_mesh(obj.data)
    with bpy.context.temp_override(area=area, region=region):
        ret = bpy.ops.foamcraft_drachis.pack_sheets()
    bm = bmesh.from_edit_mesh(obj.data)
    selection = [f.select for f in bm.faces]
    bpy.ops.object.mode_set(mode='OBJECT')
    st = stock.stock_in_uv(width, height, 1000.0, 1.0)
    return ret, selection, st, _boxes(obj)


def _needs_window():
    return {"skipped": "needs a window; run with --gui",
            "checks": {"ran_with_a_window": False}}


def test_pack_into_sheets():
    """Twelve 0.28 m squares, 10 mm gap, onto 0.6 x 1.2 m sheets.

    Arithmetic: a piece plus its share of gap is 0.29 m, with 5 mm in from
    the edge, so a sheet holds 2 across (0.585 <= 0.6) and 4 down (1.165 <=
    1.2): eight on the first sheet, four on the second, none left off.
    Pieces keep their size (scale off), no two are closer than the gap, and
    the user's selection comes back.
    """
    if bpy.app.background:
        return _needs_window()
    obj = _squares([0.28] * 12)
    ret, selection, st, boxes = _run_pack(obj, 0.6, 1.2, 0.01, False)
    on = [stock.sheet_of(b, st) for b in boxes]
    sizes = {round(b[2] - b[0], 5) for b in boxes}
    per_sheet = {k: on.count(k) for k in set(on)}
    gaps = [_min_gap([b for b, k in zip(boxes, on) if k == j])
            for j in (0, 1)]
    return {"per_sheet": {str(k): v for k, v in per_sheet.items()},
            "min_gap": [round(g, 4) for g in gaps], "checks": {
        "finished": ret == {'FINISHED'},
        "eight_then_four": per_sheet == {0: 8, 1: 4},
        "true_size": sizes == {0.28},
        "gap_kept": min(gaps) >= 0.01 - 1e-4,
        # Upper bound too: the packer did pack, not spread them out.
        "gap_not_wasted": min(gaps) <= 0.012,
        "selection_restored": selection == [True] + [False] * 11,
    }}


def test_pack_with_rotation_still_fits():
    """Same pieces with Rotate Pieces on: still all on two sheets."""
    if bpy.app.background:
        return _needs_window()
    obj = _squares([0.28] * 12)
    ret, _sel, st, boxes = _run_pack(obj, 0.6, 1.2, 0.01, True)
    use = stock.usage(boxes, st)
    return {"usage": list(use), "checks": {
        "finished": ret == {'FINISHED'},
        "two_sheets": use.count == 2,
        "none_off": use.off_sheet == 0,
    }}


def test_placed_pieces_stay_put_in_vertex_mode():
    """A cube, every edge a seam: six 0.2 m pieces sharing their corners in
    3D, one per 0.25 m sheet, 10 mm gap, vertex select mode on.

    The operator's first version held placed pieces still by selecting
    only the rest, and in vertex mode five offered faces select all eight
    corners, which flushes the placed sixth face into the selection too --
    the first way the skull's pieces got torn (2026-11-19). It now pins
    placed pieces instead, so selection mode should not matter. Expected:
    six sheets, one piece each, none off, and the mode left as it was.

    Not with a zero gap: two faces that are neighbours in 3D, packed edge
    to edge, share UV coordinates along that edge and so join into one
    piece by the add-on's own rule (foam_angle_core.uv_islands) -- measured,
    six pieces became five. A real gap cannot do that.
    """
    if bpy.app.background:
        return _needs_window()
    _clear()
    me = bpy.data.meshes.new("SeamCube")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=0.2)
    uv = bm.loops.layers.uv.new("UVMap")
    for i, f in enumerate(bm.faces):
        n = f.normal
        a = max(range(3), key=lambda j: abs(n[j]))
        u_ax, v_ax = [j for j in range(3) if j != a]
        for l in f.loops:
            l[uv].uv = (i * 0.3 + l.vert.co[u_ax] + 0.1,
                        l.vert.co[v_ax] + 0.1)
    for e in bm.edges:
        e.seam = True
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("SeamCube", me)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    tool = bpy.context.scene.tool_settings
    tool.mesh_select_mode = (True, False, False)
    ret, _sel, st, boxes = _run_pack(obj, 0.25, 0.25, 0.01, False)
    on = [stock.sheet_of(b, st) for b in boxes]
    return {"on": on, "sheets": [list(st.rect(k)) for k in range(2)],
            "boxes": [[round(c, 3) for c in b] for b in boxes],
            "checks": {
        "finished": ret == {'FINISHED'},
        "one_per_sheet": sorted(on, key=lambda k: -1 if k is None else k)
                         == [0, 1, 2, 3, 4, 5],
        "select_mode_restored":
            tuple(tool.mesh_select_mode) == (True, False, False),
    }}


def test_piece_bigger_than_a_sheet_is_left_off():
    """A 0.8 m square cannot be cut from a 0.6 m wide sheet. It is left off
    every sheet and counted, and the pieces that do fit are still packed."""
    if bpy.app.background:
        return _needs_window()
    obj = _squares([0.8, 0.2, 0.2])
    ret, _sel, st, boxes = _run_pack(obj, 0.6, 1.2, 0.0, False)
    on = [stock.sheet_of(b, st) for b in boxes]
    return {"on": on, "checks": {
        "finished": ret == {'FINISHED'},
        "big_one_off": on[0] is None,
        "small_ones_on_sheet_0": on[1:] == [0, 0],
    }}


# ---------------------------------------------------------------------------
# One page per stock sheet

def _placed(pieces, name="Placed"):
    """Squares of (side, u, v): UV at (u, v) + local xy, 3D at a spread-out
    x so no two touch. UV area equals 3D area, so 1000 mm per UV unit."""
    _clear()
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    for i, (side, u, v) in enumerate(pieces):
        x0 = i * 2.0
        vs = [bm.verts.new((x0 + dx, dy, 0.0))
              for dx, dy in ((0, 0), (side, 0), (side, side), (0, side))]
        f = bm.faces.new(vs)
        for l in f.loops:
            l[uv].uv = (u + l.vert.co.x - x0, v + l.vert.co.y)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


def _settings(price=0.0):
    s = bpy.context.scene.foamcraft_drachis
    s.sheet_width, s.sheet_height = 0.6, 1.2
    s.sheet_price, s.tax_rate, s.currency = price, 8.0, "$"
    # Set, not inherited: a skull test earlier in the same session loads
    # the snapshot's own grade and thickness.
    s.foam_grade, s.foam_thickness = 'L400', 0.5 * IN
    s.show_scale_ruler = True
    return s


def _pages(obj, s):
    from bl_ext.user_default.foamcraft_drachis import foam_marks as fm
    from bl_ext.user_default.foamcraft_drachis import foam_export as fx
    with fx.SheetSource([obj]) as items:
        return fm.stock_pages(items, s, 1.0)


def test_one_page_per_stock_sheet():
    """Three pieces: two on sheet 1, one on sheet 2 (UV-placed, no packer).

    Each page is the board at true size -- 600 x 1200 mm plus a 10 mm
    margin each side, plus the 44 mm ruler strip -- with the board's dashed
    outline exactly there, and only its own pieces. Piece names are the
    whole pattern's, so the three names across the pages are the whole
    sheet's three, each once.
    """
    from bl_ext.user_default.foamcraft_drachis import foam_marks as fm
    s = _settings()
    pitch = 0.6 * (1 + stock.SHEET_SPACING)
    obj = _placed([(0.28, 0.05, 0.05), (0.28, 0.3, 0.8),
                   (0.28, pitch + 0.1, 0.4)])
    whole, pages, use = _pages(obj, s)
    sizes = [(round(m.width_mm, 3), round(m.height_mm, 3)) for _k, m in pages]
    fills = [sum(1 for f in m.fills if f.kind == 'piece') for _k, m in pages]
    names = sorted(l.text for _k, m in pages for l in m.labels
                   if l.kind == 'number')
    whole_names = sorted(l.text for l in whole.labels if l.kind == 'number')
    outline = [next(st for st in m.strokes if st.kind == 'stock').points
               for _k, m in pages]
    m = fm.MARGIN_MM
    board = ((m, m), (m + 600, m), (m + 600, m + 1200), (m, m + 1200))
    # Every piece outline on a page lies inside its board.
    inside = all(
        m - 1e-6 <= x <= m + 600 + 1e-6 and m - 1e-6 <= y <= m + 1200 + 1e-6
        for _k, pg in pages for st in pg.strokes if st.kind == 'outline'
        for x, y in st.points)
    return {"sizes": sizes, "fills": fills, "names": names,
            "outline": [[[round(c, 9) for c in p] for p in o] for o in outline],
            "checks": {
        "two_pages": [k for k, _m in pages] == [0, 1],
        "usage": use.count == 2 and use.off_sheet == 0,
        "board_sized": sizes == [(620.0, 1264.0)] * 2,
        "two_then_one": fills == [2, 1],
        "names_are_the_wholes": names == whole_names and len(names) == 3,
        # To a micron, not to 1e-6: page coordinates come through
        # `_Sheet.to_sheet`, a mathutils Vector, which is float32 -- the
        # second board, ~700 mm out, measured 610.00012. The pieces go
        # through the same transform, so they and the board agree.
        "outline_is_the_board": all(
            all(abs(a - b) < 1e-3 for p, q in zip(o, board)
                for a, b in zip(p, q)) for o in outline),
        "pieces_inside_board": inside,
    }}


def test_shopping_line_only_when_priced():
    """The line under the ruler appears once a price is set, says the
    user's sum, and is on the whole sheet and every page alike."""
    pitch = 0.6 * (1 + stock.SHEET_SPACING)
    obj = _placed([(0.28, 0.05, 0.05), (0.28, pitch + 0.1, 0.4)])

    def lines(marks):
        return [l.text for l in marks.labels
                if l.kind == 'ruler' and "sheet" in l.text]
    whole0, pages0, _u = _pages(obj, _settings(0.0))
    whole1, pages1, _u = _pages(obj, _settings(20.50))
    want = "2 sheets of 60.0 x 120.0 cm L400, 1/2 in; about $44.28 " \
           "with 8% tax"
    # (60 x 120 cm because these sheets are 0.6 x 1.2 m, not whole inches;
    # L400 and 1/2 in are the scene's default grade and thickness.)
    return {"whole": lines(whole1), "checks": {
        "none_unpriced": not lines(whole0)
                         and not any(lines(m) for _k, m in pages0),
        "on_the_whole": lines(whole1) == [want],
        "on_every_page": [lines(m) for _k, m in pages1] == [[want]] * 2,
    }}


def test_svg_export_writes_a_file_per_sheet():
    """Export SVG with the option on writes <stem>_sheet1.svg and
    _sheet2.svg and not the whole file; off writes the whole file only."""
    import os
    import tempfile
    pitch = 0.6 * (1 + stock.SHEET_SPACING)
    obj = _placed([(0.28, 0.05, 0.05), (0.28, pitch + 0.1, 0.4)])
    _settings()
    tmp = tempfile.mkdtemp(prefix="fc_stock_")
    path = os.path.join(tmp, "pattern.svg")
    bpy.ops.foamcraft_drachis.export_panel_pattern(filepath=path,
                                                   stock_sheets=True)
    on = sorted(os.listdir(tmp))
    for f in on:
        os.remove(os.path.join(tmp, f))
    bpy.ops.foamcraft_drachis.export_panel_pattern(filepath=path,
                                                   stock_sheets=False)
    off = sorted(os.listdir(tmp))
    with open(os.path.join(tmp, off[0]), encoding="utf-8") as fh:
        whole = fh.read()
    return {"on": on, "off": off, "checks": {
        "a_file_per_sheet": on == ["pattern_sheet1.svg", "pattern_sheet2.svg"],
        "whole_when_off": off == ["pattern.svg"],
        "whole_has_no_stock_group": 'id="stock"' not in whole,
    }}


# ---------------------------------------------------------------------------
# The maker's own model

def _skull_helpers():
    import os
    root = r"O:\Work\BlenderPlugin\FoamCraft"
    src = open(os.path.join(root, "tests", "test_overlay_gui.py"),
               encoding="utf-8").read()
    ns = {"__name__": "sheet_pack_helpers"}
    exec(compile(src[:src.index("\nTESTS = (")], "test_overlay_gui", "exec"),
         ns)
    # Removes the last load's objects and meshes outright, not just from
    # the scene: left as orphans they keep their names, and a second load in
    # the same session comes back as head_simplified.001 -- "snapshot lacks
    # heads", measured twice on 2026-11-19. The loader also appends the
    # snapshot's scene, which links the heads and keeps them alive, so that
    # goes first.
    # Removing the scene is not enough: its collections outlive it and keep
    # the objects at one user (measured: eight head_simplified copies). So
    # every object not in this scene goes, and the collections with them.
    for sc in list(bpy.data.scenes):
        if sc != bpy.context.scene:
            bpy.data.scenes.remove(sc)
    _clear()
    here = set(bpy.context.scene.objects)
    bpy.data.batch_remove([o for o in bpy.data.objects if o not in here])
    bpy.data.batch_remove([c for c in bpy.data.collections if c.users == 0
                           or not c.objects])
    bpy.data.orphans_purge(do_recursive=True)
    return ns


def _islands_split_by_seams(bm, uv_layer):
    """UV islands, also cut at every seam edge. What Pack Islands treats as
    an island when seams are marked inside a UV-connected region?"""
    from bl_ext.user_default.foamcraft_drachis import foam_angle_core as core
    bm.faces.ensure_lookup_table()
    seen, count = set(), 0
    for f in bm.faces:
        if f.index in seen:
            continue
        count += 1
        stack = [f]
        seen.add(f.index)
        while stack:
            g = stack.pop()
            for l in g.loops:
                e = l.edge
                if e.seam or core.uv_boundary_edge(e, uv_layer):
                    continue
                for h in e.link_faces:
                    if h.index not in seen:
                        seen.add(h.index)
                        stack.append(h)
    return count


def test_skull_islands_uv_versus_seams():
    """Why packing the skull turned 52 pieces into 89 (2026-11-19).

    Counts, per head, the UV islands (foam_angle_core.uv_islands: faces
    joined where their UVs meet) and the islands again with every seam edge
    cut as well. If the second is larger, the mesh has seams inside
    UV-connected pieces, and a packer that splits at seams tears pieces.
    """
    if bpy.app.background:
        return _needs_window()
    ns = _skull_helpers()
    objs, tmp = ns["_load_heads"]()
    if objs is None:
        return {"skipped": tmp, "checks": {}}
    from bl_ext.user_default.foamcraft_drachis import foam_angle_core as core
    out = {}
    for name, obj in sorted(objs.items()):
        bm = bmesh.from_edit_mesh(obj.data)
        uv = bm.loops.layers.uv.active
        out[name] = {"uv": len(core.uv_islands(bm, uv)),
                     "uv_and_seams": _islands_split_by_seams(bm, uv),
                     "seam_edges": sum(1 for e in bm.edges if e.seam)}
    bpy.ops.object.mode_set(mode='OBJECT')
    return {"heads": out, "checks": {"measured": bool(out)}}


def test_skull_plain_pack_keeps_pieces():
    """Blender's own Pack Islands on the skull, everything selected, no
    regions, no selection changes: do the add-on's islands survive it?

    If they do not, the add-on's idea of an island
    (foam_angle_core.uv_islands) and the packer's disagree, and any packing
    tears pieces whatever the operator does around it.
    """
    if bpy.app.background:
        return _needs_window()
    ns = _skull_helpers()
    objs, tmp = ns["_load_heads"]()
    if objs is None:
        return {"skipped": tmp, "checks": {}}
    from bl_ext.user_default.foamcraft_drachis import foam_angle_core as core

    def count():
        n = 0
        for obj in objs.values():
            bm = bmesh.from_edit_mesh(obj.data)
            n += len(core.uv_islands(bm, bm.loops.layers.uv.active))
        return n
    area, region = ns["_uv_area"]()
    before = count()
    sync = bpy.context.scene.tool_settings.use_uv_select_sync
    with bpy.context.temp_override(area=area, region=region):
        bpy.ops.uv.select_all(action='SELECT')
        bpy.ops.uv.pack_islands(scale=False, rotate=True,
                                rotate_method='ANY', margin=0.0)
    after = count()
    bpy.ops.object.mode_set(mode='OBJECT')
    return {"before": before, "after": after, "uv_sync": sync,
            "checks": {"kept": before == after}}


def test_skull_hidden_pack_keeps_pieces():
    """Pack the skull with a third of its pieces hidden -- how the operator
    holds placed pieces still while it packs the rest
    (foam_stock._offer_only).

    History (2026-11-19), both measured here first:
    - Selecting only the others tore pieces: mesh-selecting 18 pieces' 250
      faces and running `uv.select_all` left only 206 of them fully
      UV-selected (none with sync on, where Blender 5 keeps a UV selection
      of its own), and one pack turned 52 pieces into 62.
    - Pinning the placed ones (pin_method 'LOCKED') kept 52 pieces and kept
      the pinned still, but the pinned stay in the packer as obstacles
      mapped into the custom region (see
      test_placed_pieces_stay_put_in_vertex_mode).
    Expected: still 52 pieces, every hidden piece exactly where it was, and
    the hide and select state put back.
    """
    if bpy.app.background:
        return _needs_window()
    ns = _skull_helpers()
    objs, tmp = ns["_load_heads"]()
    if objs is None:
        return {"skipped": tmp, "checks": {}}
    from bl_ext.user_default.foamcraft_drachis import foam_stock as fs
    from bl_ext.user_default.foamcraft_drachis import foam_angle_core as core
    area, region = ns["_uv_area"]()

    def count():
        return sum(len(core.uv_islands(bm, uv)) for _o, bm, uv in
                   fs._pairs(fs._edit_objects(bpy.context)))

    with bpy.context.temp_override(area=area, region=region):
        islands = fs._island_indices(fs._pairs(fs._edit_objects(bpy.context)))
        fixed = list(range(0, len(islands), 3))
        before = count()
        saved = fs._faces_state(bpy.context)
        offer = [i for i in range(len(islands)) if i not in set(fixed)]
        fs._offer_only(bpy.context, islands, offer)
        boxes0 = fs._boxes(bpy.context, islands)
        bpy.ops.uv.pack_islands(scale=False, rotate=True,
                                rotate_method='ANY', margin=0.0)
        boxes1 = fs._boxes(bpy.context, islands)
        after = count()
        fs._restore_faces(bpy.context, saved)
        restored = fs._faces_state(bpy.context) == saved
    moved_pinned = sum(1 for i in fixed
                       if max(abs(a - b) for a, b in
                              zip(boxes0[i], boxes1[i])) > 1e-6)
    moved_free = sum(1 for i in range(len(islands)) if i not in set(fixed)
                     and max(abs(a - b) for a, b in
                             zip(boxes0[i], boxes1[i])) > 1e-6)
    bpy.ops.object.mode_set(mode='OBJECT')
    return {"pieces": [before, after], "pinned": len(fixed),
            "moved_pinned": moved_pinned, "moved_free": moved_free,
            "checks": {"kept": before == after == 52,
                       "pinned_stayed": moved_pinned == 0,
                       # Both bounds: the pack did something.
                       "others_moved": moved_free > 0,
                       "faces_restored": restored}}


def test_skull_keeps_the_best_attempt():
    """The skull on 24 x 24 in boards (small enough to need several, so the
    attempts have room to disagree), packed once with one attempt and once
    with six, each from the same freshly loaded layout.

    Expected: the layout left behind is the best attempt's (its measured
    sheet count equals the best score's), the best is the minimum over all
    attempts, and six attempts never do worse than the first one alone --
    the first attempt of six *is* that single attempt. The per-attempt
    table is reported, to see how much the variants actually differ.
    """
    if bpy.app.background:
        return _needs_window()

    def run(attempts):
        ns = _skull_helpers()
        objs, tmp = ns["_load_heads"]()
        if objs is None:
            return None, tmp
        # Imported after loading: the loader re-enables the add-on, and a
        # module imported before it is a stale copy whose `last_attempts`
        # the operator never writes to (measured: an empty list).
        from bl_ext.user_default.foamcraft_drachis import foam_stock as fs
        from bl_ext.user_default.foamcraft_drachis import foam_export as fx
        s = bpy.context.scene.foamcraft_drachis
        unit = bpy.context.scene.unit_settings.scale_length
        s.sheet_width, s.sheet_height = 24 * IN / unit, 24 * IN / unit
        s.piece_gap, s.stock_rotate = 0.003 / unit, True
        s.pack_attempts, s.pack_shape = attempts, 'CONCAVE'
        tool = bpy.context.scene.tool_settings
        tool.use_uv_custom_region = False
        area, region = ns["_uv_area"]()
        with bpy.context.temp_override(area=area, region=region):
            bpy.ops.foamcraft_drachis.pack_sheets()
        with fx.SheetSource(fx.export_objects(bpy.context)) as items:
            use = fs.usage_of_items(items, s, unit)
        return {"attempts": [tuple(a) for a in fs.last_attempts],
                "measured": [use.count, use.off_sheet],
                "region_outline_off": not tool.use_uv_custom_region}, None

    one, why = run(1)
    if one is None:
        return {"skipped": why, "checks": {}}
    six, _w = run(6)
    best = min(six["attempts"], key=lambda a: (a[4], a[3], a[5]))
    return {"one": one, "six": six, "checks": {
        "six_tried": len(six["attempts"]) == 6,
        "left_the_best": six["measured"] == [best[3], best[4]],
        "never_worse_than_one":
            (best[4], best[3]) <= (one["attempts"][0][4],
                                   one["attempts"][0][3]),
        "first_of_six_is_the_single": six["attempts"][0][1:]
                                      == one["attempts"][0][1:],
        "outline_put_back": six["region_outline_off"],
    }}


def test_snapshot_skull_packed():
    """Look at it: the beast skull packed onto 24 x 48 in sheets, 3 mm gap.

    A judgement, so it writes a capture (screenshots/NNN_stock_skull.png).
    The numbers bound it from both sides: every piece on a sheet; no fewer
    sheets than the pieces' area allows, and not wildly more (at most twice
    that bound -- a packer using half its foam would be a defect worth
    seeing, even if the exact figure is the packer's business). And the
    pieces keep their size: the scale before and after agrees, since
    packing only moves and turns them.
    """
    if bpy.app.background:
        return _needs_window()
    import os
    import time
    root = r"O:\Work\BlenderPlugin\FoamCraft"
    ns = _skull_helpers()
    objs, tmp = ns["_load_heads"]()
    if objs is None:
        return {"skipped": tmp, "checks": {}}
    from bl_ext.user_default.foamcraft_drachis import foam_stock as fs
    from bl_ext.user_default.foamcraft_drachis import foam_export as fx
    s = bpy.context.scene.foamcraft_drachis
    unit = bpy.context.scene.unit_settings.scale_length
    s.sheet_width, s.sheet_height = 24 * IN / unit, 48 * IN / unit
    s.piece_gap, s.stock_rotate = 0.003 / unit, True
    s.sheet_price, s.tax_rate = 20.50, 0.0
    s.show_stock = True

    def measure():
        with fx.SheetSource(fx.export_objects(bpy.context)) as items:
            from bl_ext.user_default.foamcraft_drachis import foam_marks as fm
            sheet, parts = fm._layout_sheet(items, s, unit)
            st, use, where = fm.stock_usage(sheet, parts, s, unit)
            area = sum(fm._face_uv_area(f, p.item.uv_layer)
                       for p in parts for isl in p.islands for f in isl.faces)
            scale = sheet.scale
            n = len(where)
            del parts
        piece_mm2 = area * scale * scale
        return use, n, scale, piece_mm2

    _u0, n0, scale0, piece_mm2 = measure()
    area, region = ns["_uv_area"]()
    t0 = time.perf_counter()
    with bpy.context.temp_override(area=area, region=region):
        ret = bpy.ops.foamcraft_drachis.pack_sheets()
    seconds = time.perf_counter() - t0
    use, n1, scale1, _a = measure()

    # Every bevel label and leader on a board's page lies on that board:
    # outside it, cutting the board out of the print crops it off (the
    # maker's point, 2026-11-19). foam_layout keeps outside labels inside
    # their piece's board (`regions`); pieces keep their own inside labels.
    from bl_ext.user_default.foamcraft_drachis import foam_marks as fm
    from bl_ext.user_default.foamcraft_drachis import foam_layout as fl
    with fx.SheetSource(fx.export_objects(bpy.context)) as items:
        _whole, pages, _use = fm.stock_pages(items, s, unit)
    m = fm.MARGIN_MM
    off_board, labels_checked, leaders = [], 0, 0
    for k, pg in pages:
        board = next(st for st in pg.strokes if st.kind == 'stock').points
        x1, y1 = board[2]

        def on(x, y):
            return m - 1e-3 <= x <= x1 + 1e-3 and m - 1e-3 <= y <= y1 + 1e-3
        for l in pg.labels:
            if l.kind == 'angle':
                labels_checked += 1
                if not all(on(x, y) for x, y in fl._label_quad(l)):
                    off_board.append((k + 1, l.text))
        for st in pg.strokes:
            if st.kind == 'leader':
                leaders += 1
                if not all(on(x, y) for x, y in st.points):
                    off_board.append((k + 1, "leader"))
    sheet_mm2 = (24 * 25.4) * (48 * 25.4)
    bound = fs.sheets_by_area(piece_mm2, sheet_mm2, 1.0)

    # One image per board, for looking at: the export the maker prints.
    s.sheet_price, s.tax_rate = 20.50, 8.0
    sys.path.insert(0, os.path.join(root, "tools"))
    from shot import next_path
    page_stem = next_path("stock_skull_page")
    bpy.ops.foamcraft_drachis.export_pattern_image(
        filepath=page_stem, resolution_mode='DPI', dpi=40,
        stock_sheets=True)
    stem, ext = os.path.splitext(page_stem)
    page_files = [f"{stem}_sheet{k + 1}{ext}" for k in range(use.count)]

    ns["_force_rebuild"](area, region)
    for _ in range(3):
        bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1)
    shot = next_path("stock_skull")
    with bpy.context.temp_override(area=area):
        bpy.ops.screen.screenshot_area(filepath=shot)
    return {"pieces_before": n0, "pieces": n1, "sheets": use.count,
            "off": use.off_sheet,
            "area_bound": bound, "seconds": round(seconds, 1),
            "foam_used": round(piece_mm2 / (use.count * sheet_mm2), 3)
            if use.count else None,
            "line": fs.shopping_line(use.count, s, unit), "shot": shot,
            "labels_checked": labels_checked, "leaders": leaders,
            "off_board": off_board[:10], "page_files": page_files,
            "checks": {
                "finished": ret == {'FINISHED'},
                "same_pieces": n1 == n0 and n1 > 0,
                "all_on_sheets": use.off_sheet == 0,
                "at_least_the_area_bound": use.count >= bound,
                "not_wildly_more": use.count <= 2 * bound,
                "scale_unchanged": abs(scale1 - scale0) < 1e-6 * scale0,
                "labels_on_their_board": not off_board,
                "a_page_per_board": all(os.path.exists(f) for f in page_files),
                # Both bounds: there were labels, and leaders, to check.
                "something_checked": labels_checked > 50 and leaders > 0,
            }}


TESTS = (
    test_pack_islands_properties,
    test_unscaled_overflow,
    test_add_margin_is_uv_units,
    test_stock_in_uv_and_sheet_of,
    test_cost_and_shopping_line,
    test_attempt_plan,
    test_sheets_by_area,
    test_pack_into_sheets,
    test_pack_with_rotation_still_fits,
    test_placed_pieces_stay_put_in_vertex_mode,
    test_piece_bigger_than_a_sheet_is_left_off,
    test_one_page_per_stock_sheet,
    test_shopping_line_only_when_priced,
    test_svg_export_writes_a_file_per_sheet,
    test_skull_islands_uv_versus_seams,
    test_skull_plain_pack_keeps_pieces,
    test_skull_hidden_pack_keeps_pieces,
    test_skull_keeps_the_best_attempt,
    test_snapshot_skull_packed,
)

result = {}
_all_pass = True
for _test in TESTS:
    try:
        _report = _test()
        _report["PASS"] = all(_report.get("checks", {}).values())
    except Exception:
        _report = {"ERROR": traceback.format_exc().splitlines()[-5:],
                   "PASS": False}
    result[_test.__name__] = _report
    _all_pass = _all_pass and _report["PASS"]
result["ALL_PASS"] = _all_pass
