import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.hashers import check_password
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient

from Pagina_Ang import datos_offline


@override_settings(
    MIDDLEWARE=[
        middleware for middleware in settings.MIDDLEWARE
        if middleware != 'Pagina_Ang.middleware.DatabaseErrorMiddleware'
    ]
)
class JWTProtectionTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()

    def test_api_endpoints_reject_requests_without_jwt(self):
        endpoints = (
            ('GET', '/api/pokemones/'),
            ('GET', '/pokemonesApi/'),
            ('GET', '/pokemonesListApi/'),
            ('GET', '/pokemonesListApi/1/'),
            ('POST', '/sincronizar-datos/'),
        )
        for method, url in endpoints:
            with self.subTest(method=method, url=url):
                response = getattr(self.client, method.lower())(url)
                self.assertEqual(response.status_code, 401)

    def test_session_token_endpoint_rejects_anonymous_user(self):
        response = self.client.post('/api/token/sesion-admin/')
        self.assertEqual(response.status_code, 403)

    def test_api_endpoints_reject_invalid_jwt(self):
        response = self.client.get(
            '/api/pokemones/',
            HTTP_AUTHORIZATION='Bearer token-invalido',
        )
        self.assertEqual(response.status_code, 401)

    def test_logout_requires_post_and_returns_to_home(self):
        get_response = self.client.get('/logout/')
        self.assertEqual(get_response.status_code, 405)

        post_response = self.client.post('/logout/')
        self.assertRedirects(post_response, '/', fetch_redirect_response=False)


class OfflineJSONSafetyTests(SimpleTestCase):
    def test_reader_rejects_non_list_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'datos.json'
            path.write_text('{"operacion": "crear"}', encoding='utf-8')
            with self.assertRaises(datos_offline.OfflineJSONError):
                datos_offline._leer_lista_json(path)

    def test_reader_rejects_files_over_size_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'datos.json'
            path.write_bytes(b' ' * (datos_offline.MAX_OFFLINE_JSON_BYTES + 1))
            with self.assertRaises(datos_offline.OfflineJSONError):
                datos_offline._leer_lista_json(path)

    def test_queued_user_password_is_hashed_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'datos.json'
            with patch.object(datos_offline, 'ARCHIVO_DATOS_OFFLINE', path):
                datos_offline.guardar_datos_offline(
                    'error_base_de_datos',
                    {'username': 'offline-user', 'password1': 'example-password'},
                )
            registro = json.loads(path.read_text(encoding='utf-8'))[0]
            self.assertNotIn('password1', registro['datos'])
            self.assertTrue(check_password('example-password', registro['datos']['password_hash']))

# Create your tests here.
