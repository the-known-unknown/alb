from datetime import datetime, timedelta, timezone

import jwt
from django.conf import settings
from django.contrib.auth.models import User
from rest_framework.test import APITestCase

COOKIE = settings.JWT_COOKIE_NAME


class AuthTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user('alice', email='alice@example.com', password='s3cret-pass')

    def login(self, username='alice', password='s3cret-pass'):
        return self.client.post('/auth/login/', {'username': username, 'password': password}, format='json')

    def make_token(self, **overrides):
        now = datetime.now(tz=timezone.utc)
        payload = {'sub': str(self.user.pk), 'iat': now, 'exp': now + timedelta(minutes=5), 'type': 'access'}
        payload.update(overrides)
        return jwt.encode(payload, settings.JWT_SIGNING_KEY, algorithm='HS256')

    # --- login ---

    def test_login_with_username_sets_httponly_cookie_and_returns_user(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['username'], 'alice')
        self.assertNotIn('token', response.data)
        cookie = response.cookies[COOKIE]
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Lax')

    def test_login_with_email_case_insensitive(self):
        self.assertEqual(self.login(username='ALICE@example.com').status_code, 200)

    def test_login_wrong_password_returns_401(self):
        response = self.login(password='wrong')
        self.assertEqual(response.status_code, 401)
        self.assertNotIn(COOKIE, response.cookies)

    def test_login_unknown_user_returns_401(self):
        self.assertEqual(self.login(username='nobody').status_code, 401)

    def test_login_inactive_user_returns_401(self):
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.login().status_code, 401)

    def test_login_missing_fields_returns_400(self):
        response = self.client.post('/auth/login/', {'username': 'alice'}, format='json')
        self.assertEqual(response.status_code, 400)

    # --- me ---

    def test_me_after_login(self):
        self.login()
        response = self.client.get('/auth/me/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {
            'id': self.user.pk, 'username': 'alice', 'email': 'alice@example.com',
            'first_name': '', 'last_name': '', 'is_staff': False,
        })

    def test_me_reports_staff_status(self):
        self.user.is_staff = True
        self.user.save()
        self.login()
        self.assertIs(self.client.get('/auth/me/').data['is_staff'], True)

    def test_login_response_includes_staff_status(self):
        self.assertIs(self.login().data['is_staff'], False)

    def test_me_without_cookie_returns_401(self):
        self.assertEqual(self.client.get('/auth/me/').status_code, 401)

    def test_me_with_tampered_token_returns_401(self):
        self.client.cookies[COOKIE] = self.make_token() + 'x'
        self.assertEqual(self.client.get('/auth/me/').status_code, 401)

    def test_me_with_expired_token_returns_401(self):
        past = datetime.now(tz=timezone.utc) - timedelta(hours=2)
        self.client.cookies[COOKIE] = self.make_token(iat=past, exp=past + timedelta(minutes=1))
        self.assertEqual(self.client.get('/auth/me/').status_code, 401)

    def test_me_with_wrong_signing_key_returns_401(self):
        payload = jwt.decode(self.make_token(), options={'verify_signature': False})
        self.client.cookies[COOKIE] = jwt.encode(payload, 'a-different-signing-key-of-32-bytes!', algorithm='HS256')
        self.assertEqual(self.client.get('/auth/me/').status_code, 401)

    def test_me_rejects_unsigned_token(self):
        payload = jwt.decode(self.make_token(), options={'verify_signature': False})
        self.client.cookies[COOKIE] = jwt.encode(payload, None, algorithm='none')
        self.assertEqual(self.client.get('/auth/me/').status_code, 401)

    def test_me_for_deleted_user_returns_401(self):
        self.client.cookies[COOKIE] = self.make_token()
        self.user.delete()
        self.assertEqual(self.client.get('/auth/me/').status_code, 401)

    # --- logout ---

    def test_logout_clears_cookie(self):
        self.login()
        response = self.client.post('/auth/logout/')
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.cookies[COOKIE].value, '')
        self.assertEqual(self.client.get('/auth/me/').status_code, 401)

    def test_old_login_route_is_gone(self):
        self.assertEqual(self.client.post('/login/', {'username': 'alice'}, format='json').status_code, 404)
