const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm');
const html=fs.readFileSync('app/experimental_biomechanics/viewer.html','utf8');
const script=html.match(/<script type="module">([\s\S]*?)<\/script>/)[1];
new vm.Script('(async()=>{'+script+'})');
const ids=[...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);
assert.equal(new Set(ids).size,ids.length);
for(const id of ['view','handedness','display','bodyplanes','spineplane','shaftplane','angles','clubtrace','handtrace','tracephase','traceelapsed','play','speed','seek','phase','camera','phasebuttons','measurements','status'])assert.ok(ids.includes(id),id);
for(const m of script.matchAll(/(?:getElementById\('|querySelector\('#)([\w-]+)'\)/g))assert.ok(ids.includes(m[1]),m[1]);
console.log('experimental viewer syntax and control wiring passed');
