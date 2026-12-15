import unittest, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import experiments, mathcheck, db

class T(unittest.TestCase):
    def test_grover_scaling_is_quadratic(self):
        s = experiments.run("grover_vs_classical")["summary"]
        self.assertGreater(s["classical_scaling_exponent"], 0.85); self.assertLess(s["quantum_scaling_exponent"], 0.75)
    def test_state_memory(self):
        s = experiments.run("state_memory")["summary"]; self.assertEqual(s["first_n_over_16GiB"], 31)
    def test_symbolic_check(self):
        r = mathcheck.check_claim({"statement": "d", "vars": {"x": [0, 6]}, "lhs": "sin(2*x)", "rhs": "2*sin(x)*cos(x)"}); self.assertTrue(r["ok"] and r["symbolic"])
        r = mathcheck.check_claim({"statement": "bad", "vars": {"x": [0, 6]}, "lhs": "sin(2*x)", "rhs": "2*sin(x)"}); self.assertFalse(r["ok"])
    def test_builtin_checks_pass(self): self.assertTrue(all(c["ok"] for c in mathcheck.builtin()))
    def test_accounts(self):
        email = f"t{os.getpid()}@example.com"; uid = db.signup(email, "T", "password123")
        try:
            with self.assertRaises(ValueError): db.login(email, "wrongpass99")
            tok = db.new_session(db.login(email, "password123")); self.assertEqual(db.user_for(tok)["id"], uid)
            cid = f"t{os.getpid()}x"; db.save_conv(f"u:{uid}", cid, "hello", {"turns": []}); self.assertEqual(db.list_convs(f"u:{uid}")[0]["title"], "hello"); self.assertIsNone(db.get_conv("u:999999", cid)); db.del_conv(f"u:{uid}", cid)
        finally: db.delete_user(uid) if hasattr(db, "delete_user") else None
class ShareRename(unittest.TestCase):
    def test_share_roundtrip_and_consistency(self):
        import store, lab
        rid = store.save("research", "share test", {"answer": "Hello <b>x</b>", "sources": []})
        tok = store.share(rid); self.assertEqual(tok, store.share(rid))
        self.assertNotIn("<b>x</b>", store.share_html(store.shared(tok)))
        store.unshare(rid); self.assertIsNone(store.shared(tok))
        self.assertIsNotNone(lab.check_prompt("apply RX(pi/2) to q1", {"n": 2, "gates": [{"g": "rx", "q": [1], "theta": 0.5}]}))

if __name__ == "__main__": unittest.main()

class HW(unittest.TestCase):
    def test_hardware_submission_path_offline(self):
        """Exercises QASM export, qiskit import, device transpile and sampling on a noisy FAKE 5-qubit device. The IQM network path is tested separately by hand (needs credits)."""
        import backends
        from qiskit.providers.fake_provider import GenericBackendV2
        from qiskit.primitives import BackendSamplerV2
        dev = GenericBackendV2(num_qubits=5, seed=3)
        c = {"n": 3, "gates": [{"g": "h", "q": [0]}, {"g": "cx", "q": [0, 1]}, {"g": "cx", "q": [1, 2]}]}
        counts = dict(backends._submit(dev, BackendSamplerV2(backend=dev), c, 2000).result()[0].data.c.get_counts())
        self.assertGreater((counts.get("000", 0) + counts.get("111", 0)) / 2000, 0.85)
    def test_replay_cache(self):
        import server, tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d, patch.object(server, "REPLAY", d), patch.object(server, "REPLAY_TTL", 86400):    # hermetic: no dependence on .cache/ or QRA_REPLAY_DAYS
            k = server.replay_key("research", "fast", "  Test  Question "); self.assertEqual(k, server.replay_key("research", "fast", "test question"))
            server.replay_save(k, [{"step": "final", "answer": "x"}]); r = server.replay_load(k); self.assertTrue(r[0]["cached"])

class Integrations(unittest.TestCase):
    def test_lab_routes_nonadjacent_cx(self):
        import lab
        r = lab.run_circuit({"n": 3, "gates": [{"g": "h", "q": [0]}, {"g": "cx", "q": [0, 2]}]}, 500, 0.01, 1, "t")
        self.assertGreaterEqual(r["comparison"]["routing_swaps_inserted"], 1)
        self.assertIn("logical", r["circuits"])
        self.assertGreaterEqual(r["comparison"]["logical_to_routed_cnot_cost_increase"], 1)
        c = r["simulations"]["refined"]["ideal_counts"]; self.assertGreater((c.get("000", 0) + c.get("101", 0) + c.get("111", 0)), 450)
        with self.assertRaises(ValueError): lab.run_circuit({"n": 2, "gates": [{"g": "sdg", "q": [0]}]})

    def test_track08_ghz_refinement_has_verified_measurable_improvement(self):
        import lab
        circuit = {"n": 3, "gates": [
            {"g": "h", "q": [0]}, {"g": "cx", "q": [0, 1]}, {"g": "cx", "q": [0, 2]},
        ]}
        r = lab.run_circuit(circuit, 2048, 0.01, 17, "3-qubit GHZ state for linear connectivity")
        logical, routed, refined = (r["circuits"][key] for key in ("logical", "routed_logical", "refined"))
        self.assertEqual(logical["cnot_equivalent_count"], 2)
        self.assertEqual(r["comparison"]["routing_swaps_inserted"], 1)
        self.assertEqual(routed["cnot_equivalent_count"], 5)
        self.assertEqual(refined["cnot_equivalent_count"], 2)
        self.assertEqual(r["comparison"]["cnot_equivalent_reduction"], 3)
        self.assertEqual(r["comparison"]["refinement_verification"], "prepared_state_equivalence")
        self.assertEqual(sum(r["simulations"]["refined"]["ideal_counts"].values()), 2048)
        self.assertEqual(r["reproducibility"]["seed"], 17)
        self.assertEqual(r["reproducibility"]["shots"], 2048)
        self.assertEqual(len(r["reproducibility"]["logical_circuit_sha256"]), 64)
        replay = lab.run_circuit(circuit, 2048, 0.01, 17, "3-qubit GHZ state for linear connectivity")
        self.assertEqual(r["simulations"]["refined"]["noisy_counts"], replay["simulations"]["refined"]["noisy_counts"])
    def test_review_sample_and_pdf(self):
        import review
        r = review.run(review.SAMPLES["real"], "arxiv"); self.assertEqual(sum(r["counts"].values()), r["coverage"]["claims"]); self.assertTrue(all(f["evidence"] is not None for f in r["findings"]))
        self.assertGreater(os.path.getsize(review.revised_pdf(r["report_id"])), 1000)


class Retrieval(unittest.TestCase):
    def test_named_targets_and_ids(self):
        import tools
        tg = dict((v, k) for k, v in tools.named_targets("How does SOGRAND decode quantum Tanner codes (Leverrier and Zemor)?"))
        self.assertIn("SOGRAND", tg); self.assertIn("Leverrier", tg)
        self.assertEqual(tools.arxiv_id_of({"id": "10.48550/arxiv.2011.04051"}), "2011.04051")
        self.assertEqual(tools.arxiv_id_of({"id": "x", "url": "https://arxiv.org/abs/2202.13641"}), "2202.13641")
        self.assertTrue(tools.seen_in("Leverrier", [{"title": "t", "abstract": "", "authors": ["Anthony Leverrier"]}]))
        self.assertFalse(tools.seen_in("SOGRAND", [{"title": "Tanner codes", "abstract": "decoding", "authors": []}]))

    def test_bm25_boosts_exact_names(self):
        import tools
        docs = ["decoding quantum LDPC codes with belief propagation", "SOGRAND soft output decoding of quantum Tanner codes", "variational circuits"]
        s = tools.bm25_scores("SOGRAND Tanner decoding", docs)
        self.assertEqual(max(range(3), key=lambda i: s[i]), 1)
        paras = ["The weather is nice today and this is a long unrelated paragraph about nothing in particular here.", "Theorem 3 shows the decoder corrects errors of linear weight with a sequential schedule on expander graphs."]
        self.assertIn("Theorem 3", tools.select_for_claims(paras, "The decoder corrects errors of linear weight with a sequential schedule on expander graphs.")[0])

    def test_iqm_listing_and_job_decode(self):
        import backends
        ids = {b["id"]: b for b in backends.available()}; self.assertIn("iqm", ids); self.assertNotIn("ibm", ids)
