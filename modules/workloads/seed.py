"""Seed deterministic synthetic turns through the local Langfuse ingestion API."""
import base64
from datetime import datetime,timezone
import json
from pathlib import Path
import urllib.request
from uuid import NAMESPACE_URL,uuid5
import time

credentials=json.loads(Path('/home/operator/.config/stean/monitor.json').read_text())
auth="Basic "+base64.b64encode((credentials['public']+':'+credentials['secret']).encode()).decode()
def request(path,payload=None):
    req=urllib.request.Request(credentials['origin']+path,data=None if payload is None else json.dumps(payload).encode(),
        headers={'Content-Type':'application/json','Authorization':auth})
    with urllib.request.urlopen(req,timeout=8) as response:return json.load(response)

def seed():
    for attempt in range(90):
        try:
            if request('/api/public/projects')['data']:break
        except OSError:
            time.sleep(2)
    events=[]
    now=datetime.now(timezone.utc).isoformat()
    for host in ('left','right'):
        trace=uuid5(NAMESPACE_URL,'stean/sample/'+host).hex
        root=uuid5(NAMESPACE_URL,trace+'/turn').hex[:16]
        tool=uuid5(NAMESPACE_URL,trace+'/tool').hex[:16]
        def event(kind,body):
            return dict(id=uuid5(NAMESPACE_URL,kind+body['id']).hex,type=kind,timestamp=now,body=body)
        metadata={'host':host,'cwd':'/lab/demo','codex.call_id':'demo-1'}
        events.append(event('trace-create',dict(id=trace,name='Isolated smoke '+host,sessionId='session-'+host,
            timestamp=now,environment='codex-cli-direct',tags=['synthetic','codex-cli-direct'],metadata=metadata)))
        events.append(event('span-create',dict(id=root,traceId=trace,name='Codex Turn',startTime=now,endTime=now,
            environment='codex-cli-direct',input='Summarize the fixture',output='The isolated fixture is ready.',metadata=metadata)))
        events.append(event('span-create',dict(id=tool,traceId=trace,parentObservationId=root,name='fixture-read',
            startTime=now,endTime=now,environment='codex-cli-direct',metadata=metadata)))
    result=request('/api/public/ingestion',{'batch':events})
    if result.get('errors'):raise RuntimeError('Synthetic ingestion rejected events')

if __name__=='__main__':seed()
