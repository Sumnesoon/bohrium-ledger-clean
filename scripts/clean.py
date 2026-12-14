"""LedgerClean 2.0. Exact long-table cleaning, Python 3.10+."""
import argparse, csv, hashlib, io, json, re, sys, tempfile
from collections import Counter, defaultdict
from decimal import Decimal,InvalidOperation
from fractions import Fraction
from pathlib import Path
from statistics import median

STATES = "ok lt missing nd invalid conflict".split()
SUSPECT = {"", "NA", "N/A", "ND", "-999", "9999", "<LOD", "INF", "NAN", "NULL"}
NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n",encoding="utf8")

def save(path, fields, rows):
    with path.open("w", encoding="utf8", newline="") as f:
        w=csv.DictWriter(f, fields, lineterminator="\r\n")
        w.writeheader()
        w.writerows(rows)

def number(x):
    text=str(x).replace("−","-")
    require(NUMBER.fullmatch(text) and len(text)<=512,"bad numeric syntax")
    try:n=Decimal(text)
    except InvalidOperation:raise ValueError("unsafe exponent")
    require(abs(n.as_tuple().exponent)<=512,"unsafe exponent")
    return Fraction(n)

def exact(x):
    d=x.denominator
    places=0
    while d%2==0 or d%5==0:
        d//=10 if d%10==0 else 2 if d%2==0 else 5
        places+=1
    require(d==1,"nonterminating conversion: explicit rounding policy required")
    n=str(abs(x.numerator)*10**places//x.denominator).zfill(places+1)
    return ("-" if x<0 else "")+(n[:-places]+"."+n[-places:] if places else n)

def load(spec):
    if isinstance(spec,str):
        spec={"path":spec}
    p=Path(spec["path"])
    raw=p.read_bytes()
    enc=spec.get("encoding") or ("utf-16" if raw.startswith((b"\xff\xfe",b"\xfe\xff")) else "utf-8-sig")
    s=raw.decode(enc,errors="strict")
    require(s.strip() and "\0" not in s and "\ufffd" not in s, f"{p}: empty or damaged text")
    lines=s.splitlines(keepends=True)
    skip=spec.get("skip",0)
    while skip<len(lines) and (not lines[skip].strip() or lines[skip].lstrip().startswith("#")):
        skip+=1
    require(0<=skip<len(lines),f"{p}: no header")
    sep=spec.get("sep") or csv.Sniffer().sniff(lines[skip], delimiters=",;\t|").delimiter
    reader=csv.reader(io.StringIO("".join(lines[skip:]),newline=""),delimiter=sep,strict=True)
    header=next(reader)
    require(all(h.strip() for h in header) and len(set(header))==len(header)>1,f"{p}: ambiguous header")
    rows=[]
    loc=[]
    for row in reader:
        require(len(row)==len(header),f"{p} line {reader.line_num+skip}: ragged input")
        rows.append(dict(zip(header,row)))
        loc.append(reader.line_num+skip)
    require(rows,f"{p}: no data")
    return rows,dict(file=p.name,sha256=hashlib.sha256(raw).hexdigest(),encoding=enc,sep=sep,
                     skipped=skip,columns=header,rows=len(rows),lines=loc)

def profile(rows,meta):
    cols={}
    for k in meta["columns"]:
        vals=[r[k] for r in rows]
        nums=[]
        for v in vals:
            try: nums.append(number(v))
            except (ValueError, ArithmeticError): pass
        info=dict(distinct=len(set(vals)),numeric=len(nums),blank=sum(not v.strip() for v in vals),
                  candidates=dict(Counter(v for v in vals if v.strip().upper() in SUSPECT)))
        if nums:
            mid=median(nums)
            mad=median([abs(n-mid) for n in nums])
            info.update(minimum=exact(min(nums)),maximum=exact(max(nums)),
                        extreme_candidates=sum(abs(n-mid)>8*mad for n in nums) if mad else None)
        cols[k]=info
    return {**meta,"fields":cols,"inspect_header":len(rows)>1 and
            all(not NUMBER.fullmatch(v) for v in rows[0].values())}

def mapping(entries):
    if isinstance(entries,dict):
        rows,_=load(entries["source"])
        entries=[[row[k] for k in entries["fields"]] for row in rows]
    table=defaultdict(set)
    for m,u,target,factor,offset in entries:
        require(not isinstance(factor,float) and not isinstance(offset,float),"use string coefficients")
        def coefficient(v):
            n,sep,d=str(v).partition("/")
            return number(n)/(number(d) if sep else 1)
        a,b=coefficient(factor),coefficient(offset)
        require(a>0 and target,"bad unit map")
        table[m,u].add((target,a,b))
    return table

def convert(x,u,m,spec,table):
    def reject(reason):return x,u,"invalid",reason
    if not spec:return reject("unknown metric")
    choices=table.get((m,u),set())
    if len(choices)!=1:return reject("ambiguous unit" if choices else "unknown unit")
    target,a,b=next(iter(choices))
    if target!=spec["target"]:return reject("target mismatch")
    for code in ("missing","nd"):
        if x in spec.get(code,[]):return "",target,code,code
    lt=x.startswith("<") and spec.get("lt",False)
    v=x[1:] if lt else x
    if spec.get("comma"):v=v.replace(",",".")
    try:t=number(v)*a+b
    except (ValueError,ArithmeticError):return reject("syntax, nonfinite or exponent")
    if ("min" in spec and t<number(spec["min"])) or ("max" in spec and t>number(spec["max"])):
        return reject("outside QC")
    try:out=exact(t)
    except ValueError:return reject("inexact conversion")
    return ("<" if lt else "")+out,target,"lt" if lt else "ok","converted"

def summary(rows,metric,changes):
    def counts(seq,names):
        c=Counter(seq)
        return {k:c[k] for k in names}
    by=defaultdict(list)
    for r in rows:by[r[metric]].append(r["status"])
    return dict(counts=dict(rows=len(rows),changes=changes,
                **counts((r["status"] for r in rows),STATES),
                **counts((r["action"] for r in rows),["keep","merge","hold"])),
                per_metric={k:counts(v,STATES) for k,v in by.items()})

def run(plan,out):
    out=Path(out)
    require(not out.exists(),"choose a fresh output path")
    tables=[load(f) for f in plan["files"]]
    require(tables and len({m["file"] for _,m in tables})==len(tables),"empty or duplicate sources")
    profiles=[profile(r,m) for r,m in tables]
    header=tables[0][1]["columns"]
    metric,value,unit=plan["fields"]
    keys=plan["key"]
    normal=plan.get("upper",[])
    require(len({metric,value,unit})==3 and keys and set(keys+normal+[metric,value,unit])<=set(header),
            "missing fields or key")
    require(not set(normal)&{value,unit} and not set(header)&{"file","line","status","action"},"reserved or overlapping fields")
    require(not set(keys)&{value,unit},"group by identifiers, not measurements")
    require(all(meta["columns"]==header for _,meta in tables),"align table headers before use")
    table=mapping(plan["units"])
    for spec in plan["metrics"].values():
        require(spec.get("target"),"missing target unit")
        require(not any(isinstance(spec.get(k),float) for k in ("min","max")),"use exact string bounds")
        require(not set(spec.get("missing",[]))&set(spec.get("nd",[])),"ambiguous missing token")
        if "min" in spec and "max" in spec:require(number(spec["min"])<=number(spec["max"]),"QC range reversed")
    counts=Counter()
    for (raw,meta),prof in zip(tables,profiles):
        units=Counter()
        for r in raw:
            key=tuple(r[k].strip().upper() if k in normal else r[k] for k in keys)
            require(all(v.strip() for v in key),f"{meta['file']}: empty key")
            counts[key]+=1
            units[r[metric],r[unit]]+=1
        prof["unit_counts"]=[[m,u,n] for (m,u),n in units.items()]
    rows,events,details=[],[],[]
    groups=defaultdict(list)
    for raw,meta in tables:
        for orig,line in zip(raw,meta["lines"]):
            ref=dict(file=meta["file"],line=str(line))
            row={**ref,**orig}
            for k in normal:row[k]=row[k].strip().upper()
            m=row[metric]
            row[value],row[unit],s,reason=convert(orig[value],orig[unit],m,plan["metrics"].get(m),table)
            key=tuple(row[k] for k in keys)
            groups[key].append(len(rows))
            for k in header:
                if row[k]!=orig[k]:
                    rule="key" if k in normal else "unit" if k==unit else "missing" if s in ("missing","nd") else "numeric"
                    events.append(dict(**ref,field=k,before=orig[k],after=row[k],rule=rule))
            details.append(dict(**ref,pre=s,reason=reason))
            rows.append(dict(**row,status=s,action="hold" if s=="invalid" else "keep"))
    conflicts=[]
    for key,ids in groups.items():
        if len({(rows[i][value],rows[i][unit],rows[i]["status"]) for i in ids})>1:
            conflicts.append(key)
            for i in ids:rows[i].update(status="conflict",action="hold")
        else:
            for i in ids[1:]:
                if rows[i]["action"]=="keep":rows[i]["action"]="merge"
    report=summary(rows,metric,len(events))
    report.update(conflicts=conflicts,duplicate_groups=sum(n>1 for n in counts.values()),
                  by_rule=dict(Counter(e["rule"] for e in events)),reasons=dict(Counter(d["reason"] for d in details)),
                  columns_in=len(header),columns_out=len(header)+4)
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as t:
        stage=Path(t)/"new"
        stage.mkdir()
        save(stage/"clean.csv",list(rows[0]),rows)
        save(stage/"audit.csv",["file","line","field","before","after","rule"],events)
        save(stage/"decisions.csv",list(details[0]),details)
        frozen=dict(plan,units=[[m,u,t,str(a),str(b)] for (m,u),maps in table.items() for t,a,b in sorted(maps)])
        if isinstance(plan["units"],dict):
            frozen["unit_source"]=plan["units"]
            frozen["unit_sha256"]=load(plan["units"]["source"])[1]["sha256"]
        for name,obj in (("report",report),("profile",profiles),("rules",frozen)):dump(stage/(name+".json"),obj)
        stage.rename(out)
    return rows,events,report

class Parser(argparse.ArgumentParser):
    def error(self,message):raise ValueError(message)

def cli(main):
    try:main()
    except Exception as e:
        code=3 if isinstance(e,OSError) else 2 if isinstance(e,(ValueError,LookupError,TypeError,csv.Error,ArithmeticError)) else 4
        print(json.dumps(dict(error=type(e).__name__,message=str(e),exit=code)),file=sys.stderr)
        sys.exit(code)

def main():
    p=Parser(description="Profile delimited tables or apply a reviewed plan to a new directory")
    p.add_argument("operation",choices=["profile","run"])
    p.add_argument("paths",nargs="+",help="source files for profile, or PLAN.json OUTPUT for run")
    a=p.parse_args()
    if a.operation=="profile":
        print(json.dumps([profile(*load(f)) for f in a.paths]))
    else:
        require(len(a.paths)==2,"run PLAN.json OUTPUT")
        plan=json.loads(Path(a.paths[0]).read_text(encoding="utf-8-sig"),parse_float=str)
        print(json.dumps(run(plan,a.paths[1])[2]["counts"]))
if __name__=="__main__":cli(main)
