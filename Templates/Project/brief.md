# {{project_name}}  · Brief

- Intended use and user
- Measured dimensions in mm
- Critical dimensions still to measure
- Installation and fit
- Material and environmental constraints
- Visual references and licenses
- Project type (new design, remix, or unchanged reprint)
- Choose the modeling agent model using Context/agent-policy.json and the available environment. Record what actually ran.
- For a remix, complete Review/remix-plan.md. Retain the source and original file, and identify protected interfaces and surfaces that may change.
- Final format defaults to 3MF for new designs. Reused projects may retain the existing format. Keep the original and its source.
- Retain editable source files with each revision.
- Acceptance criteria
- Out of scope

## Public Sharing Intent (Optional)

Default to local design and private printing. Verify permission before publishing adaptations based on saved models or style references. When the user requests public MakerWorld sharing, follow `Library/Publishing/README.md` to identify an original design, substantial remix, or print profile. Run `printlab publish init / check / prepare` and record the result in `Review/Publication/record.json`. Confirm upload separately from design and print approvals.

## Unverified Assumptions

List dimensions, loads, materials, and preferences that still need evidence.

## Nonprinted Parts

Build decision pending. After confirmation, record parts using the shared `printlab shop confirm / sync` commands. Flag unknown specifications and quantities. Record requirement sources here and track inventory and purchases in `Library/Shopping/list.json`.

## Design Stage and User Choices

For appearance-led work, confirm the requirements, choose a concept, choose one complete set from four sets of matching three-view drawings, then model, compare the actual geometry, and revise. Confirm colors, export the final 3MF, trial slice, authorize the specific print job, and inspect the part. Carry forward prior selections. Unchanged reprints can skip image selection.

- Current stage is requirements discussion.
- Candidate IDs, image paths, and differences
- Label images as simplified model renders or concept images.
- Selected shape, approval source, and requested changes
- Paths, IDs, and consistency checks for the four three-view sets
- Selected three-view set, approval source, and known assumptions
- Current model, corresponding three views, and differences or corrections from the selected images
- Color options and previews for the selected shape
- Confirmed colors, planned spools, and approval source
- Final 3MF path, revision, and actual model checks

## Materials, Colors, and Finish

- Available spools, colors, finish, and date last checked
- Loaded AMS spools and planned swaps
- Material requirements for use, strength, and temperature
- Primary, secondary, and accent colors in relation to the shape and setting
- Plan and rationale for multicolor, gradients, or color-separated parts
- Surface finish, seams, visible print surfaces, and assembled appearance
- Trade-offs among color-change waste, print time, and filament use
- Color previews, user feedback, and actual 3MF color and filament mapping
- Material and printer conditions still to verify

## Filament Changes, Overhangs, and Part Inspection

- Original material and orientation, any changes, and their rationale
- Record modeled supports and slicer-generated supports separately.
- Support coverage, clearance, and layer toolpaths for critical fillets, overhangs, bridges, and thin edges
- Record configured and tested values for local speed, cooling, bridge flow, and drying conditions.
- Areas or heights to observe after the first layer and checks for the finished part
- Quality before and after support removal, fit, and acceptance checks still pending

Inspect the finished part even when temperatures, supports, the first layer, and the printer completion report look correct.

## Loaded Filament and Usage Records

- Printer and inventory read times
- Brand as printed on the packaging, filament series, color, and verified part number
- Slots 1–4, assigned spools, and actual nozzle mapping
- Loaded status and printer-reported amount. Treat missing values and -1 as unknown.
- Remaining-filament evidence (printer report, inventory estimate, historical baseline, or measured snapshot) and freshness
- Print run, spools used, result (completed, failed, or cancelled), and known usage
- Unverified mappings and possible duplicate RFID and manual spool records

Record the source of the remaining filament amount. Save the physical build plate type on the device card. Tie each clear-plate and filament confirmation to the current job.
