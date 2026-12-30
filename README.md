# PrintLab

English · [简体中文](README.zh-CN.md)

Turn an idea into something you can hold.

![PrintLab v1.0 — Live 3D printer monitor, 5+1 icon rail, and holographic print progress](docs/images/printlab-v1-home-en.png)

## What's new in v1.1.0

- The printer header shows the reported model. P2S profiles now support offline slicing, and `--nozzle-volume-type` checks the selected variant, including High Flow, against the slice.
- Add `--stage-only` to a Bambuddy queue submission to leave the job pending for manual start. The default submission flow is unchanged.
- Search Print History by failure reason or use **Failed / Unverified**. Queue errors appear only when an ID identifies the record.

Thanks to @netflash for #18, #20, #19 and the report in #23. P2S evidence comes from community feedback and offline Studio CLI checks. AFangTeam has not tested P2S, High Flow or manual staging on physical hardware.

## What's new in v1.0

- **Five views and one settings drawer.** The obsidian dark and frost light themes share a 96 px rail. Printer, Models, Projects, Favorites and Materials replace overlapping galleries. Open Settings below them or press **+** to start an idea.
- **A live 3D printer homepage.** A rotating emerald dial, bright sweep, illuminated layer ring and glowing nozzle show the job in progress. Local lighting follows the tool. When position and slice paths are missing, a labelled simulated sweep keeps the view moving. Check AMS levels and switch to Print History on the same page.
- **Models and Projects.** Browse printed models by month, jump to the parent project and revision, or adopt an external print in one click. Projects keep the brief, design timeline, files and slices together.
- **Tags from you and your agent.** Combine filters, add free-form tags and confirm or mute suggestions. Models inherit project tags. The workbench can suggest `#Multicolor` automatically.
- **Favorites and printing.** Collect projects, revisions, prints and external ideas in one place. Open a prepared plate from its project to check the device and materials and confirm the plate is clear. Stars and tags use separate files in `Library/References`. Adding them leaves legacy `project.json` and `favorites.json` intact. See [upgrade and rollback](docs/UPGRADING.md).
- **Instant English and Chinese.** Switch with **EN / 中** in the top bar or Settings. The built-in dictionary needs no translation service. Your agent can set a workspace default during onboarding.
- **Design Colours.** Select a part on the 3D model, compare proposals and pick a swatch directly from the loaded AMS slots, with remaining filament shown where available.
- **Recovery and desktop controls.** Reuse Bambuddy archive thumbnails without rendering again. If the configured local port fails, check the alternate loopback port without credentials. The macOS app opens Printer and supports ⌘1–5. **Settings → About** shows the version, PolyForm Noncommercial 1.0.0, notices and third-party credits.

The screenshots show the running workbench with synthetic models and printer readings.

![Printed models with project links and tags](docs/images/printlab-v1-models-tags-en.png)

![Design Colours with loaded AMS swatches](docs/images/printlab-v1-colors-ams-en.png)

### Community thanks

Thank you to [@Ali-Shaikh](https://github.com/Ali-Shaikh) ([PR #16](https://github.com/AFangTeam/PrintLab/pull/16)), [@ScaredBow](https://github.com/ScaredBow) ([PR #15](https://github.com/AFangTeam/PrintLab/pull/15)), [@netflash](https://github.com/netflash) ([PR #17](https://github.com/AFangTeam/PrintLab/pull/17)), [@DanceWithFeathers](https://github.com/DanceWithFeathers) ([Issue #14](https://github.com/AFangTeam/PrintLab/issues/14)), and [@Chriswaz](https://github.com/Chriswaz) ([Issue #7](https://github.com/AFangTeam/PrintLab/issues/7)) for the pull requests and issue reports.

PrintLab is the 3D-printing workbench and collaboration workflow AFang (Eric) uses in his E41 video. It is designed for **Mac / Windows + Codex + Bambu Lab printers**. Describe what you want to make, then work with Codex on the design, CAD, slicing comparisons, materials, print records, and physical feedback in one workspace.

## Watch PrintLab in use

[![PrintLab demonstration by AFang EricFang: ChatGPT meets a 3D printer (Chinese audio)](https://i.ytimg.com/vi/q7G8J5Tz0aQ/hqdefault.jpg)](https://www.youtube.com/watch?v=q7G8J5Tz0aQ)

[Watch on YouTube](https://www.youtube.com/watch?v=q7G8J5Tz0aQ) · [Watch on Bilibili · 阿方EricFang](https://www.bilibili.com/video/BV1r1W26hEHg/)

[1:43 AI design workflow](https://www.youtube.com/watch?v=q7G8J5Tz0aQ&t=103s) · [3:11 iPhone cage](https://www.youtube.com/watch?v=q7G8J5Tz0aQ&t=191s) · [4:07 HomePod mini stand](https://www.youtube.com/watch?v=q7G8J5Tz0aQ&t=247s) · [Related video · 3D modeling at 5:50](https://www.youtube.com/watch?v=lAsBtmaoCvA&t=350s)

By AFang EricFang. Video language: Chinese. For current dispatch capabilities, use this README and the printing guide.

> **Acknowledgments and project roles:** Thank you to [Text-to-CAD](https://github.com/earthtojake/text-to-cad) for CAD modeling and viewing tools, [Bambuddy](https://github.com/maziggy/bambuddy) for printer status, filament and print-record management, and [Bambu Studio](https://github.com/bambulab/BambuStudio) for slicing and official print submission. PrintLab contributes the workbench, collaboration workflow and adapters. These third-party tools are maintained by their respective authors, installed independently from their original projects, and governed by their own licenses. See [third-party sources and licenses](docs/DEPENDENCIES.md).

## Get started

Start in **Printer** and open **Projects** from the rail. The gallery is empty and the printer is unconfigured until you add your own.

**Try the workbench first.** You need Python 3.11+, Node.js 22+ with npm, a browser and package downloads. The [release ZIP](https://github.com/AFangTeam/PrintLab/releases/latest) works without Git or Codex. Add [Bambuddy](docs/BAMBUDDY_SETUP.md) for printer status and Bambu Studio for slicing. You can reuse a running Bambuddy service.

For a quick start with an agent, ask it to install and verify only the workbench, leaving team setup and printer credentials for later. For the workbench **and team**, give Codex or another local agent this prompt.

> Install https://github.com/AFangTeam/PrintLab and set up my workbench and team following the repository’s agent guide.

<details>
<summary>Agent setup and verification</summary>

During setup, run `printlab onboarding language en-GB` or `printlab onboarding language zh-CN` to match the owner's language. Use `printlab onboarding language auto` when unsure. An explicit browser choice takes priority.

Read AGENTS.md and [the agent guide](docs/AGENT_START.md). Use one persistent workspace, start and verify the workbench, and set up Sarah and Mike with shared records. Follow [onboarding](docs/ONBOARDING.md) for host limitations, explicit permissions and real role readback. Report the workspace, URL, roles, checks and remaining steps. Setup never authorizes a print.

</details>

The repository includes a [PrintLab skill](.agents/skills/printlab/SKILL.md) and a [first-run checklist](docs/FIRST_RUN.md). The interaction guide explains what happens in chat, what happens in the web workbench, and how roles exchange project context. The agent guide provides executable setup steps and completion checks. [User interaction guide](docs/GETTING_STARTED.md) · [Agent onboarding guide](docs/AGENT_START.md)

Setup includes the independent print-file inspector by default. On versions supporting `--workbench-only`, append it to the setup command to defer that download until print checks. Start the workbench with the same start command either way.

**macOS** with Git (for Windows use the PowerShell commands below)

```bash
git clone https://github.com/AFangTeam/PrintLab.git
cd PrintLab
bash scripts/setup.sh
bash scripts/start.sh
```

Open <http://127.0.0.1:8018>. Setup creates an empty workspace and local configuration. Running it again preserves existing settings. If the system Python is too old, select an interpreter with `PRINTLAB_PYTHON=/path/to/python3 bash scripts/setup.sh`.

You can also download `PrintLab.zip` from a release. Extract it and open the resulting `PrintLab/` folder in Codex, or use these macOS commands. [Latest release](https://github.com/AFangTeam/PrintLab/releases/latest)

```bash
curl -fL -o PrintLab.zip https://github.com/AFangTeam/PrintLab/releases/latest/download/PrintLab.zip
unzip PrintLab.zip
cd PrintLab
bash scripts/setup.sh
bash scripts/start.sh
```

[Installation guide](docs/SETUP.md) · [Language coverage and contribution policy](docs/LANGUAGE.md)

**Windows** — extract the ZIP and open PowerShell in the folder containing `scripts`.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

The Windows guide covers tool paths, verification, and official Studio handoff. [Windows guide](docs/WINDOWS.md)

**Language coverage:** The workbench supports English and Simplified Chinese. The default README, installation and core agent collaboration guides are in English; some detailed references and project templates remain in Chinese. Your agent can explain them in your preferred language. [Language policy](docs/LANGUAGE.md)

## Design colors

Choose **+ → Create project** to create a project in the workbench, or open an existing project. In **Design Colours**, select a part on the 3D model and pick a swatch (or choose directly from **Loaded in AMS**). Compare proposals, save a favorite and confirm your choice. Try the twelve reference colors if you haven't connected an inventory yet.

Your agent can [plan parts and suggest colors over MCP or the CLI](docs/DESIGN_COLORS.md) even before CAD. Later edits leave the confirmed design available. A single mesh can be recolored as a whole. Color decisions do not edit existing 3MF files or authorize printing. [Upgrade an existing workspace](docs/UPGRADING.md#design-colors-in-v070)

## Three collaboration roles

- **Sarah, 3D-printing advisor** helps track equipment, filament, common problems, and parts. Shopping lists span projects. Adding products to a shopping cart uses Codex browser capabilities after the user authorizes it.
- **Mike, workflow designer** maintains tool connections, the workbench, and shared procedures. Mike handles installation, versions, interfaces, and workflow problems.
- **Task group, named after the object** gives each object its own chat and project. Requirements, selected references, source models, slices, and feedback stay together for later sessions.

PrintLab provides context through files and commands. Available models and tools depend on the user's Codex installation. Copy the role prompts to start your own chats. [Role prompts](docs/ROLES.md)

## The workbench

- Project gallery, 3D model previews, and design revisions. Open a project and choose **Delete project** to delete its local folder, prepared entries, and shopping requirements. The workbench shows the project name and ID before asking for permanent deletion.
- Device status, filament inventory, and captured print history from Bambuddy.
- Reference collections, personal preferences, and image-selection records.
- Shared parts lists, stock, and purchasing records.
- Prepared print packages, material mappings, estimates, task-specific confirmations, and execution receipts.

## History and collection coverage

PrintLab shows print history already captured by Bambuddy and locally maintained inspiration collections. Importing older Bambu Cloud history and MakerWorld account collections is outside the current scope. Preserve existing Handy and cloud needs when choosing a connection mode. Missing archive thumbnails can be recovered from Mac Studio caches or explicitly linked local PNG/3MF files using `history-recover`. [Sync limits](docs/SYNC_TROUBLESHOOTING.md) · [Preview recovery](docs/PREVIEW_RECOVERY.md)

## From idea to physical result

Purpose and dimensions → choose a shape → confirm three views → build CAD → compare revisions → choose colors and materials → compare slices → confirm the exact print → record physical feedback.

For a new shape, the default workflow first selects one concept image, then one of four three-view sets derived from that concept. Small revisions are handled according to their impact, using existing decisions. Text-to-CAD provides modeling and viewing capabilities. Dimensions, interfaces, and assembly still require checks. [Full workflow](Context/workflow.md)

## Supported environment

Mac requires macOS 14+, with Apple Silicon recommended. Windows provides native PowerShell setup, command-line tools, and the browser workbench. The general workbench runs independently. Device status and print history use a separately installed Bambuddy service.

The Mac automated sending helper targets **X2D, Chinese Bambu Studio 02.08.02.61, 0.4 mm, one main AMS filament, the left main nozzle, and one Textured PEI plate**. Other printers, software versions, and multi-material routes need verification in the user's environment. [Printing and compatibility](docs/PRINTING.md)

v0.4.3 adds the offline `dispatch-plan` command to assess the model and feeding route before recommending permissions. Supported A1, A1 mini, P1S, P2S and X1 Carbon AMS combinations prefer the Bambuddy queue on Mac or Windows; actual device acceptance still requires on-site validation. Declined permissions, cloud-preserving choices or unsupported combinations use official Studio with manual handoff if automation is unavailable. **PrintLab A1 external-spool automatic dispatch is not yet adapted.** Unknown send outcomes require reconciliation before any route change.

The dedicated Studio GUI helper is macOS-only. Windows users can use an eligible Bambuddy queue route or hand prepared files to official Studio. Setup independently downloads the pinned public file inspector on both systems, and `doctor` exercises it with a disposable file. Complete the printer and material questionnaire before creating a design. [First-run questionnaire](docs/FIRST_RUN.md) · [Connections](docs/CONNECTIONS.md)

The repository includes a PrintLab Agent Skill at `.agents/skills/printlab/SKILL.md`. Open this workspace in a compatible agent and verify that it discovers the skill. Text-to-CAD is installed separately, with pinned-version commands and a modeling smoke test in the CAD guide. [CAD setup](docs/CAD_SETUP.md)

This repository contains the workbench source, original workflow documents, role prompts, and empty project templates. Obtain third-party projects, model weights, Bambu applications, and plugins independently from their original authors. Your own objects live in the local `Project/` directory. [Third-party dependencies](docs/DEPENDENCIES.md)

## Development and verification

```bash
Runtime/venv/bin/python scripts/verify_onboarding.py
Runtime/venv/bin/python -m pytest Harness/tests -q
node --test Harness/tests/native-inspection.test.mjs
cd Harness/studio && npm run build
```

Tests use temporary workspaces and synthetic devices. Read-only integration tests for installed equipment require an explicit `PRINTLAB_LIVE_TEST=1` opt-in. The release verification record documents completed checks, skipped tests, and remaining physical validation. [Verification record](docs/VERIFICATION.md)

## License and attribution

PrintLab-authored source and documentation use **PolyForm Noncommercial 1.0.0**. Use, modification, and redistribution are permitted for the noncommercial purposes defined by that license. Redistribution must include the license terms and required attribution from `NOTICE.txt`. Commercial use requires separate authorization from AFangTeam.

Original author is **AFangTeam / 阿方 (Eric)**. Independently installed third-party software retains its own license. [License](LICENSE.md) · [Required notices](NOTICE.txt) · [Project](https://github.com/AFangTeam/PrintLab)

## v0.6.1 · Studio window recovery

If Computer Use cannot reach Bambu Studio on macOS, use the [window diagnostic and recovery guide](docs/STUDIO_COMPUTER_USE.md). The helper now reports hidden windows and accessibility errors and waits for the preview to finish loading. Preview access does not extend automatic sending to A1 external spools or unverified Studio versions.

## Workflow updates in v0.6.0

Choose a dimension-driven CAD track, an appearance-led design track, or an existing-model import track. Preserve original downloads with `archive-models`, import geometry with `ingest-model`, and keep actual model previews with the controlled revision. An optional function-first workflow validates shared interfaces before styling. Printer-independent lessons are included; personal preferences, inventory, print records and credentials stay local.

Studio diagnosis and approved sending now share the workbench adapter. Existing independently installed X2D native adapters can also be used from the workbench; this does not install an adapter, change printer modes, or extend supported hardware. See [workflow and migration details](docs/WORKFLOW_SYNC.md).
