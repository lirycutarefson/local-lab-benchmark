"""Offline French/English UI and messages. Never translate archived source data."""
from pathlib import Path
import re

CATALOG={}
for line in (Path(__file__).parent/'translations.tsv').read_text(encoding='utf-8').splitlines():
    if '\t' in line:
        key,value=line.split('\t',1)
        if key:CATALOG[key]=value
PATTERN=re.compile('|'.join(re.escape(k) for k in sorted(CATALOG,key=len,reverse=True)))


def translate(text,language='en'):
    return PATTERN.sub(lambda match:CATALOG[match[0]],text) if language=='en' and isinstance(text,str) else text


def translate_value(value):
    """Localize generated labels/messages, preserve model text, identifiers and proofs."""
    protected={'final','content','documents','files','sandbox_final','turns','tool_trace','external_reviews','review','notes','metadata','declared','engine','engines','model','tests','configuration','settings','sampling','input_sha256','test_hash','judge','parameters','local_trace','auxiliary_turns','events'}
    if isinstance(value,list):return [translate_value(v) for v in value]
    if isinstance(value,dict):return {k:v if k in protected else translate_value(v) for k,v in value.items()}
    return translate(value) if isinstance(value,str) else value
