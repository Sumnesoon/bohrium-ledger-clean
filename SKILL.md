---
name: ledger-clean
description: Clean published aggregate tables under a work order and reconcile cell edits, QC and units. Use for dictionary-driven transcription repair, never imputation or inference.
---

Read the real case, task, data dictionary and footnotes together. Preserve case_id and every output_contract field. In Harbor use /input/case.json, work under /app/work and deliver to /app/output. Let S be this directory (/skills/weekly-skill there).

For long tables use the verified fast path. Write plan.json and run `python "$S/scripts/deliver.py"` once. Profiling, exact conversions, original cell audit, reconciliation, final projection and hash checks are built in. Avoid rewriting them. For a requested standalone runner call the CLI via subprocess with sys.executable and a relative skill path. Rerun unchanged in place.

Plan keys (JSON):
- case_id, files (ordered paths), sources (rule document paths), key (group columns), upper (trim+uppercase columns), fields (defaults to metric,value,unit).
- metrics maps each metric to target, min, max, missing and nd token arrays, comma and lt flags. All except target optional. defaults shares settings. extra_missing appends tokens.
- units is a CSV path with columns metric,unit,target,factor,offset or explicit [metric,source,target,factor,offset] rows. Use strings including rational offsets. identity=true adds target identities to inline maps only.
- layout.rules maps key, missing, numeric, unit to required rule IDs. Default clean.csv contains original columns then status,action. audit.csv uses id,field,before,after,rule. Both prepend file for multiple tables. Without id both use file,line. Override layout.ids and layout.columns together for custom keys.
- result.json includes case_id,status,sources,uncertainty,counts,per_metric. required lists mandatory keys. extra adds custom fields. Include limitations and cite rule locations in evidence.

Check output counts, held groups and source examples. Invalid readings stay raw, unresolved groups stay held. Read README.md for alternate schemas. If semantics differ, retain a reversible adapter and recheck final files. Never infer missing evidence. On error preserve partial work, inspect JSON stderr and retry only evidenced fixes in a new directory. If blocked, report partial with missing inputs, failed steps and uncertainties. Include requested code, rules, editable artifacts and rendered previews where applicable.
