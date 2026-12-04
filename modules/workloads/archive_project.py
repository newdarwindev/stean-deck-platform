"""Initialize a second local project with the installed Langfuse headless initializer."""
import base64
import json
import os
from pathlib import Path
import subprocess
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from bootstrap import ensure, random


def kube(*args,**kw):
    return subprocess.check_output(["kubectl","-n","stean",*args],**kw)


def configure():
    ensure("stean-archive",lambda:dict(PROJECT_ID="archive",PROJECT_NAME="Fixture archive",
        PROJECT_PUBLIC_KEY="pk-lf-"+random(),PROJECT_SECRET_KEY="sk-lf-"+random()))
    keys={k:base64.b64decode(v).decode() for k,v in json.loads(kube("get","secret","stean-archive","-o","json"))["data"].items()}
    config=dict(project=keys["PROJECT_ID"],origin="https://localhost:8443",public=keys["PROJECT_PUBLIC_KEY"],secret=keys["PROJECT_SECRET_KEY"])
    auth=base64.b64encode((config["public"]+":"+config["secret"]).encode()).decode()
    def available():
        try:
            with urlopen(Request(config["origin"]+"/api/public/projects",headers={"Authorization":"Basic "+auth}),timeout=6) as r:
                return any(p["id"]==config["project"] for p in json.load(r)["data"])
        except HTTPError as err:
            if err.code in (401,403): return False
            raise
    if not available():
        web=json.loads(kube("get","deploy","langfuse-web","-o","json"))["spec"]["template"]["spec"]
        c=next(c for c in web["containers"] if c["name"]=="langfuse-web")
        for env in c["env"]:
            if env["name"].removeprefix("LANGFUSE_INIT_") in keys:
                env["valueFrom"]["secretKeyRef"]["name"]="stean-archive"
        # Start a private bootstrap process, then exit after the scoped API verifies its key.
        check="""const auth=Buffer.from(process.env.LANGFUSE_INIT_PROJECT_PUBLIC_KEY+':'+process.env.LANGFUSE_INIT_PROJECT_SECRET_KEY).toString('base64');
fetch('http://127.0.0.1:3000/api/public/projects',{headers:{Authorization:'Basic '+auth}})
.then(r=>r.json()).then(v=>process.exit(v.data?.some(p=>p.id==='archive')?0:1)).catch(()=>process.exit(1));"""
        import shlex
        c.update(command=["/bin/sh","-ec"],args=["HOSTNAME=127.0.0.1 LANGFUSE_AUTO_POSTGRES_MIGRATION_DISABLED=true LANGFUSE_AUTO_CLICKHOUSE_MIGRATION_DISABLED=true sh web/entrypoint.sh node web/server.js & pid=$!; trap 'kill $pid 2>/dev/null || true' EXIT; for n in $(seq 1 60); do kill -0 $pid || exit 1; node -e "+shlex.quote(check)+" && exit 0; sleep 2; done; exit 1"])
        for key in ("livenessProbe","startupProbe","readinessProbe","ports"):
            c.pop(key,None)
        web.update(containers=[c],restartPolicy="Never")
        job=dict(apiVersion="batch/v1",kind="Job",metadata=dict(generateName="archive-init-"),
            spec=dict(backoffLimit=0,activeDeadlineSeconds=180,template=dict(spec=web)))
        name=kube("create","-f","-","-o","name",input=json.dumps(job).encode()).decode().strip()
        kube("wait","--for=condition=complete",name,"--timeout=190s")
        if not available():
            raise ValueError("Archive project identity check failed")
    dest=Path("/home/operator/.config/stean/archive.json")
    tmp=dest.with_suffix(".new")
    tmp.write_text(json.dumps(config))
    subprocess.run(["chown","operator:operator",tmp],check=True)
    tmp.replace(dest)


if __name__=="__main__":
    os.umask(0o077)
    configure()
