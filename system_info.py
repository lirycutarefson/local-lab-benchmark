"""Découverte et télémétrie en lecture seule ; aucune commande du modèle sur l'hôte."""
import ast
import configparser
import hashlib
import http.client
import ipaddress
import json
import math
import os
from pathlib import Path
import platform
import re
import shlex
import subprocess
import sys
import threading
import time
import urllib.parse

from portable import external_environment

DEFAULT_ENGINES = [
    dict(id='openai-local',label='OpenAI-compatible API',base_url='http://127.0.0.1:8080/v1',adapter='openai',cache_prompt=False),
    dict(id='ollama',label='Ollama',base_url='http://127.0.0.1:11434',adapter='ollama',cache_prompt=False),
]
KNOWN_SERVICES=['llama-standard.service','llama-prism.service','freetoken.service','freetoken-kat-coder.service','freetoken-qwen.service','llama-router.service','strata.service']
SECRET_NAME=re.compile(r'(?i)(api[_-]?key|password|passwd|secret|access[_-]?token|authorization|credential)')

SAMPLING_CORE=('temperature','top_p','top_k','min_p','repeat_penalty','presence_penalty','frequency_penalty','seed','reasoning_effort')
SAMPLING_EXTRA=('samplers','typical_p','repeat_last_n','dynatemp_range','dynatemp_exponent','xtc_probability','xtc_threshold',
                'mirostat','mirostat_tau','mirostat_eta','dry_multiplier','dry_base','dry_allowed_length','dry_penalty_last_n')
SAMPLING_KEYS=SAMPLING_CORE+SAMPLING_EXTRA

def sampling_values(options):
    """Ne conserver que les paramètres connus et les valeurs interprétables."""
    result={}
    for key,value in options.items():
        key=key.replace('-','_')
        key={'temp':'temperature','repetition_penalty':'repeat_penalty','typ_p':'typical_p'}.get(key,key)
        if key not in SAMPLING_KEYS:continue
        if key=='samplers':
            if isinstance(value,str):value=[part for part in re.split(r'[;,\s]+',value.strip()) if part]
            if not isinstance(value,list) or not all(isinstance(v,str) for v in value):continue
        elif key=='reasoning_effort':
            if not isinstance(value,str) or not value.strip():continue
            value=value.strip()
        else:
            if isinstance(value,str):
                try:value=float(value)
                except ValueError:continue
            if type(value) not in (int,float) or isinstance(value,float) and not math.isfinite(value):continue
            if isinstance(value,float) and value.is_integer():value=int(value)
        result[key]=value
    return result

def props_sampling(props):
    defaults=props.get('default_generation_settings') if isinstance(props,dict) else None
    if not isinstance(defaults,dict):return {}
    return {**sampling_values(defaults),**sampling_values(defaults['params'] if isinstance(defaults.get('params'),dict) else {})}

def model_names(entry):
    aliases=entry.get('aliases')
    return {entry['id'],*(a for a in aliases if isinstance(a,str))} if isinstance(aliases,list) else {entry['id']}


def run(argv,timeout=8):
    try:
        p=subprocess.run(argv,capture_output=True,text=True,errors='replace',timeout=timeout,env=external_environment())
        return p.stdout.strip() if p.returncode==0 else None
    except (OSError,subprocess.TimeoutExpired): return None

def redact(obj):
    if isinstance(obj,dict): return {k:'[MASQUÉ]' if SECRET_NAME.search(str(k)) and k!='api_key_env' else redact(v) for k,v in obj.items()}
    if isinstance(obj,list):
        out=[]; mask=False
        for x in obj:
            out.append('[MASQUÉ]' if mask else redact(x))
            mask=isinstance(x,str) and bool(re.fullmatch(r'--(?:api-key|password|secret|access-token)',x,re.I))
        return out
    if not isinstance(obj,str): return obj
    obj=re.sub(r'(?i)(Bearer\s+)\S+',r'\1[MASQUÉ]',obj)
    obj=re.sub(r'(?i)((?:[A-Z0-9_]*(?:API_KEY|PASSWORD|SECRET|ACCESS_TOKEN)[A-Z0-9_]*|api[_-]?key|password|secret|access[_-]?token)\s*[:=]\s*)(?:"[^"\n]*"|\x27[^\x27\n]*\x27|[^\s,;]+)',r'\1[MASQUÉ]',obj)
    obj=re.sub(r'(?i)(--(?:api-key|password|secret|access-token)(?:=|\s+))\S+',r'\1[MASQUÉ]',obj)
    return obj

def validate_engines(engines):
    if not isinstance(engines,list) or not 1<=len(engines)<=30: raise ValueError('Il faut entre 1 et 30 moteurs')
    ids=set()
    allowed={'id','label','service','base_url','adapter','repo','preset','environment_file','llama_router','cache_prompt','tokenize_path','api_key_env','stream_usage','output_field'}
    for e in engines:
        if not isinstance(e,dict) or set(e)-allowed: raise ValueError('Champ moteur inconnu')
        if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,39}',e.get('id','')) or e['id'] in ids: raise ValueError('Identifiant moteur invalide ou dupliqué')
        ids.add(e['id'])
        if not isinstance(e.get('label'),str) or not 1<=len(e['label'])<=120: raise ValueError('Libellé invalide')
        url=urllib.parse.urlparse(e.get('base_url',''))
        if url.scheme not in ['http','https'] or not url.hostname or url.username or url.password or url.query or url.fragment: raise ValueError('URL HTTP(S) sans identifiants requise')
        if e.get('adapter') not in ['openai','ollama']: raise ValueError('Adaptateur attendu : openai ou ollama')
        if e.get('service') and not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_@.-]*\.service',e['service']): raise ValueError('Unité systemd invalide')
        if e.get('api_key_env') and not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',e['api_key_env']): raise ValueError('Nom de variable invalide')
        if e.get('output_field','max_tokens') not in ['max_tokens','max_completion_tokens']: raise ValueError('Champ de limite de sortie invalide')
        if e.get('tokenize_path') and (not e['tokenize_path'].startswith('/') or '?' in e['tokenize_path']): raise ValueError('Chemin de tokenisation invalide')
        for k in ['llama_router','cache_prompt','stream_usage']:
            if k in e and type(e[k]) is not bool: raise ValueError(f'{k} doit être booléen')
    return engines

def state(entry):
    s=entry.get('status'); return s.get('value') if isinstance(s,dict) else s

def check_model(entries,model):
    ids={m['id']:m for m in entries}
    if model not in ids: raise ValueError('Alias absent de /models ; reconnecter le moteur')
    s=state(ids[model])
    if s is not None and s!='loaded': raise ValueError(f'{model} est {s}. Charge-le dans ton moteur avant le test.')
    others=[m['id'] for m in entries if m['id']!=model and state(m)=='loaded']
    if others: raise ValueError('Autre modèle chargé : '+', '.join(others))
    return ids[model]

def service_states(engines):
    names=sorted(set(KNOWN_SERVICES+[e['service'] for e in engines if e.get('service')]))
    states={n:run(['systemctl','--user','show','--property=ActiveState','--value',n],timeout=3) for n in names}
    return states

def loopback_engine(engine):
    host=urllib.parse.urlsplit(engine.get('base_url','')).hostname
    try:return ipaddress.ip_address(host).is_loopback
    except ValueError:return host=='localhost'

def has_systemd_metadata(engine):
    return sys.platform.startswith('linux') and loopback_engine(engine)

def exclusive(engine,engines):
    if not has_systemd_metadata(engine):return {}
    states=service_states(engines)
    busy=[n for n,s in states.items() if s in ['active','activating','reloading','deactivating']]
    selected=engine.get('service')
    others=[n for n in busy if n!=selected]
    if others: raise ValueError('Autre moteur actif ou en transition : '+', '.join(others))
    if selected and states.get(selected) not in [None,'active']: raise ValueError(f'{selected} n’est pas actif : {states.get(selected)}')
    return states

def argument_options(argv):
    aliases={'m':'model','c':'ctx-size','ngl':'gpu-layers','n-gpu-layers':'gpu-layers','ctk':'cache-type-k','ctv':'cache-type-v','np':'parallel','ncmoe':'n-cpu-moe','model-draft':'spec-draft-model','temp':'temperature'}
    options={};i=0
    while i<len(argv):
        word=argv[i];i+=1
        if not isinstance(word,str) or not word.startswith('-'):continue
        key,sep,value=word.lstrip('-').partition('=');key=aliases.get(key,key)
        if not sep:
            value='true'
            if i<len(argv) and (not argv[i].startswith('-') or re.fullmatch(r'-\d+(?:\.\d+)?',argv[i])):
                value=argv[i];i+=1
        options[key]=value
    return options

def runtime_info(engine):
    info=dict(argv=[],environment={},environment_files=[],preset=None,working_directory=engine.get('repo'))
    if engine.get('repo') and Path(engine['repo']).is_dir():info['engine_commit']=run(['git','-C',engine['repo'],'rev-parse','HEAD'])
    service=engine.get('service')
    if not service or not has_systemd_metadata(engine):return info
    unit=run(['systemctl','--user','cat',service]) or ''
    command=[]
    for line in unit.replace('\\\n',' ').splitlines():
        if line.startswith('EnvironmentFile='):
            value=line.partition('=')[2].strip()
            if not value:info['environment_files']=[]
            else:
                try:info['environment_files']+=[p.lstrip('-') for p in shlex.split(value)]
                except ValueError:pass
        elif line.startswith('ExecStart='):
            try:command=shlex.split(line.partition('=')[2])
            except ValueError:command=[]
        elif line.startswith('WorkingDirectory='):info['working_directory']=line.partition('=')[2].strip()
    info['configured_argv']=command
    info['argv']=command
    pid=run(['systemctl','--user','show','--property=MainPID','--value',service],timeout=3)
    if pid and pid.isdigit() and pid!='0':
        try:info['argv']=Path('/proc',pid,'cmdline').read_bytes().decode(errors='replace').strip('\0').split('\0')
        except OSError:pass
        try:
            for item in Path('/proc',pid,'environ').read_bytes().decode(errors='replace').split('\0'):
                key,sep,value=item.partition('=')
                if sep and key in ['FT_MODEL','FT_NAME','FT_CONTEXT','FT_QUANT_ARGS','FT_MOE_CACHE','FT_MEMORY_RATIO','FT_PREFILL','FT_OUTPUT','FT_TEMPERATURE','FT_TOP_P','FT_TOP_K','FT_MIN_P','FT_REPEAT_PENALTY','FT_SAMPLING_DEFAULTS','FREETOKEN_MODEL']:info['environment'][key]=value
        except OSError:pass
    info['preset']=argument_options(info['argv']).get('models-preset')
    return info


def model_preset(engine,runtime):
    """Registre déclaré, ou constante CONFIG du lanceur FreeToken (jamais exécuté)."""
    declared=runtime.get('preset') or engine.get('preset')
    if declared:return str(declared)
    for arg in runtime.get('configured_argv',runtime.get('argv',[])):
        if Path(arg).name not in ['freetoken-launcher','freetoken-launcher.py']:continue
        try:
            path=Path(arg)
            if not path.is_absolute():path=Path(runtime.get('working_directory') or '.')/path
            if path.stat().st_size>2*1024*1024:continue
            tree=ast.parse(path.read_text())
            for node in tree.body:
                if not isinstance(node,ast.Assign) or not any(isinstance(t,ast.Name) and t.id=='CONFIG' for t in node.targets):continue
                value=node.value
                if isinstance(value,ast.Call) and isinstance(value.func,ast.Name) and value.func.id=='Path' and len(value.args)==1 and not value.keywords:value=value.args[0]
                if isinstance(value,ast.Constant) and isinstance(value.value,str):
                    config=Path(value.value).expanduser()
                    if not config.is_absolute():config=Path(runtime.get('working_directory') or '.')/config
                    return str(config)
        except (OSError,ValueError,SyntaxError):pass
    return None


def local_model_metadata(path):
    """En-tête GGUF ou petits JSON HF ; aucun tenseur ni code du modèle chargé."""
    p=Path(path);out={}
    if p.is_dir():
        for name in ['config.json','hf_quant_config.json']:
            f=p/name
            if not f.is_file() or f.stat().st_size>2*1024*1024:continue
            obj=json.loads(f.read_text(encoding='utf-8-sig'))
            if name=='config.json':
                out['family']=obj.get('model_type') or (obj.get('architectures') or [None])[0]
                out['training_context']=obj.get('max_position_embeddings')
            quant=obj.get('quantization_config') or obj.get('quantization') or {}
            if isinstance(quant,dict):
                algo=quant.get('quant_algo') or quant.get('quantization')
                if isinstance(algo,str):out['quantization']=algo
                elif quant.get('quant_method') in ['nvfp4','fp8','awq','gptq']:out['quantization']=quant['quant_method']
        return out
    if p.suffix.lower()!='.gguf' or not p.is_file():return out
    import struct
    sizes={0:1,1:1,2:2,3:2,4:4,5:4,6:4,7:1,10:8,11:8,12:8}
    formats={0:'B',1:'b',2:'H',3:'h',4:'I',5:'i',6:'f',7:'?',10:'Q',11:'q',12:'d'}
    with p.open('rb') as f:
        def read(n):
            if n<0 or f.tell()+n>8*1024*1024:raise ValueError('Limite de lecture de l’en-tête GGUF atteinte')
            data=f.read(n)
            if len(data)!=n:raise ValueError('En-tête GGUF incomplet')
            return data
        def integer():return struct.unpack('<Q',read(8))[0]
        def string():return read(integer()).decode('utf-8',errors='replace')
        def value(kind,keep):
            if kind==8:
                n=integer()
                if keep:return read(n).decode('utf-8',errors='replace')
                read(n);return None
            if kind==9:
                subtype=struct.unpack('<I',read(4))[0];count=integer()
                if count>1000000:raise ValueError('Tableau GGUF trop volumineux')
                if subtype in sizes:read(count*sizes[subtype])
                elif subtype==8:
                    for _ in range(count):value(8,False)
                else:raise ValueError('Type de tableau GGUF inconnu')
                return None
            if kind not in sizes:raise ValueError('Type de métadonnée GGUF inconnu')
            data=read(sizes[kind]);return struct.unpack('<'+formats[kind],data)[0] if keep else None
        if read(4)!=b'GGUF':return out
        if struct.unpack('<I',read(4))[0] not in [2,3]:return out
        integer();count=integer()
        for _ in range(min(count,2048)):
            key=string();kind=struct.unpack('<I',read(4))[0]
            if key.startswith('tokenizer.') and out.get('general.architecture'):break
            keep=key in ['general.architecture','general.basename','general.name','general.file_type'] or key.endswith('.context_length')
            v=value(kind,keep)
            if keep:out[key]=v
            if key.startswith('tokenizer.') and out.get('general.architecture'):break
    out['family']=out.get('general.basename') or out.get('general.architecture')
    return out


def identify_model(engine,entry,runtime=None,props=None,ollama_sampling=None):
    metadata={};sources=[];warnings=[];values={};origins={};provenance={};status={};props=props or {}
    runtime=runtime if runtime is not None else runtime_info(engine)
    entry_status=entry.get('status')
    published=entry_status.get('args',[]) if isinstance(entry_status,dict) else []
    actual=argument_options(published or runtime.get('argv',[]))
    actual={k.replace('_','-'):v for k,v in actual.items()}
    names=model_names(entry)
    api_alias=props.get('model_alias')
    if isinstance(api_alias,str) and api_alias and api_alias not in names:
        warnings.append('Propriétés API d’un autre alias ignorées.');props={}
    canonical={'n-gpu-layers':'gpu-layers','model-draft':'spec-draft-model','temp':'temperature','n_ctx':'ctx-size','n_parallel':'parallel','context':'max-seq-len-override','repetition-penalty':'repeat-penalty','typ-p':'typical-p'}
    def merge(options,source):
        options={canonical.get(k.replace('_','-'),k.replace('_','-')):(v if isinstance(v,list) else str(v).strip()) for k,v in options.items() if v is not None}
        values.update(options);origins.update({k:source for k in options})
        if options and source not in sources:sources.append(source)
    def text(path):
        try:
            f=Path(path).expanduser()
            if f.stat().st_size>2*1024*1024:raise ValueError('Fichier supérieur à 2 Mio')
            return f.read_text(encoding='utf-8-sig',errors='replace')
        except (OSError,ValueError) as exc:warnings.append(str(path)+' : '+str(exc));return None
    def environment(raw):
        out={}
        for line in raw.replace('\\\n',' ').splitlines():
            m=re.match(r'^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$',line)
            if m:out[m[1]]=' '.join(shlex.split(m[2],comments=False))
        return out
    preset=model_preset(engine,runtime)
    config_files=[preset] if preset else []
    if preset:
        raw=text(preset)
        if raw is not None:
            try:
                ini=configparser.ConfigParser(interpolation=None,strict=False,inline_comment_prefixes=('#',';'))
                ini.read_string('[__header__]\n'+raw)
                candidates=[name for name in names if name in ini]
                if not candidates:
                    weight=actual.get('model-path') or actual.get('model') or props.get('model_path')
                    for section in ini.sections():
                        if section in ['*','__header__']:continue
                        cfg=ini[section]
                        if (names&set(re.split(r'[,\s]+',cfg.get('alias',''))) or cfg.get('served_model_name') in names
                            or weight and (cfg.get('model') or cfg.get('model_path','')).strip('"\x27')==weight):candidates.append(section)
                if len(candidates)==1:
                    if '*' in ini:merge(dict(ini['*']),str(preset)+' [*]')
                    merge(dict(ini[candidates[0]]),str(preset)+' ['+candidates[0]+']')
                else:warnings.append('Aucune section INI unique pour '+entry['id']+' ; seules les données API/processus sont utilisées.')
            except configparser.Error as exc:warnings.append('Lecture INI impossible : '+str(exc))
    env={};envfiles=runtime.get('environment_files') or ([engine['environment_file']] if engine.get('environment_file') else [])
    for path in envfiles:
        raw=text(path)
        if raw is not None:
            try:env.update(environment(raw))
            except ValueError as exc:warnings.append('Lecture .conf impossible : '+str(exc))
    env.update(runtime.get('environment',{}))
    if env:
        if env.get('FT_NAME') and env['FT_NAME'] not in names:warnings.append('FT_NAME ne correspond pas à l’alias ; aucune valeur FreeToken étrangère reprise.')
        else:
            mapping={dest:env[k] for k,dest in [('FT_MODEL','model-path'),('FT_CONTEXT','max-seq-len-override'),('FT_PREFILL','max-prefill-length'),('FT_OUTPUT','max-output-tokens'),('FT_MEMORY_RATIO','memory-ratio'),('FT_TEMPERATURE','temperature'),('FT_TOP_P','top-p'),('FT_TOP_K','top-k'),('FT_MIN_P','min-p'),('FT_REPEAT_PENALTY','repeat-penalty'),('FT_SAMPLING_DEFAULTS','sampling-defaults')] if k in env}
            for key in ['FT_QUANT_ARGS','FT_MOE_CACHE']:
                try:mapping.update(argument_options(shlex.split(env.get(key,''))))
                except ValueError as exc:warnings.append(str(exc))
            merge(mapping,'Environnement du processus' if runtime.get('environment') else ' ; '.join(envfiles))
    actual={k:re.sub(r'\$\{(FT_[A-Z_]+)\}|\$(FT_[A-Z_]+)',lambda m:env.get(m[1] or m[2],m[0]),v) for k,v in actual.items()}
    served=actual.get('served-model-name') or actual.get('alias')
    if served and served not in names:
        actual={}
        if published:warnings.append('Alias des arguments différent ; vérifier la sélection API.')
    merge(actual,'Arguments API du modèle' if published else 'Arguments du service actif')
    if props:
        defaults=props.get('default_generation_settings')
        defaults=defaults if isinstance(defaults,dict) else {}
        merge(props_sampling(props),'API /props : défaut du moteur')
        if props.get('model_path'):merge({'model':props['model_path']},'API /props du modèle chargé')
        # n_ctx dans /props est déjà le contexte par séquence.
        if defaults.get('n_ctx') is not None:merge({'effective-context':defaults['n_ctx']},'API /props du modèle chargé')
        if props.get('model_ftype') is not None:merge({'model-file-type':props['model_ftype']},'API /props du modèle chargé')
        if props.get('build_info'):merge({'engine.build-info':json.dumps(props['build_info'],ensure_ascii=False)},'API /props du modèle chargé')
    if ollama_sampling:merge(ollama_sampling,'API Ollama /api/show : réglages du modèle')
    if runtime.get('engine_commit'):merge({'engine.commit':runtime['engine_commit']},'Dépôt local du moteur')
    def put(k,v,source,inferred=False):
        if v not in [None,'']:
            metadata[k]=v;provenance[k]=source;status[k]='inferred' if inferred else 'observed'
    weights=values.get('model-path') or values.get('model')
    put('weights',weights,origins.get('model-path',origins.get('model','')))
    key=next((k for k in ['effective-context','max-seq-len-override','ctx-size'] if k in values),None)
    if key:
        try:
            length=int(values[key]);parallel=int(values.get('parallel',1)) if key=='ctx-size' else 1
            if length>0 and parallel>0:put('context_length',length//parallel,origins[key])
        except ValueError:warnings.append('Contexte non numérique ou automatique ; aucune valeur déduite.')
    kv=' / '.join(label+' '+values[k] for k,label in [('cache-type-k','K'),('cache-type-v','V')] if k in values)
    put('kv_cache',kv,' ; '.join(dict.fromkeys(origins[k] for k in ['cache-type-k','cache-type-v'] if k in origins)))
    put('offload',' ; '.join(k+'='+values[k] for k in ['gpu-layers','n-cpu-moe','moe-strategy','memory-ratio','tensor-split','split-mode'] if k in values),'Fichiers et arguments actifs')
    put('moe_cache',values['moe-cache-mib']+' MiB' if 'moe-cache-mib' in values else values.get('moe-cache-size'),origins.get('moe-cache-mib',origins.get('moe-cache-size','')))
    spec=values.get('spec-type')
    if spec:put('mtp',' ; '.join(k+'='+v for k,v in values.items() if k.startswith('spec-')),origins.get('spec-type'))
    elif published and state(entry)=='loaded':put('mtp','Aucune spéculation déclarée dans les arguments actifs','Arguments API du modèle')
    if re.search(r'(?i)(?:^|[.,\s])nvfp4(?:=|[,\s]|$)',values.get('quant-backend','')):put('quantization','NVFP4',origins['quant-backend'])
    if weights:
        try:
            path=Path(weights.strip('"\x27')).expanduser()
            if not path.is_absolute() and runtime.get('working_directory'):path=Path(runtime['working_directory'])/path
            generation=path/'generation_config.json'
            if values.get('sampling-defaults')=='model' and generation.is_file():
                raw=text(generation)
                if raw is not None:
                    config_files.append(str(generation))
                    try:
                        defaults=json.loads(raw)
                        if not isinstance(defaults,dict):raise ValueError('Objet JSON attendu')
                        for key in ['temperature','top_p','top_k','min_p','repetition_penalty','presence_penalty','frequency_penalty','seed']:
                            option=canonical.get(key.replace('_','-'),key.replace('_','-'))
                            if option not in values and defaults.get(key) is not None:merge({key:defaults[key]},str(generation)+' [sampling_defaults=model]')
                    except (ValueError,TypeError) as exc:warnings.append('Lecture generation_config.json impossible : '+str(exc))
            local=local_model_metadata(path)
            put('family',local.get('family'),'Métadonnées des poids : '+str(path))
            if local.get('quantization'):put('quantization',local['quantization'],'Métadonnées des poids : '+str(path))
            if local:merge({'metadata.'+k:v for k,v in local.items()},'Métadonnées des poids')
        except (OSError,ValueError,KeyError,TypeError,OverflowError) as exc:warnings.append('Métadonnées locales indisponibles : '+str(exc))
        if 'quantization' not in metadata:
            m=re.search(r'(?i)(?<![A-Za-z0-9])(?:PTQ\d+_\d+|NVFP4|IQ\d+(?:_[A-Za-z0-9]+)+|Q\d+(?:_[A-Za-z0-9]+)+|I-Quality)(?![A-Za-z0-9])',Path(weights).name.removesuffix('.gguf'))
            if m:put('quantization',m[0],'Déduit du nom des poids ; à vérifier',True)
    fields=['family','quantization','weights','weights_revision','weights_sha256','context_length','kv_cache','offload','moe_cache','mtp']
    for field in fields:
        if field not in metadata:status[field]='unavailable'
    allowed={'model','model-path','ctx-size','effective-context','max-seq-len-override','parallel','cache-type-k','cache-type-v','gpu-layers','n-cpu-moe','moe-strategy','memory-ratio','moe-cache-mib','moe-cache-size','temperature','top-p','top-k','min-p','repeat-penalty','presence-penalty','frequency-penalty','seed','reasoning-effort','sampling-defaults','batch-size','ubatch-size','threads','threads-batch','no-warmup','max-prefill-length','max-output-tokens','quant-backend','model-file-type'}
    observed={k:v for k,v in values.items() if k in allowed or k.replace('-','_') in SAMPLING_KEYS or k.startswith(('spec-','metadata.','engine.'))}
    result=redact(dict(metadata=metadata,sources=sources,field_sources=provenance,field_status=status,warnings=warnings,observed=observed,observed_sources={k:origins[k] for k in observed},config_files=config_files,selection=dict(engine_id=engine.get('id'),base_url=engine.get('base_url'),model=entry['id'])))
    result['signature']=hashlib.sha256(json.dumps(result,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:24]
    return result

def meminfo():
    if not sys.platform.startswith('linux'):return {}
    try:
        values={p[0].rstrip(':'):int(p[1])*1024 for line in Path('/proc/meminfo').read_text().splitlines() if len(p:=line.split())>=2}
        return dict(ram_total_bytes=values['MemTotal'],ram_used_bytes=values['MemTotal']-values['MemAvailable'],swap_used_bytes=values.get('SwapTotal',0)-values.get('SwapFree',0))
    except (OSError,KeyError,ValueError): return {}

def process_rss(pid):
    if not pid or not sys.platform.startswith('linux'): return None
    entries={}
    try:
        for p in Path('/proc').iterdir():
            if not p.name.isdigit(): continue
            try:
                text=(p/'stat').read_text(); fields=text[text.rfind(')')+2:].split()
                entries[int(p.name)]=(int(fields[1]),int(fields[21])*os.sysconf('SC_PAGE_SIZE'))
            except (OSError,ValueError,IndexError): pass
        descendants={int(pid)}
        while True:
            new={n for n,(parent,rss) in entries.items() if parent in descendants}-descendants
            if not new: break
            descendants.update(new)
        found=[entries[n][1] for n in descendants if n in entries]
        return sum(found) if found else None
    except OSError: return None

def inspect_model(engine,entry,client,runtime):
    """Une seule politique de détection pour l’aperçu et l’archive."""
    props={};ollama={};error=None
    routed=bool(engine.get('llama_router') or runtime.get('preset'))
    single=getattr(client,'model_ids',())==[entry['id']]
    try:
        if engine.get('adapter')=='ollama':
            show=client.json('/api/show',{'model':entry['id']},timeout=5)
            parameters=show.get('parameters') if isinstance(show,dict) else None
            if isinstance(parameters,str):
                ollama=sampling_values(dict(parts for line in parameters.splitlines() if len(parts:=line.split(None,1))==2))
        elif state(entry) in (None,'loaded'):
            raw=client.json('/props?'+urllib.parse.urlencode(dict(model=entry['id'],autoload='false')),timeout=5)
            if isinstance(raw,dict) and isinstance(raw.get('default_generation_settings'),dict):
                alias=raw.get('model_alias')
                if (alias in model_names(entry) if isinstance(alias,str) and alias else routed or single):
                    props=raw
                else:error='Propriétés API non attribuables au modèle sélectionné.'
    except (OSError,RuntimeError,ValueError,http.client.HTTPException) as exc:
        # /props est facultatif pour une API compatible OpenAI.
        if routed or engine.get('adapter')=='ollama':error='Propriétés API indisponibles : '+str(exc)
    identified=identify_model(engine,entry,runtime,props,ollama)
    if error:identified['warnings'].append(error)
    return identified,props


def snapshot(engine,entry,client):
    service=engine.get('service'); repo=engine.get('repo')
    local=loopback_engine(engine)
    cpu=(run(['lscpu']) if sys.platform.startswith('linux') else platform.processor() or None) if local else None
    obj=dict(platform=platform.platform(),python=platform.python_version(),cpu=cpu,memory=meminfo() if local else {},
             telemetry_scope='local' if local else 'remote',
             gpu=run(['nvidia-smi','--query-gpu=name,uuid,memory.total,driver_version','--format=csv,noheader']) if local else None,
             model_entry=entry,git_commit=run(['git','-C',repo,'rev-parse','HEAD']) if repo and Path(repo).is_dir() else None,
             git_dirty=run(['git','-C',repo,'status','--porcelain']) if repo and Path(repo).is_dir() else None)
    obj['engine_version']=None
    if engine.get('llama_router') and repo:
        binary=Path(repo)/'build/bin'/('llama-server.exe' if sys.platform=='win32' else 'llama-server')
        if binary.is_file(): obj['engine_version']=run([str(binary),'--version'])
    if service and has_systemd_metadata(engine):
        obj['systemd_unit']=run(['systemctl','--user','cat',service])
        obj['exec_start']=run(['systemctl','--user','show','--property=ExecStart','--value',service])
        obj['main_pid']=run(['systemctl','--user','show','--property=MainPID','--value',service])
    runtime=runtime_info(engine)
    obj['identification'],props=inspect_model(engine,entry,client,runtime)
    if props:obj['server_props']=props
    paths=obj['identification'].get('config_files',[])+(runtime.get('environment_files') or [engine.get('environment_file')])
    files={}
    for path in dict.fromkeys(p for p in paths if p):
        if Path(path).is_file() and Path(path).stat().st_size<2*1024*1024:files[path]=Path(path).read_text(encoding='utf-8',errors='replace')
    obj['config_snapshots']=files
    return redact(obj)

class Sampler:
    def __init__(self,pid=None,interval=1):
        self.pid=pid; self.interval=interval; self.stop_event=threading.Event(); self.samples=[]; self.start_time=time.monotonic(); self.thread=None

    def sample(self):
        s=dict(at_s=time.monotonic()-self.start_time,**meminfo(),engine_rss_bytes=process_rss(self.pid))
        raw=run(['nvidia-smi','--query-gpu=index,memory.used,memory.total,utilization.gpu,temperature.gpu,power.draw','--format=csv,noheader,nounits'],timeout=3)
        gpus=[]
        if raw:
            for line in raw.splitlines():
                cols=[c.strip() for c in line.split(',')]
                if len(cols)!=6: continue
                def num(i):
                    try: return float(cols[i])
                    except ValueError: return None
                gpus.append(dict(index=cols[0],used_mib=num(1),total_mib=num(2),utilization=num(3),temperature_c=num(4),power_w=num(5)))
        s['gpus']=gpus
        try: s['load1']=os.getloadavg()[0]
        except (AttributeError,OSError): pass
        self.samples.append(s)

    def start(self):
        self.sample()
        def loop():
            while not self.stop_event.wait(self.interval): self.sample()
        self.thread=threading.Thread(target=loop,daemon=True); self.thread.start(); return self

    def finish(self):
        self.stop_event.set()
        if self.thread: self.thread.join(timeout=5)
        self.sample()
        peaks={k:max((s[k] for s in self.samples if s.get(k) is not None),default=None) for k in ['ram_used_bytes','swap_used_bytes','engine_rss_bytes']}
        peaks['gpu_used_mib']=max((g['used_mib'] for s in self.samples for g in s['gpus'] if g['used_mib'] is not None),default=None)
        return dict(interval_s=self.interval,scope='RAM hôte et GPU entiers ; RSS moteur = somme échantillonnée des processus descendants, pages partagées potentiellement comptées plusieurs fois.',peaks=peaks,samples=self.samples)
