/* Measured CKKS layout/error diagnostics; not a cryptographic noise estimator. */
(function(root){
  const TOLERANCE=1e-4, LOG_MIN=-16, LOG_MAX=-4, GROUP=8;
  const clamp=x=>Math.max(0,Math.min(1,x));
  function visualModel(state, latest, selected='') {
    const w=state?.worker, config=w?.ckks;
    if(!config || !Number.isInteger(config.logical_slots) || config.logical_slots<=0) return {ready:false};
    const trace=latest?.report?.trace;
    const valid=!!latest?.report?.query?.id && w.ready!==false && trace?.worker_id===w.worker_id &&
      latest.report.worker.worker_id===w.worker_id && latest.report.worker.gallery_revision===w.gallery_revision && (latest.report.worker.policy_revision||0)===(w.policy_revision||0) && trace.gallery_revision===w.gallery_revision &&
      trace.query_id===latest.report.query.id && (trace.policy_revision||0)===(w.policy_revision||0);
    const scores=valid?latest.report.query.scores:[];
    const worst=scores.reduce((a,b)=>!a || Math.abs(b.ckks-b.fp64)>Math.abs(a.ckks-a.fp64)?b:a,null);
    const score=scores.find(s=>s.template===selected)||worst;
    const result=score?trace.score_ciphertexts.find(ct=>ct.template===score.template)?.metadata:null;
    const input=valid?trace.query_metadata:Object.values(w.ciphertext_metadata||{})[0];
    const error=score?Math.abs(score.ckks-score.fp64):null;
    const groups=Array.from({length:Math.ceil(config.logical_slots/GROUP)},(_,i)=>({
      first:i*GROUP,last:Math.min((i+1)*GROUP,config.logical_slots)-1,
      inputFraction:1,outputFraction:i===0?1/Math.min(GROUP,config.logical_slots):0
    }));
    return {ready:true,valid,config,groups,scores,score,input,result,
      packedFraction:config.embedding_dimensions/config.logical_slots,
      ringFraction:config.logical_slots/config.ring_complex_capacity,
      consumedOutputSlots:1, outputFraction:1/config.logical_slots,
      remainingRnsFraction:input&&result?result.rns_towers/input.rns_towers:null,
      error:error===null?null:{absolute:error,tolerance:TOLERANCE,
        toleranceFraction:error/TOLERANCE,displayFraction:clamp(error/TOLERANCE),
        logPosition:error===0?0:clamp((Math.log10(error)-LOG_MIN)/(LOG_MAX-LOG_MIN)),
        overTolerance:error>TOLERANCE,belowLogFloor:error<10**LOG_MIN}};
  }
  if(typeof module!=='undefined'&&module.exports)module.exports={visualModel,TOLERANCE,LOG_MIN,LOG_MAX,GROUP};
  if(!root.document)return;
  const doc=root.document,get=id=>doc.getElementById(id);
  let state=null,latest=null,selected='';
  const el=(tag,text,cls)=>{const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
  function slotRow(label,model,output){
    const row=el('div',undefined,'slot-row');row.append(el('strong',label));
    const track=el('div',undefined,'slot-track');track.setAttribute('role','img');
    track.setAttribute('aria-label',output?'Only slot 0 is read; other slots are not consumed, not necessarily zero.':model.config.embedding_dimensions+' dimensions mapped to '+model.config.logical_slots+' logical slots.');
    for(const group of model.groups){
      const cell=el('span',undefined,'slot-cell'+(output?' unread':''));
      const fill=el('span',undefined,'slot-fill');fill.style.width=100*(output?group.outputFraction:group.inputFraction)+'%';cell.append(fill);
      cell.title='Logical slots '+group.first+'–'+group.last+(output?': only slot 0 is consumed':': embedding input');track.append(cell);
    }
    row.append(track,el('small',output?'Read slot 0 · 1/'+model.config.logical_slots+' ('+(model.outputFraction*100).toFixed(3)+'%). Other positions: not read.':model.config.embedding_dimensions+'/'+model.config.logical_slots+' logical positions mapped · '+(model.packedFraction*100).toFixed(0)+'%. Each cell = up to '+GROUP+' slots.'));
    return row;
  }
  function render(){
    const m=visualModel(state,latest,selected), rootNode=get('ckksLayout');
    if(!m.ready){rootNode.replaceChildren(el('p','Waiting for worker metadata.'));get('ckksErrorValue').textContent='Run a query.';get('ckksErrorFill').style.width='0%';get('ckksErrorPin').hidden=true;get('ckksErrorMeta').textContent='';get('ckksScore').replaceChildren(el('option','No score'));return;}
    const config=m.config;
    const packing=el('div',undefined,'ckks-block');packing.append(el('h3','Logical packing'),
      slotRow(m.valid?'Input ciphertext · query / template':'Configured input layout',m,false),
      slotRow(m.valid?'Encrypted inner-product result':'Output layout · planned',m,true));
    const ring=el('div',undefined,'ckks-block');ring.append(el('h3','Batch / ring capacity'));
    const ringTrack=el('div',undefined,'ckks-meter'),ringFill=el('span',undefined,'ckks-meter-fill');ringFill.style.width=100*m.ringFraction+'%';ringTrack.append(ringFill);
    ring.append(ringTrack,el('p',config.logical_slots+' configured / '+config.ring_complex_capacity+' complex-slot capacity ('+(m.ringFraction*100).toFixed(2)+'%) · ring dimension '+config.ring_dimension),
      el('small','This is the configured batch ratio, not the fraction of physical slots holding zeros. Sparse encoding may replicate the logical batch.'));
    const chain=el('div',undefined,'ckks-block');chain.append(el('h3','Stored modulus chain'));
    function describe(label,info){
      if(!info)return el('p',label+': awaiting ciphertext');
      return el('p',label+': level '+info.level+' · '+info.rns_towers+' RNS limbs · '+info.components+' components · log₂(scale) '+(info.scale_bits?.toFixed(1)??'unknown'));
    }
    chain.append(describe('Input',m.input),describe('Inner product',m.result));
    if(m.remainingRnsFraction!==null){
      const row=el('div',undefined,'rns-track');row.setAttribute('role','img');row.setAttribute('aria-label',m.result.rns_towers+' of '+m.input.rns_towers+' input RNS limbs remain');
      for(let i=0;i<m.input.rns_towers;i++)row.append(el('span',i<m.result.rns_towers?'Q':'removed',i<m.result.rns_towers?'rns-limb':'rns-limb removed'));chain.append(row);
    }
    chain.append(el('small','Actual GetLevel / RNS metadata. These counts are not a decryption noise budget or a guarantee of remaining operations.'));
    rootNode.replaceChildren(packing,ring,chain);
    const chooser=get('ckksScore');chooser.replaceChildren(el('option','Worst absolute error'));
    chooser.children[0].value='';
    for(const score of m.scores){const item=el('option',score.company+' / '+(state.enrollments.find(r=>r.id===score.template)?.person||score.template));item.value=score.template;chooser.append(item);}
    if(!m.scores.some(s=>s.template===selected))selected='';chooser.value=selected;
    const error=m.error;
    get('ckksErrorFill').style.width=(error?100*error.displayFraction:0)+'%';
    get('ckksErrorPin').style.left=(error?100*error.logPosition:0)+'%';get('ckksErrorPin').hidden=!error;
    get('ckksErrorValue').textContent=error?'|CKKS − FP64| = '+error.absolute.toExponential(4)+' · '+(100*error.toleranceFraction).toExponential(3)+'% of tolerance'+(error.overTolerance?' · EXCEEDS 1e-4':'')+(error.belowLogFloor?' · below log plot floor':''):'Run a query to measure numerical error.';
    get('ckksErrorFill').className='ckks-meter-fill'+(error?.overTolerance?' exceeded':'');
    get('ckksErrorMeta').textContent=m.score?'FP64 '+m.score.fp64.toPrecision(12)+' · CKKS '+m.score.ckks.toPrecision(12)+' · output slot 0':'No error or noise estimate is fabricated before a query.';
    get('ckksErrorBar').setAttribute('aria-label',error?'Absolute numerical error '+error.absolute+' relative to tolerance '+TOLERANCE:'No measured numerical error');
  }
  root.MPHECKKS={update(s,result){state=s;latest=result;render();}};
  get('ckksScore').onchange=e=>{selected=e.target.value;render();};
})(typeof window!=='undefined'?window:globalThis);
