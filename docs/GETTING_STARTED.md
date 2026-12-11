# Using PrintLab

## Start in the standalone macOS app

Drag PrintLab from the disk image to Applications and launch it there. Pick English or Simplified Chinese in the toolbar. **Studio → Open Workspace Folder** reveals the files used by this app.

Select **New Idea**, enter a project name and any measurements you have, then choose **Create project**. The new project opens with its ID and brief. You can work without a printer or a Codex login.

Choose **Continue in Codex** in the project. **Sign in with ChatGPT** opens your browser for authorization. If you are already signed in, choose **Open Codex terminal**. Review the proposed text and choose **Insert prompt** once Codex is ready for input. Edit it as needed and press Return to send. Switching sections keeps the terminal open. **End session** closes it, and **Resume a session** opens the Codex session picker.

## Install from the repository with an agent

Use Codex or another agent on this computer with terminal and local file access, then send:

> Install https://github.com/AFangTeam/PrintLab on this computer. Read README.md, AGENTS.md and docs/AGENT_START.md. Create a persistent workspace, install and start the workbench, and run onboarding verification. Create Sarah, the 3D-printing advisor, and Mike, the workflow designer, as two chats sharing that workspace, and record their actual setup status. Create a task-group chat when I choose my first object. Install missing third-party tools independently from their original authors. Tell me the exact actions required for device information, login or system permissions. Report the workspace path, workbench URL, role entry points, verified results and next steps. Communicate in my preferred language.

The agent downloads the repository, installs workbench dependencies, initializes local configuration and opens the page. A fresh installation normally has no projects and no connected device. The agent can then collect preferences/device facts and connect modeling, image and printing tools individually.

Reading the repository in a browser does not give an agent local installation capability. Chat creation is also a host capability. If available, the agent can create and verify chats under the explicit request above. Otherwise, it supplies titles, prompts and the workspace path so the user can create chats in the same workspace.

## Where to interact

The language selector changes the controls and menus. Saved project text, files and terminal output keep their original language.

| Goal | Entry point | Result |
| --- | --- | --- |
| Discuss requirements, share references, revise dimensions/appearance | Task-group chat in Codex | Agent updates project files and design versions |
| Ask about machines, filament, faults and accessories | Sarah chat | Updates device knowledge, material evidence and shopping list |
| Install tools, diagnose connections, repair the workbench | Mike chat | Updates local configuration and verification records |
| View projects, models, materials, history and handoffs | PrintLab web workbench | Displays data from the current workspace |
| Save a brief | **New Idea → Create project** | Saves a local project with an ID |
| Discuss an idea before saving | **New Idea → Copy project brief** | Copies instructions to paste into your chat |
| Start a specific prepared print | Task checks and start control under **Prepared Prints** | Uses current device state, clear-plate confirmation and task-specific authorization |

The standalone app has an embedded terminal. In a browser, use your own agent in the same workspace. An embedded Bambuddy panel offers the copy action. Open PrintLab directly to create or delete a project.

## Create your first object

If you prefer starting in chat, create a chat in the same workspace, for example “Task group · Desk headphone hook”, and send:

> I want a desk headphone hook. Create a PrintLab project and record its purpose plus the desk thickness, available space and headphone weight that I need to measure. Establish requirements first; wait for my measurements before shape concepts. Record Sarah's material/accessory checks and Mike's tool checks in the project assignments. Give me the project ID and gallery entry point.

The agent uses `printlab new` to create a folder and an ID such as `P001`, then records requirements and assignments. If you already saved the project in the UI, give the agent that ID and continue it. Open **Projects** to see requirements, files and handoffs. A model preview becomes available when real geometry is exported.

One task-group chat can cover every stage of one object. When collaboration is needed, give Sarah or Mike the same project ID and a specific question. Save actual chat entry points in `Context/team.md` and project tasks in `Review/team.md`.

## Assignments and handoffs

For Sarah:

> Take over P001. Run printlab context P001 first. Check suitable materials I already own, accessories to obtain and unresolved facts. Save results in the corresponding records and Review/team.md, then write a handoff.

For Mike:

> Take over P001 and read the latest handoff. Check local modeling/export tools, repair the current blocker, record actual versions and verification, then save a handoff.

Back in the task group:

> Continue P001. Read the current context, assignments and handoff. Retain confirmed dimensions and appearance, and continue from the next step.

Every chat must point to the same absolute workspace. At session end, use `printlab handoff`; the next session follows `project.json.latest_session`. The current task group coordinates the official version, while collaborators use separate candidate directories.

## Move from design to printing

After requirements are complete, proceed through concepts, three-view selection, actual CAD, comparisons/revisions, colors, final engineering and slicing comparisons. The agent shows results when aesthetic choices or physical measurements are needed. After device connections and material mappings are checked, confirm the exact job and that the plate is clear. Once printing finishes, provide physical photos, measurements and usage feedback for the task group to record.

This repository can establish the workbench, roles, shared records and project continuation. Image generation, CAD, slicing and physical dispatch depend on independently installed tools, account permissions, model and materials. Record each capability's real verification status. See [dependencies](DEPENDENCIES.md), [printing](PRINTING.md) and [language coverage](LANGUAGE.md).
