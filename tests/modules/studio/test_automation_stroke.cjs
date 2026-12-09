const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const ctx = vm.createContext({});
vm.runInContext(fs.readFileSync(path.resolve(__dirname,'../../../outils/parcours/AutomationStroke.js'),'utf8'),ctx);
const plain = v => JSON.parse(JSON.stringify(v));
test('grille bornée, extrémités incluses',()=>{
    for (const n of [1,2,31,32,33,60,180,360]) {
        const slots=ctx.grid(n*8000,8000);
        assert.equal(slots[0],0); assert.equal(slots.at(-1),n*8000);
        assert.ok(slots.length<=33); assert.ok(slots.every(v=>v%8000===0));
    }
});
test('remplissage des intervalles et retour en arrière',()=>{
    const slots=[0,10,20,30,40];
    let s=ctx.extendStroke([],null,{offset:0,value:0},slots);
    s=ctx.extendStroke(s.points,s.last,{offset:40,value:100},slots);
    assert.deepEqual(plain(s.points.map(p=>p.value)),[0,25,50,75,100]);
    s=ctx.extendStroke(s.points,s.last,{offset:20,value:0},slots);
    assert.deepEqual(plain(s.points.map(p=>p.value)),[0,25,0,50,100]);
    s=ctx.extendStroke(s.points,s.last,{offset:20,value:15},slots);
    assert.equal(s.points[2].value,15);
});
test('dessin partiel conserve les points et valeurs extérieures',()=>{
    const old=[{offset:0,value:0},{offset:100,value:100}];
    const stroke=[{offset:40,value:90},{offset:60,value:20}];
    const merged=ctx.mergeStroke(old,stroke,'linear',0,100,10);
    assert.deepEqual(plain(merged),[{offset:0,value:0},{offset:30,value:30},
        ...stroke,{offset:70,value:70},{offset:100,value:100}]);
    for (let t of [0,10,20,30,70,80,90,100])
        assert.equal(ctx.valueAt(merged,'linear',t,0),t);
    assert.deepEqual(old,[{offset:0,value:0},{offset:100,value:100}]);
});
test('crayon sur valeur statique et interpolation par paliers',()=>{
    const merged=ctx.mergeStroke([],[{offset:20,value:500}], 'hold',1000,40,10);
    assert.deepEqual(plain(merged),[{offset:10,value:1000},{offset:20,value:500},{offset:30,value:1000}]);
    assert.equal(ctx.valueAt(merged,'hold',29,0),500);
    assert.equal(ctx.valueAt(merged,'hold',30,0),1000);
});


test('conversion et poignées Bézier bornées',()=>{
    const source=[{offset:0,value:0},{offset:30,value:1000}];
    const b=ctx.convertPoints(source,'bezier','linear');
    assert.deepEqual(plain(ctx.controlHandles(b)),[
        {index:0,key:'out_value',offset:10,value:0},
        {index:1,key:'in_value',offset:20,value:1000}]);
    b[0].out_value=900;
    const moved=ctx.movePoint(b[0],{offset:0,value:500},'bezier',0,1000);
    assert.deepEqual(plain(moved),{offset:0,value:500,in_value:500,out_value:1000});
    assert.deepEqual(plain(ctx.convertPoints(b,'hold','bezier')),source);
    assert.equal(b[0].out_value,900);
});


test('conversion locale sans changement des autres segments',()=>{
    const source=[{offset:0,value:0},{offset:30,value:500},{offset:60,value:1000},{offset:90,value:0}];
    const mixed=ctx.changeSegment(source,'linear',1,'hold');
    assert.deepEqual(plain(mixed.map(p=>p.segment)),['linear','hold','linear','linear']);
    const curved=ctx.changeSegment(mixed,'mixed',2,'bezier');
    assert.deepEqual(plain(curved.map(p=>p.segment)),['linear','hold','bezier','linear']);
    assert.equal(ctx.controlHandles(curved,'mixed').length,2);
    assert.equal(ctx.controlHandles(curved,'mixed')[0].index,2);
    assert.equal(ctx.segmentAt(curved,30),1);
    assert.equal(ctx.segmentAt(curved,90),-1);
    assert.equal(ctx.changeSegment(curved,'mixed',1,'hold'),null);
    assert.deepEqual(plain(ctx.convertPoints(curved,'linear','mixed')),source);
    assert.equal(ctx.newPoint(curved,'mixed',{offset:45,value:400}).segment,'hold');
    assert.equal(ctx.movePoint(curved[1],{offset:31,value:600},'mixed',0,1000).segment,'hold');
    assert.equal(mixed[2].segment,'linear');
});


test('poignées libres, limite du voisin et conservation des temps',()=>{
    const b=ctx.convertPoints([{offset:0,value:0},{offset:30,value:1000}],'bezier','linear');
    ctx.moveControl(b,0,'out_value',15,250,false);
    assert.equal(b[0].out_time,1500000000);
    assert.equal(ctx.controlHandles(b)[0].offset,15);
    ctx.moveControl(b,1,'in_value',2,800,false);
    assert.equal(b[1].in_time,1500000000);
    ctx.moveControl(b,0,'out_value',0,400,true);
    assert.equal(b[0].out_time,1500000000);
    assert.equal(b[0].out_value,400);
    assert.equal(ctx.movePoint(b[0],{offset:1,value:20},'bezier',0,1000).out_time,1500000000);
    assert.equal(ctx.convertPoints(b,'mixed','bezier')[0].out_time,1500000000);
    const rejoined=[{...b[0],out_time:2500000000},b[1]];
    ctx.constrainHandles(rejoined,'bezier');
    assert.equal(rejoined[1].in_time,500000000);
});
