"""API OpenAI et Ollama, mesures brutes et outils, bibliothèque standard uniquement."""
import json
import http.client
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request

class ProtocolError(RuntimeError):
    pass

class EngineIncident(ProtocolError):
    """Transport ou réponse API inutilisable : arrêter la passe, pas le correcteur."""
    pass

class ConnectionFailure(EngineIncident):
    pass

def number(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)

class Client:
    def __init__(self,engine,timeout=1800):
        self.engine=engine; self.timeout=timeout
        base=engine['base_url'].rstrip('/')
        self.base=base[:-3] if base.endswith('/v1') else base
        self.headers={'Content-Type':'application/json'}
        key=os.environ.get(engine.get('api_key_env','BENCH_API_KEY'),'')
        if key: self.headers['Authorization']='Bearer '+key
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def request(self,path,payload=None,timeout=None):
        req=urllib.request.Request(self.base+path,data=None if payload is None else json.dumps(payload,ensure_ascii=False).encode(),headers=self.headers)
        try:
            return self.opener.open(req,timeout=timeout or self.timeout)
        except urllib.error.HTTPError as exc:
            detail=exc.read(3000).decode(errors='replace')
            # Ne jamais recopier un éventuel secret reflété par un serveur.
            secret=self.headers.get('Authorization','').removeprefix('Bearer ')
            if secret: detail=detail.replace(secret,'[MASQUÉ]')
            error=EngineIncident(f'HTTP {exc.code}: {detail}'); error.http_status=exc.code
            raise error from None
        except (urllib.error.URLError,TimeoutError,ConnectionError) as exc:
            reason=getattr(exc,'reason',exc)
            raise ConnectionFailure(f'Connexion impossible au moteur à {self.base} : {reason}. Vérifie le moteur sélectionné et attends son démarrage.') from None

    def json(self,path,payload=None,timeout=10):
        with self.request(path,payload,timeout) as r:
            raw=r.read(32*1024*1024+1)
            if len(raw)>32*1024*1024: raise ProtocolError('Réponse JSON trop volumineuse')
            return json.loads(raw)

    def models(self):
        if self.engine.get('adapter')=='ollama':
            raw=self.json('/api/tags'); return [dict(id=m['name'],status=None,details=m.get('details')) for m in raw.get('models',[])]
        data=self.json('/v1/models').get('data',[])
        if self.engine.get('llama_router'):
            routed=self.json('/models').get('data',[])
            indexed={m['id']:m for m in data if isinstance(m,dict) and isinstance(m.get('id'),str)}
            for m in routed:
                if isinstance(m,dict) and isinstance(m.get('id'),str): indexed[m['id']]={**indexed.get(m['id'],{}),**m}
            data=list(indexed.values())
        entries=[m for m in data if isinstance(m,dict) and isinstance(m.get('id'),str)]
        self.model_ids=[m['id'] for m in entries]
        return entries

    def tokenize(self,text,model):
        path=self.engine.get('tokenize_path')
        if not path: raise ProtocolError('Aucun endpoint de tokenisation configuré pour ce moteur')
        obj=self.json(path,dict(content=text,model=model,add_special=False),timeout=self.timeout)
        if isinstance(obj.get('tokens'),list): return len(obj['tokens'])
        if number(obj.get('count')): return int(obj['count'])
        raise ProtocolError('Réponse de tokenisation non reconnue')

    def body(self,model,messages,settings,tools=None,max_tokens=None):
        if self.engine.get('adapter')=='ollama':
            converted=[]
            for msg in messages:
                msg=dict(msg)
                if 'reasoning_content' in msg: msg['thinking']=msg.pop('reasoning_content')
                if msg.get('tool_calls'):
                    calls=[]
                    for c in msg['tool_calls']:
                        f=dict(c['function']); f['arguments']=json.loads(f['arguments']) if isinstance(f['arguments'],str) else f['arguments']
                        calls.append(dict(function=f))
                    msg['tool_calls']=calls
                converted.append(msg)
            opts={'num_predict':max_tokens or settings['max_tokens']}
            for k in ['temperature','top_p','seed']:
                if settings.get(k) is not None: opts[k]=settings[k]
            p=dict(model=model,messages=converted,stream=True,options=opts,keep_alive='30m')
            if tools: p['tools']=tools
            return p
        p=dict(model=model,messages=messages,stream=True)
        p[self.engine.get('output_field','max_tokens')]=max_tokens or settings['max_tokens']
        if self.engine.get('stream_usage',True): p['stream_options']={'include_usage':True}
        for k in ['temperature','top_p','seed','reasoning_effort']:
            if settings.get(k) is not None: p[k]=settings[k]
        if tools: p.update(tools=tools,tool_choice='auto')
        if self.engine.get('cache_prompt'):
            p['cache_prompt']=settings['cache_policy']!='disabled'
        return p

    def chat(self,payload):
        start=time.perf_counter(); ollama=self.engine.get('adapter')=='ollama'
        path='/api/chat' if ollama else '/v1/chat/completions'+('?autoload=false' if self.engine.get('llama_router') else '')
        out=dict(content='',reasoning='',tool_calls=[],usage={},timings={},finish_reason=None,
                 ttft_any_s=None,ttft_answer_s=None,last_output_s=None,stream_complete=False,events=[])
        self.last_response=out
        calls={}; size=0
        def process(obj):
            nonlocal size
            now=time.perf_counter()-start
            out['events'].append(dict(at_s=now,data=obj))
            if not isinstance(obj,dict): raise EngineIncident('Événement non objet')
            if obj.get('error'): raise EngineIncident(str(obj['error']))
            size+=len(json.dumps(obj,ensure_ascii=False))
            if size>32*1024*1024: raise EngineIncident('Flux trop volumineux')
            if obj.get('usage'): out['usage'].update(obj['usage'])
            if obj.get('timings'): out['timings'].update(obj['timings'])
            if isinstance(obj.get('generation_settings'),dict):out['generation_settings']=obj['generation_settings']
            if ollama:
                if obj.get('done'):
                    out['stream_complete']=True; out['finish_reason']=obj.get('done_reason','stop')
                    out['usage']={k:obj[v] for k,v in [('prompt_tokens','prompt_eval_count'),('completion_tokens','eval_count')] if number(obj.get(v))}
                    for n,prefix in [('prompt','prompt_eval'),('predicted','eval')]:
                        if number(obj.get(prefix+'_count')): out['timings'][n+'_n']=obj[prefix+'_count']
                        if number(obj.get(prefix+'_duration')): out['timings'][n+'_ms']=obj[prefix+'_duration']/1e6
                chunks=[dict(delta=obj.get('message') or {})]
            else: chunks=obj.get('choices') or []
            for choice in chunks:
                d=choice.get('delta',choice.get('message',{})) or {}
                content=d.get('content') or ''; reasoning=d.get('reasoning_content') or d.get('reasoning') or d.get('thinking') or ''
                if not isinstance(content,str) or not isinstance(reasoning,str): raise ProtocolError('Contenu non textuel non pris en charge')
                tc=d.get('tool_calls') or []
                if content or reasoning or tc:
                    out['last_output_s']=now
                    if out['ttft_any_s'] is None: out['ttft_any_s']=now
                if content and out['ttft_answer_s'] is None: out['ttft_answer_s']=now
                out['content']+=content; out['reasoning']+=reasoning
                for j,fragment in enumerate(tc):
                    idx=fragment.get('index',j)
                    if type(idx) is not int or idx<0: raise ProtocolError('Index outil invalide')
                    c=calls.setdefault(idx,dict(id='',type='function',function=dict(name='',arguments='')))
                    if fragment.get('id'): c['id']=fragment['id']
                    if ollama and not c['id']: c['id']=f'ollama_call_{idx}'
                    f=fragment.get('function') or {}
                    c['function']['name']+=f.get('name') or ''
                    a=f.get('arguments',''); c['function']['arguments']+=a if isinstance(a,str) else json.dumps(a)
                if choice.get('finish_reason') is not None: out['finish_reason']=choice['finish_reason']
        def decode(raw):
            try: process(json.loads(raw))
            except (ValueError,UnicodeError,TypeError,KeyError,AttributeError) as exc:
                out.setdefault('unparsed_events',[]).append(raw[:16384].decode(errors='replace') if isinstance(raw,bytes) else raw[:16384])
                raise EngineIncident('Réponse API illisible : '+str(exc)) from exc
        try:
            with self.request(path,payload) as response:
                out['http_status']=response.status
                mime=response.headers.get('Content-Type','')
                if 'json' in mime and 'ndjson' not in mime and not ollama:
                    raw=response.read(32*1024*1024+1)
                    if len(raw)>32*1024*1024: raise EngineIncident('Réponse trop volumineuse')
                    decode(raw); out['stream_complete']=True
                    # Une réponse non stream ne permet pas de mesurer le premier token.
                    out['ttft_any_s']=None; out['ttft_answer_s']=None; out['last_output_s']=None
                else:
                    parts=[]
                    for raw in response:
                        if len(raw)>16*1024*1024: raise EngineIncident('Événement trop volumineux')
                        line=raw.decode('utf-8').rstrip('\r\n')
                        if ollama:
                            if line.strip(): decode(line)
                        elif line.startswith('data:'): parts.append(line[5:].lstrip())
                        elif not line and parts:
                            data='\n'.join(parts); parts=[]
                            if data=='[DONE]': out['stream_complete']=True; break
                            decode(data)
                    if parts:
                        data='\n'.join(parts)
                        if data=='[DONE]': out['stream_complete']=True
                        else: decode(data)
        except (OSError,EOFError,http.client.HTTPException) as exc:
            raise ConnectionFailure('Flux du moteur interrompu : '+str(exc)) from exc
        except UnicodeError as exc:
            raise EngineIncident('Flux du moteur illisible : '+str(exc)) from exc
        finally:
            out['tool_calls']=[calls[k] for k in sorted(calls)]
            out['elapsed_s']=time.perf_counter()-start
        return out

def metrics(turns,total):
    responses=[t['response'] for t in turns if t.get('response')]
    phases={}
    for prefix,name in [('prompt','prefill_server'),('predicted','decode_server')]:
        valid=[r.get('timings',{}) for r in responses if number(r.get('timings',{}).get(prefix+'_n')) and r['timings'][prefix+'_n']>=0 and number(r['timings'].get(prefix+'_ms')) and r['timings'][prefix+'_ms']>0]
        phases[name+'_tokens']=sum(t[prefix+'_n'] for t in valid) if valid else None
        phases[name+'_s']=sum(t[prefix+'_ms'] for t in valid)/1000 if valid else None
        phases[name+'_calls']=len(valid)
        phases[name+'_tps']=phases[name+'_tokens']/phases[name+'_s'] if valid else None
    counts=[r.get('usage',{}).get('completion_tokens') for r in responses]
    tokens=sum(counts) if counts and all(number(n) for n in counts) else None
    spans=[(r.get('usage',{}).get('completion_tokens'),(r['last_output_s']-r['ttft_any_s']) if number(r.get('last_output_s')) and number(r.get('ttft_any_s')) else None) for r in responses]
    valid=[(n,d) for n,d in spans if number(n) and n>1 and d is not None and d>0]
    # Entrée / TTFT : débit apparent, qui inclut attente et premier token.
    # Il ne remplace jamais une durée de préfill mesurée par le serveur.
    inputs=[(r.get('usage',{}).get('prompt_tokens'),r.get('ttft_any_s')) for r in responses]
    apparent=[(n,d) for n,d in inputs if number(n) and n>0 and number(d) and d>0]
    return dict(elapsed_s=total,ttft_any_s=responses[0].get('ttft_any_s') if responses else None,
                ttft_answer_s=responses[0].get('ttft_answer_s') if responses else None,
                prompt_tokens=responses[0].get('usage',{}).get('prompt_tokens') if responses else None,
                prompt_tokens_total=sum(n for n,_ in inputs) if inputs and len(inputs)==len(turns) and all(number(n) and n>=0 for n,_ in inputs) else None,
                completion_tokens=tokens,**phases,
                decode_client_estimated_tps=sum(n-1 for n,d in valid)/sum(d for n,d in valid) if valid else None,
                decode_client_tokens=sum(n-1 for n,d in valid) if valid else None,
                decode_client_s=sum(d for n,d in valid) if valid else None,decode_client_calls=len(valid),
                prefill_client_apparent_tps=sum(n for n,d in apparent)/sum(d for n,d in apparent) if apparent else None,
                prefill_client_tokens=sum(n for n,d in apparent) if apparent else None,
                prefill_client_s=sum(d for n,d in apparent) if apparent else None,prefill_client_calls=len(apparent),
                effective_output_tps=tokens/total if tokens is not None and total>0 else None,
                turns=len(responses))

def throughput(trials):
    """Débits pondérés par les durées observées, avec couverture de chaque source."""
    out={}
    measures=[t.get('metrics',{}) for t in trials]
    calls=sum(m.get('turns',0) or 0 for m in measures)
    for name,token_key,time_key,rate_key in [
        ('prefill','prefill_server_tokens','prefill_server_s','prefill_server_tps'),
        ('decode','decode_server_tokens','decode_server_s','decode_server_tps'),
        ('decode_estimated','decode_client_tokens','decode_client_s','decode_client_estimated_tps'),
        ('prefill_apparent','prefill_client_tokens','prefill_client_s','prefill_client_apparent_tps')]:
        valid=[m for m in measures if number(m.get(token_key)) and m[token_key]>=0 and number(m.get(time_key)) and m[time_key]>0]
        tokens=sum(m[token_key] for m in valid); duration=sum(m[time_key] for m in valid)
        out[name]=dict(tps=tokens/duration if duration else None,tokens=tokens if valid else None,seconds=duration if valid else None,
                       trials=len(valid),total_trials=len(trials),calls=sum(m.get(time_key[:-2]+'_calls',0) or 0 for m in valid),total_calls=calls)
    return out
