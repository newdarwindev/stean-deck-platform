"""Initialize the lab board using Homarr's claimed onboarding session."""
from http.cookiejar import MozillaCookieJar
import json
import os
from pathlib import Path
import secrets
import urllib.error
import urllib.parse
import urllib.request

ORIGIN="https://localhost:8444"
STATE=Path("/var/lib/stean/homarr")
STATE.mkdir(mode=0o700,exist_ok=True)
os.umask(0o077)
jar=MozillaCookieJar(str(STATE/"cookies"))
if (STATE/"cookies").exists():
    jar.load(ignore_discard=True,ignore_expires=True)
client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def api(path,payload=None,form=False):
    data=None if payload is None else (urllib.parse.urlencode(payload).encode() if form else json.dumps(payload).encode())
    headers={"Origin":ORIGIN,"Content-Type":"application/x-www-form-urlencoded" if form else "application/json"}
    with client.open(urllib.request.Request(ORIGIN+path,data=data,headers=headers),timeout=10) as stream:
        result=stream.read()
    jar.save(ignore_discard=True)
    return json.loads(result) if result.strip().startswith((b"{",b"[")) else {}


def trpc(name,payload=None,query=False):
    arg={"json":payload}
    path="/api/trpc/"+name
    result=api(path+"?"+urllib.parse.urlencode({"input":json.dumps(arg)})) if query else api(path,arg)
    return result["result"]["data"]["json"]


def initialize():
    password=STATE/"owner-password"
    if not password.exists():password.write_text(secrets.token_urlsafe(30))
    creds={"username":"operator","password":password.read_text(),"confirmPassword":password.read_text(),"email":"operator@stean.invalid"}
    status=trpc("onboard.currentStep",query=True)
    if status['step']!="finish":
        api("/api/onboarding/claim",{})
        if status['step'] in ("start","import"):
            trpc("onboard.nextStep")
        if trpc("onboard.currentStep",query=True)["step"]=="user":
            trpc("user.initUser",creds)
        if trpc("onboard.currentStep",query=True)["step"]=="setup":
            links=[("traces","Conversations","https://localhost:8443/project/conversations/traces"),
                   ("sessions","Sessions","https://localhost:8443/project/conversations/sessions"),
                   ("usage","Usage","https://localhost:8445")]
            result=trpc("onboard.completeSetup",dict(server=dict(defaultLocale="en",defaultColorScheme="dark",analyticsEnabled=False),
                board=dict(name="Stean-status",primaryColor="#53C6FF",secondaryColor="#66DDCA",itemRadius="md",columnCount=12),
                apps=[dict(sourceId=k,name=n,href=url,pingUrl=None,iconUrl=None,description=n) for k,n,url in links]))
            (STATE/"board-id").write_text(result["boardId"])
    if not (STATE/"board-id").exists():
        raise RuntimeError("Initialized board ID is missing from the installation record")
    csrf=api("/api/auth/csrf")["csrfToken"]
    api("/api/auth/callback/credentials",{"csrfToken":csrf,"username":"operator","name":"operator",
        "password":password.read_text(),"callbackUrl":ORIGIN,"json":"true"},form=True)
    trpc("board.changeBoardVisibility",dict(id=(STATE/"board-id").read_text(),visibility="public"))

if __name__=="__main__":initialize()
