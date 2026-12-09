const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {visualModel,overlapModel}=require('../scripts/ckks_view.js');
const before={slots:512,level:0,rns_towers:5,components:2,scale_bits:50};
const after={...before,level:1,rns_towers:4};
const worker={worker_id:'w',ready:true,gallery_revision:1,policy_revision:0,
  ckks:{logical_slots:512,embedding_dimensions:512,ring_dimension:16384,ring_complex_capacity:8192},ciphertext_metadata:{e:before}};
const state={worker,enrollments:[]};
function sample(error){return{report:{worker,query:{id:'q',scores:[{template:'e',company:'A',fp64:0,ckks:error}]},trace:{worker_id:'w',gallery_revision:1,policy_revision:0,query_id:'q',query_metadata:before,score_ciphertexts:[{template:'e',metadata:after}]}}};}
let result=visualModel(state,sample(1e-12));
assert.equal(result.packedFraction,1);
assert.equal(result.ringFraction,0.0625);
assert.equal(result.groups.length,64);
assert.equal(result.groups[0].outputFraction,1/8);
assert.equal(result.groups.slice(1).every(g=>g.outputFraction===0),true);
assert.equal(result.outputFraction,1/512);
assert.equal(result.remainingRnsFraction,4/5);
assert.ok(Math.abs(result.error.toleranceFraction-1e-8)<1e-22);
assert.ok(Math.abs(result.error.logPosition-1/3)<1e-12);
assert.equal(visualModel(state,sample(0)).error.logPosition,0);
assert.equal(visualModel(state,sample(1e-3)).error.overTolerance,true);
assert.equal(visualModel(state,sample(1e-3)).error.displayFraction,1);
assert.equal(visualModel(state,sample(1e-3)).error.toleranceFraction,10);
assert.equal(visualModel(state,null).error,null);
assert.equal(visualModel({...state,worker:{...worker,worker_id:'restarted'}},sample(1e-12)).error,null);
assert.equal(visualModel({...state,worker:{...worker,policy_revision:1}},sample(1e-12)).error,null);
assert.equal(visualModel({worker:{}},sample(1e-12)).ready,false);
const fixture=path.join(__dirname,'../local/webcam/ckks-visualization-verification.results.json');
if(fs.existsSync(fixture)){
  const real=JSON.parse(fs.readFileSync(fixture,'utf8'));
  const actual=visualModel(real.state,real.latest);
  assert.equal(actual.valid,true);
  assert.equal(actual.input.slots,512);
  assert.ok(actual.result.rns_towers<=actual.input.rns_towers);
  assert.ok(actual.error.absolute<=1e-4);
}
console.log('PASS: logical slots vs ring capacity, observed RNS metadata, linear/log error scales and stale result removal');

for(const [reference,error] of [[0.8,0.01],[0.8,-0.01],[-0.8,0.01],[-0.8,-0.01],[0,1e-12]]){
  const image=overlapModel({fp64:reference,ckks:reference+error},'zoom');
  assert.equal(image.reference,0.5);
  assert.ok(image.bandStart<=image.reference);
  assert.ok(image.bandStart+image.bandWidth>=image.reference);
  assert.ok(Math.abs(image.bandWidth-2*image.errorWidth)<1e-12);
  assert.ok(Math.abs(image.e-error)<1e-15);
}
const actual=overlapModel({fp64:0.8,ckks:0.800000000001},'actual');
assert.ok(actual.errorWidth<1e-10);
assert.ok(actual.bandWidth<1e-10);
const exact=overlapModel({fp64:0.8,ckks:0.8},'zoom');
assert.equal(exact.errorWidth,0);assert.equal(exact.bandWidth,0);
assert.equal(overlapModel(null),null);
console.log('PASS: message/error overlap, shared zoom scaling, both signs and zero error');
