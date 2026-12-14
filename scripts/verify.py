"""Independent reconciliation of LedgerClean files against immutable sources."""
import csv,json,sys
from pathlib import Path
from collections import Counter,defaultdict
sys.dont_write_bytecode=True
from clean import load,require,Parser,cli,mapping,convert

def verify(d):
    d=Path(d)
    def get(n):return json.loads((d/(n+".json")).read_text(encoding="utf8"))
    def read(n):
        with (d/(n+".csv")).open(encoding="utf8",newline="") as f:return list(csv.DictReader(f,strict=True))
    plan,profiles,rep=get("rules"),get("profile"),get("report")
    metric,value,unit=plan["fields"]
    lookup=mapping(plan["units"])
    if "unit_source" in plan:
        require(load(plan["unit_source"]["source"])[1]["sha256"]==plan["unit_sha256"] and
                mapping(plan["unit_source"])==lookup,"mapping changed")
    cleaned,dec,audit=map(read,["clean","decisions","audit"])
    orig=[]
    for spec,prof in zip(plan["files"],profiles,strict=True):
        rows,meta=load(spec)
        require(all(prof[k]==v for k,v in meta.items()),"input metadata or digest changed")
        orig.extend(dict(file=meta["file"],line=str(n),**r) for r,n in zip(rows,meta["lines"]))
    require(len(orig)==len(cleaned)==len(dec)>0,"row conservation")
    changes=Counter()
    groups=defaultdict(list)
    for i,(a,b,c) in enumerate(zip(orig,cleaned,dec)):
        require(list(b)==list(a)+["status","action"],"output schema")
        for k in ("file","line"):require(a[k]==b[k]==c[k],"row identity")
        require(c["pre"] in ("ok","lt","invalid","missing","nd"),"bad state")
        observed=(b[value],b[unit],c["pre"],c["reason"])
        require(observed==convert(a[value],a[unit],b[metric],plan["metrics"].get(b[metric]),lookup),"rule replay failed")
        if c["pre"]=="invalid":require((a[value],a[unit])==(b[value],b[unit]),"edited invalid data")
        if c["pre"] in ("missing","nd"):require(b[value]=="","imputed value")
        for k in a:
            if k in plan.get("upper",[]):require(b[k]==a[k].strip().upper(),"key edit")
            if a[k]==b[k]:continue
            require(k in plan.get("upper",[])+[value,unit],"unexpected edit")
            rule="unit" if k==unit else "key" if k!=value else "missing" if c["pre"] in ("nd","missing") else "numeric"
            changes[a["file"],a["line"],k,a[k],b[k],rule]+=1
        groups[tuple(b[k] for k in plan["key"])].append(i)
    require(changes==Counter(tuple(e[k] for k in ("file","line","field","before","after","rule")) for e in audit),"unexplained or duplicate edits")
    conflicts=[]
    for key,ids in groups.items():
        clash=len(set((cleaned[i][value],cleaned[i][unit],dec[i]["pre"]) for i in ids))>1
        if clash:conflicts.append(list(key))
        for i in ids:
            s="conflict" if clash else dec[i]["pre"]
            action="hold" if s in ("conflict","invalid") else "keep" if i==ids[0] else "merge"
            require((s,action)==(cleaned[i]["status"],cleaned[i]["action"]),"bad group disposition")
    states="ok lt missing nd invalid conflict".split()
    counts={k:0 for k in states+["keep","merge","hold"]}
    per={}
    for row in cleaned:
        counts[row["action"]]+=1
        counts[row["status"]]+=1
        per.setdefault(row[metric],dict.fromkeys(states,0))[row["status"]]+=1
    counts.update(rows=len(orig),changes=len(audit))
    expected=dict(counts=counts,per_metric=per,conflicts=conflicts,duplicate_groups=sum(len(v)>1 for v in groups.values()),
                  columns_in=len(orig[0])-2,columns_out=len(cleaned[0]),by_rule=dict(Counter(r["rule"] for r in audit)),
                  reasons=dict(Counter(r["reason"] for r in dec)))
    require(rep==expected,"report does not reconcile")
    return counts

def main():
    p=Parser(description="Reconcile one run with its original files from the same working directory")
    p.add_argument("directory")
    print(json.dumps(verify(p.parse_args().directory)))
if __name__=="__main__":cli(main)
