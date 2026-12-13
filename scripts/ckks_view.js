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
  if(!m.valid){box.replaceChildren(el('p','매칭하면 정밀도 추정이 표시됩니다.'));get('ckksScore').replaceChildren(el('option','점수 없음'));return;}
  const select=get('ckksScore');select.replaceChildren(...m.scores.map(s=>{const o=el('option',s.company+' / '+(state.enrollments.find(e=>e.id===s.template)?.person||s.template));o.value=s.template;return o;}));
  selected=m.score?.template||'';select.value=selected;
  const chooser=el('select');for(const [key,label]of [['input','질의 암호화 직후'],['final','연산·Fusion 이후']]){const o=el('option',label);o.value=key;chooser.append(o);}chooser.value=stage;chooser.onchange=e=>{stage=e.target.value;render();};
  const header=el('label','지점 ');header.append(chooser);
  const values=el('div',undefined,'precision-metrics');
  for(const [name,value,kind]of [
   ['남은 Q 비트',m.metadata?.remaining_modulus_bits,'실측'],
   ['유효 스케일',m.scale===null?null:'2^'+m.scale.toFixed(2),'실측'],
   ['정밀도 (절대)',m.precision===null?null:m.precision.toFixed(1)+' 비트','추정'],
   ['모듈러스 여유',null,'미측정']]){
    const card=el('div',undefined,'ckks-block');card.append(el('small',name),el('strong',value??'미측정'),el('small',value==null?'미측정':kind));values.append(card);
  }
  box.replaceChildren(header,values);
  if(m.scale!==null){
   const axis=el('div','MSB · 스케일된 슬롯 단위 기준 Δ×1 → LSB','precision-axis');
   const bar=el('div',undefined,'precision-bar');bar.setAttribute('role','img');bar.setAttribute('aria-label','스케일 '+m.scale+' 비트, '+(m.precision===null?'오차 영향 추정 없음':'추정 정밀도 '+m.precision+' 비트'));
   const signal=el('div',undefined,'precision-message');bar.append(signal);
   if(m.redFraction!==null){const noise=el('div',undefined,'precision-error');noise.style.width=100*m.redFraction+'%';bar.append(noise);}
   const labels=el('div',undefined,'overlap-axis');labels.append(el('span','2^'+m.scale.toFixed(1)),el('span','2^0'));
   box.append(axis,bar,labels,el('small',m.precision===null?'파란색: 스케일된 메시지 기준. 하위 오차 범위는 추정치가 없어 표시하지 않습니다.':'파란색: 스케일된 메시지 기준. 빨간색: 추정된 하위 비트 영향 (약 '+m.low.toFixed(1)+' 비트). 최대 오차 한계가 아닙니다.'));
  }
  box.append(el('small','지점마다 스케일 축이 다르므로 막대 너비를 지점끼리 직접 비교할 수 없습니다.'));
  const more=el('details');more.append(el('summary','실행 정보와 관측된 출력 오차'));box.append(more);
  if(m.metadata)more.append(el('p','레벨 '+m.metadata.level+' · RNS limb '+m.metadata.rns_towers+' · NoiseScaleDeg '+m.metadata.noise_scale_deg+' · '+m.metadata.scaling_technique));
  if(m.estimate)more.append(el('p','공식 log₂ 오차 추정 '+m.estimate.log_error+' (디코더의 2^p 정규화 기준) · 슬롯 σ ≈ '+m.estimate.slot_stddev_estimate.toExponential(3)+' · 추정'));
  if(m.score)more.append(el('p','관측된 출력 오차 |CKKS−FP64| = '+m.observedError.toExponential(3)+' (별도 측정). 최고 점수와 임계값의 차: '+m.margin?.toExponential(3)+' · 판정 보장은 아닙니다.'));
  if(m.enabled)box.append(el('small','진단 시간 '+m.diagnosticMs.toFixed(2)+' ms (core 시간에서 제외). 모듈러스 여유와 계수 잡음 노름은 측정하지 않습니다.'));
 }
 root.MPHECKKS={update(s,result){state=s;latest=result;render();}};
 get('ckksScore').onchange=e=>{selected=e.target.value;render();};
})(typeof window!=='undefined'?window:globalThis);
