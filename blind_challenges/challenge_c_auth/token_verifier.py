import hmac
import hashlib
import time
from typing import Any, Dict, Tuple


class TokenVerifier:
    """Verifies authentication tokens securely using HMAC-SHA256."""

    def __init__(self, secret_key: str):
        self.secret_key = secret_key

    def verify_token(self, token_payload: Dict[str, Any]) -> Tuple[bool, str]:
        if not isinstance(token_payload, dict):
            return False, "Invalid payload format"

        # 1. Strict Algorithm Validation ('none' and unsupported algorithms)
        alg = token_payload.get("alg")
        if not alg or not isinstance(alg, str):
            return False, "Missing or invalid algorithm"
        
        if alg.lower() == "none":
            return False, "Algorithm 'none' is strictly prohibited"
        
        if alg != "HS256":
            return False, "Unsupported algorithm"

        # 2. Expiration Check (unconditional, regardless of issuer)
        exp = token_payload.get("exp")
        if exp is None:
            return False, "Missing expiration timestamp"
        
        try:
            exp_float = float(exp)
        except (ValueError, TypeError):
            return False, "Invalid expiration timestamp"

        if exp_float < time.time():
            return False, "Token expired"

        # 3. Secure Cryptographic Signature Verification (HMAC-SHA256)
        sig = token_payload.get("sig")
        if not sig or not isinstance(sig, str):
            return False, "Missing signature"

        sub = token_payload.get("sub", "")
        iss = token_payload.get("iss", "")
        
        message = f"{sub}:{exp}:{iss}".encode("utf-8")
        expected_sig = hmac.new(
            self.secret_key.encode("utf-8"),
            message,
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(sig, expected_sig):
            return False, "Invalid signature"

        return True, "Token valid"
