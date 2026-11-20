"""Check durable trace ingestion using the same project as the GTK monitor."""
import json
import base64
from pathlib import Path
from urllib.request import Request,urlopen

config=json.loads((Path.home()/".config/stean/monitor.json").read_text())
token=base64.b64encode((config['public']+':'+config['secret']).encode()).decode()
request=Request(config['origin']+'/api/public/traces?limit=50',headers={'Authorization':'Basic '+token})
with urlopen(request,timeout=8) as response:
    names={record['name'] for record in json.load(response)['data']}
if not {'Isolated smoke left','Isolated smoke right'}.issubset(names):
    raise SystemExit("Both synthetic host traces must be readable")
