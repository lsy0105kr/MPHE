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
  function overlapModel(score,mode='zoom') {
    if(!score || !Number.isFinite(score.fp64) || !Number.isFinite(score.ckks))return null;
    const m=score.fp64,e=score.ckks-m;
    const halfSpan=Math.max(2*Math.abs(e),4*Number.EPSILON*Math.max(1,Math.abs(m)));
    const zoom=mode==='zoom';
    const position=value=>zoom?clamp(0.5+(value-m)/(2*halfSpan)):clamp((value+1)/2);
    const reference=zoom?0.5:position(m), decoded=zoom?clamp(0.5+e/(2*halfSpan)):position(score.ckks);
    const radius=zoom?Math.abs(e)/(2*halfSpan):Math.abs(e)/2;
    const bandStart=clamp(reference-radius),bandEnd=clamp(reference+radius);
    const zero=position(0), signalStart=Math.min(zero,reference), signalEnd=Math.max(zero,reference);
    return {m,e,absolute:Math.abs(e),mode,halfSpan,reference,decoded,
      signalStart,signalWidth:signalEnd-signalStart,errorStart:Math.min(reference,decoded),
      errorWidth:Math.abs(decoded-reference),bandStart,bandWidth:bandEnd-bandStart,magnification:zoom?1/halfSpan:1,
      clipped:!zoom&&(Math.abs(m)>1||Math.abs(score.ckks)>1)};
  }
  if(typeof module!=='undefined'&&module.exports)module.exports={visualModel,overlapModel,TOLERANCE,LOG_MIN,LOG_MAX,GROUP};
  if(!root.document)return;
  const doc=root.document,get=id=>doc.getElementById(id);
  let state=null,latest=null,selected='',mode='zoom';
  const el=(tag,text,cls)=>{const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
  function render(){
    const m=visualModel(state,latest,selected), rootNode=get('ckksLayout');
    if(!m.ready){rootNode.replaceChildren(el('p','Waiting for worker metadata.'));get('ckksOverlap').replaceChildren(el('p','Run a query.'));get('ckksAdvanced').replaceChildren();get('ckksScore').replaceChildren(el('option','No score'));return;}
    const config=m.config;
    const flow=el('div',undefined,'packing-flow');
    const inputs=el('div',undefined,'packing-inputs');
    for(const [name,symbol] of [['Query','q'],['Employee template','x']]){
      const box=el('div',undefined,'packed-message');box.append(el('strong',name+' · 1 ciphertext'),el('div','[ '+symbol+'₀ | '+symbol+'₁ | '+symbol+'₂ | … | '+symbol+'₅₁₁ ]','feature-strip'));inputs.append(box);
    }
    const operation=el('div',undefined,'packing-operation');operation.append(el('strong','× then Σ'),el('small','512 pairwise products, summed'));
    const output=el('div',undefined,'packing-output');output.append(el('strong','1 encrypted score'),el('div','Enc(Σ qⱼxⱼ)','encrypted-score'),el('small',m.score?'Decoded: '+m.score.ckks.toFixed(9):'Decoded after all companies contribute'));
    flow.append(inputs,operation,output);
    rootNode.replaceChildren(el('h3','512 features → one similarity score'),flow,
      el('small','512 positions hold one face embedding. Inner product reduces them to one number; the program reads result slot 0. Other result positions are not additional employees or unused enrollment capacity.'));
    const technical=get('ckksAdvanced');
    technical.replaceChildren(el('p','Configured batch: '+config.logical_slots+' feature slots. Ring dimension: '+config.ring_dimension+'; theoretical complex capacity: '+config.ring_complex_capacity+'. This is not memory occupancy; sparse encoding can replicate the logical batch.'));
    for(const [name,info] of [['Input',m.input],['Result',m.result]]) if(info)technical.append(el('p',name+': level '+info.level+' · RNS limbs '+info.rns_towers+' · log₂(scale) '+info.scale_bits?.toFixed(1)));
    const chooser=get('ckksScore');chooser.replaceChildren(el('option','Worst absolute error'));chooser.children[0].value='';
    for(const score of m.scores){const item=el('option',score.company+' / '+(state.enrollments.find(r=>r.id===score.template)?.person||score.template));item.value=score.template;chooser.append(item);}
    if(!m.scores.some(s=>s.template===selected))selected='';chooser.value=selected;
    const picture=overlapModel(m.score,mode), container=get('ckksOverlap');
    if(!picture){container.replaceChildren(el('p','Run a query to compare the reference message m and CKKS-decoded m + e.'));return;}
    const formula=el('div',undefined,'message-equation');
    formula.append(el('span','m = '+picture.m.toPrecision(17),'message-legend'),el('span',' + e = '+(picture.e>=0?'+':'')+picture.e.toExponential(4),'error-legend'),el('strong',' → '+m.score.ckks.toPrecision(17)));
    const chart=el('div',undefined,'message-overlap');chart.setAttribute('role','img');chart.setAttribute('aria-label','Reference score '+picture.m+', decoded score '+m.score.ckks+', observed signed error '+picture.e+'. '+(mode==='zoom'?'Zoomed around the reference.':'Full score scale.'));
    const signal=el('div',undefined,'message-signal');signal.style.left=100*picture.signalStart+'%';signal.style.width=100*picture.signalWidth+'%';
    const error=el('div',undefined,'message-error');error.style.left=100*picture.bandStart+'%';error.style.width=100*picture.bandWidth+'%';
    const reference=el('div',undefined,'message-reference');reference.style.left=100*picture.reference+'%';
    const decoded=el('div',undefined,'message-decoded');decoded.style.left=100*picture.decoded+'%';
    chart.append(signal,error,reference,decoded);
    const axis=el('div',undefined,'overlap-axis');axis.append(el('span',mode==='zoom'?'m − '+picture.halfSpan.toExponential(2):'−1'),el('span',mode==='zoom'?'m (reference)':'0'),el('span',mode==='zoom'?'m + '+picture.halfSpan.toExponential(2):'+1'));
    container.replaceChildren(formula,chart,axis,
      el('p','Blue: reference message m · red overlay: ±|e| around m · red marker: actual decoded m + e.'),
      el('small',mode==='zoom'?'Horizontal zoom ×'+picture.magnification.toExponential(2)+' around m. The same horizontal scale is used for message and ±|e| band.':'Actual score scale. A tiny error may be visually indistinguishable; use Zoom.'),
      el('small','|e| = '+picture.absolute.toExponential(4)+' / tolerance 1e-4. This is the measured FP64 difference, the ±|e| band is a visual aid, not a noise bound or a confidence interval.'));
    if(picture.clipped)container.append(el('small','Marker outside the displayed [−1,1] range is clipped.'));
  }
  root.MPHECKKS={update(s,result){state=s;latest=result;render();}};
  get('ckksScore').onchange=e=>{selected=e.target.value;render();};
  get('ckksScale').onchange=e=>{mode=e.target.value;render();};
})(typeof window!=='undefined'?window:globalThis);
