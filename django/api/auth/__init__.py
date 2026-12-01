"""
JWT authentication for the API.

- `tokens`: issue and decode signed JWTs (PyJWT, HS256).
- `cookies`: set / clear the httpOnly cookie that carries the JWT.
- `authentication`: DRF authentication class that validates the cookie on every API request.

The browser never handles the token directly: login sets it in an httpOnly cookie, the browser
sends it back automatically, and logout clears it.
"""
