// Régressions du formulaire : Node.js suffit, aucun moteur réel requis.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const {test}=require('node:test');
const root=path.resolve(__dirname,'..');
const scenarioCatalogues=JSON.parse(require('node:child_process').execFileSync('python3',['-c',"import suite,json; print(json.dumps({lang:[{k:t[k] for k in ['id','title','profile']} for t in suite.suite(lang)] for lang in ['fr','en']}))"],{cwd:root,encoding:'utf8'}));
const keys=['label','family','quantization','weights','weights_revision','weights_sha256','context_length','kv_cache','offload','moe_cache','mtp','notes'];
const engines=[
  {id:'standard',label:'llama.cpp standard',base_url:'http://127.0.0.1:8080/v1',cache_prompt:true,adapter:'openai',tokenize_path:'/tokenize'},
  {id:'freetoken',label:'FreeToken',base_url:'http://127.0.0.4:1920/v1',cache_prompt:false}
];
class Element {
  constructor(value=''){this.value=value;this.listeners={};this.disabled=false;}
  addEventListener(name,fn){this.listeners[name]=fn;}
  set innerHTML(html){
    this.html=html;
    this.registerInputs?.(html);
    const options=[...html.matchAll(/<option value="([^"]*)"([^>]*)>/g)];
    if(options.length)this.value=options.find(m=>!m[2].includes('disabled'))?.[1]||'';
  }
  async fire(name,event={}){return this.listeners[name]?.(event);}
  showModal(){this.open=true;}
  close(){this.open=false;}
}
async function form(language="fr",catalogueError=false){
  const html=fs.readFileSync(path.join(root,'web/index.html'),'utf8');
  const els=Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map(m=>['#'+m[1],new Element()]));
  function registerInputs(source){
    for(const match of source.matchAll(/<input\b[^>]*name="(profile|scenario)"[^>]*>/g)){
      const tag=match[0],name=match[1],value=tag.match(/value="([^"]*)"/)[1];
      const id=tag.match(/id="([^"]*)"/)?.[1]||'profile-'+value;
      const input=els['#'+id]||new Element();
      Object.assign(input,{name,value,checked:/\bchecked\b/.test(tag)});els['#'+id]=input;
    }
  }
  registerInputs(html);
  for(const [key,el] of Object.entries(els))if(key.startsWith('#scenarios-'))el.registerInputs=registerInputs;
  els['#kind'].value='quality';els['#repeats'].value='3';
  const models={standard:[{id:'Qwen3.8',status:{value:'loaded'}}],freetoken:[{id:'KAT-Coder-V2.5-Dev'},{id:'Modele-futur'}]};
  const configs=[{engine_id:'standard',model:'KAT-Coder-V2.5-Dev',declared:{label:'Autre moteur',mtp:'Q4'}}];
  const context=vm.createContext({UI_LANGUAGE:language,catalogueError,
    document:{querySelector:s=>{assert.ok(els[s],s);return els[s];},querySelectorAll:s=>{
      const name=s.match(/^\[name=(profile|scenario)\](:checked)?$/);
      return name?Object.values(els).filter(el=>el.name===name[1]&&(!name[2]||el.checked)):[];
    }},
    setTimeout:()=>{},confirm:()=>false,
    fetch:async(url,opts)=>{
      let body;
      if(url==='/api/state')body={engines,runs:context.serverRuns||[],csrf:'test',version:'test',progress:{},judge:context.serverJudge||null};
      else if(url.startsWith('/api/run?id='))body=context.detailRun;
      else if(url==='/api/configurations')body=configs;
      else if(url==='/api/scenarios'){if(context.catalogueError)throw Error('Catalogue indisponible');body=scenarioCatalogues[language];}
      else if(url==='/api/compare')body=context.comparison;
      else if(url==='/api/delete'){context.deleted=JSON.parse(opts.body);if(context.deleteError)throw Error('Suppression refusée');body={ok:true,warnings:[]};}
      else if(url==='/api/qualitative/export'){context.exportedQuality=JSON.parse(opts.body);body={filename:'analyse.zip',base64:'emlw',count:2};}
      else if(url==='/api/qualitative/import'){context.importedQuality=JSON.parse(opts.body);if(context.qualityError)throw Error('Citation absente');body={imported:2,duplicates:1,previous_attempts:context.previousAttempts||0};}
      else if(url==='/api/judge/discover'){context.judgeDiscovered=JSON.parse(opts.body);body={engine:engines[0],models:context.judgeModels||[{id:'Prometheus-2-7B',status:{value:'loaded'}}]};}
      else if(url==='/api/judge/start'){context.judgeStarted=JSON.parse(opts.body);if(context.judgeError)throw Error('Juge refusé');body={job_id:'job-a'};}
      else if(url==='/api/judge/stop'){context.judgeStopped=true;body={ok:true,note:'Pause après la réponse'};}
      else if(url==='/api/identify'){const p=JSON.parse(opts.body);if(context.identification)return context.identification(p);body=context.identifiedConfigs?.[p.engine_id]?.[p.model]||{metadata:{},sources:[],field_status:{},warnings:[],signature:'unknown'};}
      else if(url==='/api/discover'){
        const id=JSON.parse(opts.body).engine_id;
        if(context.discovery)return context.discovery(id);
        body={engine:engines.find(e=>e.id===id),models:models[id],identified_configs:context.identifiedConfigs?.[id]||{}};
      }else if(url==='/api/start'){context.submitted=JSON.parse(opts.body);body={run_id:'test'};}
      else throw Error('URL inattendue : '+url);
      return {ok:true,json:async()=>body};
    }
  });
  let source=fs.readFileSync(path.join(root,'web/app.js'),'utf8');
  if(language==='en')source=require('node:child_process').execFileSync('python3',['-c',"from i18n import translate; from pathlib import Path; print(translate(Path('web/app.js').read_text()))"],{cwd:root,encoding:'utf8'});
  vm.runInContext(source,context);
  await new Promise(resolve=>setImmediate(resolve));
  const get=id=>els['#'+id];
  return {context,get,configs,models,choose:async id=>{get('engine').value=id;await get('engine').fire('change');},connect:()=>get('connect').fire('click')};
}

test('passer de llama.cpp/Qwen à FreeToken/KAT remplace le nom et les métadonnées',async()=>{
  const f=await form();await f.connect();
  assert.equal(f.get('label').value,'Qwen3.8 · llama.cpp standard');
  keys.forEach(k=>f.get(k).value='Ancienne valeur');
  await f.choose('freetoken');
  keys.forEach(k=>assert.equal(f.get(k).value,''));
  await f.connect();
  assert.equal(f.get('label').value,'KAT-Coder-V2.5-Dev · FreeToken');
  keys.filter(k=>k!=='label').forEach(k=>assert.equal(f.get(k).value,''));
  assert.match(f.get('configuration-note').textContent,/KAT-Coder-V2.5-Dev · FreeToken/);
  assert.equal(f.get('cache_policy').value,'native');
  assert.equal(f.get('context_length').value,'');
});

test('changer d’alias sur un même moteur réinitialise la configuration',async()=>{
  const f=await form();await f.choose('freetoken');await f.connect();
  f.get('mtp').value='Ancienne tête';f.get('model').value='Modele-futur';await f.get('model').fire('change');
  assert.equal(f.get('label').value,'Modele-futur · FreeToken');assert.equal(f.get('mtp').value,'');
});

test('redétecter conserve la sélection et les annotations mais recharge les paramètres',async()=>{
  const f=await form();await f.choose('freetoken');await f.connect();
  f.get('model').value='Modele-futur';await f.get('model').fire('change');
  keys.forEach(k=>f.get(k).value='Saisie '+k);
  await f.connect();
  assert.equal(f.get('model').value,'Modele-futur');
  for(const k of ['label','notes'])assert.equal(f.get(k).value,'Saisie '+k);
  keys.filter(k=>!['label','notes'].includes(k)).forEach(k=>assert.equal(f.get(k).value,''));
});

test('reprendre les métadonnées cible uniquement le moteur et l’alias choisis',async()=>{
  const f=await form();await f.choose('freetoken');await f.connect();await f.get('reuse-config').fire('click');
  assert.equal(f.get('label').value,'KAT-Coder-V2.5-Dev · FreeToken');assert.equal(f.get('mtp').value,'');
  f.configs.unshift({engine_id:'freetoken',model:'KAT-Coder-V2.5-Dev',declared:{label:'Mon KAT',quantization:'NVFP4'}});
  await f.get('reuse-config').fire('click');
  assert.equal(f.get('label').value,'Mon KAT');assert.equal(f.get('quantization').value,'');
});

test('une détection tardive de l’ancien moteur ne remplace pas le nouveau',async()=>{
  const f=await form();let resolveOld;
  f.context.discovery=id=>id==='standard'?new Promise(resolve=>resolveOld=resolve):Promise.resolve({ok:true,json:async()=>({engine:engines[1],models:f.models.freetoken})});
  const pending=f.connect();await f.choose('freetoken');await f.connect();
  resolveOld({ok:true,json:async()=>({engine:engines[0],models:f.models.standard})});await pending;
  assert.equal(f.get('model').value,'KAT-Coder-V2.5-Dev');assert.equal(f.get('label').value,'KAT-Coder-V2.5-Dev · FreeToken');
});

test('une reconnexion en échec invalide l’ancienne identification',async()=>{
  const f=await form();await f.connect();f.get('mtp').value='Q4';
  f.context.discovery=async()=>{throw Error('Moteur arrêté');};await f.connect();
  assert.equal(f.get('model').value,'');assert.equal(f.get('label').value,'');assert.equal(f.get('mtp').value,'');
  assert.equal(f.get('reuse-config').disabled,true);
});

test('le lancement transmet l’identité FreeToken et ne reprend pas les paramètres Qwen',async()=>{
  const f=await form();await f.connect();f.get('mtp').value='Q4';await f.choose('freetoken');await f.connect();
  for(const [id,value] of Object.entries({repeats:'1',max_tokens:'8192',max_turns:'12',timeout:'1800',context_output_reserve:'2048',kind:'quality',context_targets:'8192'}))f.get(id).value=value;
  await f.get('run-form').fire('submit',{preventDefault(){}});
  const p=f.context.submitted;
  assert.equal(p.engine_id,'freetoken');assert.equal(p.model,'KAT-Coder-V2.5-Dev');
  assert.equal(p.metadata.label,'KAT-Coder-V2.5-Dev · FreeToken');assert.equal(p.metadata.mtp,'');assert.equal(p.metadata.context_length,null);
});

test('la comparaison affiche débits, écarts et graphiques même entre protocoles différents',async()=>{
  const f=await form();
  const stats=x=>({mean:x,median:x,n:x===null?0:1});
  const metricKeys=['score','duration','ttft','answer_ttft','prefill','decode','decode_estimated','effective','input_tokens','output_tokens'];
  const measures={score:8,duration:2,ttft:0.1,answer_ttft:0.2,prefill:300,decode:30,decode_estimated:28,effective:20,input_tokens:100,output_tokens:40};
  const paired=Object.fromEntries(metricKeys.map(k=>[k,{tests:1,means:[measures[k],measures[k]*2],deltas_percent:[0,100]}]));
  const sessions=[0,1].map(i=>({id:'run'+i,label:'Modèle '+i,engine:'Moteur '+i,created:'2026-10-22T12:00:00+02:00',status:i?'paused':'completed',summary:{attempted:i?2:3,planned:3},aggregate:{metrics:Object.fromEntries(metricKeys.map(k=>[k,stats(i&&k==='prefill'?null:measures[k]*(i+1))])),attempted:i?2:3,planned:3,success:2,failures:1,gpu_peak_mib:9000,ram_peak_gib:10}}));
  sessions.forEach((s,i)=>s.aggregate.quality={assessed:s.summary.attempted,success:i?1:2,planned:3,success_rate:i?100/3:200/3,critical_trials:i?1:0,critical_events:i?1:0,tool_errors:i?2:0,answer_passed:2,tools_passed:2,total_elapsed_s:10,failed_elapsed_s:8,mean_elapsed_s:3,partial_credit_mean:8,human_rubric:{}});
  sessions.forEach((s,i)=>s.aggregate.throughput=Object.fromEntries(['prefill','decode','prefill_apparent','decode_estimated'].map(k=>[k,{tps:i&&k==='prefill'?null:30*(i+1),calls:2,total_calls:3,trials:1,total_trials:2}])));
  const values=sessions.map((s,i)=>({n:i?2:3,planned:3,success:2,score_delta_vs_first:i?8:0,errors:i?[{repeat:2,error:'Échec <script>QA</script>'}]:[],quality:s.aggregate.quality,throughput:s.aggregate.throughput,...s.aggregate.metrics}));
  f.context.comparison={sessions,paired,common_tests:1,same_protocol:false,warnings:['Protocoles différents'],protocol_differences:[{field:'cache_policy',values:['disabled','native']}],rows:[{id:'S1',title:'Scénario commun',values}]};
  await f.get('compare-selected').fire('click');
  assert.match(f.get('comparison-summary').html,/Préfill serveur/);
  assert.match(f.get('comparison-summary').html,/Génération serveur/);
  assert.match(f.get('comparison-summary').html,/Indisponible/);
  assert.match(f.get('comparison-summary').html,/Préfill apparent client/);
  assert.match(f.get('comparison-summary').html,/2\/3 appels mesurés/);
  assert.match(f.get('comparison-summary').html,/Aucune note saisie/);
  assert.match(f.get('comparison-summary').html,/Aucune appréciation locale ou externe/);
  assert.match(f.get('comparison-analysis').html,/Réussite supérieure/);
  assert.match(f.get('scatter').html,/<svg/);
  assert.match(f.get('prefill-chart').html,/<svg/);
  assert.match(f.get('protocol-differences').html,/Cache du prompt/);
  assert.match(f.get('protocol-differences').html,/Réutilisation désactivée/);
  assert.doesNotMatch(f.get('protocol-differences').html,/disabled</);
  assert.match(f.get('comparison-table').html,/Réponses, critères et traces/);
  assert.match(f.get('comparison-table').html,/&lt;script&gt;/);
  assert.doesNotMatch(f.get('comparison-table').html,/<script>/);
});

test('une erreur de reprise conserve les différences structurées de configuration',async()=>{
  const f=await form();
  f.context.discovery=async()=>({ok:false,status:409,json:async()=>({error:'Contexte modifié',code:'configuration_changed',differences:[{field:'n_ctx',before:196608,after:65536}]})});
  await assert.rejects(vm.runInContext("api('/api/discover',{engine_id:'standard'})",f.context),e=>e.details.code==='configuration_changed'&&e.details.differences[0].after===65536);
});

test('les valeurs lues suivent le modèle chargé et une modification de son fichier',async()=>{
  const f=await form();
  const config=(signature,metadata)=>({signature,metadata,sources:['models.ini'],observed:{'ctx-size':metadata.context_length},field_sources:{context_length:'models.ini'},warnings:[]});
  f.context.identifiedConfigs={standard:{'Qwen3.8':config('qwen',{context_length:196608,mtp:'draft-mtp Q4',weights:'/models/Qwen.gguf'})}};
  await f.connect();assert.equal(f.get('context_length').value,'196608');assert.equal(f.get('mtp').value,'draft-mtp Q4');
  f.models.standard=[{id:'Ternary-Bonsai-2-27B-PTQ1_0-mtp-lean',status:{value:'loaded'}}];
  f.context.identifiedConfigs.standard={'Ternary-Bonsai-2-27B-PTQ1_0-mtp-lean':config('bonsai',{context_length:147456,kv_cache:'K q4_0 / V q4_0',quantization:'PTQ1_0',weights:'/models/Bonsai.gguf'})};
  await f.connect();
  assert.match(f.get('label').value,/Ternary-Bonsai/);assert.equal(f.get('context_length').value,'147456');assert.equal(f.get('mtp').value,'');
  assert.equal(f.get('weights').value,'/models/Bonsai.gguf');assert.match(f.get('configuration-note').textContent,/models.ini/);
  f.get('notes').value='Ma note';await f.connect();assert.equal(f.get('notes').value,'Ma note');
  f.context.identifiedConfigs.standard['Ternary-Bonsai-2-27B-PTQ1_0-mtp-lean']=config('bonsai-reconfigured',{context_length:65536});
  await f.connect();assert.equal(f.get('context_length').value,'65536');assert.equal(f.get('kv_cache').value,'');
});

test('reprendre des métadonnées ne remplace pas les paramètres actuellement lus',async()=>{
  const f=await form();
  f.context.identifiedConfigs={freetoken:{'KAT-Coder-V2.5-Dev':{signature:'kat',metadata:{context_length:180224,weights:'/models/KAT-NVFP4'},sources:['model-active.conf'],warnings:[]}}};
  f.configs.unshift({engine_id:'freetoken',model:'KAT-Coder-V2.5-Dev',declared:{label:'Mon KAT',context_length:65536,weights:'/old/path'}});
  await f.choose('freetoken');await f.connect();await f.get('reuse-config').fire('click');
  assert.equal(f.get('label').value,'Mon KAT');assert.equal(f.get('context_length').value,'180224');assert.equal(f.get('weights').value,'/models/KAT-NVFP4');
});

test('une source devenue indisponible efface la valeur précédente et explique le champ vide',async()=>{
  const f=await form();
  f.context.identifiedConfigs={standard:{'Qwen3.8':{metadata:{context_length:196608},field_status:{context_length:'observed'},field_sources:{context_length:'API'},sources:['API'],signature:'known'}}};
  await f.connect();assert.equal(f.get('context_length').value,'196608');assert.equal(f.get('context_length').readOnly,true);
  f.context.identifiedConfigs.standard['Qwen3.8']={metadata:{},field_status:{context_length:'unavailable'},sources:[],signature:'unavailable'};
  await f.connect();assert.equal(f.get('context_length').value,'');assert.match(f.get('context_length').placeholder,/Non exposé/);assert.equal(f.get('context_length').readOnly,false);
});

test('une identification en retard ne remplit pas les champs du moteur suivant',async()=>{
  const f=await form();await f.connect();let resolveOld;
  f.context.identification=()=>new Promise(resolve=>resolveOld=resolve);
  f.get('model').value='Autre';const pending=f.get('model').fire('change');
  assert.equal(f.get('launch').disabled,true);assert.equal(f.get('context_length').value,'');
  await vm.runInContext('refresh()',f.context);assert.equal(f.get('launch').disabled,true);
  await f.choose('freetoken');await f.connect();
  resolveOld({ok:true,json:async()=>({metadata:{context_length:196608,mtp:'MTP ancien'},sources:['Ancien moteur'],signature:'old'})});await pending;
  assert.equal(f.get('context_length').value,'');assert.equal(f.get('mtp').value,'');assert.match(f.get('label').value,/KAT-Coder/);
});

test('le plan de contexte suit la capacité détectée et écarte les paliers trop grands',async()=>{
  const f=await form();
  f.get('context_targets').value='8192,32768,65536,131072,184320';
  f.get('context_output_reserve').value='2048';f.get('context_near_limit').checked=true;
  f.context.identifiedConfigs={standard:{'Qwen3.8':{signature:'small',metadata:{context_length:147456},sources:[],warnings:[]}}};
  await f.connect();
  assert.match(f.get('context-preview').textContent,/142.?336/);
  assert.match(f.get('context-preview').textContent,/écartés.*184.?320/);
  f.context.identifiedConfigs.standard['Qwen3.8']={signature:'large',metadata:{context_length:196608},sources:[],warnings:[]};
  await f.connect();
  assert.match(f.get('context-preview').textContent,/190.?464/);
  assert.doesNotMatch(f.get('context-preview').textContent,/écartés/);
});

test('les notes manuelles sont séparées des contrôles et les débits restent visibles',async()=>{
  const f=await form();
  const html=vm.runInContext("comparisonSummary({analysis_version:'1.3.0',sessions:[{label:'Test',aggregate:{quality:{assessed:1,success:1,planned:1,answer_passed:1,tools_passed:1,explanation_present:1,sources_grounded:1,human_rubric:{}},metrics:{},throughput:{prefill:{tps:null},prefill_apparent:{tps:50,calls:1,total_calls:1,trials:1,total_trials:1}}}}]})",f.context);
  assert.match(html,/Références citées.*contrôle automatique/);
  assert.match(html,/<details><summary>Appréciation manuelle facultative/);
  assert.ok(html.indexOf('</details><h3>Évaluation qualitative')>0);
  assert.ok(html.indexOf('<h3>Préfill')>html.indexOf('<h3>Évaluation qualitative'));
  assert.match(html,/50 t\/s/);assert.match(html,/Durées serveur non exposées/);
  assert.match(html,/ne pénalise pas le modèle/);
});

function usageComparison(){
  const labels=['Usage général','GlassNux-Helper','Développement'];
  const profiles=['standard','glassnux-helper','developpement'].map((id,index)=>{
    const sessions=[0,1].map(i=>{
      const q={assessed:4,planned:4,success:4,reserved:0,failures:0,success_rate:100,answer_passed:4,tools_passed:4,critical_trials:0,critical_events:0,tool_errors:0,loop_trials:id==='glassnux-helper'?1:0,missing_reads:0,total_elapsed_s:(index+1)*10,failed_elapsed_s:0,review_elapsed_s:0,mean_elapsed_s:(index+1)*2.5,human_rubric:{}};
      const throughput=Object.fromEntries(['prefill','decode','prefill_apparent','decode_estimated'].map(k=>[k,{tps:(index+1)*100,calls:4,total_calls:4,trials:4,total_trials:4}]));
      return {id:'run'+i,label:'Modèle '+i,engine:'Test',settings:{repeats:1},scope_planned:4,scope_scenarios:4,summary:{attempted:12,planned:12},aggregate:{attempted:4,planned:4,quality:q,throughput,metrics:{duration:{mean:q.mean_elapsed_s,n:4}}}};
    });
    const testId=['S1','G1','D1'][index];
    const rows=[{id:testId,title:'Test '+id,profile:id,values:sessions.map(s=>({n:4,planned:4,quality:s.aggregate.quality,throughput:s.aggregate.throughput,duration:{mean:2},errors:[],warnings:[],reservations:[]}))}];
    return {id,label:labels[index],common_tests:1,scenario_counts:[4,4],same_protocol:true,sessions,rows};
  });
  return {profiles,sessions:profiles[0].sessions,common_tests:3,same_protocol:true,analysis_version:'1.4.0',warnings:[],protocol_differences:[],rows:profiles.flatMap(g=>g.rows)};
}

test('les trois résultats par usage sont visibles et le filtre actualise détails et graphiques',async()=>{
  const f=await form();f.context.comparison=usageComparison();await f.get('compare-selected').fire('click');
  const cards=f.get('comparison-profiles').html;
  for(const label of ['Usage général','GlassNux-Helper','Développement'])assert.ok(cards.includes(label));
  assert.match(cards,/Moins de trois répétitions/);assert.match(cards,/lectures absentes récupérables/);
  f.get('comparison-profile').value='developpement';await f.get('comparison-profile').fire('change');
  assert.equal(f.get('comparison-scope-title').textContent,'Développement — détail');
  assert.match(f.get('comparison-table').html,/>D1</);assert.doesNotMatch(f.get('comparison-table').html,/>G1</);
  assert.match(f.get('prefill-chart').html,/300 t\/s/);assert.match(f.get('chart-title').textContent,/Développement/);
  assert.match(f.get('comparison-legend').html,/4\/4 enregistrés dans la vue/);
});

test('un usage sans scénario commun reste indisponible et les incidents sont échappés',async()=>{
  const f=await form(),c=usageComparison();
  c.profiles[1].common_tests=0;c.profiles[1].scenario_counts=[4,0];c.profiles[1].rows=[];
  c.profiles[0].rows[0].values[0].errors=[{repeat:1,error:'Erreur <script>non exécuté</script>'}];
  f.context.comparison=c;await f.get('compare-selected').fire('click');
  const cards=f.get('comparison-profiles').html;
  assert.match(cards,/Aucun scénario commun pour cet usage/);
  assert.match(cards,/&lt;script&gt;/);assert.doesNotMatch(cards,/<script>/);
  const insight=vm.runInContext('usageInsight({scenario_counts:[0,0]})',f.context);
  assert.match(insight,/Usage non testé/);assert.doesNotMatch(insight,/0 %/);
});

test('les réserves ne sont pas présentées comme des échecs avérés',async()=>{
  const f=await form();
  const cell=vm.runInContext('qualityCell({assessed:4,success:2,planned:4,success_rate:50,reserved:1,failures:1,critical_trials:0,tool_errors:0,missing_reads:1,loop_trials:0,answer_passed:3,tools_passed:4})',f.context);
  assert.match(cell,/2\/4 réussites confirmées/);assert.match(cell,/1 avec réserve d’analyse · 1 échecs avérés/);
  assert.match(cell,/1 lectures absentes récupérables/);
});


test('supprimer une session demande confirmation et nettoie sélection et comparaison',async()=>{
  const f=await form();
  vm.runInContext("state.runs=[{id:'target',model:'Swift',created:'2026-10-27T10:00:00Z'}];selected.add('target');comparisonData={};",f.context);
  let message='';f.context.confirm=text=>{message=text;return false;};
  await vm.runInContext("deleteRun('target')",f.context);assert.equal(f.context.deleted,undefined);
  assert.match(message,/Swift/);assert.match(message,/définitivement/);
  f.context.confirm=()=>true;await vm.runInContext("deleteRun('target')",f.context);
  assert.equal(f.context.deleted.run_id,'target');assert.equal(vm.runInContext("selected.has('target')",f.context),false);
  assert.equal(vm.runInContext('comparisonData',f.context),null);assert.equal(f.get('comparison-content').hidden,true);
});

test('une exécution active bloque la suppression et une erreur conserve la sélection',async()=>{
  const f=await form();f.context.confirm=()=>true;
  vm.runInContext("state.runs=[{id:'target',model:'Swift',created:'2026-10-27'}];state.active='target';selected.add('target');",f.context);
  await vm.runInContext("deleteRun('target')",f.context);assert.equal(f.context.deleted,undefined);
  f.context.deleteError=true;vm.runInContext('state.active=null',f.context);
  await vm.runInContext("deleteRun('target')",f.context);
  assert.equal(vm.runInContext("selected.has('target')",f.context),true);
  assert.equal(vm.runInContext('state.runs.length',f.context),1);assert.match(f.get('notice').textContent,/Suppression refusée/);
});

test('l’export externe suit la sélection et le filtre de comparaison, sans appel au moteur',async()=>{
  const f=await form();
  f.context.saveResult=result=>{f.context.savedQuality=result;};
  vm.runInContext("downloadBase64=saveResult;selected=new Set(['session-a','session-b'])",f.context);
  await f.get('prepare-external-selected').fire('click');
  assert.equal(JSON.stringify(f.context.exportedQuality),JSON.stringify({run_ids:['session-a','session-b'],profile:'all',language:'fr'}));
  assert.equal(f.context.savedQuality.filename,'analyse.zip');
  vm.runInContext("comparisonData={sessions:[{id:'session-c'}]}",f.context);
  f.get('comparison-profile').value='developpement';
  await f.get('prepare-external-comparison').fire('click');
  assert.equal(f.context.exportedQuality.profile,'developpement');
  assert.equal(f.context.exportedQuality.run_ids[0],'session-c');
  const previous=f.context.exportedQuality;
  vm.runInContext("state.active='en-cours'",f.context);
  await f.get('prepare-external-selected').fire('click');
  assert.equal(f.context.exportedQuality,previous);
  assert.match(f.get('notice').textContent,/Attendre la fin/);
});

test('les appréciations restent séparées par juge, avec couverture et notes appariées',async()=>{
  const f=await form();
  const criterion={n:2,unavailable:1,mean:4};
  const group={judge_key:'juge-a',rubric_version:'1.0.0',judge:{kind:'external_model',name:'Juge <script>',model:'Modèle',revision:'rev',parameters:'t=0'},evaluated:3,criteria:Object.fromEntries(['correctness','justification','usefulness','consistency'].map(k=>[k,criterion]))};
  f.context.qualityView={sessions:[{label:'A',aggregate:{attempted:4,quality:{qualitative:{total:4,groups:[group]}}}},{label:'B',aggregate:{attempted:4,quality:{qualitative:{total:4,groups:[]}}}}],qualitative_paired:[{judge_key:'juge-a',criteria:Object.fromEntries(['correctness','justification','usefulness','consistency'].map(k=>[k,{n:0,means:[null,null]}]))}]};
  const html=vm.runInContext('qualitativeSummary(qualityView)',f.context);
  assert.match(html,/Juge &lt;script&gt;/);assert.doesNotMatch(html,/<script>/);
  assert.match(html,/2\/4 réponses notées · 1 non évaluables/);
  assert.match(html,/0\/4 réponses notées/);
  assert.match(html,/0 réponses communes/);assert.match(html,/Indisponible/);
  assert.match(html,/Cohérence entre réponse et actions/);
  assert.match(html,/ne modifient ni réussites/);
});

test('les justifications et citations externes sont affichées comme du texte',async()=>{
  const f=await form();
  f.context.reviewedTrial={external_reviews:[{rubric_version:'1.0.0',judge:{kind:'external_model',name:'Test',model:'M',revision:'r',parameters:'p'},criteria:Object.fromEntries(['correctness','justification','usefulness','consistency'].map(k=>[k,{score:k==='consistency'?null:4,reason:'Erreur <img src=x>',evidence:[{document:'reponse',quote:'<script>alert(1)</script>'}]}]))}]};
  const html=vm.runInContext('externalReviews(reviewedTrial)',f.context);
  assert.match(html,/Non évaluable/);assert.match(html,/4\/5/);
  assert.match(html,/&lt;img/);assert.match(html,/&lt;script&gt;/);
  assert.doesNotMatch(html,/<script>|<img/);
});

test('importer des appréciations actualise la comparaison et conserve le filtre',async()=>{
  const f=await form();
  f.context.FileReader=class{readAsDataURL(){this.result='data:application/json;base64,e30=';this.onload();}};
  f.context.comparison={sessions:[{id:'a'},{id:'b'}]};
  f.context.redrawn=()=>{f.context.wasRedrawn=true;};
  vm.runInContext('comparisonData={sessions:[{id:"a"},{id:"b"}]};renderComparison=redrawn',f.context);
  f.get('comparison-profile').value='glassnux-helper';f.context.previousAttempts=1;
  const target={files:[{size:2,name:'appreciations.json'}],value:'fichier'};
  await f.get('qualitative-file').fire('change',{target});
  assert.equal(f.context.importedQuality.base64,'e30=');assert.ok(f.context.wasRedrawn);
  assert.equal(f.get('comparison-profile').value,'glassnux-helper');assert.equal(target.value,'');
  assert.match(f.get('notice').textContent,/2 appréciation/);assert.match(f.get('notice').textContent,/ancienne tentative/);
  f.context.qualityError=true;f.context.wasRedrawn=false;target.value='à relire';
  await f.get('qualitative-file').fire('change',{target});
  assert.match(f.get('notice').textContent,/Citation absente/);assert.equal(f.context.wasRedrawn,false);assert.equal(target.value,'');
});

test('le dossier préparé est téléchargé en ZIP et les retours restent visibles dans le détail',async()=>{
  const f=await form();let clicked=false,removed=false,download,blob;
  f.context.atob=value=>Buffer.from(value,'base64').toString('binary');
  f.context.Blob=class{constructor(parts,options){blob={parts,options};}};
  f.context.URL={createObjectURL:()=> 'blob:test',revokeObjectURL:()=>{}};
  f.context.document.createElement=()=>download={click(){clicked=true;},remove(){removed=true;}};
  f.context.document.body={appendChild:()=>{}};
  vm.runInContext("downloadBase64({base64:'emlw',filename:'analyse-qualitative.zip'});qualitativeNotice('Citation incorrecte',true)",f.context);
  assert.ok(clicked&&removed);assert.equal(download.download,'analyse-qualitative.zip');
  assert.equal(download.href,'blob:test');assert.equal(blob.options.type,'application/zip');
  assert.equal(Buffer.from(blob.parts[0]).toString(),'zip');
  assert.equal(f.get('qualitative-feedback').textContent,'Citation incorrecte');
  assert.equal(f.get('qualitative-feedback').hidden,false);
});

test('le juge local utilise la sélection, détecte un alias chargé et transmet ses propres réglages',async()=>{
  const f=await form();vm.runInContext("selected=new Set(['a','b'])",f.context);
  await f.get('analyze-local-selected').fire('click');
  assert.equal(f.get('local-judge-dialog').open,true);assert.equal(f.get('start-judge').disabled,true);
  await f.get('discover-judge').fire('click');
  assert.equal(f.get('judge-model').value,'Prometheus-2-7B');assert.equal(f.get('start-judge').disabled,false);
  f.get('judge-max-tokens').value='1024';f.get('judge-timeout').value='180';f.get('judge-context').value='16384';
  await f.get('start-judge').fire('click');
  assert.equal(f.context.judgeStarted.engine_id,'standard');assert.equal(f.context.judgeStarted.model,'Prometheus-2-7B');
  assert.equal(f.context.judgeStarted.context_length,16384);assert.equal(f.context.judgeStarted.max_tokens,1024);
  assert.equal(JSON.stringify(f.context.judgeStarted.run_ids),'["a","b"]');assert.equal(f.get('local-judge-dialog').open,false);
});

test('la vue locale respecte le filtre d’usage et une détection sans modèle reste bloquée',async()=>{
  const f=await form();vm.runInContext("comparisonData={sessions:[{id:'a'},{id:'b'}]}",f.context);
  f.get('comparison-profile').value='developpement';await f.get('analyze-local-comparison').fire('click');
  assert.match(f.get('judge-selection').textContent,/Développement/);
  f.context.judgeModels=[{id:'Qwen',status:{value:'unloaded'}}];await f.get('discover-judge').fire('click');
  assert.equal(f.get('start-judge').disabled,true);assert.equal(f.get('judge-model').value,'');
  f.get('judge-context').value='ancienne valeur';await f.get('judge-engine').fire('change');
  assert.equal(f.get('judge-context').value,'');
  f.context.judgeModels=[{id:'Prometheus',status:{value:'loaded'}}];await f.get('discover-judge').fire('click');
  f.get('judge-max-tokens').value='1024';f.get('judge-timeout').value='180';
  await f.get('start-judge').fire('click');assert.equal(f.context.judgeStarted.profile,'developpement');
});

test('un juge en cours bloque le benchmark et ses erreurs sont affichées sans interprétation HTML',async()=>{
  const f=await form();
  f.context.serverJudge={id:'j',model:'Prometheus',status:'running',total:2,done:1,done_items:['a'],calls:4,phase:'Évaluation',failed_items:{a:['Échec <script>']},error:'Erreur <img>'};
  await vm.runInContext('refresh()',f.context);
  assert.equal(f.get('launch').disabled,true);assert.equal(f.get('judge-running').hidden,false);
  assert.match(f.get('judge-errors').html,/&lt;script&gt;/);assert.doesNotMatch(f.get('judge-errors').html,/<script>|<img>/);
  await f.get('pause-judge').fire('click');assert.ok(f.context.judgeStopped);
  f.context.serverJudge.status='completed_with_errors';await vm.runInContext('refresh()',f.context);
  assert.equal(f.get('resume-judge').hidden,false);assert.equal(f.get('pause-judge').hidden,true);
  await f.get('resume-judge').fire('click');assert.equal(f.context.judgeStarted.job_id,'j');
});

test('les appréciations et traces locales sont identifiées séparément de l’analyse externe',async()=>{
  const f=await form();
  f.context.localReview={external_reviews:[{rubric_version:'1.0.0',judge:{kind:'local_model',name:'Prometheus',model:'7B',revision:'r',parameters:'p'},local_trace:{requests:[{output:'<script>'}]},criteria:Object.fromEntries(['correctness','justification','usefulness','consistency'].map(k=>[k,{score:4,reason:'Explication',evidence:[]}]))}]};
  const html=vm.runInContext('externalReviews(localReview)',f.context);
  assert.match(html,/Modèle local/);assert.match(html,/Traces et coût du juge local/);assert.match(html,/&lt;script&gt;/);
});

test('le formulaire ne propose trois usages de dix tests et conserve les samplers natifs par défaut',async()=>{
  const html=fs.readFileSync(path.join(root,'web/index.html'),'utf8');
  const profiles=[...html.matchAll(/name="profile" value="([^"]+)"/g)].map(m=>m[1]);
  assert.deepEqual(profiles,['glassnux-helper','developpement','text']);assert.match(html,/Agent <span>10 scénarios/);assert.match(html,/Développement <span>10 scénarios/);
  assert.match(html,/id="temperature"[^>]*value=""/);assert.match(html,/id="top_p"[^>]*value=""/);
  const f=await form();f.context.identifiedConfigs={standard:{'Qwen3.8':{metadata:{},observed:{temperature:'0.4','top-p':'0.95'},sources:['INI']}}};
  await f.connect();assert.match(f.get('sampling-detected').html,/0.4/);
  assert.equal(f.get('temperature').value,'');assert.equal(f.get('top_p').value,'');
  await f.choose('freetoken');await f.connect();assert.doesNotMatch(f.get('sampling-detected').html,/0.4/);
});

test('les comparatifs affichent explicitement valeur native et surcharge',async()=>{
  const f=await form();f.context.samplingView={sessions:[{label:'Test',settings:{max_tokens:8192},sampling:{native:{temperature:0.4,top_p:0.95},overrides:{temperature:0.2}}}]};
  const html=vm.runInContext('generationSummary(samplingView)',f.context);
  assert.match(html,/0.2/);assert.match(html,/natif 0.4/);assert.match(html,/0.95/);assert.match(html,/Surcharge de la requête/);assert.match(html,/Limite de sortie par tour/);
});


test('les exports externes suivent le choix explicite d’anonymisation',async()=>{
  const f=await form();
  f.get('anonymize-external').checked=false;
  await vm.runInContext("prepareExternal(['session-a'])",f.context);
  assert.equal(f.context.exportedQuality.anonymize,false);
  f.get('anonymize-external').checked=true;
  await vm.runInContext("prepareExternal(['session-a'])",f.context);
  assert.equal(f.context.exportedQuality.anonymize,true);
});


test('English UI submits English tests and keeps model identity unchanged',async()=>{
  const f=await form('en');await f.connect();
  assert.equal(f.get('language').value,'en');assert.equal(f.get('live').textContent,'LOCAL · READY');
  assert.equal(f.get('label').value,'Qwen3.8 · llama.cpp standard');
  for(const [id,value] of Object.entries({repeats:'1',max_tokens:'8192',max_turns:'12',timeout:'1800',context_output_reserve:'2048',kind:'quality',context_targets:'8192'}))f.get(id).value=value;
  await f.get('run-form').fire('submit',{preventDefault(){}});
  assert.equal(f.context.submitted.settings.language,'en');
  const labels=vm.runInContext('qualityCell({assessed:1,success:1,planned:1,success_rate:100,critical_trials:0,tool_errors:0,answer_passed:1,tools_passed:1})',f.context);
  assert.match(labels,/confirmed successes/);assert.doesNotMatch(labels,/réussites|confirmées/);
});

test('Atlas control is shown separately from the score and escapes the model response',async()=>{
  for(const language of ['fr','en']){
    const f=await form(language);
    const html=f.context.atlasControl({status:'complete',final:'<model-response>',assessment:{full_success:true},turns:[],tool_trace:[]});
    assert.match(html,language==='fr'?/Témoin Atlas sain — hors score/:/Clean Atlas control — unscored/);
    assert.match(html,/&lt;model-response&gt;/);
    assert.equal(f.context.atlasControl(undefined),'');
  }
});

test('les scénarios sont tous cochés par défaut et le nombre d’essais suit les répétitions',async()=>{
  const f=await form();
  assert.equal(vm.runInContext('selectedScenarios().length',f.context),30);
  assert.match(f.get('scenario-summary').textContent,/30 scénario\(s\).*90 essai\(s\)/);
  f.get('repeats').value='1';await f.get('repeats').fire('input');
  assert.match(f.get('scenario-summary').textContent,/30 essai\(s\)/);
  await f.get('run-form').fire('submit',{preventDefault(){}});
  assert.equal(f.context.submitted,undefined); // configuration not identified yet
});

test('un scénario peut être sélectionné seul, sans être réinitialisé par le rafraîchissement ou le moteur',async()=>{
  const f=await form();await f.connect();
  await f.get('clear-scenarios').fire('click');
  assert.equal(f.get('launch').disabled,true);
  await f.get('run-form').fire('submit',{preventDefault(){}});
  assert.equal(f.context.submitted,undefined);assert.match(f.get('notice').textContent,/au moins un scénario/);
  const target=f.get('scenario-G7');target.checked=true;
  await f.get('quality-options').fire('change',{target});
  assert.equal(f.get('profile-glassnux-helper').checked,false);
  assert.equal(f.get('profile-glassnux-helper').indeterminate,true);
  assert.equal(f.get('profile-developpement').checked,false);
  assert.equal(f.get('scenario-count-glassnux-helper').textContent,'1/10');
  assert.equal(f.get('launch').disabled,false);
  for(const [id,value] of Object.entries({repeats:'1',max_tokens:'8192',max_turns:'12',timeout:'1800',context_output_reserve:'2048',context_targets:'8192'}))f.get(id).value=value;
  await f.get('repeats').fire('input');
  assert.match(f.get('scenario-summary').textContent,/1 scénario\(s\).*1 essai\(s\)/);
  await vm.runInContext('refresh()',f.context);
  assert.equal(f.get('scenario-G7'),target);assert.equal(target.checked,true);
  await f.choose('freetoken');await f.connect();assert.equal(target.checked,true);
  await f.get('run-form').fire('submit',{preventDefault(){}});
  assert.deepEqual(f.context.submitted.test_ids,['G7']);
  assert.deepEqual(f.context.submitted.settings.profiles,['glassnux-helper']);
  assert.equal(f.context.submitted.settings.repeats,1);
});

test('les catégories permettent de cocher et décocher leurs dix scénarios',async()=>{
  const f=await form();
  await f.get('clear-scenarios').fire('click');
  const target=f.get('profile-developpement');target.checked=true;
  await f.get('quality-options').fire('change',{target});
  assert.equal(vm.runInContext('selectedScenarios().length',f.context),10);
  assert.equal(target.indeterminate,false);
  assert.equal(f.get('scenario-D1').checked,true);assert.equal(f.get('scenario-G1').checked,false);
  target.checked=false;await f.get('quality-options').fire('change',{target});
  assert.equal(vm.runInContext('selectedScenarios().length',f.context),0);
  await f.get('select-all-scenarios').fire('click');
  assert.equal(vm.runInContext('selectedScenarios().length',f.context),30);
  assert.equal(f.get('scenario-T10').checked,true);
});

test('une sélection mixte suit la langue de l’interface et les diagnostics avancés restent indépendants',async()=>{
  for(const language of ['fr','en']){
    const f=await form(language);await f.connect();
    for(const [id,value] of Object.entries({max_tokens:'8192',max_turns:'12',timeout:'1800',context_output_reserve:'2048',context_targets:'8192'}))f.get(id).value=value;
    await f.get('clear-scenarios').fire('click');
    for(const id of ['T7','D1']){
      const target=f.get('scenario-'+id);target.checked=true;
      await f.get('quality-options').fire('change',{target});
    }
    assert.match(f.get('scenario-summary').textContent,language==='fr'?/2 scénario\(s\).*6 essai\(s\)/:/2 scenario\(s\).*6 planned trial\(s\)/);
    assert.match(f.get('scenarios-developpement').html,new RegExp(scenarioCatalogues[language].find(t=>t.id==='D1').title));
    await f.get('run-form').fire('submit',{preventDefault(){}});
    assert.deepEqual(f.context.submitted.test_ids,['D1','T7']);
    assert.deepEqual(f.context.submitted.settings.profiles,['developpement','text']);
    await f.get('clear-scenarios').fire('click');
    f.get('kind').value='performance';await f.get('kind').fire('change');
    assert.equal(f.get('quality-options').hidden,true);assert.equal(f.get('launch').disabled,false);
    await f.get('run-form').fire('submit',{preventDefault(){}});
    assert.equal(f.context.submitted.kind,'performance');
    assert.equal('test_ids' in f.context.submitted,false);
    assert.deepEqual(f.context.submitted.settings.profiles,['glassnux-helper','developpement','text']);
    f.get('kind').value='quality';await f.get('kind').fire('change');
    assert.equal(f.get('quality-options').hidden,false);assert.equal(f.get('launch').disabled,true);
  }
});


test('un échec de chargement du catalogue bloque le lancement puis permet une nouvelle tentative',async()=>{
  const f=await form('fr',true);
  assert.equal(f.get('engine').value,'standard');
  await f.connect();assert.equal(f.get('launch').disabled,true);
  f.context.catalogueError=false;
  await vm.runInContext('refresh()',f.context);
  assert.equal(vm.runInContext('selectedScenarios().length',f.context),30);
  assert.equal(f.get('launch').disabled,false);
});

test('FreeToken expose les paramètres détectés et leur provenance sans surcharge implicite',async()=>{
  const f=await form();
  f.context.identifiedConfigs={freetoken:{'KAT-Coder-V2.5-Dev':{metadata:{},observed:{temperature:'0.9','top-p':'0.95','top-k':'20'},observed_sources:{temperature:'/data/IA/config/freetoken-models.ini [KAT]'},sources:['INI']}}};
  await f.choose('freetoken');await f.connect();
  assert.match(f.get('sampling-detected').html,/0.9/);assert.match(f.get('sampling-detected').html,/Top-k 20/);
  assert.match(f.get('detected-values').textContent,/freetoken-models.ini/);assert.equal(f.get('temperature').value,'');
  f.context.samplingView={sessions:[{label:'KAT',settings:{},sampling:{native:{temperature:0.9,top_k:20},sources:{top_k:'/models.ini [KAT]'}}}]};
  assert.match(vm.runInContext('generationSummary(samplingView)',f.context),/\/models.ini \[KAT\]/);
});

test('un incident au dernier essai conserve un bouton de reprise en français et anglais',async()=>{
  for(const language of ['fr','en']){
    const f=await form(language);
    f.context.detailRun={id:'last',status:'paused',engine:{label:'Prism'},model:'model',configuration:{label:'Test'},settings:{},events:[{event:'warmup',turns:[]}],technical_stop:{phase:'atlas_control'},last_error:'<engine down>',summary:{success:1,planned:1,missing:[],failures:0,failed_checks:0,unsupported:0},trials:[]};
    await vm.runInContext("openDetail('last')",f.context);
    const html=f.get('detail-content').html;
    assert.match(html,language==='en'?/Resume after the technical incident/:/Reprendre après l’incident technique/);
    assert.match(html,/data-retry="true"/);assert.match(html,/&lt;engine down&gt;/);assert.match(html,/atlas_control/);assert.match(html,/warmup/);
  }
});

test('historique et comparaison séparent le cache du protocole et affichent les samplers archivés',async()=>{
  for(const language of ['fr','en']){
    const f=await form(language);
    const run={id:'a12',config_id:'cfg12',created:'2026-11-24T12:00:00Z',status:'completed',model:'<swift>',kind:'quality',engine:{label:'llamAmpere'},
      settings:{cache_policy:'disabled',language:'fr',repeats:3},scenario_counts:{'glassnux-helper':10,developpement:10},
      sampling:{native:{temperature:1,top_p:0.949999988,top_k:20,mirostat:0},overrides:{temperature:0.3},sources:{temperature:'API /props : défaut du moteur'},source_kinds:{temperature:'props'}},
      summary:{planned:60,attempted:60,success:55,failures:0}};
    f.context.serverRuns=[run];await vm.runInContext('refresh()',f.context);
    const history=f.get('history-body').html;
    assert.match(history,language==='en'?/Agent 10 · Development 10/:/Agent 10 · Développement 10/);
    assert.match(history,language==='en'?/Reuse disabled \(requested\)/:/Réutilisation désactivée \(demandée\)/);
    assert.match(history,/Top-k 20/);assert.match(history,/&lt;swift&gt;/);assert.doesNotMatch(history,/>disabled</);
    f.context.savedRun=run;
    const comparison=vm.runInContext('generationSummary({sessions:[{...savedRun,label:savedRun.model}]})',f.context);
    assert.match(comparison,language==='en'?/Prompt cache/:/Cache du prompt/);
    assert.match(comparison,language==='en'?/request override|Request override|Request overload|native 1/i:/Surcharge de la requête · natif 1/);
    assert.match(comparison,/Mirostat/);
    assert.match(comparison,language==='en'?/API \/props: engine default/:/API \/props : défaut du moteur/);
    assert.doesNotMatch(comparison,/0\.949999988<\/strong>/);
  }
});

test('la comparaison Texte distingue la conformité du zéro rédactionnel et identifie les réglages homonymes',async()=>{
  const f=await form();
  f.context.textView={
    sessions:[0.25,0.75].map((temperature,i)=>({
      label:'Gemma',sampling:{effective:{temperature,seed:0},native:{temperature:1,seed:0},overrides:{temperature}},
      aggregate:{quality:{assessed:30,planned:30,objective_planned:0,text_planned:30,text_trials:30,text_completed:30,text_constraints_passed:i?21:26,text_constraints_rate:i?70:26/30*100,text_constraint_failures:i?9:4,text_length_only:i?8:1,text_execution_failures:0}}
    }))
  };
  const ctx=f.context;
  const result=vm.runInContext('qualityCell(textView.sessions[0].aggregate.quality)',ctx);
  assert.match(result,/26\/30 essais Texte conformes/);
  assert.doesNotMatch(result,/0\/30|réussites confirmées/);
  assert.match(vm.runInContext('comparisonAnalysis(textView)',ctx),/2\. Gemma.*points de conformité.*1\. Gemma/);
  const settings=vm.runInContext('generationSummary(textView,{compare:true})',ctx);
  assert.match(settings,/Réglages qui diffèrent/);
  assert.match(settings,/1\. Gemma/);assert.match(settings,/2\. Gemma/);
  const inline=vm.runInContext('comparisonSampling(textView.sessions[1],changedSampling(textView.sessions))',ctx);
  assert.match(inline,/Température : 0[,.]75\*/);assert.match(inline,/Surcharge envoyée/);
});
