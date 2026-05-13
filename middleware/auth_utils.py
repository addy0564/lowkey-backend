import hmac, hashlib, base64, json, time, os, secrets

SECRET_KEY = "lowkey-dev-secret"
ACCESS_TOKEN_TTL = 60 * 60
REFRESH_TOKEN_TTL = 60 * 60 * 24 * 30

def hash_password(password):
    salt = secrets.token_hex(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 260000)
    return f"pbkdf2:sha256:260000:{salt}:{key.hex()}"

def verify_password(password, stored):
    try:
        _, _, iterations, salt, stored_key = stored.split(":")
        key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations))
        return hmac.compare_digest(key.hex(), stored_key)
    except:
        return False

def _b64url_encode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

def _b64url_decode(s):
    return base64.urlsafe_b64decode(s + "=" * (4 - len(s) % 4))

def _sign(h, p):
    msg = f"{h}.{p}".encode()
    sig = hmac.new(SECRET_KEY.encode(), msg, hashlib.sha256).digest()
    return _b64url_encode(sig)

def create_access_token(user_id, role, uuid):
    h = _b64url_encode(json.dumps({"alg":"HS256","typ":"JWT"}).encode())
    p = _b64url_encode(json.dumps({"sub":str(user_id),"uuid":uuid,"role":role,"iat":int(time.time()),"exp":int(time.time())+ACCESS_TOKEN_TTL,"type":"access"}).encode())
    return f"{h}.{p}.{_sign(h,p)}"

def create_refresh_token(user_id):
    return secrets.token_urlsafe(48)

def hash_refresh_token(token):
    return hashlib.sha256(token.encode()).hexdigest()

def decode_access_token(token):
    try:
        h, p, sig = token.split(".")
    except:
        return None
    if not hmac.compare_digest(_sign(h, p), sig):
        return None
    payload = json.loads(_b64url_decode(p))
    if payload.get("exp", 0) < time.time():
        return None
    if payload.get("type") != "access":
        return None
    return payload