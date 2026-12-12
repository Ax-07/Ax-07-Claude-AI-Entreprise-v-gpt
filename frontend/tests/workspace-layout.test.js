import test from 'node:test';
import assert from 'node:assert/strict';
import {defaultLayout,resizeLayout,resizeDelta,closestSize} from '../src/features/studio/workspace-layout.ts';
test('largeurs et hauteur discrètes, bornées, sans mutation',()=>{
 assert.deepEqual(defaultLayout,{left:22,right:22,height:400});
 assert.deepEqual(resizeLayout(defaultLayout,'left',99),{...defaultLayout,left:30});
 assert.deepEqual(resizeLayout(defaultLayout,'right',-50),{...defaultLayout,right:18});
 assert.deepEqual(resizeLayout(defaultLayout,'height',445),{...defaultLayout,height:440});
 assert.equal(resizeLayout(defaultLayout,'left',NaN),defaultLayout);
 assert.equal(closestSize('height',10000),640);
});
test('delta de séparation : droite inversée, hauteur en pixels',()=>{
 assert.equal(resizeDelta(defaultLayout,'left',40,1000).left,26);
 assert.equal(resizeDelta(defaultLayout,'right',40,1000).right,18);
 assert.equal(resizeDelta(defaultLayout,'right',-40,1000).right,26);
 assert.equal(resizeDelta(defaultLayout,'height',80,0).height,480);
 assert.equal(resizeDelta(defaultLayout,'left',40,0),defaultLayout);
});
