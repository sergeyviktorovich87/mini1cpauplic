"""Network-free preflight of v2 compose transform/approval and bounded probe code."""
from pathlib import Path
import tempfile,subprocess,sys
root=Path(__file__).resolve().parents[1]
src=root/"deploy/lookup/upgrade-v2.sh"
subprocess.run(["bash","-n",str(src)],check=True)
raw=src.read_text()
needle='python3 - "$src/deploy/lookup/compose.lookup.yaml" "$work/compose.lookup.yaml" <<\'PY2\'\n'
assert raw.count(needle)==1
code=raw.split(needle,1)[1].split("\nPY2\n",1)[0]
with tempfile.TemporaryDirectory() as d:
    p=Path(d)/"compose.yaml";p.write_bytes((root/"deploy/lookup/compose.lookup.yaml").read_bytes())
    out=Path(d)/"external.yaml"
    ret=subprocess.run([sys.executable,"-c",code,str(p),str(out)],capture_output=True)
    assert ret.returncode==0
    before=p.read_text();after=out.read_text()
    assert after==before.replace("  egress:\n    driver: bridge\n","  egress:\n    external: true\n    name: mini1c-lookup_egress\n")
    # Any unexpected transform source must stop, not create/replace a network.
    p.write_text(before.replace("driver: bridge","driver: overlay"))
    ret=subprocess.run([sys.executable,"-c",code,str(p),str(out)],capture_output=True)
    assert ret.returncode!=0
assert "down" not in [line.strip().split()[0] for line in raw.splitlines() if line.strip()]
assert "--approve-registry-v2" in raw and "MINI_APPROVED_MANIFEST_MISMATCH" in raw
assert "look \"$old\" up -d --no-deps --no-build --force-recreate proxy" in raw
assert "probe v1\nprobe v2" in raw
print("MINI_LOOKUP_V2_TRANSFORM_PREFLIGHT_OK (synthetic only; actual Compose/recreate and rollback require CI)")

# Exact effective proxy validator: any prior unreviewed config must fail.
import copy
from lookup_proxy_guard import verify
digest="sha256:"+"a"*64; hashv="b"*64; edge="172.31.240.4"; app="172.31.240.3"
image={"Config":{"Env":["PATH=/usr/bin"],"Cmd":["python","/app/lookup_proxy.py"],"Entrypoint":None}}
proxy={"State":{"Running":True},"Image":digest,
"Config":{"Labels":{"com.docker.compose.config-hash":hashv,"com.docker.compose.project":"mini1c-lookup","com.docker.compose.service":"proxy"},"User":"10002:10002","WorkingDir":"/app","Cmd":image["Config"]["Cmd"],"Entrypoint":None,"Env":["PATH=/usr/bin","LOOKUP_BIND_IP="+edge,"LOOKUP_APP_IP="+app]},
"HostConfig":{"ReadonlyRootfs":True,"CapDrop":["ALL"],"SecurityOpt":["no-new-privileges:true"],"RestartPolicy":{"Name":"unless-stopped","MaximumRetryCount":0},"PidsLimit":24,"Memory":96*1024*1024,"NanoCpus":250000000,"Tmpfs":{"/tmp":"rw,noexec,nosuid,nodev,size=8m"},"LogConfig":{"Type":"none","Config":{}}},
"NetworkSettings":{"Networks":{"mini1c-edge":{"IPAddress":edge,"GwPriority":-1,"Aliases":["mini1c-lookup-proxy-1","proxy","mini1c-lookup"]},"mini1c-lookup_egress":{"GwPriority":1,"Aliases":["mini1c-lookup-proxy-1","proxy"]}}},
"Mounts":[{"Type":"bind","Source":"/etc/mini1c-lookup/dadata-token","Destination":"/run/secrets/dadata_token","RW":False,"Propagation":"rprivate"}]}
verify(proxy,image,digest,edge,app,hashv)
for section,key,value in [("Config","Cmd",["sh"]),("Config","Env",proxy["Config"]["Env"]+["EXTRA=1"]),("HostConfig","Privileged",True),("HostConfig","Memory",0),("HostConfig","NanoCpus",0),("HostConfig","PidsLimit",0),("HostConfig","RestartPolicy",{}),("HostConfig","Dns",["1.2.3.4"]),("HostConfig","Tmpfs",{}),("HostConfig","PortBindings",{"8091/tcp":[{}]})]:
    subject=copy.deepcopy(proxy);subject[section][key]=value
    try:verify(subject,image,digest,edge,app,hashv)
    except AssertionError:pass
    else:raise AssertionError((section,key))
try:verify(proxy,image,digest,edge,app,"c"*64)
except AssertionError:pass
else:raise AssertionError("unknown Compose hash accepted")
# Explicit identity checks precede any proxy probe or build.
for marker in ("MINI_LOOKUP_INSTALLED_MANIFEST_MISMATCH","MINI_LOOKUP_APP_LABEL_MISMATCH"):
    assert raw.index(marker)<raw.index("probe v1\nif docker image inspect")
print("MINI_LOOKUP_EXACT_CONFIG_DENIAL_OK")

# Edge discovery is tied to current app's configured reverse proxy address,
# not a deployment name. Missing/duplicate/stopped/replaced peers are denied.
from lookup_proxy_guard import exact_edge_id, verify_edge_container
cid="d"*64
net={"Name":"mini1c-edge","Internal":True,"Containers":{cid:{"IPv4Address":"172.31.240.2/29"},"e"*64:{"IPv4Address":"172.31.240.3/29"}}}
assert exact_edge_id(net,"172.31.240.2")==cid
container={"Id":cid,"State":{"Running":True},"NetworkSettings":{"Networks":{"mini1c-edge":{"IPAddress":"172.31.240.2"}}}}
verify_edge_container(container,cid,"172.31.240.2")
for changed in ("missing","duplicate","external"):
    candidate=copy.deepcopy(net)
    if changed=="missing":candidate["Containers"].pop(cid)
    elif changed=="duplicate":candidate["Containers"]["f"*64]={"IPv4Address":"172.31.240.2/29"}
    else:candidate["Internal"]=False
    try:exact_edge_id(candidate,"172.31.240.2")
    except AssertionError:pass
    else:raise AssertionError(changed)
for changed in ("stopped","replaced","wrong_ip"):
    candidate=copy.deepcopy(container)
    if changed=="stopped":candidate["State"]["Running"]=False
    elif changed=="replaced":candidate["Id"]="f"*64
    else:candidate["NetworkSettings"]["Networks"]["mini1c-edge"]["IPAddress"]="172.31.240.5"
    try:verify_edge_container(candidate,cid,"172.31.240.2")
    except AssertionError:pass
    else:raise AssertionError(changed)
assert 'MINI_PROXY_IP' in raw and '$(edge_id) == "$caddy"' in raw and 'edge_unchanged ||' in raw
print("MINI_LOOKUP_EXACT_EDGE_DISCOVERY_OK")
