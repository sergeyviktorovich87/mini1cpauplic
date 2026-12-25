"""Fail closed unless running proxy matches reviewed Compose service and restrictions."""
import hashlib, ipaddress, json, re, subprocess, sys
def verify(p, image, ident, edge, app, service_hash):
    h=p["HostConfig"]; cfg=p["Config"]; n=p["NetworkSettings"]["Networks"]
    assert p["State"]["Running"] and p["Image"]==ident
    assert cfg["Labels"]["com.docker.compose.config-hash"]==service_hash
    assert cfg["Labels"]["com.docker.compose.project"]=="mini1c-lookup" and cfg["Labels"]["com.docker.compose.service"]=="proxy"
    assert cfg["User"]=="10002:10002" and cfg["WorkingDir"]=="/app"
    assert cfg["Cmd"]==["python","/app/lookup_proxy.py"] and not cfg.get("Entrypoint")
    assert cfg["Cmd"]==image["Config"]["Cmd"] and cfg.get("Entrypoint")==image["Config"].get("Entrypoint")
    expected=set(image["Config"]["Env"])|{"LOOKUP_BIND_IP="+edge,"LOOKUP_APP_IP="+app}
    assert set(cfg["Env"])==expected and len(cfg["Env"])==len(expected)
    assert h["ReadonlyRootfs"] and not h.get("PortBindings") and not h.get("PublishAllPorts")
    assert not h.get("Privileged") and not h.get("CapAdd") and set(h.get("CapDrop") or [])=={"ALL"}
    assert set(h.get("SecurityOpt") or []) in ({"no-new-privileges:true"},{"no-new-privileges"})
    assert h["RestartPolicy"]=={"Name":"unless-stopped","MaximumRetryCount":0}
    assert h["PidsLimit"]==24 and h["Memory"]==96*1024*1024 and h["NanoCpus"]==250000000
    assert set((h.get("Tmpfs") or {}).keys())=={"/tmp"} and set(h["Tmpfs"]["/tmp"].split(","))=={"rw","noexec","nosuid","nodev","size=8m"}
    for field in ("Dns","DnsOptions","DnsSearch","ExtraHosts","Links","VolumesFrom","Devices","DeviceRequests","DeviceCgroupRules","GroupAdd","Sysctls","Ulimits"):
        assert not h.get(field),field
    for field in ("CpuShares","CpuPeriod","CpuQuota","CpuRealtimePeriod","CpuRealtimeRuntime","BlkioWeight","OomScoreAdj","MemoryReservation","KernelMemory","KernelMemoryTCP"):
        assert not h.get(field),field
    assert h.get("MemorySwap",0) in (0,192*1024*1024)
    for field in ("CpusetCpus","CpusetMems","PidMode","UTSMode","UsernsMode","CgroupParent","CgroupnsMode"):
        assert h.get(field) in (None,"","private"),field
    assert not h.get("OomKillDisable") and not h.get("Init")
    assert h["LogConfig"]["Type"]=="none" and not h["LogConfig"].get("Config")
    assert set(n)=={"mini1c-edge","mini1c-lookup_egress"}
    assert n["mini1c-edge"]["IPAddress"]==edge and n["mini1c-edge"]["GwPriority"]==-1 and n["mini1c-lookup_egress"]["GwPriority"]==1
    assert set(n["mini1c-edge"].get("Aliases") or [])=={"mini1c-lookup-proxy-1","proxy","mini1c-lookup"}
    assert set(n["mini1c-lookup_egress"].get("Aliases") or [])=={"mini1c-lookup-proxy-1","proxy"}
    assert len(p["Mounts"])==1
    m=p["Mounts"][0]
    assert (m["Type"],m["Source"],m["Destination"],m["RW"],m["Propagation"])==("bind","/etc/mini1c-lookup/dadata-token","/run/secrets/dadata_token",False,"rprivate")
def exact_edge_id(network, edge):
    assert network["Name"]=="mini1c-edge" and network["Internal"] is True
    expected=ipaddress.IPv4Address(edge)
    peers=[cid for cid,endpoint in network["Containers"].items()
           if ipaddress.IPv4Interface(endpoint["IPv4Address"]).ip==expected]
    assert len(peers)==1 and re.fullmatch(r"[a-f0-9]{64}",peers[0])
    return peers[0]

def verify_edge_container(container,cid,edge):
    assert container["Id"]==cid and container["State"]["Running"] is True
    assert container["NetworkSettings"]["Networks"]["mini1c-edge"]["IPAddress"]==edge

def locate_edge(edge):
    net=json.loads(subprocess.check_output(["docker","network","inspect","mini1c-edge"],stderr=subprocess.DEVNULL))[0]
    cid=exact_edge_id(net,edge)
    container=json.loads(subprocess.check_output(["docker","inspect",cid],stderr=subprocess.DEVNULL))[0]
    verify_edge_container(container,cid,edge)
    return cid

if __name__=="__main__":
    try:
        if len(sys.argv)==3 and sys.argv[1]=="--edge":
            print(locate_edge(sys.argv[2]));sys.exit(0)
        cid,ident,edge,app,service_hash=sys.argv[1:]
        p=json.loads(subprocess.check_output(["docker","inspect",cid],stderr=subprocess.DEVNULL))[0]
        image=json.loads(subprocess.check_output(["docker","image","inspect",ident],stderr=subprocess.DEVNULL))[0]
        verify(p,image,ident,edge,app,service_hash)
        # Compare actual HostConfig and effective command/env/mount/net aliases
        # on recreation, without emitting raw inspect JSON or credentials.
        stable={"host":p["HostConfig"],"mounts":p["Mounts"],"cmd":p["Config"]["Cmd"],
                "entry":p["Config"].get("Entrypoint"),"env":sorted(p["Config"]["Env"]),
                "user":p["Config"]["User"],"workdir":p["Config"]["WorkingDir"]}
        print(hashlib.sha256(json.dumps(stable,sort_keys=True,separators=(",",":")).encode()).hexdigest())
    except Exception:
        print("MINI_LOOKUP_EFFECTIVE_CONFIG_NOT_CONFIRMED",file=sys.stderr)
        sys.exit(1)
