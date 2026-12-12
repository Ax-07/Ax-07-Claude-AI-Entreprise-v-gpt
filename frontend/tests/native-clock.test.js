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
 assert.equal(c.count,2);assert.equal(c.skipped,13);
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

test('scrub continu : accepte une image intermédiaire, puis demande uniquement la dernière cible',()=>{
 const c=new NativeClock(180,30,1);
 c.update(0,false,0);assert.ok(c.accept(c.next(0)));
 c.update(10,false,10,true);const first=c.next(10);
 c.update(20,false,11,true);c.update(30,false,12,true);c.update(40,false,13,true);
 assert.equal(c.accept(first),true);
 assert.equal(c.next(14).position,40);
 assert.equal(c.count,0);
 const intermediate=c.next(14);
 c.update(55,false,15,true);c.update(55,false,16,false);
 assert.equal(c.accept(intermediate),false);
 const final=c.next(16);assert.equal(final.position,55);assert.equal(c.accept(final),true);
 assert.equal(c.next(17),null);
});
test('scrub inversion, relâchement, pause et lecture invalident les réponses précédentes',()=>{
 const c=new NativeClock(180,30,1);
 c.update(20,true,0);const play=c.next(100);
 c.update(60,false,101,true);assert.equal(c.accept(play),false);
 const forward=c.next(101);
 c.update(80,false,102,true);c.update(50,false,103,true);
 assert.equal(c.accept(forward),false);
 const back=c.next(103);
 c.update(25,false,104,true);assert.equal(c.accept(back),true);
 const pending=c.next(104);
 c.update(25,false,105,false);assert.equal(c.accept(pending),false);
 const exact=c.next(105);assert.ok(c.accept(exact));
 c.update(25,true,106);assert.equal(c.accept(exact),false);
 assert.equal(c.next(206,30).position,30);
});
