const assert=require('node:assert/strict');
const {errorModel}=require('../scripts/error_view.js');
assert.equal(errorModel(null).valid,false);
assert.equal(errorModel({report:{query:{},error_stages:{stages:[],error:'boom'}}}).reason,'boom');
const stage=(name,max)=>({stage:name,max_abs_error:max,rms_error:max/2,level:1,scale_bits:100,rns_towers:4,compared_slots:512});
const m=errorModel({report:{query:{ckks_best:0.9,threshold:0.5},error_stages:{description:'d',stages:[stage('in',1e-12),stage('mul',2e-12),stage('sum',8e-12)]}}});
assert.equal(m.valid,true);
assert.deepEqual(m.rows.map(r=>r.growth),[1,2,8]);
assert.equal(m.totalGrowth,8);
assert.ok(Math.abs(m.margin-0.4)<1e-12);
assert.ok(m.rows[0].fraction<m.rows[1].fraction&&m.rows[1].fraction<m.rows[2].fraction&&m.rows[2].fraction<1);
assert.ok(m.marginRatio>1e9);
// A zero measured error must not produce -Infinity bars.
const z=errorModel({report:{query:{ckks_best:0.9,threshold:0.5},error_stages:{stages:[stage('in',0),stage('sum',1e-12)]}}});
assert.equal(z.rows[0].bits,null);assert.equal(z.rows[0].fraction,0);assert.equal(z.totalGrowth,null);
console.log('error view model ok');
