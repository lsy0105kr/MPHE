(function(root){
  function comparisonModel(state,latest){
    const w=state?.worker,r=latest?.report,c=r?.comparison,t=r?.trace;
    const valid=!!w?.worker_id && !!r?.query?.id && w.ready!==false &&
      r.worker.worker_id===w.worker_id && r.worker.gallery_revision===w.gallery_revision &&
      (r.worker.policy_revision||0)===(w.policy_revision||0) && t?.query_id===r.query.id &&
      t.worker_id===w.worker_id && t.gallery_revision===w.gallery_revision &&
      (t.policy_revision||0)===(w.policy_revision||0);
    if(!valid||!c)return null;
    const plain=c.fp64.match_decide_ms,encrypted=c.ckks.query_encrypt_match_decrypt_decide_ms;
    if(!Number.isFinite(plain)||!Number.isFinite(encrypted)||plain<0||encrypted<0)return null;
    const common=Number.isFinite(latest.extraction_ms)?latest.extraction_ms:null;
    return {plain,encrypted,common,ratio:plain>0?encrypted/plain:null,
      plainWithFace:common===null?null:common+plain,ckksWithFace:common===null?null:common+encrypted,
      plainAllow:c.fp64.allow,ckksAllow:c.ckks.allow,agree:c.fp64.allow===c.ckks.allow,
      templates:c.templates,parties:c.parties,queryMode:c.query_mode==='plain'?'plain':'cipher',queryId:r.query.id,components:c.ckks};
  }
  if(typeof module!=='undefined'&&module.exports)module.exports={comparisonModel};
  if(!root.document)return;
  const doc=root.document,get=id=>doc.getElementById(id);
  const el=(tag,text)=>{const n=doc.createElement(tag);n.textContent=text;return n;};
  const ms=value=>value===null?'—':value<0.1?(value*1000).toFixed(3)+' µs':value.toFixed(3)+' ms';
  root.MPHESpeed={update(state,latest){
    const m=comparisonModel(state,latest),body=get('speedRows');
    if(!m){body.replaceChildren();get('speedSummary').textContent='매칭하면 같은 입력으로 두 경로를 측정합니다.';get('speedCommon').textContent='';get('speedBreakdown').textContent='';return;}
    const row=(label,core,withFace,allow)=>{const tr=doc.createElement('tr');tr.append(...[label,ms(core),ms(withFace),allow?'통과':'거부'].map(v=>el('td',v)));return tr;};
    body.replaceChildren(row('평문 FP64',m.plain,m.plainWithFace,m.plainAllow),row(m.queryMode==='plain'?'N-of-N CKKS · 평문 q × Enc(x)':'N-of-N CKKS · Enc(q) × Enc(x)',m.encrypted,m.ckksWithFace,m.ckksAllow));
    get('speedSummary').textContent='회사 '+m.parties+'곳 · '+m.templates+'명 · '+(m.ratio===null?'FP64가 타이머 해상도보다 빠름':'CKKS / FP64 core 시간 ×'+m.ratio.toLocaleString(undefined,{maximumFractionDigits:1}))+' · 판정 '+(m.agree?'일치':'불일치');
    get('speedCommon').textContent=m.common===null?'이 측정에는 얼굴 추출이 포함되지 않았습니다.':'공통 얼굴 추출: '+ms(m.common)+'. "얼굴 추출 + core"는 합산값이며 따로 잰 전체 요청 시간이 아닙니다.';
    get('speedBreakdown').textContent='CKKS: '+(m.queryMode==='plain'?'질의 인코딩 ':'질의 암호화 ')+ms(m.components.query_encrypt_ms)+' · 매칭 '+ms(m.components.match_ms)+' · 부분 복호화 '+ms(m.components.partial_decrypt_ms)+' · Fusion '+ms(m.components.fusion_ms)+'. 질의 '+m.queryId;
  }};
})(typeof window!=='undefined'?window:globalThis);
