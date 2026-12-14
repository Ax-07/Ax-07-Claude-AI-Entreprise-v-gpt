import test from 'node:test';
import assert from 'node:assert/strict';
import {thumbnailTiles,MAX_TILES} from '../src/features/studio/timeline-thumbnails.ts';
test('timeline thumbnails respect source trim, zoom and exclusive end',()=>{
 const asset={kind:'video',duration_ticks:1000},clip={source_in:200,duration:600};
 const tiles=thumbnailTiles(asset,clip,240,30);
 assert.equal(tiles.length,4);
 assert.deepEqual(tiles.map(t=>t.tick),[275,425,575,725]);
 assert.equal(thumbnailTiles(asset,clip,100000,30).length,MAX_TILES);
 assert.deepEqual(thumbnailTiles(asset,{source_in:999,duration:1},240,30).map(t=>t.tick),[999]);
 assert.deepEqual(thumbnailTiles(asset,{source_in:999,duration:2},240,30),[]);
 assert.deepEqual(thumbnailTiles(asset,clip,20,30),[]);
 assert.equal(thumbnailTiles({...asset,kind:'image'},clip,240,30).length,1);
 assert.deepEqual(thumbnailTiles({...asset,kind:'audio'},clip,240,30),[]);
});
