import assert from 'node:assert/strict';
import {test} from 'node:test';
import {materialDisplayColor} from '../studio/src/presentation.js';

test('a known product name with no recorded color stays unknown', () => {
  const spool = {brand:'Bambu Lab', material:'PETG', subtype:'Basic', color_name:'Purple'};
  assert.deepEqual(materialDisplayColor(spool), {name:'Purple', hex:null});
  assert.equal(materialDisplayColor({...spool, color_hex:'#1289d1'}).hex, '#1289d1');
  assert.equal(materialDisplayColor(null).hex, null);
});

test('invalid color is never rendered as a material swatch', () => {
  assert.equal(materialDisplayColor({color_hex:'url(example)'}).hex, null);
  assert.equal(materialDisplayColor({rgba:'bad',color:'013A42FF'}).hex, '#013A42');
});
