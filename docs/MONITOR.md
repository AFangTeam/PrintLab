# Printer and live monitoring

Printer opens at `#/printer`. Select Print History to review captured jobs. A fresh workspace can show an unconfigured printer until you complete [setup](SETUP.md).

## Reading the chamber

The visible page polls local status every five seconds. Polling pauses in a hidden tab and resumes when you return. “Refresh delayed” means the last report is still within its age limit but the page has received no new reading for at least 14 seconds. Controls stay disabled. Refresh the page and check the local workbench connection if the delay persists. Check freshness before interpreting progress, layer, temperatures and remaining time. A matched job links to its project and revision. The lit ring indicates the current height. Tool movement uses a reported position, a replay of available slice segments or a labelled simulated sweep. Only the camera view shows a device image, when available.

AMS groups and the external feed reflect reported slots. Missing data does not establish filament identity or quantity. Stale readings do not confirm completion. Inspect the actual plate before authorizing the next job.

## Understanding status freshness

Settings checks whether the Bambuddy service responds. The monitor also needs permission to read the selected printer. Repeated HTTP responses can contain the same old data.

PrintLab uses `last_ams_update`, the time the Bambuddy host processed an AMS list. A partial report can leave it unchanged. If the time is missing or zero, freshness is unknown. This can happen without an AMS. If the reported time is ahead by more than five seconds or consistently too old, compare both host clocks and check AMS updates in Bambuddy.

The monitor accepts reports up to 60 seconds old. The dispatch check requires an AMS report within 30 seconds, so a 45-second reading can appear live while dispatch remains blocked. A compatible provider's `last_status_update` can support monitoring when the AMS timestamp is absent or null. It cannot replace a zero or stale AMS timestamp or satisfy dispatch. Approval and clear-plate checks still apply.

## Connection recovery

Check Settings for Bambuddy status. On loopback only, the diagnostic can check the other common port (8017 or 8000) without credentials. Verify the instance before changing the saved address. Keep existing cloud and network settings unless the owner chooses otherwise.

For a prepared plate, open its project, check the revision and materials, and confirm clearance in the verification drawer. A submitted job still needs device confirmation. Reconcile uncertain results before sending again. See [printing](PRINTING.md).
