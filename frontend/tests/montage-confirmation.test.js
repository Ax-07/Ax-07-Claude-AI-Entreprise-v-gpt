import test from 'node:test';
import assert from 'node:assert/strict';
import {editConfirmation} from '../src/features/studio/montage-confirmation.ts';
test('gestes de montage ordinaires enregistrés directement',()=>{
 for(const kind of ['track','toggle','insert','caption','update','split','move-group','paste'])assert.equal(editConfirmation({kind}),'direct');
});
test('retrait de clip et opération inconnue protégés par confirmation',()=>{
 for(const kind of ['delete','delete-group','future-operation'])assert.equal(editConfirmation({kind}),'confirm');
});
