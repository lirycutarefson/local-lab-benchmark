"""Détection et restitution des samplers sans moteur ni GPU réels."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch
from urllib.parse import parse_qs,urlsplit

import bench
import suite
import system_info
from protocol import EngineIncident


class SamplingTests(unittest.TestCase):
    def test_llamampere_router_and_archived_settings_use_same_model_properties(self):
        with tempfile.TemporaryDirectory() as folder:
            preset=Path(folder)/'llamampere-models.ini'
            model='Qwen3.8-27B-Swift1.5-ATX-AI3'
            preset.write_text(f'version=1\n[{model}]\npreset=12dense\nmodel=/models/swift.gguf\ntemperature=0.6\n')
            runtime=dict(argv=[],preset=str(preset))
            engine=dict(id='llamampere',label='llamAmpere',adapter='openai',base_url='http://localhost:8080/v1')
            client=Mock(model_ids=[model,'Inkling-2-Mini'])
            props=dict(model_path='/models/swift.gguf',default_generation_settings=dict(n_ctx=196608,
                       temperature=0.8,params=dict(temperature=1.0,top_k=20,top_p=0.949999988,repeat_penalty=1,
                       samplers=['top_k','top_p','temperature'],mirostat=0)))
            client.json.return_value=props
            entry=dict(id=model,status=dict(value='loaded',args=['--temp','0.7']))
            app=bench.Application(folder)
            preview=app.identification(engine,entry,client,runtime)
            call=client.json.call_args.args[0]
            self.assertEqual(urlsplit(call).path,'/props')
            self.assertEqual(parse_qs(urlsplit(call).query),{'model':[model],'autoload':['false']})
            self.assertEqual(preview['sampling']['native']['temperature'],1)
            self.assertEqual(preview['sampling']['native']['top_k'],20)
            self.assertEqual(preview['sampling']['native']['samplers'],['top_k','top_p','temperature'])
            self.assertEqual(preview['sampling']['source_kinds']['temperature'],'props')
            with patch.object(system_info,'runtime_info',return_value=runtime),patch.object(system_info,'run',return_value=None):
                snap=system_info.snapshot(engine,entry,client)
            self.assertEqual(preview['signature'],snap['identification']['signature'])
            settings=bench.settings_from(dict(temperature=0.3,repeats=3))
            cid=app.store.save_config(dict(identity={},label=model,model=model,family='Qwen',engine_id='llamampere',engine_label='llamAmpere',declared={}))
            tests=[t for t in suite.suite() if t['id'] in ['G7','D1']]
            data=dict(model=model,engine=engine,kind='quality',settings=settings,metadata=snap,tests=tests)
            rid=app.store.create_run(cid,data)
            # No reads of the current preset or engine are needed in history and comparison.
            preset.unlink()
            run=app.store.get_run(rid,detail=False)
            self.assertEqual(run['scenario_counts'],{'glassnux-helper':1,'developpement':1})
            self.assertEqual(run['sampling']['native']['temperature'],1)
            self.assertEqual(run['sampling']['effective']['temperature'],0.3)
            old=app.store.create_run(cid,{**data,'metadata':{}})
            comp=app.compare([old,rid])
            self.assertEqual([s['sampling']['native']['temperature'] for s in comp['sessions']],[None,1])
            self.assertIn(dict(field='generation.samplers',values=[None,['top_k','top_p','temperature']]),comp['protocol_differences'])

    def test_generic_props_single_multi_and_mismatched_model(self):
        model=dict(id='wanted')
        props=dict(default_generation_settings=dict(params=dict(top_p=0.8,top_k=0)))
        engine=dict(adapter='openai')
        client=Mock(model_ids=['wanted']);client.json.return_value=props
        result,_=system_info.inspect_model(engine,model,client,{})
        self.assertEqual(result['observed']['top-k'],'0')
        client.model_ids=['wanted','other']
        result,archived=system_info.inspect_model(engine,model,client,{})
        self.assertEqual(result['observed'],{});self.assertEqual(archived,{})
        for alias,found in [('other',False),('wanted',True)]:
            client.json.return_value={**props,'model_alias':alias}
            result,_=system_info.inspect_model(engine,model,client,{})
            self.assertEqual('top-p' in result['observed'],found)
        client.reset_mock()
        system_info.inspect_model(dict(engine,llama_router=True),dict(model,status='unloaded'),client,{})
        client.json.assert_not_called()
        client.json.side_effect=EngineIncident('HTTP 404')
        result,_=system_info.inspect_model(engine,model,client,{})
        self.assertEqual(result['observed'],{})

    def test_ollama_reads_named_model_and_filters_non_sampling_options(self):
        client=Mock()
        client.json.return_value={'parameters':'temperature 0.0\ntop_k 16\nrepeat_penalty 1.1\nstop "<end>"\nmin_p inf\n'}
        engine=dict(adapter='ollama')
        identified,_=system_info.inspect_model(engine,dict(id='model:latest'),client,{})
        client.json.assert_called_once_with('/api/show',{'model':'model:latest'},timeout=5)
        data=bench.sampling_info(dict(identification=identified),{})
        self.assertEqual(data['native']['temperature'],0)
        self.assertEqual(data['native']['top_k'],16)
        self.assertEqual(data['native']['repeat_penalty'],1.1)
        self.assertIsNone(data['native']['min_p'])
        self.assertNotIn('stop',data['native'])
        self.assertEqual(data['source_kinds']['repeat_penalty'],'ollama')
