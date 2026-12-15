import unittest
from communication import BB84_ABORT_QBER, run_bb84, run_basic, run_trusted_network, run_qrng, run_b92, run_e91, run_qber_sweep
from communication_benchmarks import catalog

class BB84Tests(unittest.TestCase):
    def test_seed_replays_identically(self):
        self.assertEqual(run_bb84(transmissions=256, channel_error=.02, seed=7), run_bb84(transmissions=256, channel_error=.02, seed=7))
    def test_protocol_flow_and_sifting(self):
        result = run_bb84(transmissions=64, seed=3)
        self.assertEqual(result["protocol"], "BB84")
        self.assertTrue(result["simulation_only"])
        self.assertEqual([e["stage"] for e in result["events"]], ["prepare", "transmit", "measure", "sift", "qber", "result"])
        self.assertLessEqual(result["stats"]["sifted"], 64)
    def test_intercept_resend_raises_qber(self):
        result = run_bb84(transmissions=4096, eve_probability=1.0, seed=11)
        self.assertGreater(result["stats"]["qber"], 0.15)
        self.assertFalse(result["stats"]["secure"])
        self.assertEqual(result["stats"]["abort_threshold"], BB84_ABORT_QBER)
    def test_phase_one_wrapper_still_works(self):
        self.assertEqual(run_basic(transmissions=16, seed=3)["protocol"], "BB84")
    def test_secure_message_never_exposes_key(self):
        result = run_bb84(transmissions=4096, message="hello", seed=7)
        self.assertIsNotNone(result["secure_message"])
        self.assertTrue(result["secure_message"]["key_exposed"] is False)
        self.assertEqual(result["secure_message"]["bytes"], 5)
    def test_trusted_network_requires_all_links(self):
        result = run_trusted_network(nodes=4, transmissions=1024, seed=7)
        self.assertEqual(result["protocol"], "BB84-trusted-network")
        self.assertEqual(result["stats"]["links"], 3)
        self.assertEqual(result["stats"]["secure"], all(link["secure"] for link in result["links"]))

    def test_trusted_network_forwards_with_authenticated_gcm(self):
        result = run_trusted_network(nodes=3, transmissions=1024, seed=7, message="hello",
                                     link1_channel_error=0.0, link2_channel_error=0.0)
        self.assertEqual(result["demo_contract"]["status"], "DELIVERED")
        self.assertTrue(result["secure_message"]["integrity_verified"])
        self.assertTrue(result["secure_message"]["tamper_caught"])
        self.assertTrue(all(x["recovered_match"] for x in result["secure_message"]["otp_forwarding"]))

    def test_trusted_network_aborts_only_compromised_hop(self):
        result = run_trusted_network(nodes=3, transmissions=1024, seed=7, message="hello",
                                     link1_eve_probability=0.0, link2_eve_probability=1.0)
        self.assertEqual(result["demo_contract"]["status"], "BLOCKED_SECURITY_ABORT")
        self.assertTrue(result["links"][0]["secure"])
        self.assertFalse(result["links"][1]["secure"])
        self.assertTrue(result["security_incident_log"])
    def test_qrng_reports_entropy_provenance(self):
        result = run_qrng(bits=128, seed=4)
        self.assertEqual(result["protocol"], "QRNG")
        self.assertEqual(len(result["random_bits"]), 128)
        self.assertIn("data_status", result["benchmark"])
    def test_real_world_fixture_has_provenance(self):
        fixture = catalog()["fixtures"][0]
        self.assertTrue(fixture["source"].startswith("https://doi.org/"))
        self.assertEqual(fixture["measurement_status"], "published field measurement")
        self.assertGreater(fixture["secure_key_rate_bps"], 0)
    def test_secondary_protocols_and_repeated_sweep(self):
        self.assertEqual(run_b92(transmissions=64, seed=2)["protocol"], "B92")
        self.assertIn("chsh", run_e91(transmissions=64, seed=2)["stats"])
        sweep = run_qber_sweep(trials=10, transmissions=64)
        self.assertEqual(len(sweep["points"]), 3)
        self.assertEqual(sweep["points"][0]["trials"], 10)

if __name__ == "__main__":
    unittest.main()
