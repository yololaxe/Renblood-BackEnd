from firebase_admin import auth

def verify_firebase_token(raw_token, request=None):
    """Reuse a verification only inside the same HTTP request and for the same JWT."""
    cached = getattr(request, "_verified_firebase_token", None)
    if cached is not None and cached[0] == raw_token:
        return cached[1]
    decoded = auth.verify_id_token(raw_token)
    if request is not None:
        request._verified_firebase_token = (raw_token, decoded)
    return decoded
