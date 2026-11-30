"""Stock sheets: the real foam boards the pieces are cut from.

Foam is bought in fixed sheets (24 x 48 in of L200, in the request that
started this, 2026-11-19). The pattern already has one true scale --
`foam_marks._Sheet.scale`, millimetres per UV unit, from the 3D and UV areas
together -- so a stock sheet is an exact rectangle in UV space, and so is
everything that follows: which sheet a piece is on, how many sheets are in
use, and what they cost.

Sheets sit in a row from the UV origin, sheet k at ``u = k * pitch``. Nothing
about the layout is stored: which sheet a piece is on is read from where the
piece *is*, so moving a piece by hand moves it between sheets and the count
follows.

Packing is Blender's own Pack Islands (`bpy.ops.uv.pack_islands`), scale
off, into its Custom Region set to one sheet at a time. With scale off the
packer keeps every piece true-size and lets what does not fit spill outside
the region (measured in tests/test_sheet_pack.py), so a sheet is filled, its
pieces are set aside, and the spill goes round again into the next one.
"""

import math
from typing import NamedTuple

import bpy
import bmesh

from . import foam_angle_core as core
from . import foam_log

_log = foam_log.get_logger()

# Space between neighbouring sheets in the row, as a fraction of a sheet's
# width. Only so their outlines read as separate boards on screen; nothing
# is ever packed into it.
SHEET_SPACING = 0.1

# Pixels the Custom Region is pulled in from each side of a sheet.
# `uv.custom_region_set` takes whole region pixels, so the region it sets
# can be up to a pixel larger than the sheet; pulling in by one makes it
# always the smaller of the two, and pieces packed into it always fit.
_REGION_INSET_PX = 1


class Stock(NamedTuple):
    """One stock sheet's size in UV units, and the row's step."""
    width: float
    height: float
    pitch: float

    def rect(self, k):
        """Sheet k as (u0, v0, u1, v1)."""
        u0 = k * self.pitch
        return (u0, 0.0, u0 + self.width, self.height)


def stock_in_uv(width_bu, height_bu, mm_per_uv, scale_length):
    """A sheet of width x height (Blender units) as UV units, or None.

    Lengths in Blender units are scene units before the unit scale, as every
    DISTANCE property stores them; `mm_per_uv` is `_Sheet.scale`, which has
    the unit scale in it already.
    """
    w_mm = width_bu * scale_length * 1000.0
    h_mm = height_bu * scale_length * 1000.0
    if mm_per_uv <= 0.0 or w_mm <= 0.0 or h_mm <= 0.0:
        return None
    w, h = w_mm / mm_per_uv, h_mm / mm_per_uv
    return Stock(w, h, w * (1.0 + SHEET_SPACING))


def sheet_of(box, stock, tol=1e-6):
    """Index of the sheet `box` (u0, v0, u1, v1) lies wholly inside, or None.

    None covers both ways a piece cannot be cut: off every sheet, and
    straddling two -- a piece across the gap between sheets is not on either.
    """
    u0, v0, u1, v1 = box
    k = math.floor((u0 + tol) / stock.pitch)
    if k < 0:
        return None
    r = stock.rect(k)
    if (u0 >= r[0] - tol and v0 >= r[1] - tol
            and u1 <= r[2] + tol and v1 <= r[3] + tol):
        return k
    return None


def island_box(faces, uv_layer):
    """UV bounding box (u0, v0, u1, v1) of one island's faces."""
    us, vs = [], []
    for f in faces:
        for l in f.loops:
            p = l[uv_layer].uv
            us.append(p.x)
            vs.append(p.y)
    return (min(us), min(vs), max(us), max(vs))


class Usage(NamedTuple):
    sheets: tuple      # indices of the sheets with at least one piece
    off_sheet: int     # pieces on no sheet, or straddling two

    @property
    def count(self):
        return len(self.sheets)


def usage(boxes, stock):
    """Which sheets the pieces with these UV boxes are on."""
    used, off = set(), 0
    for box in boxes:
        k = sheet_of(box, stock)
        if k is None:
            off += 1
        else:
            used.add(k)
    return Usage(tuple(sorted(used)), off)


def sheets_by_area(piece_area_bu2, width_bu, height_bu):
    """The fewest sheets the pieces could possibly need: their total area
    over one sheet's. A lower bound, since nothing packs perfectly."""
    sheet = width_bu * height_bu
    if sheet <= 0.0:
        return 0
    return max(1, math.ceil(piece_area_bu2 / sheet - 1e-9)) \
        if piece_area_bu2 > 0.0 else 0


def cost(n, price, tax_percent):
    """(subtotal, tax, total) for n sheets at `price` each."""
    subtotal = n * price
    tax = subtotal * tax_percent / 100.0
    return subtotal, tax, subtotal + tax


def _inches(metres):
    return metres * 39.37007874


def _fmt_size(metres):
    """A stock dimension the way the shop sells it: whole or half inches
    when it is one, else centimetres."""
    inches = _inches(metres)
    if abs(inches * 2 - round(inches * 2)) < 0.02:
        whole = round(inches * 2) / 2
        return (f"{whole:.0f}" if whole == int(whole) else f"{whole:.1f}"), "in"
    return f"{metres * 100:.1f}", "cm"


def _fmt_thickness(metres):
    """Foam thickness as a sixteenths fraction when it is one, e.g. 1/2 in."""
    sixteenths = _inches(metres) * 16
    n = round(sixteenths)
    if n > 0 and abs(sixteenths - n) < 0.05:
        whole, rest = divmod(n, 16)
        if rest == 0:
            return f"{whole} in"
        g = math.gcd(rest, 16)
        frac = f"{rest // g}/{16 // g}"
        return f"{whole} {frac} in" if whole else f"{frac} in"
    return f"{metres * 1000:.1f} mm"


def stock_name(settings, scale_length=1.0):
    """What to ask for at the shop: "24 x 48 in L200, 1/2 in"."""
    w, wu = _fmt_size(settings.sheet_width * scale_length)
    h, hu = _fmt_size(settings.sheet_height * scale_length)
    size = f"{w} x {h} {wu}" if wu == hu else f"{w} {wu} x {h} {hu}"
    grade = settings.foam_grade if settings.foam_grade != 'CUSTOM' else "foam"
    return (f"{size} {grade}, "
            f"{_fmt_thickness(settings.foam_thickness * scale_length)}")


def fmt_money(settings, amount):
    return f"{settings.currency}{amount:,.2f}"


# Between what to buy and what it costs. Plain ASCII: a '--' printed as
# two loose hyphens on the exported page.
COST_SEP = "; "


def shopping_line(n, settings, scale_length=1.0):
    """One line for the shopping list, e.g.

        3 sheets of 24 x 48 in L200, 1/2 in; about $66.42 with 8% tax

    The cost is left off when no price is set.
    """
    noun = "sheet" if n == 1 else "sheets"
    line = f"{n} {noun} of {stock_name(settings, scale_length)}"
    if settings.sheet_price > 0.0 and n:
        _sub, _tax, total = cost(n, settings.sheet_price, settings.tax_rate)
        line += f"{COST_SEP}about {fmt_money(settings, total)}"
        if settings.tax_rate > 0.0:
            line += f" with {settings.tax_rate:g}% tax"
    return line


# ---------------------------------------------------------------------------
# Measuring a set of edit-mode objects

def _edit_objects(context):
    objects = getattr(context, "objects_in_mode", None) or []
    if not objects and context.edit_object is not None:
        objects = [context.edit_object]
    return [o for o in objects
            if o is not None and o.type == 'MESH' and o.data.is_editmode
            and o.data.uv_layers.active is not None]


def _scale_length(context):
    return context.scene.unit_settings.scale_length or 1.0


def mm_per_uv(pairs, scale_length):
    """The sheet's mm per UV unit for these (obj, bm, uv_layer), computed by
    `foam_marks._Sheet` itself so packing and printing share one scale."""
    from . import foam_marks as fm
    groups = [([list(bm.faces)], uv_layer, obj.matrix_world)
              for obj, bm, uv_layer in pairs]
    return fm._Sheet(None, None, scale_length, groups=groups).scale


def _pairs(objects):
    out = []
    for obj in objects:
        bm = bmesh.from_edit_mesh(obj.data)
        out.append((obj, bm, bm.loops.layers.uv.active))
    return out


def _island_indices(pairs):
    """[(object name, [face index, ...]), ...] in a fixed order. Indices,
    not faces: they are used again after an operator has run, and BMesh
    elements must not be held across one (CLAUDE.md)."""
    out = []
    for obj, bm, uv_layer in pairs:
        bm.faces.ensure_lookup_table()
        for faces in core.uv_islands(bm, uv_layer):
            out.append((obj.name, [f.index for f in faces]))
    return out


def _boxes(context, islands):
    """Current UV box of each island, read fresh."""
    pairs = {o.name: (bm, uv) for o, bm, uv in
             _pairs(_edit_objects(context))}
    out = []
    for name, idx in islands:
        bm, uv = pairs[name]
        bm.faces.ensure_lookup_table()
        out.append(island_box([bm.faces[i] for i in idx], uv))
    return out


def usage_of_items(items, settings, scale_length=1.0):
    """Usage for export `SheetItem`s, or None when no stock size is set.

    Cheap enough for an export dialog's invoke: islands and areas only,
    none of the run segmentation a full sheet layout does. The scale is
    `_Sheet`'s own, over the same islands, so it is the printed one.
    """
    from . import foam_marks as fm
    islands = [core.uv_islands(it.bm, it.uv_layer) for it in items]
    scale = fm._Sheet(None, None, scale_length, groups=[
        (isl, it.uv_layer, it.matrix)
        for isl, it in zip(islands, items)]).scale
    stock = stock_in_uv(settings.sheet_width, settings.sheet_height, scale,
                        scale_length)
    if stock is None:
        return None
    return usage([island_box(faces, it.uv_layer)
                  for isl, it in zip(islands, items) for faces in isl],
                 stock)


def estimate_lines(use, settings, scale_length=1.0):
    """Plain lines for an export dialog: the shopping line, split so it
    fits, and what is wrong with the count if anything is."""
    if use is None:
        return []
    if not use.count:
        return ["No piece is on a stock sheet yet:",
                "Pack Into Sheets (UV editor, FoamCraft tab)"]
    line = shopping_line(use.count, settings, scale_length)
    out = line.split(COST_SEP)
    if use.off_sheet:
        out.append(f"+ {use.off_sheet} piece(s) on no sheet; "
                   "pack again or move them")
    return out


# ---------------------------------------------------------------------------
# The UV editor view

def _redraw(area, region):
    # view2d is only brought up to date by a redraw; read before one and it
    # describes the previous view.
    with bpy.context.temp_override(area=area, region=region):
        bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1)


def frame_rect(area, region, rect, fill=0.9):
    """Zoom and pan the UV editor so `rect` fills `fill` of the region,
    with the editor's own operators (as tests/test_overlay_gui.py does)."""
    space = area.spaces.active
    view = region.view2d
    with bpy.context.temp_override(area=area, region=region):
        bpy.ops.image.view_zoom_ratio(ratio=1.0)
    _redraw(area, region)
    x0, _y = view.view_to_region(0.0, 0.0, clip=False)
    x1, _y = view.view_to_region(1.0, 0.0, clip=False)
    px_per_uv = abs(x1 - x0) or 1.0
    w = max(rect[2] - rect[0], 1e-9)
    h = max(rect[3] - rect[1], 1e-9)
    want = fill * min(region.width / w, region.height / h)
    space.cursor_location = ((rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2)
    with bpy.context.temp_override(area=area, region=region):
        bpy.ops.image.view_zoom_ratio(ratio=want / px_per_uv)
        bpy.ops.image.view_center_cursor()
    _redraw(area, region)


def _set_region(area, region, rect):
    """Blender's Custom Region to `rect`, inset so it is never larger."""
    view = region.view2d
    x0, y0 = view.view_to_region(rect[0], rect[1], clip=False)
    x1, y1 = view.view_to_region(rect[2], rect[3], clip=False)
    with bpy.context.temp_override(area=area, region=region):
        bpy.ops.uv.custom_region_set(
            xmin=math.ceil(x0) + _REGION_INSET_PX,
            ymin=math.ceil(y0) + _REGION_INSET_PX,
            xmax=math.floor(x1) - _REGION_INSET_PX,
            ymax=math.floor(y1) - _REGION_INSET_PX,
            wait_for_input=False)


def _faces_state(context):
    """{object name: [(select, hide) per face]}, to put back afterwards."""
    return {o.name: [(f.select, f.hide)
                     for f in bmesh.from_edit_mesh(o.data).faces]
            for o in _edit_objects(context)}


def _restore_faces(context, saved):
    for obj in _edit_objects(context):
        bm = bmesh.from_edit_mesh(obj.data)
        state = saved.get(obj.name, ())
        for f, (sel, hide) in zip(bm.faces, state):
            f.hide_set(hide)
        for f, (sel, hide) in zip(bm.faces, state):
            if not hide:
                f.select_set(sel)
        bm.select_flush_mode()
        if hasattr(bm, "uv_select_sync_valid"):
            bm.uv_select_sync_valid = False
        bmesh.update_edit_mesh(obj.data, loop_triangles=False,
                               destructive=False)


def _offer_only(context, islands, keep):
    """Show and select exactly the pieces islands[i] for i in `keep`, every
    other face hidden, so Pack Islands moves those and sees nothing else.

    Hidden, because the two other ways of holding placed pieces still both
    failed on the skull (2026-11-19, tests/test_sheet_pack.py):

    - Selecting only the pieces to move tore pieces apart. Mesh-selecting
      18 pieces' 250 faces and then `uv.select_all` left only 206 of them
      fully UV-selected, and one pack turned 52 pieces into 62 -- worse in
      vertex select mode, where faces whose corners are all selected join
      the selection, and worse again with UV Sync Selection on, where
      Blender 5 keeps a UV selection of its own that a script leaves stale.
    - Pinning the placed pieces (pin_method 'LOCKED') kept them still but
      left them in the packer as obstacles mapped into the custom region by
      their offset: a piece pinned at sheet 1's corner kept sheet 2's
      corner empty, and an empty sheet that fits one piece took none.

    With everything visible selected, the packer keeps every piece whole
    (measured: 52 in, 52 out).
    """
    wanted = {}
    for i in keep:
        name, idx = islands[i]
        wanted.setdefault(name, set()).update(idx)
    for obj in _edit_objects(context):
        bm = bmesh.from_edit_mesh(obj.data)
        on = wanted.get(obj.name, set())
        for f in bm.faces:
            f.hide_set(f.index not in on)
        for f in bm.faces:
            if f.index in on:
                f.select_set(True)
        bm.select_flush_mode()
        # Blender 5's own UV selection (kept beside the mesh's in sync mode)
        # is stale after a script selects; False tells it to go by the mesh.
        if hasattr(bm, "uv_select_sync_valid"):
            bm.uv_select_sync_valid = False
        bmesh.update_edit_mesh(obj.data, loop_triangles=False,
                               destructive=False)
    if not context.scene.tool_settings.use_uv_select_sync:
        bpy.ops.uv.select_all(action='SELECT')


def _window_region(area):
    return next((r for r in area.regions if r.type == 'WINDOW'), None)


# One way of packing: whether pieces may turn, and by what steps
# (Pack Islands' rotate / rotate_method). Tried in this order; Rotate Pieces
# off leaves only the last. Measured on the maker's skull (2026-11-19): any
# angle needed 2 sheets where no rotation fitted 1, so no one of these is
# reliably best -- which is why they are all tried.
VARIANTS = (
    ("any angle", True, 'ANY'),
    ("90 degree steps", True, 'CARDINAL'),
    ("no rotation", False, 'ANY'),
)


class Attempt(NamedTuple):
    """One full pack, as plain data: what was tried and how it came out."""
    number: int
    variant: str
    start: str          # 'as found' or 'from best'
    sheets: int         # sheets with pieces
    off: int            # pieces left on no sheet
    last_fill: float    # piece area on the last sheet / that sheet's area

    def score(self):
        """Lower is better: fewest pieces left off, then fewest sheets,
        then the emptiest last sheet -- its leftover foam in one piece."""
        return (self.off, self.sheets, self.last_fill)


# The last press's attempts, for the panel and the tests. Plain data.
last_attempts = []


def _uv_snapshot(context):
    """{object name: [(u, v) per loop, face-table order]}."""
    out = {}
    for obj in _edit_objects(context):
        bm = bmesh.from_edit_mesh(obj.data)
        uv = bm.loops.layers.uv.active
        out[obj.name] = [tuple(l[uv].uv) for f in bm.faces for l in f.loops]
    return out


def _uv_restore(context, snap):
    for obj in _edit_objects(context):
        bm = bmesh.from_edit_mesh(obj.data)
        uv = bm.loops.layers.uv.active
        it = iter(snap.get(obj.name, ()))
        for f in bm.faces:
            for l in f.loops:
                l[uv].uv = next(it)
        bmesh.update_edit_mesh(obj.data, loop_triangles=False,
                               destructive=False)


def _island_uv_areas(context, islands):
    pairs = {o.name: (bm, uv) for o, bm, uv in
             _pairs(_edit_objects(context))}
    out = []
    for name, idx in islands:
        bm, uv = pairs[name]
        bm.faces.ensure_lookup_table()
        area = 0.0
        for i in idx:
            pts = [l[uv].uv for l in bm.faces[i].loops]
            face = 0.0
            for a, b in zip(pts, pts[1:] + pts[:1]):
                face += a.x * b.y - b.x * a.y
            area += abs(face) / 2.0
        out.append(area)
    return out


def _pack_once(context, area, region, stock, islands, gap_uv, rotate,
               rotate_method, shape):
    """Fill sheet 1, then the spill into sheet 2, and so on. Returns
    (sheets used, indices of pieces left on no sheet)."""
    remaining = list(range(len(islands)))
    k = 0
    while remaining and k <= len(islands):
        rect = stock.rect(k)
        _offer_only(context, islands, remaining)
        frame_rect(area, region, rect, fill=0.95)
        _set_region(area, region, rect)
        with context.temp_override(area=area, region=region):
            bpy.ops.uv.pack_islands(
                udim_source='CUSTOM_REGION', scale=False,
                rotate=rotate, rotate_method=rotate_method,
                margin_method='ADD', margin=gap_uv / 2.0,
                shape_method=shape, merge_overlap=False, pin=False)
        boxes = _boxes(context, islands)
        placed = [i for i in remaining if sheet_of(boxes[i], stock) == k]
        # Where the rest went: still on an earlier sheet means the packer
        # did not move it, which it should have.
        stray = [sheet_of(boxes[i], stock) for i in remaining
                 if i not in set(placed)]
        _log.debug(foam_log.summary(
            "pack_sheet", sheet=k + 1, offered=len(remaining),
            placed=len(placed),
            on_earlier=sum(1 for j in stray if j is not None and j < k),
            on_later=sum(1 for j in stray if j is not None and j > k),
            off=sum(1 for j in stray if j is None),
            # Pieces as the add-on counts them, which packing must not
            # change: it only moves and turns whole pieces.
            pieces=sum(len(core.uv_islands(bm, uv))
                       for _o, bm, uv in _pairs(_edit_objects(context)))))
        if not placed:
            break
        remaining = [i for i in remaining if i not in set(placed)]
        k += 1
    return k, remaining


def plan_attempts(rotate, count):
    """[(variant name, rotate, rotate_method, start), ...]: every variant
    from the layout as found, then from the best so far, round and round,
    until `count` attempts. A re-pack from the packer's own result can land
    differently -- the maker got one sheet by rearranging pieces where the
    first press needed two (2026-11-19)."""
    variants = VARIANTS if rotate else VARIANTS[-1:]
    out = []
    while len(out) < max(1, count):
        start = 'as found' if len(out) < len(variants) else 'from best'
        name, rot, method = variants[len(out) % len(variants)]
        out.append((name, rot, method, start))
    return out


class FOAMCRAFT_DRACHIS_OT_pack_sheets(bpy.types.Operator):
    """Pack every piece onto as few stock sheets as it takes, at true size,
    with Blender's Pack Islands: several ways, keeping the best"""
    bl_idname = "foamcraft_drachis.pack_sheets"
    bl_label = "Pack Into Sheets"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        area = context.area
        return (area is not None and area.type == 'IMAGE_EDITOR'
                and bool(_edit_objects(context)))

    def execute(self, context):
        s = context.scene.foamcraft_drachis
        area = context.area
        region = _window_region(area)
        if region is None:
            self.report({'ERROR'}, "No UV editor region to pack in")
            return {'CANCELLED'}

        objects = _edit_objects(context)
        scale_length = _scale_length(context)
        pairs = _pairs(objects)
        scale = mm_per_uv(pairs, scale_length)
        stock = stock_in_uv(s.sheet_width, s.sheet_height, scale,
                            scale_length)
        if stock is None:
            self.report({'ERROR'}, "Set a sheet width and height first")
            return {'CANCELLED'}
        islands = _island_indices(pairs)
        del pairs
        # What each face had selected and hidden, and whether Blender's
        # packing-region outline was showing, put back afterwards.
        saved = _faces_state(context)
        tool = context.scene.tool_settings
        show_region = getattr(tool, "use_uv_custom_region", None)
        areas = _island_uv_areas(context, islands)
        sheet_area = stock.width * stock.height

        # Half the gap round every piece: two neighbours are a whole gap
        # apart, and a piece is half a gap in from the sheet edge. 'ADD'
        # is a margin in UV units, unaffected by the region's size
        # (tests/test_sheet_pack.py).
        gap_uv = s.piece_gap * scale_length * 1000.0 / scale
        found = _uv_snapshot(context)
        best, best_snap = None, None
        last_attempts.clear()
        plan = plan_attempts(s.stock_rotate, s.pack_attempts)
        wm = context.window_manager
        wm.progress_begin(0, len(plan))
        try:
            for n, (name, rot, method, start) in enumerate(plan, 1):
                _uv_restore(context, found if start == 'as found'
                            else best_snap)
                k, remaining = _pack_once(context, area, region, stock,
                                          islands, gap_uv, rot, method,
                                          s.pack_shape)
                boxes = _boxes(context, islands)
                last = sum(a for a, b in zip(areas, boxes)
                           if k and sheet_of(b, stock) == k - 1)
                got = Attempt(n, name, start, k, len(remaining),
                              round(last / sheet_area, 4))
                last_attempts.append(got)
                _log.info(foam_log.summary(
                    "pack_attempt", n=n, variant=name.replace(" ", "_"),
                    start=start.replace(" ", "_"), sheets=got.sheets,
                    off=got.off, last_fill=got.last_fill))
                if best is None or got.score() < best.score():
                    best, best_snap = got, _uv_snapshot(context)
                wm.progress_update(n)
        finally:
            wm.progress_end()
        _uv_restore(context, best_snap)

        # Put the selection and hidden faces back, and show every sheet.
        _restore_faces(context, saved)
        if show_region is not None:
            tool.use_uv_custom_region = show_region
        n = max(best.sheets, 1)
        frame_rect(area, region,
                   (0.0, 0.0, stock.rect(n - 1)[2], stock.height), fill=0.9)

        line = shopping_line(best.sheets, s, scale_length)
        how = f"best of {len(plan)}: {best.variant}"
        if best.off:
            self.report({'WARNING'},
                        f"{best.off} piece(s) will not fit on one sheet "
                        f"and were left off; {line} ({how})")
        else:
            self.report({'INFO'},
                        f"Packed {len(islands)} pieces: {line} ({how})")
        return {'FINISHED'}


_classes = (FOAMCRAFT_DRACHIS_OT_pack_sheets,)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
