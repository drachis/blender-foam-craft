# Research: packing only some UV pieces with Pack Islands, without tearing them

The question: how can a script make `bpy.ops.uv.pack_islands` move *some*
pieces and leave the others exactly where they are, one stock sheet at a
time (`foamcraft_drachis/foam_stock.py`, Pack Into Sheets)?

## The symptom (2026-11-19)

First run of Pack Into Sheets on the beast skull snapshot
(`tests/fixtures/beast_skull_snapshot.blend`, two heads, 52 UV pieces by
`foam_angle_core.uv_islands`; GUI Blender on port 9892, appended copy,
never saved). Sheets were 24 x 48 in, with a 3 mm gap.

- **What went wrong:** 52 pieces went in and **89** came out. 15 pieces sat
  on no sheet, several straddled the gap between sheets, and the third pass
  could not fit 7 "pieces" onto an empty sheet.
- **Why that pointed at the selection:** torn pieces have huge bounding
  boxes, which explained the third pass.
- **Isolating the bad step:** the per-pass log line
  (`pack_sheet ... pieces=`) showed pass 1 kept 52 and pass 2 made 65. Pass 1
  ran with everything selected; pass 2 ran with only 17 pieces selected.

## Root cause: selecting a subset does not reliably select whole pieces

Measured in `tests/test_sheet_pack.py`. The case is now
`test_skull_hidden_pack_keeps_pieces`; its docstring keeps the history.

- **Everything selected keeps every piece.** The plain `uv.pack_islands`,
  everything selected, no regions: 52 in, 52 out
  (`test_skull_plain_pack_keeps_pieces`).
- **Seams are not the cause.** UV islands and islands also cut at seams agree:
  26 + 26 (`test_skull_islands_uv_versus_seams`).
- **A partial selection leaves pieces part-selected.** The test mesh-selected
  every third piece, 18 pieces with 250 faces, then ran `uv.select_all(SELECT)`.
  - With sync off, only **206 of 250** faces had every UV selected.
  - With UV Sync Selection on, which the snapshot has, **0 of 250** did.
    Blender 5 keeps its own UV selection beside the mesh's, and a script
    changing the mesh selection leaves that UV selection stale.
- **Packing the part-selected pieces tears them.** One pack with that
  selection turned 52 pieces into 62.
- **Vertex select mode adds to it.** Selecting faces and flushing also selects
  any face whose corners are all selected. Pieces share 3D vertices along
  every seam, so faces of *placed* pieces join the selection.
- **The stale UV selection can be switched off.** `bm.uv_select_sync_valid =
  False` makes Blender ignore it, per the property's own docstring.
  Necessary, but on its own it did not stop the tearing: 52 still became 70.

## A second dead end: pinning (pin_method 'LOCKED')

The idea was to pin the placed pieces, select everything, and pack with
`pin=True, pin_method='LOCKED'`.

- **What worked:** it kept 52 pieces and the pinned pieces did not move.
- **What didn't:** a cube with every edge a seam, six 0.2 m faces at one per
  0.25 m sheet (`test_placed_pieces_stay_put_in_vertex_mode`). On pass 2 the
  packer filled every cell *except* sheet 2's corner, and an empty sheet that
  fits one piece took none.
- **Inference, not read in source:** locked pins stay in the packer as
  obstacles, mapped into the custom region by their offset from it.

## What works: hide everything that must not move

The operator now hides the faces of every placed piece and shows and selects
the rest (`foam_stock._offer_only`). Hidden faces are out of the UV editor and
out of the packer, and every visible piece is whole.

It saves `(select, hide)` per face beforehand and puts it back afterwards
(`_faces_state`, `_restore_faces`). Results:

- **Skull:** 52 → 52, all on 2 sheets, none off, about 1.2 s.
- **Cube:** one piece per sheet, six sheets.
- **Hidden pieces:** bit-for-bit where they were (`moved_pinned == 0`).

## Other packer behaviour pinned down at the same time

- **Scale off spills instead of shrinking.** `scale=False` keeps pieces
  true-size and places whatever does not fit *outside* the target
  (`test_unscaled_overflow`).
- **Margins are in UV units.** `margin_method='ADD'` puts margin m round each
  piece in UV units: pieces end 2m apart and m in from the edge
  (`test_add_margin_is_uv_units`).
- **The custom region is set in pixels.** `udim_source='CUSTOM_REGION'` packs
  into the rectangle from `uv.custom_region_set(xmin, ymin, xmax, ymax)`,
  which takes whole **region pixels**. It needs a UV editor and is
  zoom-limited in precision, so the operator zooms each sheet to fill the view
  and pulls the region in 1 px.
- **Zero-gap packing can merge pieces.** Two faces that are 3D neighbours,
  packed edge to edge, share UVs along that edge and become one piece by
  `uv_islands`' rule (6 → 5 measured). Any real gap prevents it.

## Several attempts, keeping the best (added 2026-11-19)

The packer's result depends on where pieces start and on the rotation
choice, and no choice is reliably best. The maker's file needed 2 sheets
with any-angle rotation and 1 with none. Pack Into Sheets now packs the same
pieces several ways and keeps the best: each of any angle, 90 degree steps
and no rotation, first from the layout as found and then from the best so
far.

Measured on the skull on 24 x 24 in boards (`test_skull_keeps_the_best_attempt`):

| Attempt | Start | Sheets | Last sheet filled |
|---|---|---|---|
| any angle | as found | 5 | 9% |
| 90 degree steps | as found | **4** | 29% |
| no rotation | as found | 5 | 8% |
| any angle | from best | 4 | 37% |
| 90 degree steps | from best | 4 | 29% |
| no rotation | from best | 5 | 20% |

## What is not yet known

- **Packing efficiency is Blender's.** The skull used 49% of two boards; the
  area bound alone allows one board. No other packer was compared.
- **Each sheet is filled greedily.** Whichever pieces fit at the first try
  stay on that sheet, and nothing is ever moved back to an earlier sheet.
- **Not tried by hand.** No user has yet run it from the sidebar with their
  own selection, hidden faces or pins.
