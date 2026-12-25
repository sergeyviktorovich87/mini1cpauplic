"""Read-only guarded additive 0022 migration fingerprint. No repair or raw data output."""
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path
from paper_rollback_guard import inspect_state, unique_object

REGISTRY_MIGRATION = "0022_party_registry_details"
REGISTRY_TABLE = "ledger_partyregistrydetails"
LIMITS = {"full_name":300,"ogrn":15,"management_name":180,"management_post":120,"entrepreneur_name":180}
COLS = [("id","INTEGER",1,1),("inn","VARCHAR(12)",1,0),("kpp","VARCHAR(9)",1,0),("data","TEXT",1,0),("party_id","CHAR(32)",1,0)]


def require(condition):
    if not condition: raise ValueError("Unconfirmed legacy or registry schema")


def registry_metadata(db):
    applied=db.execute("SELECT COUNT(*) FROM django_migrations WHERE app='ledger' AND name=?",(REGISTRY_MIGRATION,)).fetchone()[0]
    table=db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",(REGISTRY_TABLE,)).fetchall()
    require(applied in (0,1) and len(table)==applied)
    if not applied:
        require(not db.execute("SELECT 1 FROM sqlite_master WHERE tbl_name=? OR name=?",(REGISTRY_TABLE,REGISTRY_TABLE)).fetchone())
        return False
    require([(r[1],r[2].upper(),r[3],r[5]) for r in db.execute("PRAGMA table_info(ledger_partyregistrydetails)")]==COLS)
    require(all(r[4] is None for r in db.execute("PRAGMA table_info(ledger_partyregistrydetails)")))
    foreign=db.execute("PRAGMA foreign_key_list(ledger_partyregistrydetails)").fetchall()
    require(len(foreign)==1 and foreign[0][2:8]==("ledger_party","party_id","id","NO ACTION","NO ACTION","NONE"))
    indexes=db.execute("PRAGMA index_list(ledger_partyregistrydetails)").fetchall()
    require(len(indexes)==1 and indexes[0][2:]==(1,"u",0))
    require(re.fullmatch(r"sqlite_autoindex_ledger_partyregistrydetails_[0-9]+",indexes[0][1]) is not None)
    require([x[2] for x in db.execute('PRAGMA index_info("'+indexes[0][1]+'")')]==["party_id"])
    sql=table[0][0]
    require("JSON_VALID" in sql and "DEFERRABLE INITIALLY DEFERRED" in sql)
    require(not db.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name=?",(REGISTRY_TABLE,)).fetchone())
    for inn,kpp,raw in db.execute("SELECT inn,kpp,data FROM ledger_partyregistrydetails"):
        require(type(inn) is str and re.fullmatch(r"[0-9]{10}|[0-9]{12}",inn) is not None)
        require(type(kpp) is str and (kpp=="" or re.fullmatch(r"[0-9]{9}",kpp) is not None))
        fields=json.loads(raw,object_pairs_hook=unique_object)
        require(type(fields) is dict and set(fields)==set(LIMITS))
        for key,limit in LIMITS.items():
            val=fields[key]
            require(type(val) is str and len(val)<=limit and not any(ord(c)<32 or 0xD800<=ord(c)<=0xDFFF for c in val))
    return True


def quote_identifier(value):
    return '"'+value.replace('"','""')+'"'


def digest_item(digest,value):
    raw=json.dumps(value,ensure_ascii=True,separators=(",",":"),default=lambda x:{"$bytes":x.hex()} if isinstance(x,bytes) else repr(x)).encode()
    digest.update(len(raw).to_bytes(8,"big"));digest.update(raw)


def snapshot(path,mode="compatible"):
    p=Path(path)
    require(p.is_file() and not p.is_symlink() and mode in ("pre","post","compatible"))
    with sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True,timeout=4) as db:
        db.execute("PRAGMA query_only=ON");db.execute("BEGIN")
        applied=registry_metadata(db)
        require(mode=="compatible" or (mode=="post")==applied)
        # 0021 guard keeps prior paper forms, triggers, historical VAT and FK integrity.
        require(inspect_state(p,same_schema=True,registry_applied=applied)=="safe")
        schema=db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall()
        legacy=hashlib.sha256();registry=hashlib.sha256()
        for row in schema:
            if row[2]==REGISTRY_TABLE:
                if applied:digest_item(registry,["schema",row])
            else:digest_item(legacy,["schema",row])
        count=0
        for kind,name,_,_ in schema:
            if kind!="table" or name=="django_migrations":continue
            columns=db.execute("PRAGMA table_info("+quote_identifier(name)+")").fetchall()
            keys=[r[1] for r in sorted(columns,key=lambda r:r[5]) if r[5]>0]
            query="SELECT * FROM "+quote_identifier(name)
            if name=="sqlite_sequence":query+=" WHERE name NOT IN ('"+REGISTRY_TABLE+"','django_migrations') ORDER BY name"
            elif keys:query+=" ORDER BY "+",".join(map(quote_identifier,keys))
            else:query+=" ORDER BY rowid"
            for row in db.execute(query):
                if name==REGISTRY_TABLE:
                    digest_item(registry,["row",row]);count+=1
                else:digest_item(legacy,[name,row])
        return {"registry_applied":applied,"rows":count,"legacy":legacy.hexdigest(),"registry":registry.hexdigest()}


def compare(before,after):
    keys={"registry_applied","rows","legacy","registry"}
    require(type(before) is dict and type(after) is dict and set(before)==set(after)==keys)
    for obj in (before,after):
        require(type(obj["registry_applied"]) is bool and type(obj["rows"]) is int and obj["rows"]>=0)
        require(all(type(obj[k]) is str and re.fullmatch(r"[a-f0-9]{64}",obj[k]) for k in ("legacy","registry")))
        require(obj["registry_applied"] or obj["rows"]==0)
    require(after["registry_applied"] and before["legacy"]==after["legacy"])
    if before["registry_applied"]:
        require(before["registry"]==after["registry"] and before["rows"]==after["rows"])
    else:require(after["rows"]==0)


def compare_rollback(before,after):
    # A failed start must not silently serve changed legacy business records.
    # No auto restore: preserve any unexpected live writes for reviewed recovery.
    require(before["legacy"]==after["legacy"])
    if before["registry_applied"]:
        require(after["registry_applied"] and before["registry"]==after["registry"] and before["rows"]==after["rows"])
    elif after["registry_applied"]:
        require(after["rows"]==0)
    else:
        require(before["registry"]==after["registry"] and before["rows"]==after["rows"]==0)


if __name__=="__main__":
    try:
        if len(sys.argv)==4 and sys.argv[1]=="snapshot":
            print(json.dumps(snapshot(sys.argv[2],sys.argv[3]),sort_keys=True,separators=(",",":")))
        elif len(sys.argv)==4 and sys.argv[1]=="compare":
            compare(json.loads(sys.argv[2]),json.loads(sys.argv[3]));print("MINI_REGISTRY_LEGACY_UNCHANGED")
        elif len(sys.argv)==4 and sys.argv[1]=="rollback":
            compare_rollback(json.loads(sys.argv[2]),json.loads(sys.argv[3]));print("MINI_REGISTRY_ROLLBACK_COMPATIBLE")
        else:raise ValueError()
    except Exception:
        print("MINI_REGISTRY_SCHEMA_OR_DATA_UNCONFIRMED",file=sys.stderr);sys.exit(1)
