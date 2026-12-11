# PrintLab on macOS

To build a standalone disk image on macOS 14 or later, install Xcode Command Line Tools, Node.js, and uv, then run `zsh Harness/macos/package-dmg.sh`. The DMG is saved in `Runtime/releases` by default. Pass a directory as the first argument to save it elsewhere. The build targets the host architecture.

The standalone app bundles the compiled web workbench and a Python runtime with the workbench dependencies. On first launch it initializes `~/Library/Application Support/PrintLab/Workspace` and starts the server on a loopback port. Use **Studio > Open Workspace Folder** to find project files and local configuration. The bundled CLI is `PrintLab.app/Contents/Resources/bin/printlab`. Both the app and CLI accept a `PRINTLAB_DESKTOP_WORKSPACE` environment override for an isolated workspace. The build is ad hoc signed for local use. Release signature and notarization use a Developer ID workflow.

In the standalone app, open **Codex Terminal** and choose **Sign in with ChatGPT**. The bundled Codex CLI runs its browser sign-in, manages its own credentials, and opens an interactive session in the PrintLab workspace. An existing Codex ChatGPT session is recognized automatically. The packaged CLI version, distribution URL, digest, and license notices are recorded by the DMG build.

For a checkout-based developer build, run `zsh Harness/macos/build.sh`. The resulting `Runtime/macos-build/PrintLab.app` uses the checkout workspace and the service at port 8018. Start it with `bash scripts/start.sh`.

Bambuddy, Bambu Studio, CAD tools, and the offline slicer inspector are installed independently. `StudioBridge.swift` is the separate Studio sender helper. See `printlab studio-bridge --help` and [Printing](../../docs/PRINTING.md) for supported setups and approval requirements.
