"""Les erreurs distantes ne doivent pas recopier des contenus confidentiels."""
import io
import unittest
import urllib.error
from ai_studio.llm import _post_with_retries, LLMError


class ProviderPrivacyTest(unittest.TestCase):
    def test_remote_error_body_is_not_exposed(self):
        secret = "données privées fictives du client"
        def fail(*args):
            raise urllib.error.HTTPError("https://example.invalid", 400, "bad", {},
                                         io.BytesIO(secret.encode()))
        with self.assertRaises(LLMError) as caught:
            _post_with_retries("https://example.invalid", {}, {}, 1, transport=fail)
        self.assertEqual(caught.exception.status, 400)
        self.assertNotIn(secret, str(caught.exception))
