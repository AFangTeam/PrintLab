import assert from 'node:assert/strict';
import {test} from 'node:test';
import {drawing, pose, track, atTime, motionSource} from '../studio/src/printerMotion.js';

const bed={width:360,depth:180,origin:[-180,-90]};
const tools=[{offset_mm:[-10,4]},{offset_mm:[8,-2]}];
test('plate origin, non-square dimensions and active nozzle offsets align',()=>{
  const scene=drawing({bed,height_mm:405,tools});
  assert.deepEqual(scene.local(-180,-90,7),[-180,7,90]);
  for(const active of [0,1]){
    const p=pose(scene,[50,27,12],active);
    assert.equal(p.blockX+tools[active].offset_mm[0],50);
    assert.equal(p.beamZ-tools[active].offset_mm[1]-p.bedZ,-27);
    assert.equal(p.beamY,12);
    assert.equal(p.bedZ,0);
  }
});
test('bed motion moves the plate and the complete model opposite the path',()=>{
  const scene=drawing({bed,tools,kinematics:'bed_y'});
  for(const active of [0,1]){
    const p=pose(scene,[125,45,82],active);
    assert.equal(p.beamZ,0);
    assert.equal(p.beamZ-tools[active].offset_mm[1]-p.bedZ,-45);
  }
});
test('a disconnected path never draws an invented extrusion',()=>{
  const t=track([[0,0,0,10,0,0,1,2],[100,0,0,120,0,0,0,4]]);
  assert.equal(t.period,10);
  assert.deepEqual(atTime(t,2.5).position,[5,0,0]);
  assert.deepEqual(atTime(t,5).position,[100,0,0]);
  assert.equal(atTime(t,5.5).kind,0);
  assert.deepEqual(atTime(t,10).position,[0,0,0]);
  assert.equal(atTime(track([[NaN],[]]),1),null);
});
test('use measured position first, never animate an inactive or unbound slice',()=>{
  const machine={position_mm:[4,5,6]},job={segments:[[1,2,3,4,5,6]],height_mm:2};
  assert.equal(motionSource(machine,job,'RUNNING',true),'position');
  assert.equal(motionSource({},job,'RUNNING',true),'replay');
  for(const state of ['PAUSE','OFFLINE','FINISH','PREPARE','ERROR']){
    assert.equal(motionSource(machine,job,state,true),'idle');
  }
  assert.equal(motionSource({},null,'RUNNING',true),'idle');
  assert.equal(motionSource({},job,'RUNNING',false),'idle');
});
test('single and multiple tools have distinct centres when offsets are unknown',()=>{
  for(const count of [1,2,4,8,16]){
    const layout=drawing({bed,tools:Array.from({length:count},()=>({}))});
    assert.equal(new Set(layout.tools.map(x=>x.offset[0])).size,count);
    assert.equal(layout.tools.reduce((a,n)=>a+n.offset[0],0),0);
  }
});
