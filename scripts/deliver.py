"""Compile a reviewed dictionary, reconcile and publish deterministic outputs."""
import sys
sys.dont_write_bytecode=True
import csv,hashlib,json,platform,tempfile
from pathlib import Path
import clean,verify
from clean import require,load,save,dump

def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"),parse_float=str)

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def compile_plan(cfg):
    plan=dict(cfg)
    plan.setdefault("fields",["metric","value","unit"])
    defaults=plan.pop("defaults",{})
    metrics={}
    for name,spec in plan['metrics'].items():
        params={**defaults,**spec}
        params['missing']=params.get('missing',[])+params.pop('extra_missing',[])
        metrics[name]=params
    plan['metrics']=metrics
    units=plan.get('units',[])
    if isinstance(units,str):
        plan['units']=dict(source=units,fields="metric unit target factor offset".split())
    elif isinstance(units,list) and plan.get('identity'):
        plan['units']=units+[[k,s['target'],s['target'],'1','0'] for k,s in metrics.items()]
    require(plan.get('units'),"supply explicit maps or authorize identity mappings")
    return plan

def draft(paths,fields):
    names=set()
    header=None
    for f in paths:
        rows,meta=load(f)
        require(header in (None,meta['columns']),"align headers first")
        header=meta['columns']
        require(set(fields)<=set(header),"set --fields METRIC VALUE UNIT")
        names.update((r[fields[0]],r[fields[2]]) for r in rows)
    return dict(case_id=None,files=paths,fields=fields,key=[],upper=[],sources=[],metrics={
        m:{"target":None} for m,u in sorted(names)},units=[[m,u,None,None,None] for m,u in sorted(names)])

def table(path):
    with path.open(encoding="utf-8",newline="") as f:return list(csv.DictReader(f,strict=True))

def deliver(config="plan.json",out="output"):
    cfg=read(config)
    p=compile_plan(cfg)
    require(p.get("case_id") and p.get("sources"),"provide case_id and evidence source paths")
    src=[Path(x if isinstance(x,str) else x["path"]) for x in p["files"]]
    if isinstance(p['units'],dict):
        u=p['units']['source']
        src.append(Path(u if isinstance(u,str) else u['path']))
    src.extend(map(Path,p['sources']))
    src=list(dict.fromkeys(src))
    require(len(set(x.name for x in src))==len(src),"duplicate source basename")
    hashes={x.name:sha(x) for x in src}
    home=Path(__file__).parent
    out=Path(out)
    require(not out.is_symlink(),"symlink output")
    out.parent.mkdir(exist_ok=True,parents=True)
    layout=p.get("layout",{})
    many=len(p["files"])>1
    with tempfile.TemporaryDirectory(dir=out.parent) as t:
        stage=Path(t)/"publish"
        ledger=stage/"evidence"
        rows,events,report=clean.run(p,ledger)
        verified=verify.verify(ledger)
        require(verified==report["counts"],"totals diverged")
        original=list(rows[0])[2:-2]
        prefix=['file'] if many else []
        ids=layout.get("ids",prefix+["id"] if "id" in original else ["file","line"])
        cols=layout.get("columns",(prefix if "id" in original else ["file","line"])+original+["status","action"])
        require(ids and len(set(ids))==len(ids) and set(ids)<=set(cols) and not set(ids)&{"field","before","after","rule"},"invalid audit key")
        require(cols and len(set(cols))==len(cols) and set(cols)<=set(rows[0]),"invalid columns")
        require(not set(ids)&(set(p["fields"][1:])|set(p.get("upper",[]))|{"status","action"}),"use stable audit IDs")
        addresses={(r['file'],r['line']):{k:r[k] for k in ids} for r in rows}
        require(len({tuple(x.values()) for x in addresses.values()})==len(rows) and
                all(v.strip() for x in addresses.values() for v in x.values()),"blank or duplicate audit key")
        codes=layout.get("rules",{})
        require(set(codes)<={"key","unit","numeric","missing"},"unexpected rule alias")
        def edit(e):
            return {**addresses[e["file"],e["line"]],**{k:e[k] for k in ["field","before","after"]},
                    "rule":codes.get(e["rule"],e["rule"])}
        fields=ids+["field","before","after","rule"]
        save(stage/"clean.csv",cols,({k:r[k] for k in cols} for r in rows))
        save(stage/"audit.csv",fields,map(edit,events))
        notes=list(p.get("limitations",[]))
        for k in report['conflicts']:
            notes.append("Held discordant group "+json.dumps(k,ensure_ascii=False))
        for reason,n in report["reasons"].items():
            if reason not in {"converted","missing","nd"}:notes.append(f"{reason} ({n} before grouping), raw readings retained")
        notes.append("No imputation or population inference. Held observations require review.")
        result=dict(case_id=p["case_id"],status=p.get("status","complete"),sources=list(hashes),
                    uncertainty=notes,counts=verified,per_metric=report["per_metric"])
        require(result['status'] in ('complete','partial'),"invalid status")
        for k,v in p.get('extra',{}).items():
            require(k not in result,"cannot overwrite computed fields")
            result[k]=v
        require(set(p.get("required",[]))<=set(result),"unmapped output contract")
        dump(stage/"result.json",result)
        require(read(stage/"result.json")==result,"JSON mismatch")
        projected=table(stage/"clean.csv")
        raw=table(ledger/"clean.csv")
        require(projected==[{k:r[k] for k in cols} for r in raw],"projection mismatch")
        require(table(stage/"audit.csv")==list(map(edit,table(ledger/"audit.csv"))),"audit mismatch")
        require(hashes=={x.name:sha(x) for x in src},"source changed during run")
        dump(ledger/"manifest.json",dict(inputs=hashes,plan=sha(config),python=platform.python_version(),
             programs={n:sha(home/n) for n in ("clean.py","verify.py","deliver.py")},version="2.0",
             output={x.name:sha(x) for x in sorted(stage.iterdir()) if x.is_file()}))
        if out.exists() and any(out.iterdir()):
            def tree(d):return {x.relative_to(d):sha(x) for x in d.rglob("*") if x.is_file()}
            require(not any(x.is_symlink() for x in out.rglob("*")) and tree(out)==tree(stage),
                    "output differs, preserve it and choose a fresh directory")
        else:
            if out.exists():out.rmdir()
            stage.rename(out)
    return verified

def main():
    p=clean.Parser(description="Draft an untrusted mapping, or clean and verify a reviewed plan")
    p.add_argument("--draft",nargs="+",help="print an incomplete plan for these sources")
    p.add_argument("--fields",nargs=3,default=["metric","value","unit"])
    p.add_argument("--plan",default="plan.json")
    p.add_argument("--out",default="output")
    a=p.parse_args()
    print(json.dumps(draft(a.draft,a.fields) if a.draft else deliver(a.plan,a.out),ensure_ascii=True))
if __name__=="__main__":clean.cli(main)
