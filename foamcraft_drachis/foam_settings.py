"""Shared scene settings for the foam workflow.

Every foam module reads from this one PropertyGroup, reached as
``context.scene.foamcraft_drachis``. Keeping it in its own module means the overlay,
the exporter, the numbering operator and the previews can be developed against
a stable contract without importing each other.

Nothing here computes anything -- the geometry lives in ``foam_angle_core``.
"""

import bpy

from . import foam_angle_core as core
from . import foam_log


def _apply_log_level(settings):
    """Push the chosen level into the logger.

    Lives here rather than inline in the property so the lambda stays short and
    the import of foam_log is at module level, where a failure shows up at
    registration instead of the first time the dropdown is touched.
    """
    foam_log.set_level(settings.log_level)



# Physical stock this project actually buys, in metres. Foam grade is a
# *density* code and says nothing about thickness -- the same L400 is sold in
# many thicknesses -- so the two are independent settings and grade never sets
# thickness.
THICKNESS_MIN = 0.003175   # 1/8"
THICKNESS_MAX = 0.0508     # 2"
THICKNESS_DEFAULT = 0.0127  # 1/2"


class FOAMCRAFT_DRACHIS_PG_panel_settings(bpy.types.PropertyGroup):
    # --- Material
    foam_grade: bpy.props.EnumProperty(
        name="Foam Grade",
        description="Closed-cell foam density grade. Density affects how far "
                    "the foam bends before it needs a relief cut; it does not "
                    "set the thickness",
        items=[
            ('L200', "L200", "Softest closed-cell PE; bends furthest unaided"),
            ('L400', "L400", "Mid-density closed-cell PE"),
            ('L600', "L600", "Firm closed-cell PE; needs relief cuts soonest"),
            ('EVA', "EVA", "EVA craft foam; different material family"),
            ('CUSTOM', "Custom", "Set the tolerances by hand"),
        ],
        default='L400')
    foam_thickness: bpy.props.FloatProperty(
        name="Thickness",
        description="Thickness of the foam sheet being cut. Independent of "
                    "grade -- read it off the stock you actually have",
        default=THICKNESS_DEFAULT, min=0.0,
        soft_min=THICKNESS_MIN, soft_max=THICKNESS_MAX,
        subtype='DISTANCE', unit='LENGTH', precision=4)

    # --- Saw
    max_tilt_deg: bpy.props.FloatProperty(
        name="Max Blade Tilt",
        description="Furthest the saw blade tilts off vertical. Seams needing "
                    "more than this are flagged for heat forming rather than "
                    "silently clamped",
        default=45.0, min=0.0, max=89.0)  # hard: tan(tilt) diverges at 90
    kerf: bpy.props.FloatProperty(
        name="Kerf",
        description="Blade width, allowed for when placing cut lines",
        default=0.0032, min=0.0, soft_max=0.02,
        subtype='DISTANCE', unit='LENGTH', precision=4)

    # --- Dart run segmentation
    max_angle_variation_deg: bpy.props.FloatProperty(
        name="Max Angle Variation",
        description="How much the bevel angle may drift along one run. One run "
                    "is one pass at one blade tilt, so this is what decides "
                    "where a run ends and the next begins",
        default=10.0, min=0.0, max=180.0, soft_min=0.5, soft_max=90.0)
    max_chord_deviation: bpy.props.FloatProperty(
        name="Straight Cut Limit",
        description="Only for straight-cut tools. How far a run may bow away "
                    "from a straight line before it is split. Zero means no "
                    "limit, correct for a band saw, which follows a curve at a "
                    "fixed blade tilt. Raise above zero only for a table saw, "
                    "where every pass has to be straight",
        default=0.0, min=0.0, soft_max=0.1,
        subtype='DISTANCE', unit='LENGTH', precision=4)
    dissolve_angle_limit_deg: bpy.props.FloatProperty(
        name="Pre-simplify Angle",
        description="Optional Decimate (Planar) pre-pass, delimited by UV and "
                    "seam so island boundaries survive. Helps on dense sculpts; "
                    "leave at zero to segment the boundary directly",
        default=0.0, min=0.0, max=180.0, soft_max=45.0)

    # --- Darts
    notch_shape: bpy.props.EnumProperty(
        name="Dart Shape",
        items=[
            ('V_WEDGE', "V Wedge", "Wedge cut into the edge that closes when glued"),
            ('SLIT', "Slit", "Straight relief slit"),
        ],
        default='V_WEDGE')
    notch_depth_ratio: bpy.props.FloatProperty(
        name="Dart Depth",
        description="Fraction of the foam thickness the dart cuts through",
        default=0.5, min=0.0, max=1.0, soft_min=0.1, soft_max=0.95)  # hard: a fraction of the thickness
    allow_gores: bpy.props.BoolProperty(
        name="Allow Gores",
        description="Permit pieces that saddle, by adding material rather than "
                    "removing it -- a wedge of foam glued into a slit. This "
                    "changes the build, it does not just relax a check: every "
                    "gore is another piece to cut, another glue line to place "
                    "accurately, and a seam running across a piece rather than "
                    "around it. Off by default, where a saddle blocks and the "
                    "fix is to re-map the island so no piece spans it",
        default=False)
    show_darts: bpy.props.BoolProperty(
        name="Relief Cuts", default=False,
        description="Cut a wedge or slit out of the edge on a tight curve, so "
                    "the foam can close without buckling. Off by default: it "
                    "removes material, and most panel work does not need it "
                    "-- a panel small enough to lie flat is the usual answer "
                    "to a curve that will not. This is NOT the alignment mark; "
                    "see Alignment Ticks, which adds no cut at all")
    dart_wedge_deg: bpy.props.FloatProperty(
        name="Widest Dart",
        description="The largest wedge one relief dart may take out. A piece's "
                    "total relief is fixed by its curvature -- how far it "
                    "refuses to lie flat -- so this only decides how many cuts "
                    "that total is divided into. Smaller values give more, "
                    "narrower darts. Darts land where the curvature is, not at "
                    "even spacing: a stretch that is developable gets none "
                    "however curved it looks, and a dome gets several",
        default=core.DART_WEDGE_DEG, min=0.0, max=180.0, soft_max=90.0)
    max_darts_per_run: bpy.props.IntProperty(
        name="Max Darts Per Run",
        description="Upper limit per cut run, whatever the spacing works out "
                    "to. A safety net for a long run on a tight curve",
        default=24, min=0, soft_max=200)

    # --- Grease Pencil patterning
    pattern_source: bpy.props.PointerProperty(
        name="Sculpt", type=bpy.types.Object,
        description="The mesh the pattern is cut from. Named explicitly rather "
                    "than taken from the selection, because the object you have "
                    "active while patterning is usually the Grease Pencil you "
                    "were just drawing with",
        poll=lambda self, obj: obj.type == 'MESH'
        and not obj.get("foam_pattern_source"))
    gp_object: bpy.props.PointerProperty(
        name="Pattern Strokes", type=bpy.types.Object,
        description="Grease Pencil object holding the drawn piece boundaries. "
                    "Draw on the sculpt with stroke placement set to Surface",
        poll=lambda self, obj: obj.type == 'GREASEPENCIL')
    snap_distance: bpy.props.FloatProperty(
        name="Snap Distance",
        description="Default for the bake. The smallest feature the saw or "
                    "hot wire can actually follow: detail drawn finer than "
                    "this is welded away, because a notch narrower than the "
                    "blade cannot be cut. Set it from the tool, and model "
                    "the sculpt at real-world scale so it means something",
        default=0.002, min=0.0, soft_max=0.05,
        # Four decimals of a metre, so the setting steps in 0.1 mm. That is
        # the right grain for a thing cut by hand at metre scale -- finer
        # steps would be tuning below what the cutting can hold anyway.
        subtype='DISTANCE', unit='LENGTH', precision=4)
    merge_fraction: bpy.props.FloatProperty(
        name="Merge Overlapping",
        description="When two marks run over each other, how much of one has "
                    "to lie inside the other's ink before they are treated as "
                    "a single thick line and cut down the middle. Two lines "
                    "that overlap for their whole length are one line drawn "
                    "twice; two that overlap only in patches are two lines "
                    "that happen to touch, and those get a junction at each "
                    "patch instead. Where between those the line falls is a "
                    "matter of taste, which is why it is here. Zero switches "
                    "merging off and leaves every overlap as a junction",
        default=0.5, min=0.0, max=1.0, subtype='FACTOR')

    # --- Alignment ticks
    #
    # Registration marks, not relief. Two pieces glued along a seam will
    # creep out of line as the foam is worked, and a tick on each side of
    # the seam is what the maker brings back together. They are drawn on
    # the surface and cut nothing.
    show_align_ticks: bpy.props.BoolProperty(
        name="Alignment Ticks", default=True,
        description="Mark each seam at intervals so two pieces can be "
                    "registered against each other while gluing. Every tick "
                    "is placed on the shared 3D edge and drawn on both "
                    "pieces, so the pair really does meet at the same point "
                    "on the foam")
    tick_mode: bpy.props.EnumProperty(
        name="Tick Spacing",
        items=[
            ('PER_RUN', "Per Cut Run",
             "A fixed number along every corner-to-corner segment of seam, "
             "evenly spread and never at a corner"),
            ('BY_DISTANCE', "By Distance",
             "Every so many millimetres along each corner-to-corner segment, "
             "centred so neither corner gets a mark"),
        ],
        default='PER_RUN',
        description="Per Cut Run puts a fixed count on each segment of seam "
                    "between two corners, so it stays predictable. By Distance "
                    "keeps their spacing on the foam even, which matters more "
                    "when runs differ wildly in length")
    ticks_per_run: bpy.props.IntProperty(
        name="Ticks Per Run", default=2, min=1, soft_max=20,
        description="How many alignment marks on each corner-to-corner "
                    "segment of seam")
    tick_spacing: bpy.props.FloatProperty(
        name="Tick Spacing", default=0.025, min=0.0001,
        soft_min=0.002, soft_max=0.5,
        subtype='DISTANCE', unit='LENGTH', precision=4,
        description="Distance along the seam between alignment marks, in real "
                    "units, when spacing By Distance")
    # By Distance, clamped (the maker, 2026-11-17: "one every 50 mm,
    # clamped to 1..4"). Spacing decides the count; these bound it.
    tick_count_min: bpy.props.IntProperty(
        name="Min Ticks", default=1, min=0, soft_max=10,
        description="Fewest alignment marks on a corner-to-corner stretch of "
                    "seam when spacing By Distance, however short it is "
                    "(stretches shorter than Skip Shorter Than still get "
                    "none)")
    tick_count_max: bpy.props.IntProperty(
        name="Max Ticks", default=0, min=0, soft_max=20,
        description="Most alignment marks on a corner-to-corner stretch of "
                    "seam when spacing By Distance. 0 means no limit. When "
                    "the limit applies, the marks are spread evenly")
    tick_skip_below: bpy.props.FloatProperty(
        name="Skip Shorter Than", default=0.0, min=0.0,
        soft_max=0.2, subtype='DISTANCE', unit='LENGTH', precision=4,
        description="A stretch of seam between two corners shorter than this "
                    "gets no alignment mark: its corners already line it up. "
                    "0 marks every stretch")
    tick_number_size: bpy.props.IntProperty(
        name="Tick Number Size", default=11, min=1, soft_min=2, soft_max=200,
        description="Height of the alignment mark numbers, in thousandths of "
                    "the UV sheet, like the angle text")
    tick_length: bpy.props.FloatProperty(
        name="Tick Length", default=0.006, min=0.0,
        soft_min=0.001, soft_max=0.05,
        subtype='DISTANCE', unit='LENGTH', precision=4,
        description="How long each alignment mark is, in real units. A "
                    "registration mark is drawn on the foam with a pen and "
                    "is the same size whatever the pattern -- it does not "
                    "scale with the sheet the way the angle text does. Six "
                    "millimetres is about what a marker leaves. It is "
                    "shortened automatically where a piece is too narrow to "
                    "take it")
    tick_numbers: bpy.props.BoolProperty(
        name="Number The Ticks", default=False,
        description="Print a small index beside each alignment mark, "
                    "counted along the seam from one corner to the next, so "
                    "the third tick on one piece is visibly the third on its "
                    "neighbour. Useful on a long seam where the marks look "
                    "alike; clutter on a short one")

    # --- Stock, for craftability checks
    sheet_width: bpy.props.FloatProperty(
        name="Sheet Width", default=0.6, min=0.0,
        subtype='DISTANCE', unit='LENGTH')
    sheet_height: bpy.props.FloatProperty(
        name="Sheet Height", default=1.2, min=0.0,
        subtype='DISTANCE', unit='LENGTH')
    # Packing onto that stock, and what it costs (foam_stock.py).
    piece_gap: bpy.props.FloatProperty(
        name="Piece Gap",
        description="Space left between pieces, and between a piece and the "
                    "sheet edge, when packing onto stock sheets. Small wastes "
                    "less foam; leave enough that the labels stay readable",
        default=0.003, min=0.0, soft_max=0.05,
        subtype='DISTANCE', unit='LENGTH', precision=4)
    stock_rotate: bpy.props.BoolProperty(
        name="Rotate Pieces", default=True,
        description="Let packing try turning pieces -- to any angle, and in "
                    "90 degree steps -- as well as not turning them, keeping "
                    "whichever uses fewest sheets. Off never turns them")
    pack_attempts: bpy.props.IntProperty(
        name="Attempts",
        description="How many ways to pack before keeping the best. Each "
                    "rotation choice is tried from the layout as it is, then "
                    "again from the best result so far. More can find a "
                    "sheet fewer, and takes longer",
        default=6, min=1, soft_max=20)
    pack_shape: bpy.props.EnumProperty(
        name="Shape",
        description="The shape packing fits pieces by (Pack Islands' own "
                    "Shape Method)",
        items=[
            ('CONCAVE', "Exact", "The pieces' real outlines; tightest, and "
                                 "Pack Islands' default"),
            ('CONVEX', "Convex Hull", "Each piece's outline with its dents "
                                      "filled in; faster, looser"),
            ('AABB', "Bounding Box", "Each piece's bounding rectangle; "
                                     "fastest, loosest"),
        ],
        default='CONCAVE')
    sheet_price: bpy.props.FloatProperty(
        name="Price per Sheet",
        description="What one sheet of stock costs, before tax. Zero hides "
                    "the cost estimate",
        default=0.0, min=0.0, soft_max=500.0, precision=2, step=100)
    tax_rate: bpy.props.FloatProperty(
        name="Tax", description="Sales tax added to the sheet price",
        default=0.0, min=0.0, soft_max=30.0, precision=2,
        subtype='PERCENTAGE')
    currency: bpy.props.StringProperty(
        name="Currency", default="$", maxlen=8,
        description="Symbol printed before prices")
    show_stock: bpy.props.BoolProperty(
        name="Stock Sheets", default=True,
        description="Outline the stock sheets the pieces are packed on, "
                    "numbered, so you can see which board each piece is cut "
                    "from. Pieces off every sheet are counted in the panel")
    stretch_tolerance: bpy.props.FloatProperty(
        name="Stretch Tolerance",
        description="How much a piece may distort when flattened before it is "
                    "called non-developable",
        default=0.25, min=0.0, soft_min=0.01, soft_max=2.0)

    # --- Numbering
    origin_object: bpy.props.PointerProperty(
        name="Numbering Origin", type=bpy.types.Object,
        description="Piece 1 is the island nearest this object, and numbering "
                    "walks outwards across the surface. Falls back to the 3D "
                    "cursor when empty")

    # --- Display
    show_overlay: bpy.props.BoolProperty(name="Show Overlay", default=True)
    show_brackets: bpy.props.BoolProperty(name="Cut Runs", default=True)
    show_seam_numbers: bpy.props.BoolProperty(
        name="Seam Numbers", default=True,
        description="Write a seam number beside each bevel, the same number "
                    "on the two pieces that glue together along that edge. "
                    "Off leaves the arrow and the degrees")
    pattern_surface: bpy.props.EnumProperty(
        name="Pattern Is On",
        description="Which face of the foam the pattern is traced on. It "
                    "decides which way the bevel arrows point: an arrow "
                    "shows the side of the line the blade's tip has to end "
                    "up on, and that reverses when the sheet is turned over",
        items=[
            ('OUTER', "Outer Skin",
             "Pattern is traced on the outer skin -- the sculpt surface -- "
             "and the foam's thickness goes inward"),
            ('INNER', "Inner Skin",
             "Pattern is traced on the inner face and the foam's thickness "
             "goes outward. Every arrow flips"),
        ],
        default='OUTER')
    min_label_mm: bpy.props.FloatProperty(
        name="Smallest Label (mm)", default=2.5, min=0.1,
        soft_min=0.5, soft_max=20.0,
        precision=2,
        description="The smallest printed text the maker's printer and eyes "
                    "can read, in millimetres on the sheet. Where a bevel "
                    "label does not fit, it slides along its cut line and "
                    "shrinks -- never below this -- and failing that goes "
                    "outside the piece on a leader line. A physical limit: "
                    "set it from a test print, not to make labels fit")
    show_island_ids: bpy.props.BoolProperty(name="Piece Numbers", default=True)
    piece_label_style: bpy.props.EnumProperty(
        name="Piece Labels",
        description="What each piece is labelled with on the sheet and on "
                    "screen",
        items=[
            ('NAME', "Name",
             "The object's abbreviation and a letter, as on hand-drawn "
             "sheets: HR A, HR B ... HR Z, HR AA. Letters continue from one "
             "object to the next on a shared sheet"),
            ('NUMBER', "Number", "A plain piece number, 1, 2, 3"),
        ],
        default='NAME')
    island_fill: bpy.props.BoolProperty(
        name="Colour Pieces", default=True,
        description="Fill each piece with its own colour, the way a UV "
                    "checker map does, so a piece can be matched between the "
                    "flat pattern and the model when the sheet is applied as "
                    "a texture. Turn it off to print: a home printer on plain "
                    "paper wants outlines and numbers, not full-bleed colour")
    show_scale_ruler: bpy.props.BoolProperty(
        name="Scale Ruler", default=True,
        description="Print a ruler and a one-inch square in a strip below the "
                    "pattern. Measure it on the paper before cutting: if it "
                    "is not exactly right the print was scaled, and every "
                    "piece on the sheet is the wrong size")
    show_heat_form: bpy.props.BoolProperty(name="Heat-form Warnings", default=True)
    show_dart_colors: bpy.props.BoolProperty(name="Convex/Concave Colour", default=True)
    only_selected: bpy.props.BoolProperty(
        name="Only Selected", default=False,
        description="Restrict the overlay to selected faces to declutter a busy mesh")

    overlay_scale: bpy.props.FloatProperty(
        name="Overlay Scale",
        description="Scales ticks and text together, so the same data can be a "
                    "readable full-size transfer pattern or a compact map",
        default=1.0, min=0.001, soft_min=0.05, soft_max=10.0)
    # Sizes relative to the pattern are given in parts per thousand of UV
    # space, as whole numbers. Expressed as a decimal fraction they landed
    # around 0.016, where a click of the arrow keys is far too coarse a step
    # to be usable.
    angle_text_size: bpy.props.IntProperty(
        name="Angle Text",
        description="Height of the angle numbers, in thousandths of the UV "
                    "sheet. They then hold their size against the pattern as "
                    "you zoom, the way they would if printed on it",
        default=16, min=1, soft_min=2, soft_max=200)
    mark_size: bpy.props.IntProperty(
        name="Mark Size",
        description="Length of the guide ticks and dart marks, in thousandths "
                    "of the UV sheet",
        default=10, min=1, soft_max=200)
    number_size: bpy.props.IntProperty(
        name="Number Size",
        description="Height of the piece numbers, in thousandths of the UV "
                    "sheet",
        default=35, min=1, soft_min=2, soft_max=400)

    # Fixed screen sizes, used only when Scale With Pattern is off.
    tick_length_px: bpy.props.FloatProperty(name="Tick Length (px)",
                                            default=10.0, min=0.0,
                                            soft_min=1.0, soft_max=100.0)
    font_size: bpy.props.IntProperty(name="Angle Text (px)", default=13,
                                     min=1, soft_min=6, soft_max=60)
    min_label_run_px: bpy.props.IntProperty(
        name="Hide Labels Under",
        description="Runs drawn shorter than this many pixels get no angle "
                    "number. Where several short runs meet, as at a notch, the "
                    "numbers pile into an unreadable clump; the guide and its "
                    "ticks still show, so nothing is lost but the crowding. "
                    "Zoom in and they come back",
        default=34, min=0, soft_max=400)
    log_level: bpy.props.EnumProperty(
        name="Log Detail",
        description="How much FoamCraft writes to its log file. Debug adds a "
                    "line for every overlay rebuild, which is one per timer "
                    "tick while the mesh is changing -- useful when checking a "
                    "number, far too noisy to leave on",
        items=[
            ('INFO', "Normal", "Operators and their results"),
            ('DEBUG', "Debug", "Every overlay rebuild, with counts"),
            ('WARNING', "Problems Only", "Warnings and errors"),
        ],
        default='INFO',
        update=lambda self, ctx: _apply_log_level(self))
    min_run_length: bpy.props.FloatProperty(
        name="Shortest Cut",
        description="Cut runs shorter than this along the real surface are "
                    "flagged with a warning mark. This is a property of the "
                    "piece, not of the view -- it is measured in millimetres "
                    "on the sculpt, so zooming the UV editor or scaling the "
                    "UVs never changes which edges are flagged. Set it to the "
                    "shortest pass you can actually make on the saw",
        default=0.006, min=0.0, soft_max=0.2,
        subtype='DISTANCE', unit='LENGTH')
    corner_angle_deg: bpy.props.FloatProperty(
        name="Corner Angle",
        description="Turn in the piece outline beyond which a vertex counts as "
                    "a corner rather than part of a curve. Corners break a cut "
                    "run, so each straight-ish edge gets its own angle guide "
                    "instead of one guide running through the corner and "
                    "describing neither edge. Lower values break more often",
        default=core.CORNER_ANGLE_DEG, min=0.0, max=180.0,
        soft_min=5.0, soft_max=170.0)
    scale_text_with_view: bpy.props.BoolProperty(
        name="Scale With Pattern", default=True,
        description="Size every mark and number relative to the pattern, the "
                    "way they would be if printed on it. Off falls back to "
                    "fixed screen sizes")
    island_id_font_size: bpy.props.IntProperty(name="Number Size (px)",
                                               default=20, min=1, soft_min=6, soft_max=120)
    decimals: bpy.props.IntProperty(name="Decimals", default=0, min=0, max=6,
                                   soft_max=2)
    min_angle: bpy.props.FloatProperty(
        name="Minimum Cut Angle",
        default=core.MIN_BEVEL_ANGLE_DEG, min=0.0, max=180.0,
        description="Below this the foam simply flexes, so no bevel is cut and "
                    "no relief dart is placed. This is a property of the "
                    "material, not of the model: a subdivided sculpt reports a "
                    "degree or two across every edge, and cutting all of them "
                    "would be meaningless work on a sheet that bends anyway")

    convex_color: bpy.props.FloatVectorProperty(
        name="Convex", default=(0.15, 0.45, 1.0, 1.0),
        min=0, max=1, subtype='COLOR', size=4)
    concave_color: bpy.props.FloatVectorProperty(
        name="Concave", default=(1.0, 0.2, 0.55, 1.0),
        min=0, max=1, subtype='COLOR', size=4)
    blocker_color: bpy.props.FloatVectorProperty(
        name="Blocker",
        description="Marks the exact places a piece cannot be made -- currently "
                    "the saddled stretches of a boundary, where flat foam has "
                    "too little material to reach",
        default=(1.0, 0.15, 0.15, 1.0),
        min=0, max=1, subtype='COLOR', size=4)
    show_blockers: bpy.props.BoolProperty(
        name="Blocker Marks", default=True,
        description="Draw a cross at each place a craftability blocker was "
                    "found, after running the check")
    suppressed_color: bpy.props.FloatVectorProperty(
        name="Hidden Label", default=(1.0, 0.85, 0.1, 1.0),
        min=0, max=1, subtype='COLOR', size=4)
    heat_form_color: bpy.props.FloatVectorProperty(
        name="Heat Form", default=(1.0, 0.35, 0.0, 1.0),
        min=0, max=1, subtype='COLOR', size=4)
    island_id_color: bpy.props.FloatVectorProperty(
        name="Number", default=(1.0, 1.0, 1.0, 1.0),
        min=0, max=1, subtype='COLOR', size=4)


class FOAMCRAFT_DRACHIS_OT_estimate_tolerances(bpy.types.Operator):
    """Suggest deviation and angle tolerances from the foam grade and thickness"""

    bl_idname = "foamcraft_drachis.estimate_tolerances"
    bl_label = "Estimate From Foam"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene.foamcraft_drachis
        deviation, angle = core.estimate_flex_tolerance(s.foam_grade,
                                                        s.foam_thickness)
        s.max_chord_deviation = deviation
        s.max_angle_variation_deg = angle
        self.report({'INFO'},
                    f"Suggested {deviation * 1000:.1f} mm deviation, "
                    f"{angle:.1f}° angle variation. These are a starting point "
                    f"-- bend a sample strip and adjust.")
        return {'FINISHED'}


def _overlay_changed(self, context):
    """Tell the overlay a setting moved, so it rebuilds and redraws.

    Measured live (tests/test_settings_refresh.py): changing a property of
    this group fires no `depsgraph_update_post` at all -- a scene's custom
    property group is not depsgraph data -- so the overlay's only other
    trigger never saw it. Toggling Convex/Concave Colour from the panel left
    the cached labels coloured until something else touched the mesh. A
    property `update=` callback is Blender's own idiom for exactly this.

    Looked up through sys.modules rather than imported: foam_overlay imports
    this module, and it may not be loaded (or may be a stale copy after a
    reload) -- in which case there is nothing to tell.
    """
    import sys
    overlay = sys.modules.get(__package__ + ".foam_overlay")
    if overlay is not None and hasattr(overlay, "mark_dirty"):
        overlay.mark_dirty()


def _chained(own):
    """`own`, then `_overlay_changed`. A closure rather than a default
    argument: Blender counts an update callback's parameters and refuses
    any but two (measured: "expected a function taking 2 arguments")."""
    def update(self, context):
        own(self, context)
        _overlay_changed(self, context)
    return update


def _with_overlay_update(cls):
    """Give every property of `cls` the `_overlay_changed` update, chained
    after any update it already has (Log Detail's).

    Done once over the class rather than written on each declaration, so a
    setting added later cannot forget it -- the omission this fixes.
    `bpy.props` returns a deferred definition carrying its `function` and
    `keywords`; it is rebuilt with one more keyword.
    """
    for name, deferred in list(cls.__annotations__.items()):
        function = getattr(deferred, "function", None)
        keywords = getattr(deferred, "keywords", None)
        if function is None or keywords is None:
            continue
        own = keywords.get("update")
        update = _overlay_changed if own is None else _chained(own)
        cls.__annotations__[name] = function(**dict(keywords, update=update))
    return cls


_with_overlay_update(FOAMCRAFT_DRACHIS_PG_panel_settings)


def _prefix_changed(self, context):
    """Keep the abbreviation upper case as it is typed, then redraw."""
    value = self.foamcraft_drachis_prefix
    if value != value.upper():
        # Assigning re-enters this callback once, with nothing left to do.
        self.foamcraft_drachis_prefix = value.upper()
        return
    _overlay_changed(self, context)


_classes = (FOAMCRAFT_DRACHIS_PG_panel_settings, FOAMCRAFT_DRACHIS_OT_estimate_tolerances)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.foamcraft_drachis = bpy.props.PointerProperty(type=FOAMCRAFT_DRACHIS_PG_panel_settings)
    # Per object, because a sheet can carry several objects and each names
    # its own pieces ("HR A", "JW A").
    bpy.types.Object.foamcraft_drachis_prefix = bpy.props.StringProperty(
        name="Piece Prefix",
        description="Short abbreviation printed before each piece's letter "
                    "(HR for horn, ST for skull top, JW for jaw), at most 3 "
                    "characters, upper case. Left empty, the first two "
                    "letters of the object's name are used",
        # Characters, not bytes with a terminator: maxlen=4 kept "ABCD"
        # (measured, tests/test_multi_object.py).
        maxlen=3,
        update=_prefix_changed)


def unregister():
    del bpy.types.Object.foamcraft_drachis_prefix
    del bpy.types.Scene.foamcraft_drachis
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
