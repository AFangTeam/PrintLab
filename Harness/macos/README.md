# PrintLab on macOS

## Install and open

Use the DMG for your Mac's architecture on macOS 14 or later. Quit an older copy with **⌘Q**, drag **PrintLab** to **Applications** and launch it from there. The app starts a private workbench on a dynamically selected loopback port. The workbench, Python interpreter, PrintLab CLI and Codex CLI are included.

The app creates `~/Library/Application Support/PrintLab/Workspace` on first launch. Use **Studio → Open Workspace Folder** to find it. Replacing the app preserves that folder. A source checkout has its own workspace. The app won't automatically import projects, credentials or printer settings from another installation.

Choose English or 简体中文 and the light or dark theme in the toolbar. The app remembers both across launches. **New Idea → Create project** saves an ID and a local brief. A printer and a ChatGPT account are optional for this step.

## Work in the embedded terminal

1. Choose **Codex Terminal** or press **⌘6**. Select **Sign in with ChatGPT** and finish the [Codex sign-in](https://developers.openai.com/codex/auth/) in your browser. The official CLI manages its own login. If the CLI already uses ChatGPT, choose **Open Codex terminal** or **Resume a session**. Signing in from another authentication method changes the login used by the local CLI.
2. Start from **Continue in Codex** on a project or **Set up with Codex** in setup. A suggested prompt appears above the terminal. Review any CLI trust or approval questions first. **Insert prompt** puts the text into the terminal for you to edit. Press Return when ready to send it.
3. Navigate to another section and return to the terminal to continue the same session. **End session** stops the process and keeps the login. Reloading the page or quitting during a live session asks for confirmation. A separate browser window has no native terminal access.

Codex starts in the workspace with its normal permissions and approval settings. Keep keys and passwords out of chat. PrintLab requires separate authorization for a print.

## Printer connections and recovery

**Devices** checks the configured [Bambuddy](../../docs/BAMBUDDY_SETUP.md) web interface and, for the default local address, the usual alternate port 8000. **Open print manager** checks availability again. If the server is unavailable, use **Set up Bambuddy** and **Refresh status**. Printer API access requires its own configuration. The web interface check uses no printer credentials.

Bambuddy, Bambu Studio, modeling tools and the offline slicer inspector are separate installations. See [Setup](../../docs/SETUP.md) and [Printing](../../docs/PRINTING.md). With Node.js 22+ and npm installed, use the workspace CLI to install or refresh the inspector. It uses the current app's dependency list, installs in the workspace and tests a synthetic file offline.

```sh
cd "$HOME/Library/Application Support/PrintLab/Workspace"
./Harness/bin/printlab install-inspector
./Harness/bin/printlab doctor
```

If the local workbench stops, select **Reconnect** or **Studio → Reload**. Inspect `Runtime/logs/desktop.log` in the workspace for startup failures. Avoid opening two copies against one workspace. If you move the app, launch it from its new location to restore the workspace CLI link.

## Optional geometry tools

For geometry imports, install Blender independently, check `blender_path` and use a separate model environment. For a fresh workspace with uv installed, run the following from the workspace root. Reuse an existing environment if present.

```sh
test -x Runtime/venv/bin/python || uv venv --python 3.12 Runtime/venv
uv pip install --python Runtime/venv/bin/python --extra models \
  -r /Applications/PrintLab.app/Contents/Resources/Workbench/Harness/pyproject.toml
export PRINTLAB_MODEL_PYTHON="$PWD/Runtime/venv/bin/python"
./Harness/bin/printlab ingest-model --help
```

The override applies to `ingest-model` and `preview` for this shell. The `build` command uses `cad_python` in `Runtime/config.json`, which defaults to that workspace environment. Keep the app bundle intact. See [model import and preview recovery](../../docs/WORKFLOW_SYNC.md) for the limits of geometry-only conversion.

## Build and verify from a checkout

Install Xcode Command Line Tools, Node.js 22+ with npm and uv. The build runs on macOS and targets the host architecture.

```sh
zsh Harness/macos/package-dmg.sh
uv run --no-project --python 3.12 python scripts/verify_macos_dmg.py Runtime/releases/PrintLab-0.6.0-macOS-$(uname -m).dmg
```

The first argument to `package-dmg.sh` optionally sets the output directory. The build downloads pinned dependencies, verifies the Codex archive, includes attribution under `Contents/Resources/Notices` and applies a local ad hoc signature. Public distribution requires a separate Developer ID signing and notarization workflow.

Run the verifier in a logged-in graphical session. It opens temporary windows, mounts the DMG read-only, copies the app, checks its signature and starts the installed executable in an isolated workspace. It verifies the server, project creation, CLI handoff, configuration and relaunch. A separate test executable uses the production Swift delegate and the packaged resources to exercise WebKit, menu navigation, crash recovery, persisted language and theme, and a simulated Codex sign-in. The default uses an empty Codex home. Add `--existing-codex` to also open and close the real bundled terminal with a current ChatGPT login, without sending a prompt.

With Node.js 22+ and npm, add `--install-inspector` to test a separate inspector install, check a synthetic file and verify the app signature again. This check also covers upgrading a workspace with an older dependency list.

For a disposable workspace set `PRINTLAB_DESKTOP_WORKSPACE` before launching `PrintLab.app/Contents/MacOS/PrintLab` or `PrintLab.app/Contents/Resources/bin/printlab`. The workspace's `./Harness/bin/printlab` link always selects its own workspace.

The separate developer wrapper built with `zsh Harness/macos/build.sh` uses an existing checkout and its server at port 8018. Start that server with `bash scripts/start.sh`. Use the standalone build to exercise the embedded Codex terminal.
