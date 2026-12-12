import test from 'node:test';
import assert from 'node:assert/strict';
import {historyShortcut,montageShortcut,transportShortcut} from '../src/features/studio/montage-shortcuts.ts';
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

test('édition et navigation : raccourcis standard, sans détourner les contrôles',()=>{
 for(const [k,action] of [['a','select-all'],['c','copy'],['x','cut'],['v','paste'],['b','split']])assert.equal(montageShortcut(key({key:k}),false),action);
 for(const [k,action] of [['Delete','delete'],['ArrowLeft','previous'],['ArrowRight','next'],['Home','first'],['End','last'],['+','zoom-in'],['-','zoom-out'],['Escape','deselect']])assert.equal(montageShortcut(key({key:k,ctrlKey:false}),false),action);
 assert.equal(montageShortcut(key({key:'c'}),true),null);
 assert.equal(montageShortcut(key({key:'Delete',ctrlKey:false}),false,true),null);
 assert.equal(montageShortcut(key({key:'a',shiftKey:true}),false),null);
 assert.equal(montageShortcut(key({key:'ArrowRight'}),false),null);
});
test('transport : Espace, K et L seulement, J non implémenté',()=>{
 for(const [k,action] of [[' ','toggle'],['K','pause'],['l','play']])assert.equal(transportShortcut(key({key:k,ctrlKey:false}),false),action);
 assert.equal(transportShortcut(key({key:'j',ctrlKey:false}),false),null);
 assert.equal(transportShortcut(key({key:'l'}),false),null);
 assert.equal(transportShortcut(key({key:'l',ctrlKey:false}),true),null);
});
