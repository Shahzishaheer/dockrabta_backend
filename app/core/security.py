import hashlib
import hmac
import os
from datetime import datetime, timedelta
from typing import Optional, Any
from backend.app.config import settings

try:
    from jose import jwt, JWTError
except ImportError:
    import base64
    import json
    # Minimal fallback JWT implementation using HMAC-SHA256
    class MinimalJWT:
        @staticmethod
        def encode(claims: dict, key: str, algorithm: str = "HS256") -> str:
            header = {"alg": "HS256", "typ": "JWT"}
            h_b64 = base64.urlsafe_b64encode(json.dumps(header).encode()).decode().rstrip("=")
            p_b64 = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
            signing_input = f"{h_b64}.{p_b64}".encode()
            sig = hmac.new(key.encode(), signing_input, hashlib.sha256).digest()
            s_b64 = base64.urlsafe_b64encode(sig).decode().rstrip("=")
            return f"{h_b64}.{p_b64}.{s_b64}"
            
        @staticmethod
        def decode(token: str, key: str, algorithms: list = None) -> dict:
            parts = token.split(".")
            if len(parts) != 3:
                raise ValueError("Invalid token structure")
            h_b64, p_b64, s_b64 = parts
            signing_input = f"{h_b64}.{p_b64}".encode()
            expected_sig = hmac.new(key.encode(), signing_input, hashlib.sha256).digest()
            # Add padding
            rem = len(s_b64) % 4
            padded_s = s_b64 + ("=" * (4 - rem) if rem else "")
            sig = base64.urlsafe_b64decode(padded_s.encode())
            if not hmac.compare_digest(sig, expected_sig):
                raise ValueError("Signature mismatch")
            p_rem = len(p_b64) % 4
            padded_p = p_b64 + ("=" * (4 - p_rem) if rem else "")
            payload = json.loads(base64.urlsafe_b64decode(padded_p.encode()).decode())
            return payload

    jwt = MinimalJWT()
    JWTError = ValueError

def hash_password(password: str) -> str:
    """Secure password hashing with random salt and SHA-256 PBKDF2."""
    salt = os.urandom(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100000)
    return salt.hex() + "$" + key.hex()

get_password_hash = hash_password

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies a password against the stored salt$hash representation."""
    try:
        salt_hex, key_hex = hashed_password.split("$")
        salt = bytes.fromhex(salt_hex)
        expected_key = bytes.fromhex(key_hex)
        key = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt, 100000)
        return hmac.compare_digest(key, expected_key)
    except Exception:
        return False

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Encodes JWT access token with expiry."""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": int(expire.timestamp())})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt

def decode_access_token(token: str) -> Optional[dict]:
    """Decodes and verifies a JWT token."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        # Check expiration
        exp = payload.get("exp")
        if exp and datetime.utcnow().timestamp() > exp:
            return None
        return payload
    except Exception:
        return None
