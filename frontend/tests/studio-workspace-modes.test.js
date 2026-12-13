import test from 'node:test';
import assert from 'node:assert/strict';
import {modePreset,inspectorMode,studioModes} from '../src/features/studio/workspace-modes.ts';
test('workspace presets use supported track and inspector modes without changing documents',()=>{
 assert.deepEqual(studioModes,['edit','audio','graphics','delivery']);
 assert.equal(modePreset('audio').trackType,'audio');
 assert.equal(modePreset('graphics').trackType,'overlay');
 assert.equal(inspectorMode('audio','video'),'audio');
 assert.equal(inspectorMode('audio','image'),'clip');
 assert.equal(inspectorMode('graphics','image'),'visual');
 assert.equal(inspectorMode('graphics','audio'),'clip');
 assert.equal(inspectorMode('delivery','video'),'clip');
});
