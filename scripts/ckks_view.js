/* Conceptual scaled-slot precision, not raw ciphertext bits or a noise budget. */
(function(root){
 const clamp=x=>Math.max(0,Math.min(1,x));
 function precisionModel(state,latest,id='',stage='final'){
  const w=state?.worker,r=latest?.report,t=r?.trace;
  const valid=!!r?.query?.id&&w?.ready!==false&&w?.worker_id===r.worker?.worker_id&&w.worker_id===t?.worker_id&&w.gallery_revision===t.gallery_revision&&(w.policy_revision||0)===(t.policy_revision||0)&&t.query_id===r.query.id;
  if(!valid)return{valid:false};
  const score=r.query.scores.find(s=>s.template===id)||r.query.scores[0];
  const d=r.precision_diagnostics;
  const unit=score?.unit||score?.template;
  const checkpoint=stage==='input'?d?.input:stage==='final'?d?.final?.find(x=>x.template===unit):null;
  const metadata=checkpoint?.metadata||(stage==='input'?t.query_metadata:stage==='final'?t.score_ciphertexts.find(x=>x.template===unit)?.metadata:null);
  const estimate=checkpoint?.estimate?.kind==='Estimated'?checkpoint.estimate:null;
  const scale=Number.isFinite(metadata?.effective_scale_bits)?metadata.effective_scale_bits:null;
  const precision=Number.isFinite(estimate?.precision_bits)?estimate.precision_bits:null;
  const low=scale!==null&&precision!==null?scale-precision:null;
  return{valid:true,metadata,estimate,scale,precision,low,redFraction:low!==null&&scale>0?clamp(low/scale):null,
   scores:r.query.scores,score,stage,enabled:!!d,diagnosticMs:r.precision_diagnostics_ms,
   observedError:score?Math.abs(score.ckks-score.fp64):null,
   margin:r.query.ckks_best===null?null:r.query.ckks_best-r.query.threshold};
 }
 if(typeof module!=='undefined'&&module.exports)module.exports={precisionModel};
 if(!root.document)return;
 const doc=root.document,get=id=>doc.getElementById(id);let state,latest,selected='',stage='final';
 const el=(tag,text,cls)=>{const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
 function render(){
  const m=precisionModel(state,latest,selected,stage),box=get('ckksPrecision');
  if(!m.valid){box.replaceChildren(el('p','Match a frame. Enable Precision debug for optional estimation.'));get('ckksScore').replaceChildren(el('option','No score'));return;}
  const select=get('ckksScore');select.replaceChildren(...m.scores.map(s=>{const o=el('option',s.company+' / '+(state.enrollments.find(e=>e.id===s.template)?.person||s.template));o.value=s.template;return o;}));
  selected=m.score?.template||'';select.value=selected;
  const chooser=el('select');for(const [key,label]of [['input','After input encryption'],['middle','Multiply / rescale — not observed'],['final','After EvalInnerProduct / Fusion']]){const o=el('option',label);o.value=key;chooser.append(o);}chooser.value=stage;chooser.onchange=e=>{stage=e.target.value;render();};
  const header=el('label','Stage ');header.append(chooser);
  const values=el('div',undefined,'precision-metrics');
  for(const [name,value,kind]of [
   ['Remaining Q bits',m.metadata?.remaining_modulus_bits,'Measured'],
   ['Effective scale',m.scale===null?null:'2^'+m.scale.toFixed(2),'Measured'],
   ['Precision (absolute)',m.precision===null?null:m.precision.toFixed(1)+' bits','Estimated'],
   ['Modulus headroom',null,'Unavailable']]){
    const card=el('div',undefined,'ckks-block');card.append(el('small',name),el('strong',value??'미측정'),el('small',value==null?'Unavailable':kind));values.append(card);
  }
  box.replaceChildren(header,values);
  if(m.scale!==null){
   const axis=el('div','MSB · scaled-slot unit reference Δ×1 → LSB','precision-axis');
   const bar=el('div',undefined,'precision-bar');bar.setAttribute('role','img');bar.setAttribute('aria-label','Conceptual scaled-slot precision; scale '+m.scale+' bits; '+(m.precision===null?'error influence unavailable':'estimated precision '+m.precision+' bits'));
   const signal=el('div',undefined,'precision-message');bar.append(signal);
   if(m.redFraction!==null){const noise=el('div',undefined,'precision-error');noise.style.width=100*m.redFraction+'%';bar.append(noise);}
   const labels=el('div',undefined,'overlap-axis');labels.append(el('span','2^'+m.scale.toFixed(1)),el('span','2^0'));
   box.append(axis,bar,labels,el('small',m.precision===null?'Blue: scaled message reference. Low-order error range unavailable; no estimate fabricated.':'Blue: scaled message reference. Red overlay: estimated low-order slot-equivalent influence (~'+m.low.toFixed(1)+' bits), not a maximum error bound.'));
  }
  if(!m.enabled)box.append(el('p','Estimation off. Enable Precision debug and match again; extra N-of-N input decryption is timed separately.'));
  if(stage==='middle')box.append(el('p','Unavailable: the internal multiplication/rescale/sum path is not instrumented. No intermediate error growth is simulated.'));
  box.append(el('small','Stage-specific scale axis: bar widths across stages are not on a fixed common bit axis. No monotonic noise-growth animation.'));
  const more=el('details');more.append(el('summary','Runtime details & observed output error'));box.append(more);
  if(m.metadata)more.append(el('p','Level '+m.metadata.level+' · RNS limbs '+m.metadata.rns_towers+' · NoiseScaleDeg '+m.metadata.noise_scale_deg+' · '+m.metadata.scaling_technique));
  if(m.estimate)more.append(el('p','Official log₂ error estimate '+m.estimate.log_error+' (decoder 2^p-normalized frame); derived slot σ ≈ '+m.estimate.slot_stddev_estimate.toExponential(3)+' · Estimated'));
  if(m.score)more.append(el('p','Observed output error |CKKS−FP64| = '+m.observedError.toExponential(3)+' (separate measurement). Best-score margin to threshold: '+m.margin?.toExponential(3)+'; not a decision guarantee.'));
  if(m.enabled)box.append(el('small','Extra precision diagnostics: '+m.diagnosticMs.toFixed(2)+' ms, excluded from existing core timers. Modulus headroom and coefficient-noise norm: Unavailable.'));
 }
 root.MPHECKKS={update(s,result){state=s;latest=result;render();}};
 get('ckksScore').onchange=e=>{selected=e.target.value;render();};
})(typeof window!=='undefined'?window:globalThis);
