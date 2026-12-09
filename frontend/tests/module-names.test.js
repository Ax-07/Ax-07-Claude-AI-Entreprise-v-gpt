import test from 'node:test';
import assert from 'node:assert/strict';
import {readdirSync} from 'node:fs';
import {join,relative} from 'node:path';
import {fileURLToPath} from 'node:url';

const root=fileURLToPath(new URL('../src/',import.meta.url));
function* sources(dir){
 for(const e of readdirSync(dir,{withFileTypes:true})){
  const path=join(dir,e.name);
  if(e.isDirectory())yield* sources(path);
  else if(e.isFile()&&/\.[cm]?[jt]sx?$/i.test(e.name))yield path;
 }
}
test('aucune collision de résolution de modules sur Windows (casse et extension)',()=>{
 const names=new Map();
 for(const path of sources(root)){
  const label=relative(root,path).split('\\').join('/');
  const key=label.replace(/\.[cm]?[jt]sx?$/i,'').toLowerCase();
  assert.ok(!names.has(key),`Modules ambigus : ${names.get(key)} et ${label}`);
  names.set(key,label);
 }
 assert.ok(names.size>0);
});
