import test from 'node:test';
import assert from 'node:assert/strict';
import {needsStudioSenderSetup} from '../studio/src/preparedRouting.js';
test('native and queue shelves do not initialize desktop permissions',()=>{
 for(const items of [null,[],[{transport:'bambu_native'}],[{transport:'bambu_native'},{transport:'bambuddy_queue'}],[{transport:'unknown'}]])assert.equal(needsStudioSenderSetup(items),false);
});
test('mixed shelf keeps Studio setup only for explicit Studio jobs',()=>{
 assert.equal(needsStudioSenderSetup([{transport:'bambu_native'},{transport:'bambu_studio'}]),true);
});

import {isExternalSupport} from '../studio/src/preparedRouting.js';
test('only identified right-hand support hides the external quantity prompt',()=>{
 const right={slot:255,extruder:0,quantity_basis:'external_support_not_checked'};
 assert.equal(isExternalSupport(right),true);
 assert.equal(isExternalSupport({...right,quantity_basis:'external_support_spool_no_rfid_visual_confirm_required'}),true);
 for (const change of [{slot:5},{slot:254},{extruder:1},{quantity_basis:'unknown'}]){
  assert.equal(isExternalSupport({...right,...change}),false);
 }
});
