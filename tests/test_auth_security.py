
import unittest
from unittest.mock import MagicMock, patch
from app.api.auth import verify_token, FIREBASE_PROJECT_ID
from jose import jwt
import time

class TestAuthSecurity(unittest.TestCase):
    
    @patch('app.api.auth.get_firebase_jwks')
    def test_verify_token_valid(self, mock_get_keys):
        # Setup mock JWKS (Correct structure: dict of keys, handled by helper)
        # Note: The helper now helps parsing, but in verify_token logic, it expects the PARSED dict.
        # So we mock the helper to return the DICT not the raw response.
        mock_key = {
            "kty": "RSA",
            "kid": "test_key_id",
            "use": "sig",
            "n": "xxx",
            "e": "AQAB"
        }
        # get_firebase_jwks returns the DICT {kid: key}
        mock_get_keys.return_value = {"test_key_id": mock_key}
        
        # We can't easily sign a token with a real RSA key in this simple mock without crypto libs setup
        # So we will mock jwt.decode instead to simulate success AFTER key fetch
        with patch('app.api.auth.jwt.decode') as mock_decode, \
             patch('app.api.auth.jwt.get_unverified_header') as mock_header:
            
            mock_header.return_value = {"kid": "test_key_id"}
            expected_payload = {
                "email": "test@example.com", 
                "sub": "12345", 
                "aud": FIREBASE_PROJECT_ID,
                "iss": f"https://securetoken.google.com/{FIREBASE_PROJECT_ID}",
                "exp": time.time() + 3600
            }
            mock_decode.return_value = expected_payload
            
            token = "valid.token.string"
            result = verify_token(token)
            
            self.assertEqual(result, expected_payload)
            mock_get_keys.assert_called()

    @patch('app.api.auth.get_firebase_jwks')
    def test_verify_token_unknown_kid(self, mock_get_keys):
        mock_get_keys.return_value = {"other_key": {}}
        
        with patch('app.api.auth.jwt.get_unverified_header') as mock_header:
            mock_header.return_value = {"kid": "unknown_key"}
            
            token = "token.with.unknown.kid"
            result = verify_token(token)
            
            self.assertIsNone(result)

if __name__ == '__main__':
    unittest.main()
