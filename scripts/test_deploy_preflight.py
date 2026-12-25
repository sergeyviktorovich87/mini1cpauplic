"""Regression for actual Docker host/none null IPAM config."""
import json,re,subprocess,sys,tempfile
from pathlib import Path
src=(Path(__file__).resolve().parents[1]/"deploy/stage.sh").read_text()
m=re.search(r'SUBNET=\$\(python3 - "\$NETS" "\$ROUTES" <<\'PY2\'\n(.*?)\nPY2\n\)',src,re.S)
assert m
with tempfile.TemporaryDirectory() as d:
 p=Path(d)
 (p/"nets.json").write_text(json.dumps([{"Name":"host","IPAM":{"Config":None}},{"Name":"none","IPAM":{"Config":None}},{"Name":"bridge","IPAM":{"Config":[{"Subnet":"172.17.0.0/16"}]}},{"Name":"other","IPAM":{"Config":[{"Subnet":"172.31.240.0/29"}]}}]))
 (p/"routes.json").write_text(json.dumps([{"dst":"default"},{"dst":"172.30.240.0/24"}]))
 r=subprocess.check_output([sys.executable,"-c",m.group(1),str(p/"nets.json"),str(p/"routes.json")],text=True).strip()
 assert r=="172.31.240.8/29",r
print("PREFLIGHT_NULL_CONFIG_REGRESSION_OK")
