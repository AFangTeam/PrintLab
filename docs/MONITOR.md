# Printer and live monitoring

Printer opens at `#/printer`. Select Print History to review captured jobs. A fresh workspace can show an unconfigured printer until you complete [setup](SETUP.md).

## Reading the chamber

The monitor polls local status every five seconds. Check freshness before interpreting progress, layer, temperatures and remaining time. A matched job links to its project and revision. The lit ring indicates the current height. Tool movement uses a reported position, a replay of available slice segments or a labelled simulated sweep. Only the camera view shows a device image, when available.

AMS groups and the external feed reflect reported slots. Missing data does not establish filament identity or quantity. Stale readings do not confirm completion. Inspect the actual plate before authorizing the next job.

## Connection recovery

Check Settings for Bambuddy status. On loopback only, the diagnostic can check the other common port (8017 or 8000) without credentials. Verify the instance before changing the saved address. Keep existing cloud and network settings unless the owner chooses otherwise.

For a prepared plate, open its project, check the revision and materials, and confirm clearance in the verification drawer. A submitted job still needs device confirmation. Reconcile uncertain results before sending again. See [printing](PRINTING.md).
