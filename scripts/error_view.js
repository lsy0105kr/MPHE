/* Measured CKKS error after each pipeline stage (log scale). Observer diagnostic, not a correctness bound. */
(function(root){
  const TOLERANCE=1e-4;
  function errorModel(latest){
    const report=latest?.report,info=report?.error_stages,stages=info?.stages||[];
    if(!stages.length)return{valid:false,reason:info?.error||null};
    const best=report.query.ckks_best,threshold=report.query.threshold;
    const margin=Number.isFinite(best)&&Number.isFinite(threshold)?Math.abs(best-threshold):null;
    const bits=stages.map(s=>s.max_abs_error>0?Math.log2(s.max_abs_error):null);
    const known=bits.filter(b=>b!==null);
    // Axis: from a little below the smallest measured error up to the decision margin (or the 1e-4 tolerance).
    const top=Math.log2(Math.max(margin||0,TOLERANCE)),low=known.length?Math.floor(Math.min(...known))-4:top-60;
    const first=stages[0].max_abs_error,last=stages.at(-1).max_abs_error;
    const rows=stages.map((s,i)=>({stage:s.stage,max:s.max_abs_error,rms:s.rms_error,bits:bits[i],
      growth:first>0?s.max_abs_error/first:null,level:s.level,scaleBits:s.scale_bits,limbs:s.rns_towers,slots:s.compared_slots,
      fraction:bits[i]===null?0:Math.max(0.01,Math.min(1,(bits[i]-low)/(top-low)))}));
    return{valid:true,rows,margin,tolerance:TOLERANCE,low,top,description:info.description,note:info.note,method:info.method,
      packing:info.packing,totalGrowth:first>0?last/first:null,finalError:last,
      marginRatio:margin!==null&&last>0?margin/last:null};
  }
  if(typeof module!=='undefined'&&module.exports)module.exports={errorModel};
  if(!root.document)return;
  const doc=root.document,get=id=>doc.getElementById(id);
  const el=(tag,text,cls)=>{const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
  const sci=x=>x===null||x===undefined?'—':x.toExponential(2);
  root.MPHEError={update(latest){
    const box=get('errorStages');if(!box)return;
    const m=errorModel(latest);
    if(!m.valid){box.replaceChildren(el('p',m.reason?'측정 실패: '+m.reason:'Precision debug를 켜고 Match frame을 누르면 단계별 오차를 측정합니다.'));return;}
    const nodes=[el('p','대상: '+m.description)];
    const summary=m.totalGrowth===null?'':'첫 단계 대비 마지막 단계 오차 ×'+m.totalGrowth.toFixed(1)+' · 최종 오차 '+sci(m.finalError)+
      (m.marginRatio===null?'':' · 판정 여유 |점수−τ| = '+sci(m.margin)+' 는 최종 오차의 약 '+m.marginRatio.toExponential(1)+'배');
    nodes.push(el('strong',summary));
    for(const r of m.rows){
      const row=el('div',undefined,'error-row');
      const track=el('div',undefined,'error-track'),fill=el('div',undefined,'error-fill');fill.style.width=100*r.fraction+'%';track.append(fill);
      track.setAttribute('role','img');track.setAttribute('aria-label',r.stage+' 최대 오차 '+sci(r.max));
      row.append(el('span',r.stage),track,el('span',sci(r.max)+(r.bits===null?'':' (2^'+r.bits.toFixed(1)+')')+(r.growth===null?'':' · ×'+r.growth.toFixed(1)),'error-value'));
      nodes.push(row,el('small','레벨 '+r.level+' · RNS limb '+r.limbs+' · 스케일 2^'+Number(r.scaleBits).toFixed(1)+' · RMS '+sci(r.rms)+' · 비교 슬롯 '+r.slots,'error-detail'));
    }
    nodes.push(el('small','막대는 로그 축입니다. 왼쪽 끝 2^'+m.low+', 오른쪽 끝 2^'+m.top.toFixed(1)+' ('+(m.margin!==null&&m.margin>m.tolerance?'판정 여유':'허용 오차 1e-4')+'). 막대가 오른쪽 끝에 닿으면 판정이 뒤집힐 수 있는 크기입니다.'));
    nodes.push(el('small',m.method+'. '+m.note));
    box.replaceChildren(...nodes);
  }};
})(typeof window!=='undefined'?window:globalThis);
