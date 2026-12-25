import assert from 'node:assert/strict';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { inspectPrintFile } from '../../Runtime/third-party/bambu-inspector/node_modules/bambu-printer-mcp/dist/safety/print-file.js';

async function inspect(t, model, command) {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'printlab-precool-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const file = path.join(dir, 'fixture.gcode');
  const diameters = model === 'x2d' ? '0.4;0.4' : '0.4';
  await writeFile(file, `; printer_model = Bambu Lab ${model.toUpperCase()}\n; nozzle_diameter = ${diameters}\n; filament_type = PLA\n${command}\n`);
  return inspectPrintFile(file, { model });
}

test('Upstream 1.1.33 rejects bare C even with a valid S target', async t => {
  await assert.rejects(inspect(t, 'x2d', 'M104 T0 S25 N0 C'), /missing numeric C/);
});

for (const [model, command, reason] of [
  ['x2d', 'M109 S220 C', /missing numeric C/],
  ['x2d', 'M104 S220 C5', /unsupported M104 temperature parameter C/],
  ['p1s', 'M104 S25 C', /missing numeric C/],
  ['x2d', 'M104 T0 S400 N0 C', /missing numeric C/],
]) {
  test(`${model} rejects ${command} for the expected reason`, async t => {
    await assert.rejects(inspect(t, model, command), reason);
  });
}
