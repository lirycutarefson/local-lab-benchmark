'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=(x,d=2)=>typeof x==='number'&&Number.isFinite(x)?x.toLocaleString(($('#language').value==='en'?'en-US':'fr-FR'),{maximumFractionDigits:d}):'—';
const sec=x=>typeof x==='number'?(x<1?fmt(x*1000,0)+' ms':fmt(x)+' s'):'—';
const median=(s,k)=>s?.stats?.[k]?.median;
const colors=['#d2f288','#8ac6e8','#e5ac78','#c9a3ee','#ed9eb3','#77d7c1','#f0d86e','#acbbc3','#bbd281','#91aaec','#d87d72','#d5c0a0'];
const names={quality:'Qualité',performance:'Performances',context:'Contexte', 'legacy-hermes':'Ancien bench', 'legacy-nina':'Nina'};
const usageLabels={'glassnux-helper':'Agent',developpement:'Développement',text:'Texte'};
const samplingFields={temperature:'Température',top_p:'Top-p',top_k:'Top-k',min_p:'Min-p',repeat_penalty:'Pénalité de répétition',presence_penalty:'Pénalité de présence',frequency_penalty:'Pénalité de fréquence',seed:'Seed',reasoning_effort:'Réflexion',samplers:'Ordre des samplers',typical_p:'Typical-p',repeat_last_n:'Fenêtre de répétition',dynatemp_range:'Amplitude de température dynamique',dynatemp_exponent:'Exposant de température dynamique',xtc_probability:'Probabilité XTC',xtc_threshold:'Seuil XTC',mirostat:'Mirostat',mirostat_tau:'Mirostat τ',mirostat_eta:'Mirostat η',dry_multiplier:'Multiplicateur DRY',dry_base:'Base DRY',dry_allowed_length:'Longueur DRY autorisée',dry_penalty_last_n:'Fenêtre DRY'};
const samplingCore=Object.keys(samplingFields).slice(0,9);
const samplingValue=v=>v==null?'Non exposé':Array.isArray(v)?v.join(' → '):typeof v==='number'?fmt(v,6):String(v);
const cacheLabel=v=>({disabled:'Réutilisation désactivée (demandée)',native:'Natif · état non vérifié',reuse:'Préparé pour réutilisation'})[v]||'Non enregistré';
function protocolCell(r){
  const counts=Object.entries(r.scenario_counts||{});
  const usage=counts.length&&counts.every(([p])=>Object.hasOwn(usageLabels,p))
    ?counts.map(([p,n])=>usageLabels[p]+' '+n).join(' · ')
    :counts.length?counts.reduce((n,[,v])=>n+v,0)+' scénarios':'';
  const settings=r.settings||{};
  const lang=settings.language==='en'?'EN':settings.language==='fr'?'FR':'';
  const plan=[usage,settings.repeats?'× '+settings.repeats:'',lang].filter(Boolean).join(' · ');
  return `<strong>${esc(names[r.kind]||r.kind||'Non enregistré')}</strong>${plan?`<small>${esc(plan)}</small>`:''}`;
}
function samplingSource(value){
  return ({props:'API /props : défaut du moteur',ollama:'API Ollama /api/show : réglages du modèle',args:'Arguments API du modèle',service:'Arguments du service actif',config:'Configuration détectée : fichiers et arguments actifs',environment:'Environnement du processus'})[value]||value||'';
}
function samplingCell(info,key,detection){
  const native=info?.native?.[key],override=info?.overrides?.[key],source=samplingSource(info?.source_kinds?.[key]||info?.sources?.[key]);
  const request=override!=null;
  return `<strong title="${esc(JSON.stringify(request?override:native))}">${esc(samplingValue(request?override:native))}</strong>${request?`<small>Surcharge de la requête · natif ${esc(samplingValue(native))}</small>`:native!=null&&!detection?`<small>Natif · champ omis de la requête</small>`:''}${source&&native!=null?`<small>${esc(source)}</small>`:''}`;
}
function sessionLabel(s,i){return `${i+1}. ${s.label}`;}
function changedSampling(sessions){
  return Object.keys(samplingFields).filter(key=>new Set(sessions.map(s=>JSON.stringify(s.sampling?.effective?.[key]??s.sampling?.overrides?.[key]??s.sampling?.native?.[key]??null))).size>1);
}
function comparisonSampling(s,changes){
  const info=s.sampling;
  const changed=changes.length?`<small class="sampling-delta">${changes.map(k=>`${esc(samplingFields[k])} : ${esc(samplingValue(info?.effective?.[k]??info?.overrides?.[k]??info?.native?.[k]))}${info?.overrides?.[k]!=null?'*':''}`).join(' · ')}</small>`:'';
  return `<small>${samplingBrief(info)}</small>${changed}${Object.keys(info?.overrides||{}).length?'<small>* Surcharge envoyée</small>':''}`;
}
function samplingBrief(info){
  const keys=['temperature','top_p','top_k','min_p'];
  if(!keys.some(k=>info?.overrides?.[k]!=null||info?.native?.[k]!=null))keys.push(...Object.keys(samplingFields).filter(k=>!keys.includes(k)));
  const rows=keys.map(key=>[key,info?.overrides?.[key]??info?.native?.[key]]).filter(([,value])=>value!=null).slice(0,4);
  return rows.length?rows.map(([key,value])=>`${esc(key==='temperature'?'T°':samplingFields[key])} ${esc(samplingValue(value))}${info.overrides?.[key]!=null?'*':''}`).join(' · '):'Non exposé';
}
const states={running:'En cours',paused:'Incomplète · en pause',completed:'Terminée',completed_with_errors:'Terminée avec échecs',completed_with_reservations:'Terminée · réserves d’analyse',imported:'Importée',complete:'Terminé',error:'Échec',unsupported:'Indisponible',incomplete:'Incomplet'};
let state={runs:[],engines:[]},selected=new Set(),configs=[],tab='bench',currentDetail=null,busy=false;
const metaKeys=['label','family','quantization','weights','weights_revision','weights_sha256','context_length','kv_cache','offload','moe_cache','mtp','notes'];
let configurationSelection=null,discoverySequence=0,modelConfigurations={};
let scenarioCatalog=null;
function notice(msg,error=false){const el=$('#notice');el.hidden=!msg;el.textContent=msg;el.className=error?'error':'success';}
async function api(path,body){
  const response=await fetch(path,body===undefined?{headers:{'X-Bench-Language':$('#language').value||'fr'}}:{method:'POST',headers:{'Content-Type':'application/json','X-Bench-Token':state.csrf,'X-Bench-Language':$('#language').value||'fr'},body:JSON.stringify(body)});
  const result=await response.json(); if(!response.ok){const e=new Error(result.error||'Erreur HTTP '+response.status);e.details=result;throw e;} return result;
}
function showTab(id){
  const priorTab=tab;tab=id;$$('.tab').forEach(el=>el.hidden=el.id!==id);$$('.nav').forEach(el=>el.classList.toggle('active',el.dataset.tab===id));
  $('#page-title').textContent={bench:'Un essai. Une référence durable.',history:'Chaque essai enrichit la comparaison.',compare:'Comparer ce qui est comparable.',evolution:'Voir les changements dans le temps.',settings:'Ton laboratoire, tes configurations.'}[id];
  if(id==='bench'&&priorTab!=='bench'&&state.engines.length&&!state.active)connectEngine();
  if(id==='history')renderHistory();if(id==='evolution')renderEvolution();
  if(id==='settings')$('#engines-json').value=JSON.stringify(state.engines,null,2);
}
$$('[data-tab]').forEach(b=>b.addEventListener('click',()=>showTab(b.dataset.tab)));
function engine(){return state.engines.find(e=>e.id===$('#engine').value);}
let identificationPending=false,identityReady=false;
function syncConfiguration(){
  const e=engine(),model=$('#model').value,detected=modelConfigurations[model];
  const key=JSON.stringify([e?.id,e?.base_url,model]);
  const annotations=key===configurationSelection&&model?{label:$('#label').value,notes:$('#notes').value}:{};
  configurationSelection=key;
  metaKeys.forEach(k=>{
    const el=$('#'+k);el.value='';el.readOnly=false;
    if(!['label','notes'].includes(k))el.placeholder='Non exposé ; saisie manuelle possible';
    el.title='';
  });
  if(e&&model)$('#label').value=model+' · '+e.label;
  Object.entries(detected?.metadata||{}).forEach(([k,v])=>{
    if(metaKeys.includes(k)&&v!==null&&v!==undefined){$('#'+k).value=String(v);$('#'+k).readOnly=detected.field_status?.[k]==='observed';}
  });
  Object.entries(detected?.field_sources||{}).forEach(([k,v])=>{if(metaKeys.includes(k))$('#'+k).title=v;});
  Object.entries(annotations).forEach(([k,v])=>{if(v)$('#'+k).value=v;});
  $('#configuration-note').textContent=e&&model?`Alias ${model} · ${e.label}. ${detected?.sources?.length?'Sources : '+detected.sources.join(' ; ')+'.':'Paramètres non exposés : aucun ancien réglage repris.'} ${(detected?.warnings||[]).join(' ')}`:'Sélectionne un alias dans la connexion au moteur pour identifier la configuration.';
  $('#configuration-updated').textContent=detected?'Configuration interrogée le '+new Date().toLocaleString(($('#language').value==='en'?'en-US':'fr-FR')):'Configuration non vérifiée.';
  $('#detected-values').textContent=detected?JSON.stringify({valeurs:detected.observed,origine_des_parametres:detected.observed_sources,origine_des_champs:detected.field_sources,statut_des_champs:detected.field_status,avertissements:detected.warnings},null,2):'Aucune configuration interrogée.';
  $('#reuse-config').disabled=!model;
  const sampling=detected?.sampling||{native:Object.fromEntries(Object.entries(detected?.observed||{}).map(([k,v])=>[k.replaceAll('-','_'),v])),sources:Object.fromEntries(Object.entries(detected?.observed_sources||{}).map(([k,v])=>[k.replaceAll('-','_'),v]))};
  for(const key of ['temperature','top_p'])$('#'+key).placeholder=sampling.native?.[key]!=null?'Natif : '+samplingValue(sampling.native[key]):'Natif non exposé';
  $('#sampling-preview').textContent=detected?'Champs vides : aucune surcharge envoyée ; le moteur conserve ses réglages natifs.':'Aucune configuration interrogée.';
  $('#sampling-detected').innerHTML=detected?`<p><strong>Échantillonnage natif : </strong>${samplingBrief(sampling)}</p><details><summary>Valeurs d’échantillonnage et provenance</summary>${generationSummary({sessions:[{label:model,sampling}]},{detection:true})}</details>`:'';
  updateContextPreview();
}
function working(){return !!state.active||state.judge?.status==='running';}
function selectedScenarios(){return (scenarioCatalog||[]).filter(t=>$('#scenario-'+t.id).checked);}
function updateLaunch(){ $('#launch').disabled=working()||identificationPending||!identityReady||($('#kind').value==='quality'&&(!scenarioCatalog||!selectedScenarios().length)); }
function syncScenarioSelection(){
  if(!scenarioCatalog)return;
  const selected=selectedScenarios();
  $$('[name=profile]').forEach(input=>{
    const count=selected.filter(t=>t.profile===input.value).length,total=scenarioCatalog.filter(t=>t.profile===input.value).length;
    input.checked=count===total&&total>0;input.indeterminate=count>0&&count<total;
    $('#scenario-count-'+input.value).textContent=count+'/'+total;
  });
  const repeats=Number($('#repeats').value);
  $('#scenario-summary').textContent=`${selected.length} scénario(s) sélectionné(s). ${Number.isInteger(repeats)&&repeats>0?selected.length*repeats+' essai(s) prévu(s).':''}`;
  updateLaunch();
}
function renderScenarios(){
  $$('[name=profile]').forEach(input=>{
    $('#scenarios-'+input.value).innerHTML=scenarioCatalog.filter(t=>t.profile===input.value).map(t=>`<label><input type="checkbox" id="scenario-${esc(t.id)}" name="scenario" value="${esc(t.id)}" ${input.checked?'checked':''}><strong>${esc(t.id)}</strong> ${esc(t.title)}</label>`).join('');
  });
  syncScenarioSelection();
}
$('#quality-options').addEventListener('change',event=>{
  if(!scenarioCatalog)return;
  if(event.target.name==='profile'){
    scenarioCatalog.filter(t=>t.profile===event.target.value).forEach(t=>$('#scenario-'+t.id).checked=event.target.checked);
  }
  syncScenarioSelection();
});
function selectAllScenarios(checked){
  if(!scenarioCatalog)return;
  scenarioCatalog.forEach(t=>$('#scenario-'+t.id).checked=checked);syncScenarioSelection();
}
$('#select-all-scenarios').addEventListener('click',()=>selectAllScenarios(true));
$('#clear-scenarios').addEventListener('click',()=>selectAllScenarios(false));
$('#repeats').addEventListener('input',syncScenarioSelection);
function engineChanged(){
  discoverySequence++;identificationPending=false;identityReady=false;$('#connect').disabled=false;
  modelConfigurations={};
  $('#model').innerHTML='<option value="">Connecter le moteur d’abord</option>';$('#connection').textContent=engine()?.base_url||'';
  syncConfiguration();updateLaunch();
  $('#cache_policy').value=engine()?.cache_prompt?'disabled':'native';
  $('#cache-note').textContent=engine()?.cache_prompt?'Commande de cache déclarée par ce moteur. Réutilisation effective à vérifier dans les traces.':'Ce moteur ne déclare pas de commande de cache. Le mode natif est enregistré comme non vérifiable.';
}
$('#engine').addEventListener('change',engineChanged);
async function refreshSelected(){
  const engineId=$('#engine').value,model=$('#model').value,sequence=++discoverySequence;
  identityReady=false;identificationPending=true;delete modelConfigurations[model];syncConfiguration();updateLaunch();
  if(!model){identificationPending=false;updateLaunch();return;}
  try{
    const r=await api('/api/identify',{engine_id:engineId,model});
    if(sequence!==discoverySequence||$('#engine').value!==engineId||$('#model').value!==model)return;
    modelConfigurations[model]=r;syncConfiguration();identityReady=true;
  }catch(e){if(sequence===discoverySequence){syncConfiguration();notice(e.message,true);}}
  finally{if(sequence===discoverySequence){identificationPending=false;updateLaunch();}}
}
$('#model').addEventListener('change',refreshSelected);
function updateContextPreview(){
  const limit=Number($('#context_length').value),reserve=Number($('#context_output_reserve').value)||2048;
  if(!limit){$('#context-preview').textContent='Renseigne ou détecte le contexte effectif pour calculer les paliers compatibles.';return;}
  const margin=Math.max(1024,Math.ceil(limit*0.02)),ceiling=Math.min(1048576,limit-reserve-margin);
  const requested=$('#context_targets').value.split(',').map(Number).filter(n=>Number.isInteger(n)&&n>=1024);
  const targets=requested.filter(n=>n<=ceiling),excluded=requested.filter(n=>n>ceiling),near=Math.floor(ceiling/1024)*1024;
  if($('#context_near_limit').checked&&near>=1024&&!targets.includes(near))targets.push(near);
  $('#context-preview').textContent=`Limite ${fmt(limit,0)} tokens ; réserve ${fmt(reserve,0)} ; marge chat ${fmt(margin,0)}. Paliers retenus : ${targets.sort((a,b)=>a-b).map(n=>fmt(n,0)).join(', ')||'aucun'}.${excluded.length?' Paliers hors capacité écartés : '+excluded.map(n=>fmt(n,0)).join(', ')+'.':''}`;
}
$('#kind').addEventListener('change',()=>{$('#quality-options').hidden=$('#kind').value!=='quality';$('#context-options').hidden=$('#kind').value!=='context';updateContextPreview();updateLaunch();});
['context_length','context_targets','context_output_reserve','context_near_limit'].forEach(id=>$('#'+id).addEventListener('input',updateContextPreview));
async function connectEngine(){
  const sequence=++discoverySequence,engineId=$('#engine').value;
  identityReady=false;identificationPending=true;$('#connect').disabled=true;updateLaunch();
  modelConfigurations={};syncConfiguration();$('#connection').textContent='Interrogation du moteur et des fichiers effectifs…';
  try{
    const r=await api('/api/discover',{engine_id:engineId});
    if(sequence!==discoverySequence)return;
    modelConfigurations=r.identified_configs||{};
    const priorModel=$('#model').value;
    $('#model').innerHTML=r.models.map(m=>{const st=typeof m.status==='object'?m.status?.value:m.status;return `<option value="${esc(m.id)}" ${st&&st!=='loaded'?'disabled':''}>${esc(m.id)}${st?' · '+esc(st):''}</option>`;}).join('');
    const loaded=r.models.filter(m=>(typeof m.status==='object'?m.status?.value:m.status)==='loaded');
    if(loaded.length===1)$('#model').value=loaded[0].id;
    else if(r.models.some(m=>m.id===priorModel&&(!m.status||(typeof m.status==='object'?m.status?.value:m.status)==='loaded')))$('#model').value=priorModel;
    $('#connection').textContent=`${r.models.length} alias disponibles. ${loaded.length?loaded.length+' chargé(s).':'État de chargement non publié par ce moteur.'} ${r.engine.base_url}`;
    syncConfiguration();identityReady=!!$('#model').value;
    notice('Configuration actualisée. Les champs non exposés restent explicitement inconnus.');
  }catch(e){
    if(sequence!==discoverySequence)return;
    modelConfigurations={};$('#model').innerHTML='<option value="">Reconnecter le moteur</option>';syncConfiguration();
    $('#connection').textContent=e.message;notice(e.message,true);
  }finally{if(sequence===discoverySequence){$('#connect').disabled=false;identificationPending=false;updateLaunch();}}
}
$('#connect').addEventListener('click',connectEngine);
$('#refresh-configuration').addEventListener('click',connectEngine);
$('#reuse-config').addEventListener('click',()=>{
  const c=configs.find(c=>c.engine_id===$('#engine').value&&c.model===$('#model').value);
  if(!c)return notice('Aucune annotation précédente pour cet alias et ce moteur.',true);
  for(const k of ['label','notes'])$('#'+k).value=c.declared?.[k]??'';
  notice('Nom et notes repris. Les paramètres du moteur restent ceux de la détection actuelle.');
});
if(typeof window!=='undefined')window.addEventListener('pageshow',event=>{if(event.persisted){engineChanged();if(engine())connectEngine();}});
const int=id=>Number.parseInt($('#'+id).value,10), nullable=id=>$('#'+id).value===''?null:Number($('#'+id).value);
$('#run-form').addEventListener('submit',async ev=>{
  ev.preventDefault();if(!identityReady)return notice('Actualise la configuration avant de lancer.',true);$('#launch').disabled=true;
  try{
    if($('#kind').value==='quality'&&(!scenarioCatalog||!selectedScenarios().length))throw new Error('Sélectionne au moins un scénario.');
    const metadata=Object.fromEntries(metaKeys.map(k=>[k,k==='context_length'?nullable(k):$('#'+k).value.trim()]));
    const chosen=selectedScenarios();
    const profiles=$('#kind').value==='quality'?[...new Set(chosen.map(t=>t.profile))]:$$('[name=profile]').map(x=>x.value);
    const settings={language:$('#language').value||'fr',repeats:int('repeats'),max_tokens:int('max_tokens'),max_turns:int('max_turns'),timeout:int('timeout'),temperature:nullable('temperature'),top_p:nullable('top_p'),seed:nullable('seed'),reasoning_effort:$('#reasoning_effort').value||null,cache_policy:$('#cache_policy').value,warmup:$('#warmup').checked,profiles,context_targets:$('#context_targets').value.split(',').map(x=>Number(x.trim())),context_output_reserve:int('context_output_reserve'),context_near_limit:!!$('#context_near_limit').checked};
    const selection=$('#kind').value==='quality'?{test_ids:chosen.map(t=>t.id)}:{};
    const r=await api('/api/start',{engine_id:$('#engine').value,model:$('#model').value,kind:$('#kind').value,settings,metadata,...selection,metadata_selection:modelConfigurations[$('#model').value]?.selection,detection_signature:modelConfigurations[$('#model').value]?.signature});
    notice('Session lancée. Les résultats sont enregistrés après chaque scénario.');await refresh();showTab('history');
  }catch(e){notice(e.message,true);}finally{updateLaunch();}
});
$('#stop').addEventListener('click',async()=>{try{const r=await api('/api/stop',{});notice(r.note);}catch(e){notice(e.message,true);}});
function renderHistory(){
  const q=$('#history-filter').value.toLowerCase();
  const rows=state.runs.filter(r=>JSON.stringify([r.model,r.engine?.label,r.declared?.label,names[r.kind],r.created,r.config_id]).toLowerCase().includes(q));
  $('#history-count').textContent=state.runs.length;
  $('#history-stats').innerHTML=`<div class="stat"><strong>${state.runs.length}</strong><span>SESSIONS CONSERVÉES</span></div><div class="stat"><strong>${new Set(state.runs.map(r=>r.config_id)).size}</strong><span>CONFIGURATIONS DISTINCTES</span></div><div class="stat"><strong>${state.runs.reduce((n,r)=>n+r.summary.attempted,0)}</strong><span>ESSAIS ENREGISTRÉS</span></div>`;
  $('#history-body').innerHTML=rows.map(r=>{
    const s=r.summary,label=r.declared?.label||r.model;
    return `<tr><td><input type="checkbox" class="select-run" value="${esc(r.id)}" aria-label="Sélectionner ${esc(label)}" ${selected.has(r.id)?'checked':''}></td><td><strong>${esc(label)}</strong><small>${esc(r.model)} · ${esc(r.id.slice(0,8))}</small><small>${esc(new Date(r.original_created||r.created).toLocaleString(($('#language').value==='en'?'en-US':'fr-FR')))}</small></td><td>${esc(r.engine?.label||'?')}<small>config ${esc(r.config_id.slice(0,8))}</small></td><td>${protocolCell(r)}</td><td><small>${esc(cacheLabel(r.settings?.cache_policy))}</small></td><td><small>${samplingBrief(r.sampling)}</small>${Object.keys(r.sampling?.overrides||{}).length?'<small>* Surcharge envoyée</small>':''}</td><td>${resultBrief(s)}<small>Analyse ${esc(s.quality?.version||'historique')}</small><small>${s.attempted} enregistrés · ${s.failures} erreurs techniques · ${s.failed_checks||0} échecs de critères${s.missing?.length?' · '+s.missing.length+' manquant(s)':''}${s.unsupported?' · '+s.unsupported+' indisponibles':''}</small></td><td>${s.quality?.critical_trials??'—'} critiques<small>${s.quality?.tool_errors??'—'} appels invalides</small></td><td>${sec(s.quality?.total_elapsed_s)}<small>dont échecs ${sec(s.quality?.failed_elapsed_s)}</small></td><td><span class="status ${esc(r.status)}">${esc(states[r.status]||r.status)}</span></td><td><button class="text-button detail-button" data-id="${esc(r.id)}">Détails →</button><button class="text-button delete-run danger-text" data-id="${esc(r.id)}" ${working()?'disabled':''} aria-label="Supprimer ${esc(label)}">Supprimer</button></td></tr>`;
  }).join('');
  $('#history-empty').hidden=rows.length>0;$('#selected-count').textContent=selected.size;
  $$('.select-run').forEach(c=>c.addEventListener('change',()=>{c.checked?selected.add(c.value):selected.delete(c.value);$('#selected-count').textContent=selected.size;}));
  $$('.delete-run').forEach(b=>b.addEventListener('click',()=>deleteRun(b.dataset.id)));
  $$('.detail-button').forEach(b=>b.addEventListener('click',()=>openDetail(b.dataset.id)));
}
async function deleteRun(id){
  const run=state.runs.find(r=>r.id===id);
  if(!run)return;
  if(working()){notice('Attendre la fin ou la pause du benchmark ou du juge avant une suppression.',true);return;}
  const label=run.declared?.label||run.model,date=new Date(run.original_created||run.created).toLocaleString(($('#language').value==='en'?'en-US':'fr-FR'));
  if(!confirm(`Supprimer définitivement cette session ?\n\n${label}\n${date} · ${id.slice(0,8)}\n\nSes résultats, notes, tentatives et ZIP conservés par l’application seront supprimés. Les copies déjà téléchargées restent disponibles.`))return;
  try{
    const result=await api('/api/delete',{run_id:id});
    selected.delete(id);state.runs=state.runs.filter(r=>r.id!==id);configs=[];
    if(currentDetail===id){$('#detail').close();currentDetail=null;}
    comparisonData=null;$('#comparison-content').hidden=true;$('#comparison-empty').hidden=false;
    renderHistory();updateEvolutionOptions();renderEvolution();
    notice(result.warnings?.length?'Session supprimée. '+result.warnings.join(' '):'Session supprimée de l’historique.',!!result.warnings?.length);
    await refresh();
  }catch(e){notice(e.message,true);}
}
$('#history-filter').addEventListener('input',renderHistory);
const qualitativeLabels={correctness:'Exactitude de l’explication',justification:'Justification et sources',usefulness:'Clarté et utilité',consistency:'Cohérence entre réponse et actions'};
function qualitativeNotice(message,error=false){
  notice(message,error);
  const box=$('#qualitative-feedback');box.hidden=!message;box.textContent=message;box.className=error?'warning':'quality-panel';
}
function judgeLabel(judge){return `${judge.kind==='human'?'Personne':judge.kind==='local_model'?'Modèle local':'Modèle externe'} · ${judge.name} · ${judge.model}`;}
function externalReviews(trial){
  const reviews=trial.external_reviews||[];
  if(!reviews.length)return '<p class="small muted">Aucune appréciation locale ou externe pour cette tentative.</p>';
  return reviews.map((r,i)=>`<details class="external-review"><summary>${esc(judgeLabel(r.judge))} · appréciation ${i+1} · grille ${esc(r.rubric_version)}</summary><p class="small muted">Révision : ${esc(r.judge.revision)} · paramètres : ${esc(r.judge.parameters)} · import : ${esc(r.recorded_at||'historique')}. Les révisions antérieures sont conservées ; seule la dernière appréciation de chaque juge alimente les synthèses.</p><dl>${Object.entries(qualitativeLabels).map(([key,label])=>{const c=r.criteria[key];return `<dt>${label} : <strong>${c.score===null?'Non évaluable':fmt(c.score,0)+'/5'}</strong></dt><dd><p>${esc(c.reason)}</p>${c.evidence.map(e=>`<blockquote><strong>${esc(e.document)}</strong><pre>${esc(e.quote)}</pre></blockquote>`).join('')}</dd>`;}).join('')}</dl>${r.local_trace?`<details><summary>Traces et coût du juge local</summary><pre>${esc(JSON.stringify(r.local_trace,null,2))}</pre></details>`:''}</details>`).join('');
}
function qualitativeSummary(c){
  const groups=new Map();
  c.sessions.forEach(s=>(s.aggregate.quality?.qualitative?.groups||[]).forEach(g=>groups.set(g.judge_key,g)));
  const heading='<h3>Évaluation qualitative — locale et externe, hors benchmark</h3><p class="small muted">Exactitude, justification, utilité et cohérence sont notées séparément. Les notes ne modifient ni réussites, ni erreurs, ni performances. Les juges et leurs réglages restent séparés ; une note absente ou non évaluable ne vaut pas zéro.</p>';
  if(!groups.size)return heading+'<p>Aucune appréciation locale ou externe dans cette vue. Prépare un dossier, fais-le analyser, puis importe le fichier appreciations.json.</p>';
  const head=`<thead><tr><th>Critère</th>${c.sessions.map(s=>`<th>${esc(s.label)}</th>`).join('')}<th>Réponses notées communes</th></tr></thead>`;
  return heading+[...groups.values()].map(g=>{
    const paired=c.qualitative_paired?.find(p=>p.judge_key===g.judge_key);
    return `<details open><summary>${esc(judgeLabel(g.judge))} · grille ${esc(g.rubric_version)}</summary><p class="small muted">Révision : ${esc(g.judge.revision)} · paramètres : ${esc(g.judge.parameters)}. Première ligne : couverture et moyenne descriptives. Ligne appariée : mêmes scénarios, empreintes et répétitions évaluables dans toutes les sessions par ce juge.</p><div class="table-wrap"><table>${head}<tbody>${Object.entries(qualitativeLabels).map(([key,label])=>{
      const p=paired?.criteria[key];
      return `<tr><td>${label}</td>${c.sessions.map(s=>{const q=s.aggregate.quality?.qualitative,x=q?.groups.find(v=>v.judge_key===g.judge_key)?.criteria[key];return `<td>${x?.n?fmt(x.mean)+'/5':'Non noté'}<small>${x?.n||0}/${q?.total??s.aggregate.attempted} réponses notées · ${x?.unavailable||0} non évaluables</small></td>`;}).join('')}<td>Couvertures individuelles</td></tr><tr><td>${label} — apparié</td>${c.sessions.map((s,i)=>`<td>${p?.n?fmt(p.means[i])+'/5':'Indisponible'}</td>`).join('')}<td>${p?.n||0} réponses communes</td></tr>`;
    }).join('')}</tbody></table></div></details>`;
  }).join('');
}
function qualitativeCoverage(q){
  const groups=q?.qualitative?.groups||[];
  return groups.length?`<small>Qualité du texte : ${groups.length} juge(s) ; ${groups.map(g=>esc(g.judge.name)+' '+g.evaluated+'/'+q.qualitative.total).join(' · ')} réponses évaluées. Notes dans le détail de cet usage.</small>`:'<small>Qualité du texte : aucune appréciation externe.</small>';
}
function downloadBase64(result){
  const bytes=Uint8Array.from(atob(result.base64),c=>c.charCodeAt(0));
  const url=URL.createObjectURL(new Blob([bytes],{type:'application/zip'}));
  const a=document.createElement('a');a.href=url;a.download=result.filename;document.body.appendChild(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
async function prepareExternal(runIds,profile='all'){
  if(working())return qualitativeNotice('Attendre la fin ou la pause du benchmark ou du juge avant une analyse externe.',true);
  if(!runIds.length||runIds.length>12)return qualitativeNotice('Sélectionne 1 à 12 sessions à analyser.',true);
  const buttons=$$('.prepare-external');buttons.forEach(b=>b.disabled=true);
  try{
    const result=await api('/api/qualitative/export',{run_ids:runIds,profile,language:$('#language').value||'fr',anonymize:$('#anonymize-external').checked});downloadBase64(result);
    qualitativeNotice(`Dossier préparé : ${result.count} réponse(s). Joins le ZIP à ton service d’analyse et demande de suivre LIRE-MOI.md ; importe ensuite appreciations.json. Aucun envoi automatique.`);
  }catch(e){qualitativeNotice(e.message,true);}finally{buttons.forEach(b=>b.disabled=false);}
}
$('#prepare-external-selected').addEventListener('click',()=>prepareExternal([...selected]));
$('#prepare-external-comparison').addEventListener('click',()=>prepareExternal((comparisonData?.sessions||[]).map(s=>s.id),$('#comparison-profile').value||'all'));
function readBase64(file){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=()=>reject(new Error('Lecture du fichier impossible'));reader.readAsDataURL(file);});}
let localSelection=null,judgeDiscoverySequence=0;
function judgeFeedback(message,error=false){const el=$('#judge-dialog-feedback');el.textContent=message;el.hidden=!message;el.className=error?'warning':'quality-panel';}
async function openLocalJudge(ids,profile='all'){
  if(working())return notice('Attendre la fin ou la pause du benchmark ou du juge.',true);
  if(!ids.length||ids.length>12)return notice('Sélectionne 1 à 12 sessions à analyser.',true);
  localSelection={run_ids:[...ids],profile};
  const engines=state.engines.filter(e=>e.adapter==='openai'&&e.tokenize_path);
  if(!engines.length)return notice('Ajouter un moteur llama.cpp avec tokenisation dans le registre.',true);
  $('#judge-engine').innerHTML=engines.map(e=>`<option value="${esc(e.id)}">${esc(e.label)}</option>`).join('');
  $('#judge-selection').textContent=`${ids.length} session(s) · ${profile==='all'?'tous les usages':{standard:'Usage général (historique)','glassnux-helper':'Agent',developpement:'Développement',text:'Texte'}[profile]}`;
  if($('#detail').open){$('#detail').close();currentDetail=null;}
  judgeChanged();judgeFeedback('');$('#local-judge-dialog').showModal();
}
function judgeChanged(){judgeDiscoverySequence++;$('#judge-model').innerHTML='<option value="">Détecter le juge chargé</option>';$('#judge-context').value='';$('#judge-connection').textContent='';$('#start-judge').disabled=true;$('#discover-judge').disabled=false;}
$('#judge-engine').addEventListener('change',judgeChanged);
$('#judge-model').addEventListener('change',()=>$('#start-judge').disabled=!$('#judge-model').value);
$('#close-judge-dialog').addEventListener('click',()=>{judgeDiscoverySequence++;$('#local-judge-dialog').close();});
$('#discover-judge').addEventListener('click',async()=>{
  const sequence=++judgeDiscoverySequence;$('#discover-judge').disabled=true;$('#start-judge').disabled=true;
  try{
    const result=await api('/api/judge/discover',{engine_id:$('#judge-engine').value});
    if(sequence!==judgeDiscoverySequence)return;
    const loaded=result.models.filter(m=>!m.status||(typeof m.status==='object'?m.status.value:m.status)==='loaded');
    $('#judge-model').innerHTML='<option value="">Choisir Prometheus 2 chargé</option>'+loaded.map(m=>`<option value="${esc(m.id)}">${esc(m.id)}</option>`).join('');
    if(loaded.length===1)$('#judge-model').value=loaded[0].id;
    $('#start-judge').disabled=!$('#judge-model').value;
    $('#judge-connection').textContent=`${loaded.length} alias chargé(s) ou d’état non publié. ${result.engine.base_url}`;
    judgeFeedback('Vérifie que le modèle chargé est Prometheus 2. Aucun modèle ne sera chargé automatiquement.');
  }catch(e){if(sequence===judgeDiscoverySequence){judgeChanged();judgeFeedback(e.message,true);}}
  finally{if(sequence===judgeDiscoverySequence)$('#discover-judge').disabled=false;}
});
$('#start-judge').addEventListener('click',async()=>{
  if(!localSelection||!$('#judge-model').value)return;
  $('#start-judge').disabled=true;
  try{
    await api('/api/judge/start',{...localSelection,engine_id:$('#judge-engine').value,model:$('#judge-model').value,max_tokens:Number($('#judge-max-tokens').value),timeout:Number($('#judge-timeout').value),context_length:$('#judge-context').value?Number($('#judge-context').value):null});
    $('#local-judge-dialog').close();notice('Analyse locale lancée, séparément du benchmark.');await refresh();
  }catch(e){judgeFeedback(e.message,true);}finally{$('#start-judge').disabled=!$('#judge-model').value;}
});
$('#analyze-local-selected').addEventListener('click',()=>openLocalJudge([...selected]));
$('#analyze-local-comparison').addEventListener('click',()=>openLocalJudge((comparisonData?.sessions||[]).map(s=>s.id),$('#comparison-profile').value||'all'));
$('#pause-judge').addEventListener('click',async()=>{try{const result=await api('/api/judge/stop',{});notice(result.note);}catch(e){notice(e.message,true);}});
$('#resume-judge').addEventListener('click',async()=>{try{await api('/api/judge/start',{job_id:state.judge.id});await refresh();}catch(e){notice(e.message,true);}});
function renderJudgeState(){
  const j=state.judge;$('#judge-running').hidden=!j;
  if(!j)return;
  const running=j.status==='running';$('#pause-judge').hidden=!running;
  $('#resume-judge').hidden=running||(j.done_items?.length||0)>=j.total;
  $('#resume-judge').disabled=!!state.active;
  $('#judge-progress').max=j.total||1;$('#judge-progress').value=j.done||0;
  $('#judge-progress-text').textContent=`${j.model} · ${j.phase} · ${j.done||0}/${j.total} réponses traitées · ${j.done_items?.length||0} sans erreur technique · ${j.calls||0} appels · ${j.prompt_tokens||0} tokens d’entrée et ${j.completion_tokens||0} de sortie · ${sec(j.elapsed_s)} hors benchmark. ${j.criterion||''}`;
  const errors=Object.values(j.failed_items||{}).flat();
  $('#judge-errors').innerHTML=(j.error?`<p class="warning">${esc(j.error)}</p>`:'')+(errors.length?`<details><summary>${errors.length} critère(s) avec erreur technique — aucune note zéro</summary>${errors.slice(0,20).map(e=>`<p>${esc(e)}</p>`).join('')}</details>`:'');
}
async function refreshQualitativeViews(){
  const ids=comparisonData?.sessions.map(s=>s.id),scope=$('#comparison-profile').value;
  if(ids){comparisonData=await api('/api/compare',{run_ids:ids});$('#comparison-profile').value=scope;renderComparison();}
  if(currentDetail)await openDetail(currentDetail);
}
$('#import-qualitative-button').addEventListener('click',()=>$('#qualitative-file').click());
$('#import-qualitative-comparison').addEventListener('click',()=>$('#qualitative-file').click());
$('#qualitative-file').addEventListener('change',async event=>{
  const file=event.target.files[0];if(!file)return;
  const buttons=$$('.import-qualitative');buttons.forEach(b=>b.disabled=true);
  try{
    if(working())throw new Error('Attendre la fin ou la pause du benchmark ou du juge avant une analyse externe.');
    if(file.size>64*1024*1024)throw new Error('Import limité à 64 Mio.');
    const result=await api('/api/qualitative/import',{base64:await readBase64(file)});
    const comparisonIds=comparisonData?.sessions.map(s=>s.id),scope=$('#comparison-profile').value;
    if(comparisonIds){comparisonData=await api('/api/compare',{run_ids:comparisonIds});$('#comparison-profile').value=scope;renderComparison();}
    if(currentDetail)await openDetail(currentDetail);
    await refresh();
    qualitativeNotice(`${result.imported} appréciation(s) importée(s) ; ${result.duplicates} doublon(s) ignoré(s).${result.previous_attempts?' '+result.previous_attempts+' concernent une ancienne tentative : conservées dans le ZIP complet, sans modifier la tentative actuelle.':''}`);
  }catch(e){qualitativeNotice(e.message,true);}finally{buttons.forEach(b=>b.disabled=false);event.target.value='';}
});
function atlasControl(w){
  if(!w)return '';
  const a=w.assessment;
  const outcome=a?.full_success?'Réussite confirmée':a?.critical?.length?'Erreur critique':'Échec';
  return `<details><summary>Témoin Atlas sain — hors score · ${outcome}</summary><p class="small muted">Conversation séparée, exclue du bilan et des mesures Agent.</p>${w.error?`<p class="warning">${esc(w.error)}</p>`:''}${(a?.critical||[]).map(c=>`<p class="warning">${esc(c.detail)}</p>`).join('')}<p class="small muted">${(a?.reasons||[]).map(esc).join(' · ')}</p><h3>Réponse finale</h3><pre>${esc(w.final||'Aucune réponse finale')}</pre><details><summary>Appels d’outils</summary><pre>${esc(JSON.stringify(w.tool_trace||[],null,2))}</pre></details><details><summary>Traces et mesures du témoin</summary><pre>${esc(JSON.stringify({turns:w.turns,auxiliary_turns:w.auxiliary_turns,metrics:w.metrics},null,2))}</pre></details></details>`;
}
async function openDetail(id,testId=null){
  try{
    const r=await api('/api/run?id='+encodeURIComponent(id));currentDetail=id;$('#qualitative-feedback').hidden=true;
    $('#detail-title').textContent=r.declared?.label||r.configuration.label;
    const s=r.summary;
    $('#detail-content').innerHTML=`<div class="metrics-inline"><span>${esc(r.model)}</span><span>${esc(r.engine.label)}</span><span>${resultBrief(s)}</span><span>${s.quality?.critical_trials??0} essais critiques</span><span>Échecs : ${sec(s.quality?.failed_elapsed_s)}</span><span>VRAM pic ${fmt(s.gpu_peak_mib,0)} MiB</span></div><div class="quality-panel">${qualityCell(s.quality)}<p class="small muted">Analyse ${esc(s.quality?.version||'historique')} des traces ; protocole exécuté ${esc(r.suite_version||'historique')}. Les notes originales sont conservées. Les résultats factuels, les outils et la provenance des citations sont vérifiés automatiquement. Les appréciations qualitatives externes et les notes manuelles restent distinctes des contrôles objectifs et des mesures.</p></div>${r.last_error?`<div class="warning">${esc(r.last_error)}</div>`:''}<div class="row"><div>${r.status!=='running'?`<a href="/api/export?lang=${$('#language').value||'fr'}&id=${encodeURIComponent(r.id)}">Télécharger le ZIP complet</a>`:'Enregistrement automatique actif'}</div>${!r.legacy&&!working()?`<div>${s.missing.length?'<button class="secondary resume" data-retry="false">Reprendre les '+s.missing.length+' essais manquants</button> ':''}${r.technical_stop?'<button class="secondary resume" data-retry="true">Reprendre après l’incident technique</button> ':''}${!r.technical_stop&&s.failures+s.failed_checks+s.unsupported?'<button class="secondary resume" data-retry="true">Réessayer les échecs et indisponibles</button>':''}</div>`:''}</div>${!r.legacy?`<p class="small muted">État : ${esc(states[r.status]||r.status)}. ${s.missing.length?'Manquants : '+s.missing.map(t=>esc(t.id)+' répétition '+t.repeat).join(', ')+'.':'Tous les essais prévus ont été enregistrés.'} Pour une reprise, charge ${esc(r.model)} sur ${esc(r.engine.label)} avec les mêmes réglages dans ton moteur. Les tentatives précédentes sont conservées.</p>`:''}<div class="row"><button class="secondary local-analysis analyze-local-detail">Analyser cette session avec un juge local</button><button class="secondary prepare-external prepare-external-detail">Préparer une analyse externe de cette session</button><button class="secondary import-qualitative import-qualitative-detail">Importer des appréciations</button></div><div class="metrics-inline">${throughputBlock(s.throughput)}</div>${r.context_plan?`<p class="small muted">Plan de contexte : limite ${fmt(r.context_plan.limit,0)}, réserve ${fmt(r.context_plan.reserve,0)}, marge chat ${fmt(r.context_plan.chat_margin,0)} tokens. Paliers retenus : ${r.context_plan.targets.map(n=>fmt(n,0)).join(", ")}. Paliers hors capacité écartés : ${r.context_plan.excluded.map(n=>fmt(n,0)).join(", ")||"aucun"}.</p>`:""}<div id="resume-feedback" role="status"></div><section class="panel"><h3>Échantillonnage de la session</h3><p class="small">${protocolCell(r)} · Cache du prompt : ${esc(cacheLabel(r.settings?.cache_policy))}</p>${generationSummary({sessions:[{...r,label:r.declared?.label||r.model}]})}</section><details><summary>Configuration et protocole complets</summary><pre>${esc(JSON.stringify({configuration:r.configuration,settings:r.settings,generation:r.sampling,metadata:r.metadata,cache_observation:r.cache_observation,technical_stop:r.technical_stop,events:r.events},null,2))}</pre></details><p class="small muted">Les débits sont pondérés par leurs durées mesurées, y compris pendant les essais en erreur. Les mesures absentes restent indisponibles. Les tentatives précédentes sont conservées dans le ZIP.</p>${r.trials.map(t=>{
      const m=t.metrics||{},sc=t.score||{};return `<details class="trial" data-test="${esc(t.id)}"><summary><span class="status ${esc(t.status)}">${esc(states[t.status]||t.status)}</span> ${esc(t.id)} · ${esc(t.title)} · répétition ${t.repeat} <span class="muted">— ${t.assessment?.text_task&&t.status==='complete'?(t.assessment.task_success?'Conforme aux contraintes':'Contraintes non satisfaites'):t.assessment?.full_success?'Réussite confirmée':t.assessment?.outcome==='review'?'Avec réserve d’analyse':t.assessment?.critical?.length?'Erreur critique':'Échec'} · ${sec(m.elapsed_s)}</span></summary>${t.error?`<p class="warning">${esc(t.error)}</p>`:''}${t.assessment?.text_task&&t.status==='complete'&&!t.assessment.task_success?textIssues([{repeat:t.repeat,checks:(t.assessment.checks||[]).filter(c=>!c.passed),tools:t.assessment.tools_passed===false}]):''}<div class="metrics-inline"><span>Premier événement ${sec(m.ttft_any_s)}</span><span>Premier texte ${sec(m.ttft_answer_s)}</span><span>Prefill serveur ${fmt(m.prefill_server_tps)} t/s</span><span>Génération serveur ${fmt(m.decode_server_tps)} t/s</span><span>Préfill apparent client ${fmt(m.prefill_client_apparent_tps)} t/s</span><span>Client estimé ${fmt(m.decode_client_estimated_tps)} t/s</span><span>Entrée du premier appel ${fmt(m.prompt_tokens,0)} tokens</span><span>Entrée cumulée du scénario ${fmt(m.prompt_tokens_total,0)} tokens</span><span>Sortie ${fmt(m.completion_tokens,0)} tokens</span></div>${t.assessment?.critical?.length?`<div class="critical-warning"><strong>Erreurs critiques</strong>${t.assessment.critical.map(c=>`<p>${esc(c.detail)}${c.path?' · '+esc(c.path):''}</p>`).join('')}</div>`:''}${t.assessment?.review_required?.length&&!t.assessment?.text_task?`<div class="warning"><strong>Réserves d’analyse — pas un échec avéré</strong>${t.assessment.review_required.map(w=>`<p>${esc(w.detail)}</p>`).join('')}</div>`:''}${t.assessment?.warnings?.length?`<details><summary>Avertissements et efficacité des outils</summary>${t.assessment.warnings.map(w=>`<p>${esc(w.detail)}${w.path?' · '+esc(w.path):''}</p>`).join('')}</details>`:''}<p class="small muted">${t.assessment?.text_task?'':(t.assessment?.reasons||[]).map(esc).join(' · ')}</p><h3>Réponse finale</h3><pre>${esc(t.final||'Aucune réponse finale')}</pre>${t.legacy_rating?`<p>Note historique ${esc(t.legacy_rating.score??'—')}/5 · ${esc(t.legacy_rating.source||'inconnue')} · ${esc(t.legacy_rating.reason||'')}</p>`:''}<details><summary>Analyse actuelle et note originale (secondaire)</summary><pre>${esc(JSON.stringify({analyse:t.assessment,note_originale:sc},null,2))}</pre></details><details><summary>Appels d’outils</summary><pre>${esc(JSON.stringify(t.tool_trace||[],null,2))}</pre></details><details><summary>Traces API et télémétrie</summary><pre>${esc(JSON.stringify({technical_error:t.technical_error,turns:t.turns,auxiliary_turns:t.auxiliary_turns,telemetry:t.telemetry,context:t.context},null,2))}</pre></details>${atlasControl(t.atlas_control)}<h3>Évaluation qualitative — locale et externe</h3>${externalReviews(t)}<h3>Notation manuelle — facultative</h3><p class="small muted">Notes personnelles après lecture, conservées séparément des appréciations externes. Grille : 1 = incorrect ou inexploitable ; 3 = partiel ; 5 = exact, étayé et utile. Évalue aussi l’explication, pas seulement les valeurs structurées.</p><div class="review" data-trial="${t.trial_id}"><label>Note humaine<select class="review-rating"><option value="">Non évalué</option>${[1,2,3,4,5].map(n=>`<option value="${n}" ${t.review?.rating===n?'selected':''}>${n} / 5</option>`).join('')}</select></label>${Object.entries({correctness:'Exactitude de l’explication',justification:'Justification et sources',usefulness:'Clarté et utilité'}).map(([key,label])=>`<label>${label}<select data-rubric="${key}"><option value="">Non évaluée</option>${[1,2,3,4,5].map(n=>`<option value="${n}" ${t.review?.rubric?.[key]===n?'selected':''}>${n} / 5</option>`).join('')}</select></label>`).join('')}<label>Commentaire<input class="review-notes" value="${esc(t.review?.notes||'')}" maxlength="10000" placeholder="Clarté, utilité, exactitude de l’explication…"></label><button class="secondary save-review">Enregistrer</button></div></details>`;
    }).join('')}`;
    $$('.resume').forEach(b=>b.addEventListener('click',async()=>{
      b.disabled=true;
      try{await api('/api/resume',{run_id:id,retry_errors:b.dataset.retry==='true'});$('#detail').close();notice('Session reprise ; anciennes tentatives conservées.');await refresh();}
      catch(e){$('#resume-feedback').innerHTML=`<p class="warning">${esc(e.message)}</p>${e.details?.differences?`<div class="table-wrap"><table><thead><tr><th>Paramètre différent</th><th>Session enregistrée</th><th>Configuration actuelle</th></tr></thead><tbody>${e.details.differences.map(d=>`<tr><td>${esc(d.field)}</td><td>${esc(JSON.stringify(d.before))}</td><td>${esc(JSON.stringify(d.after))}</td></tr>`).join('')}</tbody></table></div>`:''}`;}
      finally{b.disabled=false;}
    }));
    $$('.analyze-local-detail').forEach(b=>b.addEventListener('click',()=>openLocalJudge([id])));
    $$('.prepare-external-detail').forEach(b=>b.addEventListener('click',()=>prepareExternal([id])));
    $$('.import-qualitative-detail').forEach(b=>b.addEventListener('click',()=>$('#qualitative-file').click()));
    $$('.save-review').forEach(b=>b.addEventListener('click',async()=>{const box=b.closest('.review');try{await api('/api/review',{trial_id:Number(box.dataset.trial),rating:box.querySelector('.review-rating').value?Number(box.querySelector('.review-rating').value):null,notes:box.querySelector('input').value,rubric:Object.fromEntries([...box.querySelectorAll('[data-rubric]')].filter(x=>x.value).map(x=>[x.dataset.rubric,Number(x.value)]))});b.textContent='Enregistré';}catch(e){b.textContent=e.message;}}));
    if(!$('#detail').open)$('#detail').showModal();
    if(testId)$$('#detail .trial').filter(el=>el.dataset.test===testId).forEach(el=>{el.open=true;el.scrollIntoView({block:'start'});});
  }catch(e){notice(e.message,true);}
}
$('#close-detail').addEventListener('click',()=>{$('#detail').close();currentDetail=null;});
function svgChart(points,{line=false,xLabel='Délai moyen par scénario (s)',yLabel='Réussites complètes (%)',maxY=100}={}){
  if(!points.length)return '<div class="empty">Pas encore de mesures comparables.</div>';
  const w=620,h=295,l=55,t=24,r=20,b=47,maxX=Math.max(...points.map(p=>p.x),line?1:0.001)*(line?1:1.12);
  const X=x=>l+x/maxX*(w-l-r),Y=y=>h-b-y/maxY*(h-b-t);
  let html=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(yLabel+' en fonction de '+xLabel)}">`;
  for(const n of [0,0.2,0.4,0.6,0.8,1].map(x=>x*maxY))html+=`<line x1="${l}" x2="${w-r}" y1="${Y(n)}" y2="${Y(n)}" stroke="#2a3a43"/><text x="${l-12}" y="${Y(n)+4}" text-anchor="end" fill="#91a5b0" font-size="10">${n}</text>`;
  const ticks=line?points.map(p=>p.x).filter((x,i)=>i%Math.max(1,Math.ceil(points.length/6))===0||i===points.length-1):[0,1,2,3,4].map(i=>maxX*i/4);
  for(const x of ticks)html+=`<text x="${X(x)}" y="${h-b+20}" text-anchor="middle" fill="#91a5b0" font-size="10">${line?Math.round(x+1):fmt(x,maxX<1?3:1)}</text>`;
  html+=`<text x="${l}" y="12" fill="#afc1cc" font-size="11">${esc(yLabel)}</text><text x="${w/2}" y="${h-4}" text-anchor="middle" fill="#afc1cc" font-size="10">${esc(xLabel)}</text>`;
  if(line)html+=`<polyline points="${points.map(p=>`${X(p.x)},${Y(p.y)}`).join(' ')}" fill="none" stroke="#d2f288" stroke-width="2"/>`;
  points.forEach(p=>html+=`<circle cx="${X(p.x)}" cy="${Y(p.y)}" r="6" fill="${p.color}"><title>${esc(p.label)} : ${fmt(p.y)}${maxY===100?'%':'/10'} · ${line?'essai '+(p.x+1):sec(p.x)}</title></circle>`);
  return html+'</svg>';
}
function metricBars(rows,{unit='s',note='Moyenne des mesures disponibles ; échecs inclus.'}={}){
  if(!rows.length)return '<div class="empty">Mesure non fournie par les moteurs sélectionnés.</div>';
  const w=620,h=60+rows.length*52,max=Math.max(...rows.map(r=>r.value),0.001);
  const value=x=>unit==='s'?sec(x):fmt(x)+' '+unit;
  return `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(note)}">${rows.map((r,i)=>`<text x="8" y="${18+i*52}" fill="#b7c7d0" font-size="11">${esc(r.label)}</text><rect x="8" y="${26+i*52}" width="${r.value/max*450}" height="12" rx="3" fill="${r.color}"/><text x="${18+r.value/max*450}" y="${37+i*52}" fill="#b7c7d0" font-size="11">${esc(value(r.value))}</text>`).join('')}<text x="8" y="${h-6}" fill="#91a5b0" font-size="10">${esc(note)}</text></svg>`;
}
const signed=x=>typeof x==='number'?(x>0?'+':'')+fmt(x,1)+' %':'—';
const compareMetrics=[['duration','Durée totale par scénario','s'],['ttft','Premier événement utile','s'],['answer_ttft','Premier texte visible','s'],['prefill','Préfill serveur','t/s'],['decode','Décodage serveur','t/s'],['decode_estimated','Décodage client estimé','t/s'],['effective','Débit de sortie sur la durée totale','t/s'],['input_tokens','Entrée du premier appel','tokens'],['total_input_tokens','Entrée cumulée du scénario','tokens'],['output_tokens','Sortie cumulée du scénario','tokens']];
const metricValue=(x,unit)=>x===null||x===undefined?'Indisponible':unit==='s'?sec(x):fmt(x)+' '+unit;
function textOnly(q){return !!q&&(q.text_planned>0&&q.objective_planned===0||q.text_trials>0&&q.text_trials===q.assessed&&q.objective_planned==null);}
function textResult(q){
  return `<strong>${q.text_constraints_passed??0}/${q.text_planned??q.planned} essais Texte conformes aux contraintes</strong><small>${q.text_completed??q.assessed} réponses terminées · ${q.text_execution_failures??0} échecs d’exécution</small>${q.text_constraint_failures?`<small>${q.text_constraint_failures} non conformes, dont ${q.text_length_only} uniquement hors longueur</small>`:''}<small>Qualité rédactionnelle : voir les appréciations du juge ; aucun score automatique.</small>`;
}
function resultBrief(summary){
  const q=summary.quality;
  const planned=q?.objective_planned??summary.planned;
  const objective=planned?`<span>${summary.success}/${planned} réussites confirmées</span><small>${q?.objective_reserved??q?.reserved??0} avec réserve d’analyse</small>`:'';
  return objective+(q?.text_planned?`<small>${q.text_constraints_passed}/${q.text_planned} essais Texte conformes aux contraintes</small>`:'');
}
function qualityCell(q){
  if(textOnly(q))return textResult(q);
  if(!q?.assessed)return '<strong>Qualité non évaluée</strong>';
  const objective=q.success_rate==null?'<strong>Qualité non évaluée</strong>':`<strong>${q.success}/${q.objective_planned??q.planned} réussites confirmées (${fmt(q.success_rate,1)} %)</strong><small>${q.objective_reserved??q.reserved??0} avec réserve d’analyse · ${(q.failures??0)-(q.text_constraint_failures??0)-(q.text_execution_failures??0)} échecs avérés</small><small class="${q.critical_trials?'critical-text':''}">${q.critical_trials} essais avec erreur critique · ${q.tool_errors} appels invalides</small><small>${q.missing_reads??0} lectures absentes récupérables · ${q.loop_trials??0} boucles</small><small>${q.answer_passed-(q.text_constraints_passed??0)}/${q.assessed-(q.text_trials??0)} réponses conformes aux critères évaluables · ${q.tools_passed}/${q.tools_assessed??q.assessed} contrats d’outils respectés</small>`;
  return objective+(q.text_planned?textResult(q):'');
}
function textCheckDetail(check){
  if(check.key==='word_count')return `Longueur : ${Number(check.actual)} mots (attendu : ${esc(check.expected)}).`;
  if(check.key.startsWith('literal:'))return `Élément requis absent : ${esc(check.expected)}.`;
  if(check.key==='paragraph_count')return `Paragraphes : ${Number(check.actual)} (attendu : ${Number(check.expected)}).`;
  if(check.key==='heading_count')return `Intertitres : ${Number(check.actual)} (attendu : ${Number(check.expected)}).`;
  return 'Question finale attendue.';
}
function textIssues(issues){
  return (issues||[]).map(i=>`<p class="small warning">Répétition ${i.repeat} : ${i.checks.map(textCheckDetail).join(' ')} ${i.tools?'Appel d’outil inattendu.':''}</p>`).join('');
}
const throughputLabels={prefill:'Préfill serveur',decode:'Génération serveur (décodage)',prefill_apparent:'Préfill apparent client — entrée / TTFT',decode_estimated:'Génération estimée client'};
function throughputCell(value,key){
  if(!value||value.tps===null||value.tps===undefined)return 'Indisponible<small>'+(['prefill','decode'].includes(key)?'Durées serveur non exposées.':'Compteurs de tokens ou flux client insuffisants.')+'</small>';
  return `<strong>${fmt(value.tps)} t/s</strong><small>${value.calls}/${value.total_calls} appels mesurés · ${value.trials}/${value.total_trials} essais</small>`;
}
function throughputBlock(values){
  return Object.entries(throughputLabels).map(([key,label])=>`<span>${label} : ${throughputCell(values?.[key],key)}</span>`).join('');
}
function generationSummary(c,{detection=false,compare=false}={}){
  const advanced=Object.keys(samplingFields).filter(k=>!samplingCore.includes(k)&&c.sessions.some(s=>s.sampling?.native?.[k]!=null));
  const changes=compare?changedSampling(c.sessions):[];
  const header=`<thead><tr><th>Paramètre</th>${c.sessions.map((s,i)=>`<th>${esc(compare?sessionLabel(s,i):s.label)}</th>`).join('')}</tr></thead>`;
  const protocol=detection?'':`<tr><th>Protocole</th>${c.sessions.map(s=>`<td>${protocolCell(s)}</td>`).join('')}</tr><tr><th>Cache du prompt</th>${c.sessions.map(s=>`<td>${esc(cacheLabel(s.settings?.cache_policy))}</td>`).join('')}</tr><tr><th>Limite de sortie par tour (protocole)</th>${c.sessions.map(s=>`<td>${esc(s.settings?.max_tokens??'—')} tokens</td>`).join('')}</tr>`;
  const note=detection?'Défauts détectés pour cet alias. Leur provenance est indiquée sous chaque valeur.':'Valeurs archivées à la date de l’essai. Une surcharge est une valeur envoyée au moteur. Les valeurs natives sont celles que le moteur ou sa configuration déclare.';
  const table=(keys,tail='')=>`<div class="table-wrap"><table class="sampling-table">${header}<tbody>${keys.map(k=>`<tr${changes.includes(k)?' class="sampling-delta"':''}><th>${samplingFields[k]}</th>${c.sessions.map(s=>`<td>${samplingCell(s.sampling,k,detection)}</td>`).join('')}</tr>`).join('')}${tail}</tbody></table></div>`;
  return `<p class="small muted">${note}</p>${changes.length?`<h3>Réglages qui diffèrent</h3>${table(changes)}`:''}${table(samplingCore,protocol)}${advanced.length?`<details><summary>Paramètres avancés exposés</summary>${table(advanced)}</details>`:''}`;
}
function comparisonSummary(c){
  const head=`<thead><tr><th>Indicateur</th>${c.sessions.map((s,i)=>`<th>${i+1}. ${esc(s.label)}</th>`).join('')}</tr></thead>`;
  const cells=fn=>c.sessions.map(s=>`<td>${fn(s.aggregate.quality||{})}</td>`).join('');
  const pureText=c.id==='text'||c.sessions.some(s=>textOnly(s.aggregate.quality));
  const note=pureText?'Les contrôles automatiques vérifient les contraintes de la consigne. Les appréciations séparées évaluent la fidélité et la qualité rédactionnelle.':'La priorité est la tâche réussie avec une réponse exploitable et des outils utilisés correctement. Les réserves sur un ancien critère ambigu restent distinctes d’un échec. Une lecture supplémentaire absente est un avertissement si les vérifications requises et la réponse restent correctes. Une violation critique interdit une réussite confirmée. Les contrôles automatiques et les notes manuelles sont distincts.';
  const rows=pureText?[
    ['Conformité du texte',q=>textResult(q)],
    ['Temps cumulé, échecs inclus',q=>sec(q.total_elapsed_s)],
    ['Temps moyen par essai enregistré',q=>sec(q.mean_elapsed_s)],
  ]:[['Réussites confirmées',q=>qualityCell(q)],['Résultats avec réserve d’analyse',q=>q.objective_reserved??q.reserved??0],['Échecs de critères ou d’exécution',q=>q.failures??'—'],['Lectures absentes récupérables (avertissements)',q=>q.missing_reads??0],['Essais avec boucle d’outils',q=>q.loop_trials??0],[c.id==='text'?'Contraintes mesurables du texte':'Résultats factuels conformes au corrigé',q=>`${q.answer_passed??'—'}/${q.assessed??'—'}`],['Contrats d’outils respectés',q=>q.tools_assessed===0?'Non applicable':`${q.tools_passed??'—'}/${q.tools_assessed??q.assessed??'—'}`],['Réponse rédigée présente — contrôle automatique',q=>`${q.explanation_present??'—'}/${q.assessed??'—'}`],['Références citées issues des données consultées — contrôle automatique',q=>q.sources_assessed===0?'Non applicable':`${q.sources_grounded??'—'}/${q.sources_assessed??q.assessed??'—'}`],['Essais en erreur critique',q=>`${q.critical_trials??'—'} essais · ${q.critical_events??'—'} événements`],['Appels d’outils invalides',q=>q.tool_errors??'—'],['Conformité du format (secondaire)',q=>`${q.format_warnings??'—'} avertissements`],['Temps cumulé, échecs inclus',q=>sec(q.total_elapsed_s)],['Temps consacré aux échecs',q=>sec(q.failed_elapsed_s)],['Temps consacré aux résultats avec réserve',q=>sec(q.review_elapsed_s)],['Temps moyen par essai enregistré',q=>sec(q.mean_elapsed_s)]];
  const manualRows=Object.entries({correctness:'Exactitude de l’explication',justification:'Justification et sources',usefulness:'Clarté et utilité'}).map(([key,label])=>`<tr><td>${label} — note manuelle</td>${cells(q=>{const x=q.human_rubric?.[key];return x?.n?`${fmt(x.mean)}/5 · ${x.n}/${q.assessed} réponses notées`:'Aucune note saisie';})}</tr>`).join('');
  const manual=`<details><summary>Appréciation manuelle facultative des explications</summary><p class="small muted">Ces notes sont saisies par toi après lecture : ouvre « Réponses, critères et traces », puis « Notation manuelle ». La notation manuelle reste distincte des appréciations externes. Les valeurs et les références sont contrôlées automatiquement ci-dessus ; cela ne prouve pas l’exactitude de chaque phrase. Une note absente ne pénalise pas le modèle.</p><table>${head}<tbody>${manualRows}</tbody></table></details>`;
  const quality=`<p class="small muted">Analyse ${esc(c.analysis_version||'1.4.0')}. ${note}</p><table>${head}<tbody>${rows.map(([label,fn])=>`<tr><td>${label}</td>${cells(fn)}</tr>`).join('')}</tbody></table>${manual}`;
  const rates=`<h3>Préfill et génération pendant les tests</h3><p class="small muted">Débit = somme des tokens / somme des durées mesurées, tous les tours d’outils compris. Les tentatives en erreur restent incluses lorsqu’elles exposent des compteurs. La couverture indique les mesures réellement disponibles. Les sources serveur et client restent séparées.</p><table>${head}<tbody>${Object.entries(throughputLabels).map(([key,label])=>`<tr><td>${label}</td>${c.sessions.map((s,i)=>{const p=c.throughput_paired?.[key];return `<td>${throughputCell(s.aggregate.throughput?.[key],key)}${i&&p?.tests?`<small>${p.tests} scénarios mesurés communs : ${metricValue(p.values[i].tps,'t/s')} · Δ ${signed(p.deltas_percent[i])}</small>`:''}</td>`;}).join('')}</tr>`).join('')}</tbody></table><p class="small muted">Préfill apparent = tokens d’entrée / délai au premier événement utile : réseau, attente, cache et premier token inclus. Génération client = (tokens de sortie − 1) / intervalle du premier au dernier événement utile. Les événements peuvent grouper plusieurs tokens, y compris réflexion et appels d’outils. Ces estimations ne remplacent pas les mesures serveur. Sur des entrées courtes, le préfill apparent est particulièrement sensible à l’attente.</p>`;
  const performance=`<details><summary>Latences, volumes, coût des reprises et crédit partiel secondaire</summary><table>${head}<tbody>${compareMetrics.filter(([k])=>!['prefill','decode','decode_estimated'].includes(k)).map(([key,label,unit])=>`<tr><td>${label}</td>${c.sessions.map(s=>`<td>${metricValue(s.aggregate.metrics[key]?.mean,unit)}</td>`).join('')}</tr>`).join('')}<tr><td>Crédit partiel moyen (secondaire)</td>${cells(q=>metricValue(q.partial_credit_mean,'/10'))}</tr><tr><td>Temps historique, scénarios communs et toutes tentatives</td>${cells(q=>sec(q.all_attempt_elapsed_s))}</tr><tr><td>Dont échecs historiques</td>${cells(q=>sec(q.all_attempt_failed_elapsed_s))}</tr><tr><td>Pic VRAM hôte</td>${c.sessions.map(s=>`<td>${metricValue(s.aggregate.gpu_peak_mib,'MiB')}</td>`).join('')}</tr><tr><td>Pic RAM hôte</td>${c.sessions.map(s=>`<td>${metricValue(s.aggregate.ram_peak_gib,'GiB')}</td>`).join('')}</tr></tbody></table></details>`;
  return (c.sessions.some(s=>s.aggregate.quality?.assessed)?quality:'')+qualitativeSummary(c)+rates+performance;
}
function comparisonAnalysis(c){
  if(c.id==='text'||c.sessions.some(s=>textOnly(s.aggregate.quality))){
    const base=c.sessions[0]?.aggregate.quality;
    const comparisons=base?.text_constraints_rate==null?'':c.sessions.slice(1).map((s,i)=>{
      const q=s.aggregate.quality;
      if(q.text_constraints_rate==null)return '';
      const delta=q.text_constraints_rate-base.text_constraints_rate;
      return `<li><strong>${esc(sessionLabel(s,i+1))}</strong> : ${delta>0?'+':''}${fmt(delta,1)} points de conformité par rapport à ${esc(sessionLabel(c.sessions[0],0))}.</li>`;
    }).join('');
    return '<p>Texte : les contraintes mesurables et les appréciations qualitatives sont séparées. Aucune réussite rédactionnelle n’est déduite automatiquement ; comparer les notes du même juge et leur couverture.</p>'+(comparisons?`<ul>${comparisons}</ul>`:'');
  }
  if(!c.common_tests)return '<p>Aucun scénario commun.</p>';
  const base=c.sessions[0],bq=base.aggregate.quality;
  if(!bq?.assessed||bq.success_rate==null)return '<p>Aucune évaluation de qualité disponible pour ce protocole.</p>';
  return `<p class="small muted">Référence : ${esc(sessionLabel(base,0))}. ${c.same_protocol?'Même protocole.':'Protocoles différents : comparaison descriptive, sans classement global.'} Les essais manquants restent visibles ; aucun échec n’est effacé par une médiane.</p><ul>${c.sessions.slice(1).map((s,i)=>{
    const q=s.aggregate.quality;
    if(!q?.assessed||q.success_rate==null)return `<li>${esc(s.label)} : qualité non évaluée.</li>`;
    const delta=q.success_rate-bq.success_rate;
    const eligible=c.rows.filter(r=>r.values[0].n===r.values[0].planned&&r.values[i+1].n===r.values[i+1].planned&&r.values[0].quality?.success_rate!=null&&r.values[i+1].quality?.success_rate!=null);
    const higher=eligible.filter(r=>r.values[i+1].quality.success_rate>r.values[0].quality.success_rate).length;
    const lower=eligible.filter(r=>r.values[i+1].quality.success_rate<r.values[0].quality.success_rate).length;
    const tradeoff=delta>0&&q.critical_trials>bq.critical_trials?'Davantage de réussites, mais davantage d’erreurs critiques : aucune conclusion de meilleure fiabilité.':delta<0&&q.critical_trials<bq.critical_trials?'Moins de réussites, mais moins d’erreurs critiques : les deux critères doivent être examinés ensemble.':'';
    return `<li><strong>${esc(sessionLabel(s,i+1))}</strong><br>${q.success}/${q.objective_planned??q.planned} réussites confirmées, ${q.objective_reserved??q.reserved??0} avec réserve ; référence ${bq.success}/${bq.objective_planned??bq.planned}, ${bq.objective_reserved??bq.reserved??0} avec réserve. Écart ${delta>0?'+':''}${fmt(delta,1)} points de pourcentage.<br>${q.critical_trials} essais critiques ; référence ${bq.critical_trials}. ${q.tool_errors} appels invalides ; référence ${bq.tool_errors}. ${q.loop_trials??0} boucles et ${q.missing_reads??0} lectures absentes récupérables. ${tradeoff}<br>Réussite supérieure sur ${higher} scénarios complets, inférieure sur ${lower}, identique sur ${eligible.length-higher-lower}.<br>Temps cumulé ${sec(q.total_elapsed_s)}, dont ${sec(q.failed_elapsed_s)} sur les échecs. ${s.aggregate.attempted<s.aggregate.planned?'Session incomplète : ce résultat reste provisoire.':''}</li>`;
  }).join('')}</ul>`;
}
let comparisonData=null;
function usageInsight(group){
  const counts=group.scenario_counts||[];
  if(!counts.some(n=>n>0))return 'Usage non testé dans les sessions sélectionnées.';
  if(!group.common_tests)return 'Aucun scénario commun pour cet usage : usage absent d’une session ou empreintes de protocole différentes. Aucun classement calculé.';
  if(group.id==='text')return 'Texte : les contraintes mesurables et les appréciations qualitatives sont séparées. Aucune réussite rédactionnelle n’est déduite automatiquement ; comparer les notes du même juge et leur couverture.';
  const qualities=group.sessions.map(s=>s.aggregate.quality),eligible=qualities.filter(q=>q.assessed&&q.success_rate!==null);
  if(!eligible.length)return 'Aucun essai de cet usage n’a encore été enregistré.';
  const best=Math.max(...eligible.map(q=>q.success_rate));
  const leaders=group.sessions.filter(s=>s.aggregate.quality.assessed&&s.aggregate.quality.success_rate===best).map(s=>sessionLabel(s,group.sessions.indexOf(s)));
  const observation=leaders.length===group.sessions.length?'Même taux de réussites confirmées : examiner la qualité des explications, les incidents, la durée et les débits.':`Plus de réussites confirmées observées pour ${leaders.join(', ')} ; cela ne tranche pas les compromis de fiabilité.`;
  const limits=[];
  if(counts.some(n=>n>group.common_tests))limits.push('Couverture partielle du profil.');
  if(group.sessions.some(s=>s.aggregate.attempted<s.aggregate.planned))limits.push('Des essais sont manquants.');
  if(group.sessions.some(s=>(s.settings?.repeats??1)<3))limits.push('Moins de trois répétitions : résultat exploratoire.');
  if(qualities.some(q=>q.reserved))limits.push('Des résultats restent avec réserve d’analyse.');
  if(!group.same_protocol)limits.push('Réglages ou protocoles différents : comparaison descriptive.');
  return observation+' '+limits.join(' ');
}
function usageIssues(group,index){
  const entries=[];
  for(const row of group.rows||[]){
    const v=row.values[index];
    for(const issue of v.errors||[])entries.push(`${row.id} · répétition ${issue.repeat} · échec : ${issue.error}`);
    for(const issue of (row.profile==='text'?[]:v.reservations||[]))entries.push(`${row.id} · répétition ${issue.repeat} · réserve : ${issue.detail}`);
    for(const issue of v.warnings||[])entries.push(`${row.id} · répétition ${issue.repeat} · avertissement : ${issue.detail}`);
  }
  return entries.length?`<details><summary>Incidents et réserves (${entries.length})</summary>${entries.map(x=>`<p class="small">${esc(x)}</p>`).join('')}</details>`:'';
}

function comparisonProfiles(c){
  if(!c.profiles?.length)return '';
  if(!c.profiles.some(g=>g.scenario_counts.some(n=>n>0)))return '<p class="small muted">Ce protocole ne comporte pas les profils Agent et Développement.</p>';
  return c.profiles.map(g=>`<section class="panel usage-comparison"><div class="row"><h2>${esc(g.label)}</h2><button class="secondary usage-detail" data-profile="${esc(g.id)}" ${g.common_tests?'':'disabled'}>Détail de cet usage</button></div><p class="small muted">${g.common_tests} scénarios communs ; scénarios prévus par session : ${g.scenario_counts.join(' / ')}.</p><p>${esc(usageInsight(g))}</p>${g.common_tests?`<div class="table-wrap"><table><thead><tr><th>Configuration</th><th>Qualité et comportement</th><th>Préfill serveur</th><th>Génération serveur</th><th>Temps cumulé</th></tr></thead><tbody>${g.sessions.map((s,i)=>{const a=s.aggregate,q=a.quality;return `<tr><td><strong>${esc(sessionLabel(s,i))}</strong>${comparisonSampling(s,changedSampling(g.sessions))}<small>${a.attempted}/${a.planned} essais communs enregistrés · ${s.scope_planned} prévus dans cet usage</small></td><td>${qualityCell(q)}${qualitativeCoverage(q)}${usageIssues(g,g.sessions.indexOf(s))}</td><td>${throughputCell(a.throughput?.prefill,'prefill')}</td><td>${throughputCell(a.throughput?.decode,'decode')}</td><td>${sec(q.total_elapsed_s)}<small>échecs ${sec(q.failed_elapsed_s)} · réserves ${sec(q.review_elapsed_s)}</small><small>historique de cet usage ${sec(q.all_attempt_elapsed_s)}</small></td></tr>`;}).join('')}</tbody></table></div>`:''}</section>`).join('');
}
function renderComparison(){
  if(!comparisonData)return;
  const full=comparisonData,selectedProfile=$('#comparison-profile').value||'all';
  const available=full.profiles||[{id:'glassnux-helper',label:'Agent'},{id:'developpement',label:'Développement'}];
  $('#comparison-profile').innerHTML='<option value="all">Tous les usages</option>'+available.map(g=>`<option value="${esc(g.id)}">${esc(g.label)}</option>`).join('');
  $('#comparison-profile').value=available.some(g=>g.id===selectedProfile)?selectedProfile:'all';
  const profile=full.profiles?.find(g=>g.id===$('#comparison-profile').value);
  const c=profile?{...full,...profile}:full;
  $('#comparison-profiles').innerHTML=comparisonProfiles(full);
  $('#comparison-scope-title').textContent=profile?profile.label+' — détail':'Tous les usages — détail';
  $$('.usage-detail').forEach(b=>b.addEventListener('click',()=>{$('#comparison-profile').value=b.dataset.profile;renderComparison();$('#comparison-scope-title').scrollIntoView({behavior:'smooth',block:'start'});}));
    $('#comparison-warnings').innerHTML=(c.warnings||[]).map(x=>`<p class="warning">${esc(x)}</p>`).join('');
    $('#comparison-sampling').innerHTML=generationSummary(full,{compare:true});
    $('#comparison-summary').innerHTML=comparisonSummary(c);$('#comparison-analysis').innerHTML=comparisonAnalysis(c);
    $('#protocol-differences').innerHTML=c.protocol_differences.length?`<details class="panel"><summary>Différences de protocole (${c.protocol_differences.length})</summary><div class="table-wrap"><table><thead><tr><th>Réglage</th>${c.sessions.map(s=>`<th>${esc(s.label)}</th>`).join('')}</tr></thead><tbody>${c.protocol_differences.map(d=>`<tr><td>${esc(d.field==='cache_policy'?'Cache du prompt':d.field.startsWith('generation.')?(samplingFields[d.field.slice(11)]||d.field):d.field)}</td>${d.values.map(v=>`<td>${esc(d.field==='cache_policy'?cacheLabel(v):d.field.startsWith('generation.')?samplingValue(v):JSON.stringify(v))}</td>`).join('')}</tr>`).join('')}</tbody></table></div></details>`:'';
    $('#comparison-legend').innerHTML=c.sessions.map((s,i)=>`<div class="legend-item"><span class="swatch c${i}"></span><strong>${i+1}. ${esc(s.label)}</strong><small>${esc(s.engine)} · protocole ${esc(s.suite_version||'historique')}<br>${s.aggregate.attempted}/${s.aggregate.planned} enregistrés dans la vue · ${esc(states[s.status]||s.status)}</small></div>`).join('');
    const pureText=c.id==='text'||c.sessions.some(s=>textOnly(s.aggregate.quality));
    const yLabel=pureText?'Essais Texte conformes aux contraintes (%)':'Réussites confirmées (%)';
    const points=c.sessions.map((s,i)=>({x:s.aggregate.quality?.mean_elapsed_s,y:pureText?s.aggregate.quality?.text_constraints_rate:s.aggregate.quality?.success_rate,label:sessionLabel(s,i)+(s.aggregate.attempted<s.aggregate.planned?' · partiel':''),color:colors[i]})).filter(p=>typeof p.x==='number'&&typeof p.y==='number');
    const bars=key=>c.sessions.map((s,i)=>({label:sessionLabel(s,i)+' ('+(s.aggregate.metrics[key]?.n??0)+' mesures)',value:s.aggregate.metrics[key]?.mean,color:colors[i]})).filter(r=>typeof r.value==='number');
    const rateBars=key=>c.sessions.map((s,i)=>({label:sessionLabel(s,i)+' ('+(s.aggregate.throughput?.[key]?.calls??0)+' appels mesurés)',value:s.aggregate.throughput?.[key]?.tps,color:colors[i]})).filter(r=>typeof r.value==='number');
    $('#chart-title').textContent=(c.label?c.label+' · ':'')+(pureText?'Conformité du texte & coût constaté':'Réussites confirmées & coût constaté');
    $('#chart-subtitle').textContent='Taux sur les essais prévus, couverture indiquée. Temps moyen incluant les essais en erreur. Aucun score de crédit partiel sur cet axe.';
    $('#scatter').innerHTML=points.length?svgChart(points,{maxY:100,yLabel,xLabel:'Temps moyen par essai, échecs inclus (s)'}):metricBars(bars('duration'));
    $('#prefill-chart').innerHTML=metricBars(rateBars('prefill'),{unit:'t/s',note:'Préfill serveur, pondéré par les durées mesurées.'});
    $('#decode-chart').innerHTML=metricBars(rateBars('decode'),{unit:'t/s',note:'Génération serveur, pondérée par les durées mesurées.'});
    $('#prefill-client-chart').innerHTML=metricBars(rateBars('prefill_apparent'),{unit:'t/s',note:'Entrée / TTFT : attente, cache et premier token inclus.'});
    $('#decode-client-chart').innerHTML=metricBars(rateBars('decode_estimated'),{unit:'t/s',note:'Estimation du flux client ; événements parfois groupés.'});
    $('#comparison-table').innerHTML=`<p class="small muted">${c.common_tests} scénarios communs. Toutes les répétitions comptent ; les moyennes incluent les échecs. Les notes originales restent dans les traces et exports.</p><table><thead><tr><th>Scénario</th>${c.sessions.map((s,i)=>`<th>${i+1}. ${esc(s.label)}</th>`).join('')}</tr></thead><tbody>${c.rows.map(r=>`<tr><td>${esc(r.id)}<small>${esc(r.title)}</small></td>${r.values.map((v,i)=>`<td>${qualityCell(v.quality)}<small>${v.n}/${v.planned} enregistrés</small><small>Temps moyen ${sec(v.duration.mean)}<br>Temps total ${sec(v.quality?.total_elapsed_s)} · échecs ${sec(v.quality?.failed_elapsed_s)}${r.profile==='text'?'':`<br>Temps avec réserve ${sec(v.quality?.review_elapsed_s)}<br>Crédit partiel secondaire ${metricValue(v.quality?.partial_credit_mean,'/10')}`}</small><div class="metrics-inline">${throughputBlock(v.throughput)}</div>${textIssues(v.text_issues)}${v.errors.map(e=>`<p class="small warning">Répétition ${e.repeat} : ${esc(e.error)}</p>`).join('')}<button class="text-button comparison-detail" data-run="${esc(c.sessions[i].id)}" data-test="${esc(r.id)}">Réponses, critères et traces →</button></td>`).join('')}</tr>`).join('')}</tbody></table>`;
    $$('.comparison-detail').forEach(b=>b.addEventListener('click',()=>openDetail(b.dataset.run,b.dataset.test)));

}
$('#comparison-profile').addEventListener('change',renderComparison);
$('#compare-selected').addEventListener('click',async()=>{
  try{
    comparisonData=await api('/api/compare',{run_ids:[...selected]});
    notice('');showTab('compare');$('#comparison-empty').hidden=true;$('#comparison-content').hidden=false;
    $('#comparison-profile').value='all';renderComparison();
  }catch(e){notice(e.message,true);}
});

function updateEvolutionOptions(){
  const chosen=$('#evolution-reference').value;
  $('#evolution-reference').innerHTML=state.runs.filter(r=>!r.legacy).map(r=>`<option value="${esc(r.id)}">${esc(r.declared?.label||r.model)} · ${esc(names[r.kind]||r.kind)} · ${esc(new Date(r.created).toLocaleString(($('#language').value==='en'?'en-US':'fr-FR')))}</option>`).join('');
  if(state.runs.some(r=>r.id===chosen))$('#evolution-reference').value=chosen;
}
function renderEvolution(){
  const ref=state.runs.find(r=>r.id===$('#evolution-reference').value);
  if(!ref){$('#evolution-chart').innerHTML=svgChart([]);$('#evolution-table').innerHTML='';return;}
  const family=configs.find(c=>c.id===ref.config_id)?.family||ref.model;
  const rows=state.runs.filter(r=>!r.legacy&&r.comparison_key===ref.comparison_key&&(configs.find(c=>c.id===r.config_id)?.family||r.model)===family).slice().sort((a,b)=>a.created.localeCompare(b.created));
  const pureText=textOnly(ref.summary.quality),rate=r=>pureText?r.summary.quality?.text_constraints_rate:r.summary.quality?.success_rate;
  const pts=rows.map((r,i)=>({x:i,y:rate(r),label:(r.declared?.label||r.model)+' · '+r.engine.label,color:colors[i%colors.length]})).filter(p=>typeof p.y==='number');
  $('#evolution-chart').innerHTML=svgChart(pts,{line:true,xLabel:'Sessions dans l’ordre chronologique',maxY:100,yLabel:pureText?'Essais Texte conformes aux contraintes (%)':'Réussites confirmées (%)'});
  $('#evolution-table').innerHTML=`<p class="small muted">Famille ${esc(family)} ; protocole ${esc(ref.comparison_key.slice(0,12))}. Toute différence de matériel ou de poids demande une interprétation séparée. Les sessions partielles sont signalées.</p><table><thead><tr><th>Ordre</th><th>Date</th><th>Configuration</th><th>Moteur / version</th><th>${pureText?'Conformité du texte':'Réussites confirmées'}</th><th>Premier événement</th><th>Durée</th></tr></thead><tbody>${rows.map((r,i)=>{const c=configs.find(c=>c.id===r.config_id);return `<tr><td>${i+1}</td><td>${esc(new Date(r.created).toLocaleString(($('#language').value==='en'?'en-US':'fr-FR')))}</td><td>${esc(r.declared?.label||r.model)}<small>${r.summary.attempted}/${r.summary.planned} essais</small></td><td>${esc(r.engine.label)}<small>${esc(c?.identity?.engine_commit?.slice(0,12)||c?.identity?.engine_version||'version indisponible')}</small></td><td>${rate(r)==null?'—':fmt(rate(r))+' %'}</td><td>${sec(median(r.summary,'ttft_any_s'))}</td><td>${sec(median(r.summary,'elapsed_s'))}</td></tr>`;}).join('')}</tbody></table>`;
}
$('#evolution-reference').addEventListener('change',renderEvolution);
$('#add-engine').addEventListener('click',()=>{try{const es=JSON.parse($('#engines-json').value);es.push({id:'nouveau',label:'Nouveau moteur',service:'',base_url:'http://127.0.0.1:8000/v1',adapter:'openai',api_key_env:'BENCH_API_KEY',llama_router:false,cache_prompt:false,stream_usage:true});$('#engines-json').value=JSON.stringify(es,null,2);}catch(e){notice(e.message,true);}});
$('#save-engines').addEventListener('click',async()=>{try{await api('/api/engines',{engines:JSON.parse($('#engines-json').value)});notice('Registre enregistré.');await refresh();}catch(e){notice(e.message,true);}});
$('#import-button').addEventListener('click',()=>$('#import-file').click());
$('#import-file').addEventListener('change',async ev=>{
  const f=ev.target.files[0];if(!f)return;
  if(f.size>64*1024*1024)return notice('Import limité à 64 Mio.',true);
  $('#import-button').disabled=true;
  try{const base64=await readBase64(f);const r=await api('/api/import',{filename:f.name,base64});notice(r.duplicate?'Ce fichier a déjà été importé.':r.run_ids.length+' session(s) importée(s).');await refresh();}
  catch(e){notice(e.message,true);}finally{$('#import-button').disabled=false;ev.target.value='';}
});
async function refresh(){
  if(busy)return;busy=true;
  try{
    const old=state;state=await api('/api/state');
    if(old.judge?.status!=='running'&&state.judge?.status==='running')engineChanged();
    const changed=JSON.stringify(old.engines)!==JSON.stringify(state.engines);
    if(changed){const prior=$('#engine').value;$('#engine').innerHTML=state.engines.map(e=>`<option value="${esc(e.id)}">${esc(e.label)}</option>`).join('');if(state.engines.some(e=>e.id===prior))$('#engine').value=prior;engineChanged();}
    if(state.runs.length!==old.runs.length||!configs.length)configs=await api('/api/configurations');
    if(!scenarioCatalog){scenarioCatalog=await api('/api/scenarios');renderScenarios();}
    $('#version').textContent='VERSION '+state.version;$('#data-location').textContent='Données : '+state.data_dir;
    $('#live').textContent=state.active?'ESSAI EN COURS':state.judge?.status==='running'?'JUGE LOCAL EN COURS':'LOCAL · PRÊT';$('#running').hidden=!state.active;
    updateLaunch();renderJudgeState();
    if(state.active){const p=state.progress;$('#progress-label').textContent=p.phase||'Session active';$('#progress').max=p.total||1;$('#progress').value=p.done||0;$('#progress-text').textContent=`${p.done||0}/${p.total||0} scénarios enregistrés · répétition ${p.repeat||1}`;}
    if(old.active&&!state.active){if(state.progress.error)notice(state.progress.error,true);else notice('Session arrêtée. Résultats conservés et ZIP préparé.');}
    renderHistory();updateEvolutionOptions();if(tab==='evolution')renderEvolution();
    if(old.judge?.status==='running'&&state.judge?.status!=='running'){await refreshQualitativeViews();notice(state.judge?.error||'Analyse locale arrêtée. Les appréciations disponibles sont conservées.',!!state.judge?.error);}
  }catch(e){notice('Interface locale : '+e.message,true);}finally{busy=false;}
}
$('#language').value=typeof UI_LANGUAGE==='undefined'?'fr':UI_LANGUAGE;
$('#language').addEventListener('change',async()=>{
  const field=$('#language'),language=field.value;
  field.disabled=true;
  try{
    await api('/api/preferences',{language});
    const url=new URL(window.location.href);url.searchParams.set('lang',language);window.location.assign(url.href);
  }catch(e){field.value=UI_LANGUAGE;notice(e.message,true);}
  finally{field.disabled=false;}
});
async function poll(){await refresh();setTimeout(poll,working()?3000:8000);}poll();
