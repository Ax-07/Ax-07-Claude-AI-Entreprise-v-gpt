import test from 'node:test';
import assert from 'node:assert/strict';
import {NativeClock,framePosition,elapsedPosition} from '../src/features/studio/native-clock.ts';

test('horloge rationnelle, grille et bornes',()=>{
 assert.equal(framePosition(240000,8000,180),30);
 assert.equal(framePosition(-100,8000,180),0);
 assert.equal(framePosition(9999999,8000,180),179);
 assert.equal(elapsedPosition(0,1001,30000,1001,180),30);
 assert.equal(elapsedPosition(10,-1,30,1,180),10);
 assert.equal(elapsedPosition(0,10000,30,1,180),179);
});
test('lecture monotone saute les demandes intermédiaires, arrêt fin',()=>{
 const c=new NativeClock(180,30,1);
 c.update(0,false,0);assert.ok(c.accept(c.next(0)));assert.equal(c.next(10),null);
 c.update(0,true,100);
 let r=c.next(200);assert.equal(r.position,3);assert.ok(c.accept(r));
 c.update(3,true,200); // la mise à jour de la tête par le lecteur ne réinitialise pas l'horloge
 r=c.next(600);assert.equal(r.position,15);assert.ok(c.accept(r));
 assert.equal(c.count,2);assert.equal(c.skipped,14);
 r=c.next(9000);assert.equal(r.position,179);assert.ok(c.accept(r));assert.equal(c.ended,true);
 c.update(179,false,9001);assert.equal(c.next(9001),null);
});
test('seek et pause invalident une réponse ancienne, pas de régression',()=>{
 const c=new NativeClock(180,30,1);
 c.update(0,true,0);const first=c.next(100);
 c.update(90,false,101);assert.equal(c.accept(first),false);
 const middle=c.next(101);assert.equal(middle.position,90);assert.equal(c.accept(middle),true);
 c.update(90,true,200);const late=c.next(400);
 c.update(90,false,401);assert.equal(c.accept(late),false);assert.equal(c.next(401),null);
 c.invalidate();assert.equal(c.next(402).position,90);
});
