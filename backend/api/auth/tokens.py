"""
Issue and decode access tokens (JWT, HS256).

Claims:
- `sub`: user id (string, per RFC 7519)
- `iat` / `exp`: issued-at and expiry timestamps
- `type`: always "access"; rejects other JWTs that happen to share the signing key
"""
from datetime import datetime, timezone

import jwt
from django.conf import settings

TOKEN_TYPE = 'access'


class InvalidToken(Exception):
    """Raised when a token is missing claims, expired, tampered with, or otherwise invalid."""


def issue_token(user):
    now = datetime.now(tz=timezone.utc)
    payload = {
        'sub': str(user.pk),
        'iat': now,
        'exp': now + settings.JWT_ACCESS_TOKEN_LIFETIME,
        'type': TOKEN_TYPE,
    }
    return jwt.encode(payload, settings.JWT_SIGNING_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token):
    """Return the token's claims, or raise `InvalidToken`."""
    try:
        claims = jwt.decode(
            token,
            settings.JWT_SIGNING_KEY,
            # Pin the algorithm so a token can't choose its own (e.g. "none").
            algorithms=[settings.JWT_ALGORITHM],
            options={'require': ['sub', 'iat', 'exp', 'type']},
        )
    except jwt.ExpiredSignatureError as exc:
        raise InvalidToken('Token has expired.') from exc
    except jwt.InvalidTokenError as exc:
        raise InvalidToken('Invalid token.') from exc

    if claims['type'] != TOKEN_TYPE:
        raise InvalidToken('Invalid token type.')
    return claims
