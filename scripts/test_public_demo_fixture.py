"""Verify the standalone public demo is explicitly fictitious and balances exactly."""
import json,re
from pathlib import Path
from uuid import UUID

p=Path(__file__).resolve().parents[1]/"fixtures/browser-demo.json"
d=json.loads(p.read_bytes())
assert d["version"]==1 and len(d["orgs"])==2 and d["current"] in {o["id"] for o in d["orgs"]}
expected=((10,12,14,22,598326,308048,290278),(4,12,4,6,95276,24457,70819))
for o,expect in zip(d["orgs"],expected):
    assert o["demo"] is True and o["profile"]["name"].startswith("ДЕМО · Учебная организация ")
    assert o["profile"]["address"]=="Учебный город, вымышленный адрес"
    for key in ("inn","kpp","bic","acc","corr"):
        assert set(o["profile"][key])=={"0"}
    assert not o["profile"]["sign"]
    people={p["id"]:p for p in o["people"]}
    goods={g["id"]:g for g in o["goods"]}
    docs={d["id"]:d for d in o["docs"]}
    for obj in [o,*people.values(),*goods.values(),*docs.values(),*o["moves"]]:assert UUID(obj["id"]).version==5
    for p in people.values():
        assert p["name"].startswith("ДЕМО · Учебный контрагент ") and p["inn"].startswith("00009")
        assert not p["email"] and not p.get("phone")
    for g in goods.values():assert g["name"].startswith("ДЕМО · Учебн") and g["code"].startswith("Д-")
    total={}
    for q in docs.values():
        assert q["demo"] is True and q["seller"]==o["profile"] and q["buyer"]==people[q["party"]]
        assert q["date"].startswith("2026-") and q["note"].startswith("ДЕМО · учебный документ") and q["no"]>9000
        assert all(l["id"] in goods and l["price"]==goods[l["id"]]["price"] for l in q["lines"])
        total[q["id"]]=sum((l["qty"]*l["price"]+500)//1000 for l in q["lines"])
    issued=sum(total[q["id"]] for q in docs.values() if q["status"]=="issued")
    paid={};sold={}
    for m in o["moves"]:
        q=docs[m["invoice"]];assert q["status"]=="issued" and q["party"]==m["party"] and q["contract"]==m["contract"]
        assert m["ref"].startswith("Учебная операция ") and m["date"].startswith("2026-")
        acc=sold if m["kind"]=="sale" else paid;acc[m["invoice"]]=acc.get(m["invoice"],0)+m["value"]
        assert 0<acc[m["invoice"]]<=total[m["invoice"]]
    assert sum(sold.values())==issued
    assert (len(people),len(goods),len(docs),len(o["moves"]),issued,sum(paid.values()),issued-sum(paid.values()))==expect
print("PUBLIC_SYNTHETIC_DEMO_SCOPE_AND_BALANCES_OK")
