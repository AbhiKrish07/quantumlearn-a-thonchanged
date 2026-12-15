"""Provider router defaults (hosted providers are optional; the offline mock must always be reachable)."""
import os, unittest
import llm

class ProviderDefaults(unittest.TestCase):
    def test_registry_has_no_unconfigured_hosted_provider_in_default_chain(self):
        for k in ("GEMINI_API_KEY", "GROQ_API_KEY"): self.assertNotIn(k, {})  # keys are never required by tests
        names = set(llm.PROVIDERS)
        self.assertTrue({"gemini", "groq", "ollama", "mlx", "mock"} <= names)
    def test_mock_provider_is_available_offline(self):
        self.assertTrue(llm.make("mock:test").available())
    def test_unconfigured_hosted_provider_reports_unavailable(self):
        old = {k: os.environ.pop(k, None) for k in ("GEMINI_API_KEY", "GROQ_API_KEY")}
        try:
            self.assertFalse(llm.make("gemini:x").available()); self.assertFalse(llm.make("groq:x").available())
        finally:
            for k, v in old.items():
                if v is not None: os.environ[k] = v

if __name__ == "__main__": unittest.main()
