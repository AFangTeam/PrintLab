import assert from 'node:assert/strict';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { inspectPrintFile } from '../../Runtime/third-party/bambu-inspector/node_modules/bambu-printer-mcp/dist/safety/print-file.js';

// Public installs use the unmodified upstream inspector. Check valid and
// excessive targets independently of the unsupported bare flags.
const cases = [
  ['x2d', 'M104 S250', 250],
  ['x2d', 'M104 S400', /nozzle temperature 400 C exceeds/],
  ['x2d', 'M104 M S250', /missing numeric M/],
  ['x2d', 'M104 M5 S250', /multiple commands/],
  ['x2d', 'M104 M-5 S250', /unsupported M104 temperature parameter M/],
  ['x2d', 'M109 M S250', /missing numeric M/],
  ['x2d', 'M140 M S60', /missing numeric M/],
  ['p1s', 'M104 M S250', /missing numeric M/],
  ['x2d', 'M104 M S400', /missing numeric M/],
  ['x2d', 'M104 M R400', /missing numeric M/],
  ['x2d', 'M104 M', /missing numeric M/],
  ['x2d', 'M104 M M S250', /missing numeric M/],
  ['x2d', 'M104 M C S250', /missing numeric M/],
  ['x2d', 'M104 M W S250', /missing numeric M/],
];

for (const [model, command, expected] of cases) {
  test(`${model}: ${command}`, async t => {
    const dir = await mkdtemp(path.join(os.tmpdir(), 'printlab-cw-'));
    t.after(() => rm(dir, { recursive: true, force: true }));
    const file = path.join(dir, 'fixture.gcode');
    const diameters = model === 'p1s' ? '0.4' : '0.4;0.4';
    await writeFile(file, `; printer_model = Bambu Lab ${model.toUpperCase()}\n; nozzle_diameter = ${diameters}\n; filament_type = PLA\n${command}\n`);
    const inspection = inspectPrintFile(file, { model });
    if (expected instanceof RegExp) await assert.rejects(inspection, expected);
    else assert.equal((await inspection).maxNozzleTemperature, expected);
  });
}
