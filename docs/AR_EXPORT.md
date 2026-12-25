# iPhone AR export (USDZ)

On macOS with Xcode command-line tools installed, PrintLab can derive an iPhone AR Quick Look file from a verified model revision:

```bash
./Harness/bin/printlab export-ar P001
./Harness/bin/printlab export-ar P001 --revision v001 --force
```

- Reads the verified `Exports/vNNN/model.stl` bound to the revision build manifest.
- Writes `Preview/vNNN/model.usdz` at real size in millimetres, Z-up, centred in XY with the base at Z = 0.
- Defaults to the project's current revision. Existing `model.usdz` files are preserved unless `--force` is given; `--force` replaces only that file.
- Validates the result with `usdchecker --arkit`.

The USDZ is a derived preview asset like `cover.png`. It is not part of the frozen build manifest, version fingerprints, slice records or print approval, and it never connects to a printer.

## Use on iPhone

AirDrop `Preview/vNNN/model.usdz` to an iPhone, open it in Files or Quick Look, then tap the AR button. The model appears at 1:1 scale.

## Limits

- macOS only: `/usr/bin/usdzip` and `/usr/bin/usdchecker` come from Xcode command-line tools. Other systems return an error.
- The AR preview uses one flat display material. Design colours and per-part materials are not exported.
- A successful `usdchecker --arkit` run checks file structure only; it does not prove visual appearance or physical fit.
