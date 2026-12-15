"""Execution backends: local exact sim, device-noise emulator (linear coupling), IQM Resonance (real hardware, optional)."""
from __future__ import annotations
import os, time, uuid, sim
from circuit_agent import to_qasm

def _load_local_env():
    path = os.path.join(os.path.dirname(__file__), ".env")
    if not os.path.exists(path): return
    for line in open(path, encoding="utf-8"):
        line=line.strip()
        if not line or line.startswith("#") or "=" not in line: continue
        key, value=line.split("=", 1); key=key.strip(); value=value.strip().strip('"').strip("'")
        if value and key not in os.environ: os.environ[key]=value
_load_local_env()

PROFILES = {"emulated_superconducting": dict(p1=0.001, p2=0.01, readout=0.02, coupling="linear", note="Generic superconducting-like profile (1q 0.1%, 2q 1%, readout 2%). An emulation, not a real device.")}

IQM_URL = "https://cocos.resonance.meetiqm.com/"; IQM_DEVICE = "garnet"      # Garnet: 20-qubit superconducting device on IQM Resonance

def available():
    tok = bool(os.getenv("IQM_API_KEY") or os.getenv("RESONANCE_API_KEY"))
    try: import iqm.qiskit_iqm; have = True
    except Exception: have = False
    return [dict(id="local", name="Local exact simulator", real=False, ok=True),
            dict(id="emulated", name="Noisy device emulator (linear coupling)", real=False, ok=True, note=PROFILES["emulated_superconducting"]["note"]),
            dict(id="iqm", name="IQM Garnet (real hardware, 20 qubits)", real=True, ok=tok and have,
                 note="Needs IQM_API_KEY (IQM Resonance) and `pip install --no-deps qiskit-iqm iqm-client`." if not (tok and have) else "Configured. Jobs run on IQM Garnet through IQM Resonance and use your Resonance credits.")]

_jobs = {}

def run_local(c, shots): return dict(counts=sim.run_shots(c, shots), backend="local", real=False)
def run_emulated(c, shots, profile="emulated_superconducting"):
    P = PROFILES[profile]; t = sim.transpile_linear(c)
    return dict(counts=sim.run_shots(t, shots, noise=P["p1"], noise2=P["p2"], readout=P["readout"]), backend="emulated", real=False, profile=P, transpiled_stats=sim.stats(t), note=P["note"])

def _submit(dev, sampler, c, shots):
    """Everything except the network call: QASM -> qiskit circuit -> transpile for the device -> sampler job. Tested offline with a fake backend."""
    from qiskit import QuantumCircuit
    from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
    qc = QuantumCircuit.from_qasm_str(to_qasm(sim.lower(c))); isa = generate_preset_pass_manager(backend=dev, optimization_level=1).run(qc)
    return sampler.run([isa], shots=shots)

def _iqm_backend():
    from iqm.qiskit_iqm import IQMProvider
    tok = os.getenv("IQM_API_KEY") or os.getenv("RESONANCE_API_KEY")
    return IQMProvider(IQM_URL + os.getenv("IQM_DEVICE", IQM_DEVICE), token=tok).get_backend()

def submit_iqm(c, shots, backend=None):
    """QASM -> qiskit circuit (with measurements) -> transpile to IQM's native gates and the device topology -> run on IQM Resonance."""
    from qiskit import QuantumCircuit, transpile
    dev = backend or _iqm_backend()
    if c["n"] > dev.num_qubits: raise ValueError(f"{dev.name} has {dev.num_qubits} qubits")
    qc = QuantumCircuit.from_qasm_str(to_qasm(sim.lower(c))); isa = transpile(qc, backend=dev, optimization_level=1)
    job = dev.run(isa, shots=shots); jid = uuid.uuid4().hex[:8]; _jobs[jid] = dict(job=job, device=f"IQM {os.getenv('IQM_DEVICE', IQM_DEVICE).capitalize()}", t=time.time(), n=c["n"])
    return dict(job_id=jid, backend="iqm", real=True, device=_jobs[jid]["device"], status="queued")

def job_status(jid):
    j = _jobs.get(jid)
    if not j: return dict(error="unknown job")
    st = str(j["job"].status())
    out = dict(job_id=jid, device=j["device"], status=st, real=True)
    if st.upper().endswith("DONE"):
        r = j["job"].result(); cts = r.get_counts() if hasattr(r, "get_counts") else dict(r[0].data.c.get_counts())
        out["counts"] = {k.replace(" ", "")[::1]: v for k, v in dict(cts).items()}
    return out
