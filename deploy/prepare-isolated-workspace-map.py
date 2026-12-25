#!/usr/bin/env python3
"""Generate a private review candidate only; never reads an installed database."""
import argparse, hashlib, json
from uuid import UUID

def make_mapping(owner, legacy_org_id):
    if not owner or len(owner)>150 or any(ord(c)<32 or 0xd800<=ord(c)<=0xdfff for c in owner):
        raise ValueError("Invalid owner username")
    org=UUID(legacy_org_id)
    if str(org)!=legacy_org_id:
        raise ValueError("Use exact canonical organization UUID")
    def wid(kind):
        raw=hashlib.sha256(("mini1c reviewed initial scope v1:"+str(org)+":"+owner+":"+kind).encode()).digest()[:16]
        return str(UUID(bytes=raw,version=4))
    return {"workspaces":[
        {"id":wid("legacy"),"name":"ТЕСТ — прежние данные","owner":owner,"organizations":[str(org)]},
        {"id":wid("business"),"name":"Рабочий аккаунт","owner":owner,"organizations":[]},
    ],"platform_administrators":[owner]}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--owner",required=True)
    p.add_argument("--legacy-org-id",required=True,help="Explicit existing TEST organization UUID, verified by owner")
    a=p.parse_args()
    print(json.dumps(make_mapping(a.owner,a.legacy_org_id),ensure_ascii=False,indent=2))
