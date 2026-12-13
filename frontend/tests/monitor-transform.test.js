import test from 'node:test';
import assert from 'node:assert/strict';
import {geometry,snapAxis,resizeCursor,moveTransform,scaleTransform,rotationTransform,transformedEffects,visuals,visualMediaKey} from '../src/features/studio/monitor-transform.ts';
const t={x:0,y:0,scale:100,rotation:0};
test('déplacement en pourcentage et bornes',()=>{assert.deepEqual(moveTransform(t,160,-90,320,180),{...t,x:50,y:-50});assert.equal(moveTransform(t,999,0,320,180).x,100);});
test('échelle et rotation libre',()=>{assert.equal(scaleTransform(t,0,0,100,0,50,0).scale,50);assert.equal(scaleTransform(t,0,0,100,0,1000,0).scale,200);assert.equal(rotationTransform(t,0,0,0,-100,100,0).rotation,90);assert.equal(rotationTransform(t,0,0,0,-100,-100,0).rotation,270);});
test('ratio et conservation des effets indépendants',()=>{assert.deepEqual(geometry(320,180,{width:90,height:160},t),{cx:160,cy:90,dw:101.25,dh:180,width:101.25,height:180});assert.deepEqual(transformedEffects({effects:{opacity:50,x:10}},t),{opacity:50});});
test('ordre visuel, pistes masquées et bornes de clip',()=>{const clip={id:'c',asset_id:'a',start:5,duration:10};const track={clips:[clip],hidden:false};const assets=new Map([['a',{kind:'image'}]]);assert.equal(visuals({tracks:[track,{...track,hidden:true}]},assets,5).length,1);assert.equal(visuals({tracks:[track]},assets,15).length,0);});

test('accrochage écran aux centres et bords, Maj et seuil',()=>{assert.deepEqual(snapAxis(1,160,320,640),{value:0,guide:1});assert.deepEqual(snapAxis(-24,160,320,640),{value:-25,guide:0});assert.deepEqual(snapAxis(24,160,320,640),{value:25,guide:2});assert.deepEqual(snapAxis(24,160,320,640,true),{value:24,guide:-1});assert.deepEqual(snapAxis(3,160,320,640),{value:3,guide:-1});});

test('source decoder key ignores affine changes but tracks video time and media identity',()=>{
 const clip={id:'c',source_in:10,start:5,effects:{x:0}},asset={id:'a',kind:'video',sha256:'hash'};
 const items=[{clip,asset}];const key=visualMediaKey(items,15);
 assert.equal(key,visualMediaKey([{clip:{...clip,effects:{x:25}},asset}],15));
 assert.notEqual(key,visualMediaKey(items,16));
 assert.notEqual(key,visualMediaKey([{clip,asset:{...asset,sha256:'new'}}],15));
 const still=[{clip,asset:{...asset,kind:'image'}}];assert.equal(visualMediaKey(still,15),visualMediaKey(still,16));
});

test('all eight cursor directions',()=>{
 assert.deepEqual([[-1,-1],[0,-1],[1,-1],[-1,0],[1,0],[-1,1],[0,1],[1,1]].map(([x,y])=>resizeCursor(x,y)),['nwse-resize','ns-resize','nesw-resize','ew-resize','ew-resize','nesw-resize','ns-resize','nwse-resize']);
});
test('center guide wins coincident edges on both axes',()=>{
 assert.deepEqual(snapAxis(0,320,320,640),{value:0,guide:1});
 assert.deepEqual(snapAxis(0,180,180,360),{value:0,guide:1});
 assert.deepEqual(snapAxis(-24,90,180,360),{value:-25,guide:0});
 assert.deepEqual(snapAxis(24,90,180,360),{value:25,guide:2});
});

test('free rotation, shift snap and rotated handles',()=>{
 const a=37*Math.PI/180;
 assert.equal(rotationTransform(t,0,0,100,0,100*Math.cos(a),100*Math.sin(a)).rotation,37);
 assert.equal(rotationTransform(t,0,0,100,0,100*Math.cos(a),100*Math.sin(a),true).rotation,30);
 assert.equal(resizeCursor(1,0,90),'ns-resize');
 const b=geometry(320,180,{width:160,height:90},{...t,rotation:45});
 assert.equal(b.dw,320);assert.equal(b.dh,180);
 assert.ok(Math.abs(b.width-500/Math.sqrt(2))<1e-8&&Math.abs(b.height-500/Math.sqrt(2))<1e-8);
});
