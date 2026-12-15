"""Generate the reproducible QKD evidence bundle: raw data (CSV/JSON), figures, manifest with versions, seeds and SHA-256 hashes.
Everything is a software simulation."""
from __future__ import annotations
import csv, hashlib, importlib.metadata as md, json, platform, subprocess, sys
from pathlib import Path
import qkd_core as K
from communication import run_protocol_comparison, run_end_to_end_showcase, run_trusted_network, run_b92, run_e91, run_qrng, module_catalog

def _w(p: Path, obj): p.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8")
def _sha(p: Path) -> str: return hashlib.sha256(p.read_bytes()).hexdigest()

def _pinned() -> str:
    names = ["numpy", "scipy", "qiskit", "qiskit-aer", "cryptography", "fastapi", "uvicorn", "reportlab", "matplotlib"]; out = [f"# python {platform.python_version()}  ({platform.platform()})"]
    for n in names:
        try: out.append(f"{n}=={md.version(n)}")
        except Exception: pass
    return "\n".join(out) + "\n"

def _figures(out: Path, study: dict):
    try:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    except Exception: return []
    made = []; cells = study["cells"]; noises = sorted({c["noise"] for c in cells}); eves = sorted({c["eve"] for c in cells})
    fig, ax = plt.subplots(figsize=(6.5, 4))
    for p in noises:
        row = [c for c in cells if c["noise"] == p]; ax.errorbar([c["eve"] for c in row], [c["mean_qber"] for c in row], yerr=[c["ci95"] for c in row], marker="o", capsize=3, label=f"noise p={p}")
    ax.axhline(K.QBER_ABORT, color="red", ls="--", label="abort 11%"); ax.set_xlabel("Eve interception fraction"); ax.set_ylabel("sampled QBER"); ax.set_title("BB84 QBER vs eavesdropping and noise (mean ± 95% CI)"); ax.legend(fontsize=7); fig.tight_layout()
    fig.savefig(out / "qber_vs_eve.png", dpi=140); plt.close(fig); made.append("qber_vs_eve.png")
    import numpy as np
    H = np.array([[next(c["abort_rate"] for c in cells if c["noise"] == p and c["eve"] == f) for f in eves] for p in noises])
    fig, ax = plt.subplots(figsize=(5.5, 4)); im = ax.imshow(H, origin="lower", aspect="auto", vmin=0, vmax=1, cmap="viridis")
    ax.set_xticks(range(len(eves)), [str(f) for f in eves]); ax.set_yticks(range(len(noises)), [str(p) for p in noises]); ax.set_xlabel("Eve fraction"); ax.set_ylabel("noise p"); ax.set_title("Abort rate"); fig.colorbar(im); fig.tight_layout()
    fig.savefig(out / "abort_rate_heatmap.png", dpi=140); plt.close(fig); made.append("abort_rate_heatmap.png"); return made

def generate(out_dir: str = "evidence/qkd", transmissions: int = 2000, trials: int = 100, seed: int = 7) -> str:
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    study = K.qber_study(transmissions, trials, seed=seed, include_raw=True)
    raw = study.pop("raw")
    with (out / "qber_study_raw.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(raw[0])); w.writeheader(); w.writerows(raw)
    with (out / "qber_study_summary.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(study["cells"][0])); w.writeheader(); w.writerows(study["cells"])
    _w(out / "qber_study.json", study)
    runs = {"showcase": run_end_to_end_showcase(transmissions=transmissions, seed=seed), "comparison": run_protocol_comparison(transmissions=transmissions, seed=seed, trials=20),
            "b92": run_b92(transmissions=20000, seed=seed), "b92_eve": run_b92(transmissions=20000, eve_probability=1, seed=seed), "e91": run_e91(transmissions=30000, seed=seed), "e91_eve": run_e91(transmissions=30000, eve_probability=1, seed=seed),
            "network_chain": run_trusted_network(nodes=3, seed=seed, message="Quantum research confirmed"), "network_mesh_reroute": run_trusted_network(topology="mesh", compromised_edge="Alice-Relay 1", seed=seed, message="Quantum research confirmed"),
            "qrng_aer": run_qrng(bits=20000, seed=seed), "qrng_biased_control": run_qrng(bits=20000, seed=seed, source="biased_control"), "qrng_correlated_control": run_qrng(bits=20000, seed=seed, source="correlated_control")}
    for k, v in runs.items():
        v = dict(v)
        if isinstance(v.get("run"), dict): v["run"] = {a: b for a, b in v["run"].items() if a not in ("rows", "raw_trace")}      # showcase embeds a run; keep evidence reviewable
        for big in ("rows", "raw_trace"):
            if isinstance(v.get(big), list): v[big] = v[big][:64]
        _w(out / f"{k}.json", v)
    _w(out / "modules.json", module_catalog())
    (out / "requirements.lock.txt").write_text(_pinned(), encoding="utf-8")
    try: rev = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except Exception: rev = "uncommitted workspace"
    figs = _figures(out, study)
    cmp_rows = runs["comparison"]["rows"]
    table = "| Protocol | Condition | Yield | QBER (mean ± sd) | CHSH \\|S\\| | Abort rate |\n|---|---|---:|---:|---:|---:|\n" + "\n".join(
        f"| {r['protocol']} | {r['condition']} | {r['key_rate']:.3f} | {r['qber']:.3f} ± {r['qber_std']:.3f} | {'-' if r['abs_S'] is None else format(r['abs_S'], '.2f')} | {r['abort_rate']:.2f} |" for r in cmp_rows)
    q = runs["qrng_aer"]; qb = runs["qrng_biased_control"]
    md_ = f"""# QKD evidence bundle (software simulation)

Run id `qkd-{seed}-{transmissions}-{trials}` · regenerate: `python3 -m communication_evidence` · seed `{seed}` · {trials} independent trials per scenario (seed sequence `[seed, noise_idx, eve_idx, trial]`).

## Mode labels
Simulation = exact state-vector/Pauli-channel software model. Analogy = none used. Hardware = none: no hardware is used or claimed.

## 1. BB84 with Eve and noise
{len(study['cells'])} scenarios × {trials} trials. Raw per-trial rows: `qber_study_raw.csv` ({study['raw_rows']} rows). Summary: `qber_study_summary.csv`. Figures: {', '.join(figs) or 'n/a (matplotlib missing)'}.
Findings: {' '.join(study['conclusions'])}

## 2. Protocol comparison
{table}

## 3. B92 / E91
B92 conclusive rate {runs['b92']['stats']['conclusive_rate']:.3f} (theory 0.25); under full intercept-resend conclusive-outcome QBER {runs['b92_eve']['stats']['qber_all_conclusive_diagnostic']:.3f}.
E91 |S| = {runs['e91']['stats']['abs_S']:.3f} ± {runs['e91']['stats']['S_sigma']:.3f} (1σ statistical error; the Tsirelson limit 2.828 is a bound on the expectation value, so a finite-sample estimate can exceed it by about 1σ); with full Eve |S| = {runs['e91_eve']['stats']['abs_S']:.3f} → {runs['e91_eve']['stats']['decision']}.

## 4. QRNG
Simulated source: {q['stats']['tests_passed']}/{q['stats']['tests_total']} NIST SP 800-22 subset tests pass, min-entropy {q['stats']['min_entropy_per_bit_mcv']:.3f} bit/bit (90B MCV). Negative control (55% ones): {qb['stats']['tests_passed']}/{qb['stats']['tests_total']} pass. Pass proportions over {q['config']['streams']} streams are in `qrng_aer.json`.

## 5. Secure use and trusted nodes
AES-256-GCM keyed by HKDF over the Toeplitz-hashed key; Bob decrypts with his own copy; tampering rejected. Chain/mesh network runs with per-link Cascade + privacy amplification, secret link keys never serialised, compromised-link reroute: `network_chain.json`, `network_mesh_reroute.json`.

## Assumptions and limits
Single-photon source, authenticated classical channel, no side channels, no composable finite-key proof (simplified bound). Trusted relays see session keys. QRNG is simulated, not a physical entropy source.

## Files and SHA-256
"""
    files = sorted(p for p in out.iterdir() if p.is_file() and p.name not in ("REPORT.md", "REPORT.pdf", "manifest.json"))
    manifest = dict(run_id=f"qkd-{seed}-{transmissions}-{trials}", created_with=K.environment(), git_revision=rev, seed=seed, transmissions=transmissions, trials=trials, execution_label="software simulation",
                    files={p.name: _sha(p) for p in files})
    md_ += "\n".join(f"- `{n}` `{h[:16]}…`" for n, h in manifest["files"].items()) + "\n"
    (out / "REPORT.md").write_text(md_, encoding="utf-8"); _w(out / "manifest.json", manifest)
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen.canvas import Canvas
        c = Canvas(str(out / "REPORT.pdf"), pagesize=letter); width, height = letter; y = height - 48
        for line in md_.replace("\\|", "|").splitlines():
            if y < 42: c.showPage(); y = height - 48
            c.setFont("Helvetica-Bold" if line.startswith("#") else "Helvetica", 12 if line.startswith("#") else 8); c.drawString(40, y, line[:140]); y -= 13
        c.save()
    except Exception: (out / "REPORT.pdf.unavailable").write_text("Install reportlab to render the PDF report.", encoding="utf-8")
    return str(out)

if __name__ == "__main__": print(generate())
