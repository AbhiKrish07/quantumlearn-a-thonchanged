"""Physics/crypto invariants for qkd_core. These fail if the simulation stops obeying the theory."""
import math, unittest
import numpy as np
import qkd_core as K
import communication as C

def mean_q(**kw):
    return float(np.mean([K.bb84_run(2000, seed=i, postprocess=False, **kw)["stats"]["qber"] for i in range(30)]))

class BB84(unittest.TestCase):
    def test_ideal_zero_qber_and_half_sifted(self):
        r = K.bb84_run(4000, seed=1); self.assertEqual(r["stats"]["qber"], 0.0); self.assertAlmostEqual(r["stats"]["sifted"] / 4000, 0.5, delta=0.04)
    def test_full_intercept_resend_is_25_percent(self):
        self.assertAlmostEqual(mean_q(eve=1.0), 0.25, delta=0.015)
    def test_partial_eve_linear(self):
        self.assertAlmostEqual(mean_q(eve=0.4), 0.10, delta=0.012)
    def test_depolarizing_noise_is_two_thirds_p(self):
        self.assertAlmostEqual(mean_q(noise=0.09), 0.06, delta=0.012)
    def test_loss_and_detector_efficiency_reduce_detections(self):
        r = K.bb84_run(20000, loss_db=10, detector_efficiency=0.5, seed=2, postprocess=False); self.assertAlmostEqual(r["stats"]["detected"] / 20000, 0.05, delta=0.006)
    def test_noise_and_eve_are_indistinguishable_by_qber_alone(self):
        self.assertAlmostEqual(mean_q(eve=0.4), mean_q(noise=0.15), delta=0.02)
    def test_cascade_corrects_and_keys_identical(self):
        r = K.bb84_run(4000, noise=0.05, seed=3); p = r["postprocessing"]; self.assertGreater(p["errors_before"], 0); self.assertEqual(p["errors_after_cascade"], 0)
        self.assertTrue(p["keys_identical"]); self.assertGreater(p["final_length"], 128); self.assertLess(p["final_length"], r["stats"]["key_bits"])
    def test_cascade_leaves_no_residual_errors_across_seeds(self):
        for i in range(25):
            p = K.bb84_run(1500, noise=0.05, seed=i)["postprocessing"]; self.assertEqual(p["errors_after_cascade"], 0)
    def test_eve_aborts_and_no_key(self):
        r = K.bb84_run(4000, eve=1.0, seed=3, message="x"); self.assertFalse(r["stats"]["secure"]); self.assertEqual(r["stats"]["final_key_bits"], 0); self.assertFalse(r["key_use"]["performed"])
    def test_aes_gcm_roundtrip_with_bobs_own_key_and_tamper(self):
        u = K.bb84_run(4000, seed=5, message="hello")["key_use"]; self.assertTrue(u["bob_decrypted_matches"]); self.assertTrue(u["tamper_rejected"])
    def test_api_never_returns_key_material(self):
        r = C.run_bb84(transmissions=2048, seed=1, message="m"); blob = str(r); self.assertNotIn("_secret", blob); self.assertNotIn("final_key_alice", blob)

class B92(unittest.TestCase):
    def test_conclusive_rate_quarter(self):
        r = K.b92_run(40000, seed=1); self.assertAlmostEqual(r["stats"]["conclusive_rate"], 0.25, delta=0.01); self.assertEqual(r["stats"]["qber"], 0.0)
    def test_eve_raises_error_to_a_third(self):
        r = K.b92_run(40000, eve=1.0, seed=1); self.assertAlmostEqual(r["stats"]["qber_all_conclusive_diagnostic"], 1 / 3, delta=0.05)

class E91(unittest.TestCase):
    def test_chsh_near_but_respecting_tsirelson(self):
        s = K.e91_run(40000, seed=1)["stats"]; self.assertLessEqual(s["abs_S"], 2 * math.sqrt(2) + 3 * s["S_sigma"]); self.assertGreater(s["abs_S"], 2.7); self.assertEqual(s["qber"], 0.0)
    def test_eve_destroys_bell_violation(self):
        s = K.e91_run(40000, eve=1.0, seed=1)["stats"]; self.assertLess(s["abs_S"], 2.0); self.assertAlmostEqual(s["abs_S"], math.sqrt(2), delta=0.12); self.assertFalse(s["secure"])

class QRNG(unittest.TestCase):
    def test_good_source_passes_and_controls_fail(self):
        good = K.qrng_run(8192, seed=3, streams=30, extract=False); self.assertEqual(good["stats"]["tests_passed"], good["stats"]["tests_total"])
        bad = K.qrng_run(8192, source="biased_control", seed=3, streams=30, extract=False); self.assertLess(bad["stats"]["tests_passed"], 3)
        cor = K.qrng_run(8192, source="correlated_control", seed=3, streams=30, extract=False); self.assertFalse(cor["stats"]["all_tests_passed"])
    def test_min_entropy_of_biased_source_below_one(self):
        self.assertLess(K.qrng_run(20000, source="biased_control", seed=1, streams=10, extract=False)["stats"]["min_entropy_per_bit_mcv"], 0.9)

class Study(unittest.TestCase):
    def test_grid_matches_theory_and_has_calibrated_test(self):
        st = K.qber_study(1500, 40, noises=(0, .05), eves=(0, .5, 1.0), seed=1)
        for c in st["cells"]: self.assertAlmostEqual(c["mean_qber"], c["theory_qber"], delta=0.02)
        self.assertTrue(any(s["eve_detected_at_1pct"] for s in st["separation"] if s["eve_true"] == 1.0)); self.assertFalse(any(s["eve_detected_at_1pct"] for s in st["separation"] if s["eve_true"] == 0 and s["noise"] == 0))

class Network(unittest.TestCase):
    def test_chain_delivers_and_hides_keys(self):
        n = C.run_trusted_network(nodes=3, seed=7, message="hi"); self.assertEqual(n["secure_message"]["bob_decrypted"], "hi"); self.assertTrue(all(l["key_digest"] is None for l in n["links"]))
    def test_compromised_link_blocks_chain_and_mesh_reroutes(self):
        self.assertEqual(C.run_trusted_network(nodes=3, seed=7, link2_eve_probability=1.0, message="x")["demo_contract"]["status"], "BLOCKED_SECURITY_ABORT")
        m = C.run_trusted_network(topology="mesh", compromised_edge="Alice-Relay 1", seed=7, message="x"); self.assertEqual(m["route"], ["Alice", "Relay 2", "Bob"]); self.assertTrue(m["stats"]["rerouted"])

class Repro(unittest.TestCase):
    def test_same_seed_same_result(self):
        a = K.bb84_run(1000, eve=.3, noise=.02, seed=9, postprocess=False)["stats"]; b = K.bb84_run(1000, eve=.3, noise=.02, seed=9, postprocess=False)["stats"]; self.assertEqual(a, b)

if __name__ == "__main__": unittest.main()
