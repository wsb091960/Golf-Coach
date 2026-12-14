const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
test('repeat runs, duplicate times, backwards seek and cleanup',async()=>{
 const source=fs.readFileSync('app/static/js/p_position_detector.js','utf8');
 const start=source.indexOf('    async function runDetection()');
 const end=source.indexOf('    detectButton.addEventListener("click", runDetection)',start);
 const runs=[]; let closed=0;
 const video={duration:1,readyState:4,currentTime:0,pause(){}};
 const detectButton={disabled:false};
 const ctx={video,detectButton,detectionRunning:false,visionTask:null,candidates:[],
 document:{getElementById(id){return {value:id==='p-detect-end'?'1':'0',textContent:'{}'}}},
 loadFrameTimestamps:async()=>[0,0.1,0.1,0.2,0.3,0.4,0.5,0.6,0.7,0.8,0.9,1],
 sampleRate:()=>24,nearestFrameIndex:t=>Math.min(11,Math.round(t*11)),
 loadVision:async()=>{const stamps=[];runs.push(stamps);return {detectForVideo(v,t){assert.ok(!stamps.length||t>stamps.at(-1));stamps.push(t);return {}},close(){closed++}}},
 waitForSeek:async t=>{video.currentTime=t},frameMetrics:()=>({visibility:1}),
 addSpeeds:x=>x,makeCandidates:()=>[],renderCandidates(){},updateFrameStatus(){},
 setStatus:(m,e)=>{if(e)throw Error(m)},requestAnimationFrame:f=>f()};
 vm.createContext(ctx);
 vm.runInContext(source.slice(start,end),ctx);
 await ctx.runDetection(); video.currentTime=0; await ctx.runDetection();
 assert.equal(runs.length,2);assert.equal(closed,2);
 assert.deepEqual(runs[0],runs[1]);assert.ok(runs[0].length>=8);
 assert.equal(ctx.visionTask,null);assert.equal(detectButton.disabled,false);
});
