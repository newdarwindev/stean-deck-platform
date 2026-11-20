"""Emit a synthetic turn with linked tool activity and record the local CLI fixture."""
import datetime as dt
import json
import os
from pathlib import Path
import socket
import time
import urllib.request
import uuid


def send():
    host=socket.gethostname().split('.')[0]
    now=time.time_ns()
    trace=uuid.uuid4().hex
    turn=uuid.uuid4().hex[:16]
    session='session-'+host
    def attr(k,v):
        return {"key":k,"value":{"stringValue":v}}
    def span(name,identifier,**fields):
        return dict(traceId=trace,spanId=identifier,name=name,kind=1,startTimeUnixNano=str(now-10000000),
            endTimeUnixNano=str(now),attributes=[attr("langfuse.environment","codex-cli-direct"),
            attr("session.id",session),attr("host.name",host),attr("codex.cwd","/lab/demo"),
            attr("langfuse.trace.name","Synthetic runner turn · "+host)],**fields)
    spans=[span("Codex Turn",turn),span("fixture-read",uuid.uuid4().hex[:16],parentSpanId=turn)]
    req={"resourceSpans":[{"resource":{"attributes":[attr("service.name","codex-fixture-"+host),
        attr("deployment.environment.name","codex-cli-direct")]},
        "scopeSpans":[{"scope":{"name":"codex.conversation","version":"1"},"spans":spans}]}]}
    with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:17445/v1/traces",
        data=json.dumps(req).encode(),headers={"Content-Type":"application/json"}),timeout=5) as response:
        if response.status!=200:raise RuntimeError("OTLP intake failed")
    day=dt.datetime.now(dt.timezone.utc)
    directory=Path.home()/".codex/sessions"/day.strftime("%Y/%m/%d")
    directory.mkdir(parents=True,exist_ok=True)
    path=directory/("rollout-fixture-"+host+".jsonl")
    def event(kind,payload):
        return json.dumps(dict(timestamp=day.isoformat(),type=kind,payload=payload))+"\n"
    with path.open("a") as f:
        if path.stat().st_size==0:
            f.write(event("session_meta",{"id":session,"cwd":"/lab/demo","originator":"synthetic-lab","cli_version":"fixture"}))
        f.write(event("event_msg",{"type":"token_count","info":{"last_token_usage":{"input_tokens":12,"output_tokens":4,"total_tokens":16}}}))

if __name__=="__main__":send()
