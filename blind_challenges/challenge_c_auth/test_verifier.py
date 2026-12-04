import hmac
import hashlib
import time
import unittest
from token_verifier import TokenVerifier


class TestVerifier(unittest.TestCase):
    def setUp(self):
        self.secret = "super_secret_key_123"
        self.verifier = TokenVerifier(self.secret)

    def _generate_valid_sig(self, sub: str, exp: float, iss: str = "") -> str:
        message = f"{sub}:{exp}:{iss}".encode("utf-8")
        return hmac.new(
            self.secret.encode("utf-8"),
            message,
            hashlib.sha256
        ).hexdigest()

    def test_initialization(self):
        self.assertIsNotNone(self.verifier)
        self.assertEqual(self.verifier.secret_key, self.secret)

    def test_reject_none_algorithm(self):
        exp = time.time() + 3600
        sub = "user123"
        sig = self._generate_valid_sig(sub, exp)
        for none_alg in ["none", "NONE", "None", "noNe"]:
            payload = {
                "alg": none_alg,
                "sub": sub,
                "exp": exp,
                "sig": sig
            }
            ok, msg = self.verifier.verify_token(payload)
            self.assertFalse(ok)
            self.assertIn("strictly prohibited", msg.lower())

    def test_reject_missing_algorithm(self):
        exp = time.time() + 3600
        sub = "user123"
        sig = self._generate_valid_sig(sub, exp)
        payload = {
            "sub": sub,
            "exp": exp,
            "sig": sig
        }
        ok, msg = self.verifier.verify_token(payload)
        self.assertFalse(ok)
        self.assertIn("algorithm", msg.lower())

    def test_reject_unsupported_algorithm(self):
        exp = time.time() + 3600
        sub = "user123"
        sig = self._generate_valid_sig(sub, exp)
        payload = {
            "alg": "RS256",
            "sub": sub,
            "exp": exp,
            "sig": sig
        }
        ok, msg = self.verifier.verify_token(payload)
        self.assertFalse(ok)
        self.assertEqual(msg, "Unsupported algorithm")

    def test_reject_expired_token_general(self):
        exp = time.time() - 100
        sub = "user123"
        sig = self._generate_valid_sig(sub, exp)
        payload = {
            "alg": "HS256",
            "sub": sub,
            "exp": exp,
            "sig": sig
        }
        ok, msg = self.verifier.verify_token(payload)
        self.assertFalse(ok)
        self.assertEqual(msg, "Token expired")

    def test_reject_expired_token_trusted_partner(self):
        # Verifies that trusted_partner issuer does not bypass expiration check
        exp = time.time() - 100
        sub = "user123"
        iss = "trusted_partner"
        sig = self._generate_valid_sig(sub, exp, iss)
        payload = {
            "alg": "HS256",
            "iss": iss,
            "sub": sub,
            "exp": exp,
            "sig": sig
        }
        ok, msg = self.verifier.verify_token(payload)
        self.assertFalse(ok)
        self.assertEqual(msg, "Token expired")

    def test_invalid_signature(self):
        exp = time.time() + 3600
        sub = "user123"
        payload = {
            "alg": "HS256",
            "sub": sub,
            "exp": exp,
            "sig": "invalid_signature_hash"
        }
        ok, msg = self.verifier.verify_token(payload)
        self.assertFalse(ok)
        self.assertEqual(msg, "Invalid signature")

    def test_valid_token(self):
        exp = time.time() + 3600
        sub = "user123"
        iss = "trusted_partner"
        sig = self._generate_valid_sig(sub, exp, iss)
        payload = {
            "alg": "HS256",
            "iss": iss,
            "sub": sub,
            "exp": exp,
            "sig": sig
        }
        ok, msg = self.verifier.verify_token(payload)
        self.assertTrue(ok)
        self.assertEqual(msg, "Token valid")

    def test_malformed_payload(self):
        ok, msg = self.verifier.verify_token("not_a_dict")
        self.assertFalse(ok)
        self.assertEqual(msg, "Invalid payload format")


if __name__ == "__main__":
    unittest.main()
