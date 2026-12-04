"""Supervise the two surf panes without activating their workspace."""
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import quote
import json
from html import escape

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from layout import fit, output, workarea


def rectangles(w,h):
    if w < 1000:
        split = h*55//100
        return [(0,0,w,split),(0,split,w,h-split)]
    split = w*55//100
    return [(0,0,split,h),(split,0,w-split,h)]


def main():
    os.umask(0o077)
    state = Path.home()/".local/state/stean"
    state.mkdir(parents=True,exist_ok=True)
    config = json.loads((Path.home()/".config/stean/monitor.json").read_text())
    project = config["origin"]+"/project/"+quote(config["project"],safe="")
    home = state/"home.html"
    links = {"Project traces": project+"/traces","Sessions": project+"/sessions",
             "Cluster health": (state/"report.html").as_uri(),"Usage dashboard":"https://localhost:8445",
             "Workstation board":"https://localhost:8444"}
    home.write_text('<meta charset=utf-8><title>Deck home</title><style>body{background:#101923;color:#edf3fc;font:18px sans-serif}a{color:#67dfff}</style><h1>Stean Deck</h1>'+''.join(
        f'<p><a href="{escape(url,quote=True)}">{name}</a></p>' for name,url in links.items()))
    panes = [(home.as_uri(),"home"),((state/"report.html").as_uri(),"health")]
    workspace = int(sys.argv[1])
    children, due, fitted, refresh = {}, {}, {}, {}
    while True:
        now=time.monotonic()
        x,y,w,h=workarea()
        windows=output("wmctrl","-lp").splitlines()
        for i, (url,name) in enumerate(panes):
            child=children.get(i)
            if child and child.poll() is not None:
                del children[i]
                due[i]=now+15
                fitted.pop(i,None)
            if i not in children:
                if now>=due.get(i,0):
                    children[i]=subprocess.Popen(["surf","-c",str(state/(name+".cookies")),"-z","0.85",url])
                    refresh[i]=now+30
                continue
            wid=next((p[0] for row in windows if len(p:=row.split(None,4))>=4 and p[2]==str(child.pid)),None)
            if not wid:
                continue
            frame=(workspace,*rectangles(w,h)[i])
            if fitted.get(i)!=(wid,x,y,frame) and fit(wid,(x,y),frame):
                fitted[i]=(wid,x,y,frame)
            if now>=refresh[i]:
                subprocess.run(["xdotool","key","--window",wid,"ctrl+r"])
                refresh[i]=now+30
        time.sleep(1)


if __name__=="__main__":
    main()
