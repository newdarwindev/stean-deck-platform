"""Display the actual session state of the isolated Langfuse project."""
import base64
import json
from pathlib import Path
from urllib.request import Request,urlopen

def main():
    cfg=json.loads((Path.home()/".config/stean/monitor.json").read_text())
    auth=base64.b64encode((cfg['public']+':'+cfg['secret']).encode()).decode()
    req=Request(cfg['origin']+'/api/public/sessions?limit=12',headers={'Authorization':'Basic '+auth})
    with urlopen(req,timeout=3) as response:
        records=json.load(response)['data']
    print("CODEX SESSIONS · isolated project")
    for row in records: print(row['id'],row.get('createdAt',''))
    if not records:print("No reporting sessions")
if __name__=="__main__":
    try:main()
    except (OSError,ValueError,KeyError):print("Session service unavailable")
