import assert from 'node:assert/strict';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { inspectPrintFile } from '../../Runtime/third-party/bambu-inspector/node_modules/bambu-printer-mcp/dist/safety/print-file.js';

const cases = [
  ['x2d', 'M104 T0 S210 N0 W', /missing numeric W/],
  ['x2d', 'M109 S220 W', /missing numeric W/],
  ['x2d', 'M104 S220 W5', /unsupported M104 temperature parameter W/],
  ['p1s', 'M104 S210 W', /missing numeric W/],
  ['x2d', 'M104 T0 S400 N0 W', /missing numeric W/],
  ['x2d', 'M104 T0 S210 N0 C W', /missing numeric C/],
  ['x2d', 'M140 S25 W', /missing numeric W/],
  ['x2d', 'M140 S25 C', /missing numeric C/],
  ['h2d', 'M104 S25 C', /missing numeric C/],
  ['x2d', 'M104 S25 C123', /parameter C/],
  ['x2d', 'M104 S25 C0', /parameter C/],
  ['x2d', 'M104 S25 C C', /missing numeric C/],
  ['x2d', 'M104 C', /missing numeric C/],
  ['x2d', 'M104 R400 C', /missing numeric C/],
  ['x2d', 'M104 T2 S25 C', /missing numeric C/],
  ['x2d', 'M104 S25 N2 C', /missing numeric C/],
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
