import test from 'node:test';
import assert from 'node:assert/strict';
import {historyShortcut} from '../src/features/studio/montage-shortcuts.ts';
const key=(patch={})=>({key:'z',ctrlKey:true,metaKey:false,shiftKey:false,altKey:false,isComposing:false,defaultPrevented:false,...patch});
test('historique : Ctrl+Z, Ctrl+Y, Ctrl+Maj+Z et équivalents Mac',()=>{
 assert.equal(historyShortcut(key(),false),'undo');
 assert.equal(historyShortcut(key({key:'y'}),false),'redo');
 assert.equal(historyShortcut(key({key:'Z',shiftKey:true}),false),'redo');
 assert.equal(historyShortcut(key({ctrlKey:false,metaKey:true}),false),'undo');
 assert.equal(historyShortcut(key({ctrlKey:false,metaKey:true,shiftKey:true}),false),'redo');
});
test('aucune interception pendant saisie, composition, dialogue ou combinaison étrangère',()=>{
 assert.equal(historyShortcut(key(),true),null);
 for(const patch of [{ctrlKey:false},{metaKey:true},{altKey:true},{isComposing:true},{defaultPrevented:true},{key:'Escape'},{key:'y',shiftKey:true},{key:'a'}]){
  assert.equal(historyShortcut(key(patch),false),null);
 }
});
