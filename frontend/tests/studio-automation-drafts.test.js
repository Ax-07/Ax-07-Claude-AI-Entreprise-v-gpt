import test from 'node:test';
import assert from 'node:assert/strict';
import {updateDraft,resolveDraft,hasDrafts} from '../src/features/studio/automation-drafts.ts';
const d={schema_version:3,tracks:[]};
test('retain and return to same clip and revision',()=>{
 const a=updateDraft({},'p:1:a',d),b=resolveDraft(a,'p:1:a',true);
 assert.equal(a['p:1:a'].dirty,true);assert.equal(b['p:1:a'].dirty,false);
 assert.equal(b['p:1:a'].doc,d);assert.equal(b['p:2:a'],undefined);
 assert.equal(updateDraft(b,'p:1:a',d)['p:1:a'].dirty,true);
});
test('discard only selected draft; cancel leaves map untouched',()=>{
 const a=updateDraft(updateDraft({},'p:1:a',d),'p:1:b',d);
 const b=resolveDraft(a,'p:1:a',false);
 assert.equal(b['p:1:a'],undefined);assert.equal(b['p:1:b'].doc,d);
 assert.equal(hasDrafts(a),true);assert.equal(hasDrafts(resolveDraft(b,'p:1:b',false)),false);
});
