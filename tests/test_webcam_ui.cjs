const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const html = fs.readFileSync(path.join(__dirname, '../scripts/webcam_demo.html'), 'utf8');
const nodes = new Map();
function element() {
  return {value:'', disabled:false, children:[], textContent:'', style:{},
    replaceChildren(...children) { this.children=children; if(children.length && 'value' in children[0]) this.value=children[0].value; },
    getContext(){return{drawImage(){}};}, toDataURL(){return'data:image/jpeg;base64,eA==';},
    append(...children) {this.children.push(...children);}, async play() {}};
}
const calls = [], tracks = [], store = new Map([['mphe-camera','camera-b']]);
let entries = [{id:'e',company:'A',person:'직원',image_url:'/enrollment-image?id=e'}];
const requests = [];
let refresh;
let captureReply = null;
let worker = {worker_id:'worker-1',ready:true,generation:1,key_generation_count:1,key_setup_ms:100,initial_enrollment_encrypt_ms:20,initial_setup_total_ms:121,templates:1,template_encrypt_count:1};
const context = vm.createContext({
  document:{getElementById(id){if(!nodes.has(id))nodes.set(id,element()); return nodes.get(id);},createElement:element},
  Option:function(label,value){this.textContent=label;this.value=value;},
  localStorage:{getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)},
  navigator:{mediaDevices:{addEventListener(){}, async enumerateDevices(){return ['a','b'].map(c=>({kind:'videoinput',deviceId:'camera-'+c,label:'Camera '+c}));},
    async getUserMedia(constraints){calls.push(constraints);const track={stopped:false,stop(){this.stopped=true;},getSettings(){return{deviceId:constraints.video.deviceId?.exact || 'camera-a'};}};tracks.push(track);return{getTracks:()=>[track],getVideoTracks:()=>[track]};}}},
  window:{addEventListener(){}},
  setInterval(callback) {refresh = callback;},
  fetch:async(url,options)=>{
    requests.push({url,options});
    if (url === '/delete-enrollment') entries=[];
    const state = {companies:['A','B','C'],threshold:worker.threshold ?? 0.5,enrollments:entries,worker,last_update:null};
    if (url === '/threshold') {worker={...worker,threshold:JSON.parse(options.body).threshold,policy_revision:1};return{ok:true,json:async()=>({state:{...state,threshold:worker.threshold,worker}})};}
    if (url === '/capture') return {ok:!captureReply.error,json:async()=>captureReply};
    if (url === '/restart-worker') {worker={...worker,worker_id:'worker-manual',generation:3};return{ok:true,json:async()=>({state:{...state,worker}})};}
    return {ok:true,json:async()=>url === '/delete-enrollment' ? {state} : state};
  }
});
(async()=>{
  vm.runInContext(html.split('<script>')[1].split('</script>')[0],context);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(nodes.get('cameraDevice').value,'camera-b');
  assert.equal(nodes.get('photos').children.length,1);
  await vm.runInContext('startCamera()',context);
  assert.equal(calls[0].video.deviceId.exact,'camera-b');
  nodes.get('cameraDevice').value='camera-a';
  await vm.runInContext('startCamera()',context);
  assert.equal(tracks[0].stopped,true);
  assert.equal(calls[1].video.deviceId.exact,'camera-a');
  assert.equal(store.get('mphe-camera'),'camera-a');
  assert.equal(nodes.get('query').disabled,false);
  assert.equal(nodes.get('photos').children[0].children[2].textContent,'등록 삭제');
  await nodes.get('photos').children[0].children[2].onclick();
  assert.equal(requests.at(-1).url,'/delete-enrollment');
  assert.equal(JSON.parse(requests.at(-1).options.body).id,'e');
  assert.equal(nodes.get('photos').children.length,0);
  assert.equal(nodes.get('query').disabled,true);
  entries=[{id:'restored',company:'A',person:'직원',image_url:'/enrollment-image?id=restored'}];
  await refresh();
  assert.equal(nodes.get('photos').children.length,1);
  nodes.get('result').textContent='old result';
  worker={...worker,worker_id:'worker-2',generation:2};
  await refresh();
  assert.equal(nodes.get('result').textContent,'');
  assert.match(nodes.get('status').textContent,/재초기화/);
  assert.match(nodes.get('workerStatus').textContent,/Key init 100.00 ms/);
  const report={worker:{...worker},passed:true,query:{id:'q-new',registered_label:true,fp64_allow:true,ckks_allow:true,fp64_best:0.8,ckks_best:0.8,max_abs_error:1e-12},query_encrypt_ms:1,match_ms:2,partial_decrypt_ms:3,fusion_ms:4,fp64_ms:0.01,worker_query_total_ms:11};
  captureReply={gate:{query_id:'q-new',worker_id:'worker-2',allow:true,best_score:0.8,threshold:0.5},report,extraction_ms:25,worker_roundtrip_ms:12,server_total_ms:40,result_file:'local/test'};
  await vm.runInContext("capture('query')",context);
  assert.match(nodes.get('result').textContent,/q-new/);
  assert.equal('registered' in JSON.parse(requests.at(-1).options.body),false);
  assert.equal(nodes.get('status').textContent.includes('FP64'),false);
  nodes.get('thresholdInput').value='0.9';
  await nodes.get('applyThreshold').onclick();
  assert.equal(requests.at(-1).url,'/threshold');
  assert.equal(JSON.parse(requests.at(-1).options.body).threshold,0.9);
  assert.match(nodes.get('status').textContent,/Threshold updated/);
  assert.equal(nodes.get('result').textContent,'');
  await vm.runInContext("capture('query')",context);
  assert.match(nodes.get('result').textContent,/Partial decrypt 3.00 ms/);
  assert.match(nodes.get('result').textContent,/Fusion 4.00 ms/);
  captureReply={...captureReply,report:{...report,worker:{...worker,worker_id:'stale-worker'}}};
  await vm.runInContext("capture('query')",context);
  assert.equal(nodes.get('result').textContent,'');
  assert.match(nodes.get('status').textContent,/다시 촬영/);
  captureReply={error:'worker died'};
  await vm.runInContext("capture('query')",context);
  assert.equal(nodes.get('result').textContent,'');
  assert.match(nodes.get('status').textContent,/worker died/);
  worker={ready:false,error:'initialization failed',generation:2};
  await refresh();
  assert.equal(nodes.get('query').disabled,true);
  assert.match(nodes.get('workerStatus').textContent,/initialization failed/);
  await nodes.get('restartWorker').onclick();
  worker={worker_id:'worker-restored',ready:true,generation:4,key_setup_ms:101,initial_enrollment_encrypt_ms:21,initial_setup_total_ms:123,templates:1,template_encrypt_count:1};
  await refresh();
  entries=[];
  await refresh();
  assert.equal(nodes.get('photos').children.length,0);
  assert.equal(nodes.get('query').disabled,true);
  console.log('PASS: setup/query timing, reset/error clears stale results; deletion and periodic directory sync; device enumeration, remembered device, switching/stopping, restored thumbnail');
})().catch(error=>{console.error(error);process.exitCode=1;});
