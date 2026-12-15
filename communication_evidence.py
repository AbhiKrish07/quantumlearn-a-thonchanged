"""Generate one reproducible QKD judge evidence bundle."""
from __future__ import annotations
import csv, json, platform, sys, subprocess
from pathlib import Path
from communication import run_protocol_comparison, run_qber_sweep, run_end_to_end_showcase

def generate(out_dir: str = "evidence/qkd", transmissions: int = 512, trials: int = 100, seed: int = 7) -> str:
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    showcase = run_end_to_end_showcase(transmissions=transmissions, seed=seed)
    comparison = run_protocol_comparison(transmissions=transmissions, seed=seed)
    sweep = run_qber_sweep(trials=trials, transmissions=transmissions, seed=seed)
    payload = {"run_id": f"qkd-{seed}-{transmissions}-{trials}", "seed": seed, "transmissions": transmissions, "trials": trials, "showcase": showcase, "comparison": comparison, "qber_sweep": sweep}
    (out / "judge_bundle.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    (out / "comparison.json").write_text(json.dumps(comparison, indent=2), encoding="utf-8")
    (out / "showcase.json").write_text(json.dumps(showcase, indent=2), encoding="utf-8")
    (out / "qber_sweep.json").write_text(json.dumps(sweep, indent=2), encoding="utf-8")
    with (out / "qber_sweep.csv").open("w", newline="") as f:
        fields=["scenario","trials","mean_qber","stdev_qber","ci95_qber","min_qber","max_qber"]; w=csv.DictWriter(f,fieldnames=fields); w.writeheader()
        for p in sweep["points"]: w.writerow({k:p[k] for k in fields})
    bars="\n".join(f"{p['scenario']:8} | {'#'*min(60,max(1,round(p['mean_qber']*200)))} {p['mean_qber']:.2%}" for p in sweep["points"])
    (out / "qber_plot.txt").write_text("QBER mean plot (each # ~= 0.5%)\n\n"+bars+"\n", encoding="utf-8")
    env={"python":sys.version,"platform":platform.platform(),"seed":seed,"transmissions":transmissions,"trials":trials,"execution_label":"software simulation; no hardware claim"}
    try: env["git_revision"]=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    except Exception: env["git_revision"]="uncommitted workspace"
    (out / "environment.json").write_text(json.dumps(env, indent=2), encoding="utf-8")
    (out / "requirements.lock.txt").write_text("Python "+platform.python_version()+"\nnumpy\nqiskit==1.4.6 (if installed)\ncryptography (if installed)\nreportlab (if installed)\n", encoding="utf-8")
    rows=comparison["comparison"]
    table="| Protocol | Yield | QBER | Eve signal | Loss sensitivity | Assumptions |\n|---|---:|---:|---|---|---|\n"+"\n".join(f"| {r['protocol']} | {r['key_rate']:.3f} | {r['qber']:.2%} | {r['eve_signal']} | {r['loss_sensitivity']} | {r['assumptions']} |" for r in rows)
    stages="\n".join(f"{i+1}. **{s['stage']}** — {s['detail']}" for i,s in enumerate(showcase["stages"]))
    md=f"""# QKD Judge Evidence Bundle

## Reproducible run

- Run ID: `qkd-{seed}-{transmissions}-{trials}`
- Command: `python3 -m communication_evidence`
- Seed: `{seed}`
- Transmissions: `{transmissions}`
- Repeated QBER trials: `{trials}`
- Expected: baseline QBER near 0, Eve QBER near 25%, secure showcase retains a key below threshold.

## End-to-end showcase

Objective: {showcase['objective']}

{stages}

### Actual output

```json
{json.dumps(showcase['actual_output'], indent=2)}
```

## Finite-key disclosure

The BB84 output includes sample size, sample errors, Wilson QBER interval, error-correction leakage, smooth-min-entropy estimate, privacy-amplification output length, and failure probability. This is an estimate only; no composable finite-key proof is claimed.

## Protocol comparison

{table}

## Raw evidence

`judge_bundle.json`, `comparison.json`, `showcase.json`, `qber_sweep.json`, `qber_sweep.csv`, `qber_plot.txt`, `environment.json`, and `requirements.lock.txt`.
"""
    (out / "REPORT.md").write_text(md, encoding="utf-8")
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen.canvas import Canvas
        c=Canvas(str(out/"REPORT.pdf"), pagesize=letter); width,height=letter; y=height-48
        for line in md.splitlines():
            if y<42: c.showPage(); y=height-48
            c.setFont("Helvetica-Bold" if line.startswith("#") else "Helvetica", 9 if not line.startswith("#") else 12)
            c.drawString(42,y,line[:125]); y-=14
        c.save()
    except Exception:
        (out / "REPORT.pdf.unavailable").write_text("Install reportlab to render the PDF report.", encoding="utf-8")
    return str(out)

if __name__ == "__main__": print(generate())
