import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import test from 'node:test';
const sandbox={module:{exports:{}},URL};vm.runInNewContext(readFileSync('src/assets/related.js','utf8'),sandbox);
const {rank}=sandbox.module.exports;
const page=(id,tags,created='2026-12-01T00:00:00Z')=>({id,tags,created,kind:'summary',url:`https://share.david.app/p/${id}`});
test('related deduplicates, counts distinct exact tags, excludes self, sorts and caps',()=>{
 const current={id:'self',tags:['AI','writing']};
 const both=page('both',['AI','writing','AI'],'2020-01-01T00:00:00Z');
 const newer=page('newer',['AI'],'2026-12-02T00:00:00Z');
 const indexes=[{pages:[both,newer,page('self',['AI']),page('not-exact',['AI engineering']),{...page('not-summary',['AI']),kind:'non-summary'}]}, {pages:[both,...'abcdef'.split('').map(id=>page(id,['writing']))]}];
 assert.equal(rank(indexes,current).map(p=>p.id).join(','),'both,newer,a,b,c');
 assert.equal(rank(indexes,current)[0].shared,2);
 assert.equal(rank([{pages:[page('different',['AI engineering'])]}],current).length,0);
});
