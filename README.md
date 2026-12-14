# LedgerClean 2.0

Python 3.10+ standard library. No installation or network. Run from the package root or resolve all input paths relative to your working directory. Designed for in-memory long tables transcribed from published aggregate data. The included example is synthetic.

```sh
python scripts/clean.py profile example/data.csv
python scripts/clean.py run example/plan.json demo
python scripts/verify.py demo
```

Example only. Five records produce one keep, one merge, three hold and six cell edits. Two different units yield one equivalent observation. ND and zero remain a conflict. An unknown scale stays unchanged. Choose a new output directory for every run.

## Verified delivery

From the package root run `python scripts/deliver.py --plan example/plan.json --out demo-final`. This calls both engines, checks the CSV projection and JSON against verified results, and publishes a complete directory. Inputs remain read-only. Repeating the command accepts byte-identical output only. Changed outputs require a fresh directory. The evidence subfolder retains the full ledger and SHA-256 manifest, including interpreter version. Retain original files and the reviewed plan for replay.

To draft a plan run `python scripts/deliver.py --draft example/data.csv --fields analyte reading scale`. Inspect the printed skeleton, fill in the case, grouping key, rule sources, metric policies and supported conversion rows. Remove unsupported mapping rows to hold unknown units. No conversion factors are guessed. Profile and confirm any complex headers first.

The layout object can specify columns in clean.csv, immutable audit ids, and a rules dictionary for key, numeric, unit and missing labels. Derived labels follow the base engine below. Output counts include all statuses and actions. sources lists input and rule document basenames. uncertainty records held keys, reasons and limitations. Only use status complete when the work order is fulfilled. A new artifact schema beyond these fields requires a separate adapter in the work directory.

## Plan

- files is an ordered list of distinct basenames with identical headers. Use paths or objects such as `{"path":"table.tsv","sep":"\t","encoding":"utf-8-sig","skip":2}`. Defaults detect UTF-16 BOM or strict UTF-8, skip leading blank and # lines and sniff comma, tab, semicolon or pipe. For nonstandard layouts inspect and map headers first. Reserved names are file, line, status and action.
- fields names the metric, value and unit columns in order. key lists grouping columns. Include the metric when needed. upper trims and uppercases only the listed columns. Supply a stable unique key when grouping is inappropriate.
- metrics maps exact metric strings to target, optional inclusive min and max, literal missing and nd lists, and optional true flags comma for decimal commas and lt for a leading less-than. No automatic sentinel replacement. Use string values for bounds and coefficients. Tokens match before numeric parsing. Thousands separators require prior clarification.
- units is a list of [metric,source,target,factor,offset] or `{"source":"units.csv","fields":["metric","unit","target","factor","offset"]}`. Use x times factor plus offset, including positive rational factors such as "5/9". Duplicate identical maps collapse. Inconsistent maps or absent units block conversion even for missing values. The caller must substantiate dimensional equivalence.
- Record evidence locations in an evidence object. Keep the original materials read-only alongside rerun instructions and the plan.

## Output

clean.csv preserves file order and raw columns except documented edits. line is the physical ending line, header included. audit.csv records changed strings only. Rules key, missing, unit and numeric identify the transformation before grouping. decisions.csv keeps the original disposition and reason. report.json counts all final states, including held and merged records, plus pre-group reasons. profile.json preserves input hashes, dimensions, locations, type and token diagnostics. Extreme candidates use eight median absolute deviations on parseable raw values when dispersion is nonzero. These mixed-unit diagnostics never authorize removal. rules.json freezes the applied plan.

No row is dropped. Compare normalized value, unit and state per key. Hold every discordant member. Otherwise hold invalid rows and merge later equivalent valid rows into the first. Nonfinite, out-of-range, inexact repeating decimals and unsupported inputs stay raw for review. Numbers are limited to 512 characters and absolute decimal exponents of 512. Normalize units on recognized missing/nd rows and leave their values blank. Adapt if the work order differs.

Verification replays conversions with the same arithmetic kernel and independently reconstructs edits, groups and report from disk. Independently spot-check the underlying scientific rules and boundary conversions. A successful check cannot validate a wrong dictionary. For reproducible comparisons retain exact Python version, input snapshots and scripts with their hashes. No random seed is needed.

Exit 0 means execution succeeded, including possible holds. Exit 2 means malformed input or plan, 3 I/O failure, 4 unexpected error. Read stderr before retrying. Maintain by updating versioned plans, rerunning the example and testing any new boundary on a fresh directory.
