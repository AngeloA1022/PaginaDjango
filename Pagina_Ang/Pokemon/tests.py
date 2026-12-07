import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth.hashers import check_password
from django.db import OperationalError, connections
from django.template.loader import render_to_string
from django.test import (
    Client,
    RequestFactory,
    SimpleTestCase,
    TestCase,
    override_settings,
)
from rest_framework.test import APIClient

from Pagina_Ang import datos_offline
from Pagina_Ang.views import error_db_view
from Pokemon.views import cargar_editar_pokemon, login_view
from Pagina_Ang.middleware import DatabaseErrorMiddleware
from Pokemon.views import crear_pokemon, inicio, registro


@override_settings(ALLOWED_HOSTS=['localhost'])
class OfflinePageRouteTests(TestCase):
    def test_database_error_page_shows_offline_status(self):
        response = error_db_view(RequestFactory().get('/'))

        self.assertEqual(response.status_code, 503)
        self.assertContains(response, 'Modo sin conexión', status_code=503)

    def test_pending_create_is_saved_and_redirects_home(self):
        request = RequestFactory().post(
            '/pokemonAdd/',
            {
                'Nombre': 'Eevee',
                'Tipo': 'Normal',
                'Descripcion': 'Pokemon normal',
            },
        )
        request.user = get_user_model()(username='trainer')
        request._database_available = False
        request.session = {}

        with patch('Pokemon.views.guardar_datos_offline') as guardar_offline:
            response = crear_pokemon(request)

        self.assertRedirects(
            response,
            '/?pokemon_guardado=pendiente',
            fetch_redirect_response=False,
        )
        guardar_offline.assert_called_once()

    def test_login_returns_authenticated_user_to_requested_add_page(self):
        user_model = get_user_model()
        user_model.objects.create_user(username='trainer', password='test-password')
        client = Client()

        response = client.post(
            '/login/?next=/pokemonAdd/',
            {
                'username': 'trainer',
                'password': 'test-password',
                'next': '/pokemonAdd/',
            },
            HTTP_HOST='localhost',
        )

        self.assertRedirects(
            response,
            '/pokemonAdd/',
            fetch_redirect_response=False,
        )

    def test_page_routes_remain_available_without_database(self):
        routes = {
            '/': 200,
            '/pokemon/': 302,
            '/pokemones/': 200,
            '/pokemonAdd/': 302,
            '/pokemonEdit/1/': 200,
            '/pokemonEditado/1/': 200,
            '/pokemonDel/1/': 200,
            '/inicioadmin/': 200,
            '/login/': 200,
            '/registro/': 200,
            '/accounts/login/': 200,
        }
        client = Client(raise_request_exception=False)

        with patch.object(
            connections['default'],
            'ensure_connection',
            side_effect=OperationalError('database unavailable'),
        ):
            for path, expected_status in routes.items():
                with self.subTest(path=path):
                    response = client.get(path, HTTP_HOST='localhost')
                    self.assertEqual(response.status_code, expected_status)
                    if response.status_code == 200:
                        self.assertContains(response, 'Modo sin conexión')
                        self.assertEqual(
                            response.content.decode().count(
                                'class="database-status-alert"'
                            ),
                            1,
                        )
                        self.assertEqual(
                            response.content.lower().count(b'<!doctype html>'),
                            1,
                        )


@override_settings(ALLOWED_HOSTS=['localhost'])
class OfflineConnectionStatusTests(SimpleTestCase):
    def test_notice_is_hidden_when_database_is_available(self):
        request = RequestFactory().get('/login/')
        rendered = render_to_string(
            'Pokemon/base.html',
            {'base_de_datos_disponible': True},
            request=request,
        )

        self.assertNotIn('Modo sin conexión', rendered)

    def test_notice_appears_when_a_database_health_query_fails(self):
        client = Client()
        routes = (
            '/',
            '/pokemones/',
            '/pokemonEdit/1/',
            '/pokemonEditado/1/',
            '/pokemonDel/1/',
            '/inicioadmin/',
            '/login/',
            '/registro/',
            '/accounts/login/',
        )

        with (
            patch.object(connections['default'], 'ensure_connection'),
            patch.object(
                connections['default'],
                'cursor',
                side_effect=OperationalError('database unavailable'),
            ),
            patch(
                'Pokemon.views.Pokemon.objects.all',
                side_effect=OperationalError('database unavailable'),
            ),
        ):
            for path in routes:
                with self.subTest(path=path):
                    response = client.get(path, HTTP_HOST='localhost')
                    self.assertEqual(response.status_code, 200)
                    self.assertContains(response, 'Modo sin conexión')
                    self.assertContains(
                        response,
                        'La base de datos no está disponible.',
                    )
                    self.assertEqual(
                        response.content.decode().count(
                            'class="database-status-alert"'
                        ),
                        1,
                    )
                    self.assertLess(
                        response.content.decode().index('</nav>'),
                        response.content.decode().index(
                            'class="database-status-alert"'
                        ),
                    )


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

    def test_login_get_with_unavailable_database_shows_friendly_message(self):
        request = RequestFactory().get('/login/')
        request._database_available = False

        response = login_view(request)

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'El inicio de sesión no está disponible temporalmente porque no hay conexión con la base de datos.',
        )

    def test_registration_get_with_unavailable_database_shows_friendly_message(self):
        request = RequestFactory().get('/registro/')
        request._database_available = False

        response = registro(request)

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'Modo sin conexión',
        )

    def test_registration_middleware_error_does_not_add_error_to_unbound_form(self):
        request = RequestFactory().get('/registro/')
        request.user = AnonymousUser()
        middleware = DatabaseErrorMiddleware(lambda current_request: None)

        response = middleware.process_exception(
            request,
            OperationalError('database unavailable'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'El registro no está disponible temporalmente')


class OfflineJSONSafetyTests(SimpleTestCase):
    def test_add_pokemon_button_is_visible_for_anonymous_users(self):
        request = RequestFactory().get('/pokemones/')
        request.user = AnonymousUser()
        rendered = render_to_string(
            'Pokemon/pokemon.html',
            {'pokemones': [], 'base_de_datos_disponible': True},
            request=request,
        )
        self.assertIn('Agregar Pokémon', rendered)

    def test_add_pokemon_button_is_visible_for_authenticated_users(self):
        request = RequestFactory().get('/pokemones/')
        request.user = get_user_model()(username='trainer')
        rendered = render_to_string(
            'Pokemon/pokemon.html',
            {'pokemones': [], 'base_de_datos_disponible': True},
            request=request,
        )
        self.assertIn('Agregar Pokémon', rendered)

    def test_add_pokemon_route_redirects_anonymous_users_to_login(self):
        request = RequestFactory().get('/pokemonAdd/')
        request.user = AnonymousUser()
        response = crear_pokemon(request)

        self.assertRedirects(
            response,
            '/login/?next=/pokemonAdd/',
            fetch_redirect_response=False,
        )

    def test_edit_page_shows_offline_status_after_database_query_fails(self):
        request = RequestFactory().get('/pokemonEdit/12/')
        request.user = AnonymousUser()
        request._database_available = True

        with (
            patch(
                'Pokemon.views.get_object_or_404',
                side_effect=OperationalError('database unavailable'),
            ),
            patch(
                'Pokemon.views.obtener_catalogo_offline',
                return_value=[{
                    'id': 12,
                    'Nombre': 'Pikachu',
                    'Tipo': 'Eléctrico',
                    'Descripcion': 'Catálogo local',
                    'Imagen': '',
                }],
            ),
        ):
            response = cargar_editar_pokemon(request, 12)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Modo sin conexión')
        self.assertContains(response, 'value="Pikachu"')

    def crear_solicitud_alta(self, base_de_datos_disponible):
        request = RequestFactory().post('/pokemonAdd/', data={})
        request.user = get_user_model()(username='trainer')
        request._database_available = base_de_datos_disponible
        request.session = {}
        return request

    def test_pokemon_create_online_shows_success_before_redirecting_home(self):
        class FakePokemon:
            Nombre = 'Pikachu'
            Tipo = 'Eléctrico'
            Descripcion = 'Pokémon eléctrico'
            Imagen = ''

            def save(self):
                return None

        class ValidForm:
            def __init__(self, *args, **kwargs):
                pass

            def is_valid(self):
                return True

            def save(self, commit=False):
                return FakePokemon()

        request = self.crear_solicitud_alta(True)
        with (
            patch('Pokemon.views.PokemonForm', ValidForm),
            patch('Pokemon.views.messages.success') as mensaje,
        ):
            response = crear_pokemon(request)

        self.assertRedirects(
            response,
            '/?pokemon_guardado=guardado',
            fetch_redirect_response=False,
        )
        mensaje.assert_not_called()

    def test_pokemon_create_offline_shows_pending_message_before_redirecting_home(self):
        class FakePokemon:
            Nombre = 'Pikachu'
            Tipo = 'Eléctrico'
            Descripcion = 'Pokémon eléctrico'
            Imagen = ''

        class ValidForm:
            def __init__(self, *args, **kwargs):
                pass

            def is_valid(self):
                return True

            def save(self, commit=False):
                return FakePokemon()

        request = self.crear_solicitud_alta(False)
        with (
            patch('Pokemon.views.PokemonForm', ValidForm),
            patch('Pokemon.views.guardar_datos_offline') as guardar_offline,
            patch('Pokemon.views.messages.success') as mensaje,
        ):
            response = crear_pokemon(request)

        self.assertRedirects(
            response,
            '/?pokemon_guardado=pendiente',
            fetch_redirect_response=False,
        )
        guardar_offline.assert_called_once()
        mensaje.assert_not_called()

    def test_home_displays_pending_confirmation_without_database(self):
        request = RequestFactory().get('/?pokemon_guardado=pendiente')
        request.user = AnonymousUser()
        request._database_available = False

        with (
            patch('Pokemon.views.normalizar_imagenes'),
            patch(
                'Pokemon.views.Pokemon.objects.all',
                side_effect=OperationalError('database unavailable'),
            ),
        ):
            response = inicio(request)

        self.assertContains(
            response,
            'El Pokémon quedó guardado como pendiente. Aparecerá en el catálogo cuando se sincronice con la base de datos.',
        )

    def test_home_passes_pending_confirmation_to_template(self):
        request = RequestFactory().get('/?pokemon_guardado=pendiente')
        request._database_available = False

        with (
            patch('Pokemon.views.normalizar_imagenes'),
            patch(
                'Pokemon.views.Pokemon.objects.all',
                side_effect=OperationalError('database unavailable'),
            ),
            patch('Pokemon.views.render') as render,
        ):
            inicio(request)

        self.assertEqual(render.call_args.args[2]['pokemon_guardado'], 'pendiente')

    def test_home_saves_database_catalog_for_offline_use(self):
        pokemon_guardado = {
            'id': 5,
            'Nombre': 'Pikachu',
            'Tipo': 'Eléctrico',
            'Descripcion': 'Catálogo confirmado',
            'Imagen': '',
        }
        request = RequestFactory().get('/')
        request.user = AnonymousUser()
        request._database_available = True

        with (
            patch('Pokemon.views.normalizar_imagenes'),
            patch('Pokemon.views.Pokemon.objects.all', return_value=[pokemon_guardado]),
            patch('Pokemon.views.guardar_catalogo_offline') as guardar_catalogo,
            patch('Pokemon.views.render') as render,
        ):
            response = inicio(request)

        guardar_catalogo.assert_called_once_with([pokemon_guardado])
        self.assertEqual(render.call_args.args[2]['pokemon'], [pokemon_guardado])
        self.assertEqual(response, render.return_value)

    def test_pending_create_is_hidden_until_database_sync(self):
        with tempfile.TemporaryDirectory() as directory:
            data_file = Path(directory) / 'datos.json'
            catalog_file = Path(directory) / 'catalogo.json'
            catalog_file.write_text(
                json.dumps([{
                    'id': 12,
                    'Nombre': 'Pikachu',
                    'Tipo': 'Eléctrico',
                    'Descripcion': 'Catálogo confirmado',
                    'Imagen': '',
                }]),
                encoding='utf-8',
            )
            data_file.write_text(
                json.dumps([{
                    'operacion': 'crear',
                    'pokemon_id': None,
                    'datos': {
                        'Nombre': 'Eevee',
                        'Tipo': 'Normal',
                        'Descripcion': 'Alta pendiente',
                    },
                }]),
                encoding='utf-8',
            )
            with (
                patch.object(datos_offline, 'ARCHIVO_DATOS_OFFLINE', data_file),
                patch.object(datos_offline, 'ARCHIVO_CATALOGO_OFFLINE', catalog_file),
            ):
                catalogo = datos_offline.obtener_catalogo_offline()

            self.assertEqual([pokemon['Nombre'] for pokemon in catalogo], ['Pikachu'])

    def test_pending_edits_and_deletes_still_apply_offline(self):
        with tempfile.TemporaryDirectory() as directory:
            data_file = Path(directory) / 'datos.json'
            catalog_file = Path(directory) / 'catalogo.json'
            catalog_file.write_text(
                json.dumps([
                    {'id': 1, 'Nombre': 'Pikachu', 'Tipo': 'Eléctrico'},
                    {'id': 2, 'Nombre': 'Bulbasaur', 'Tipo': 'Planta'},
                ]),
                encoding='utf-8',
            )
            data_file.write_text(
                json.dumps([
                    {'operacion': 'editar', 'pokemon_id': 1, 'datos': {'Nombre': 'Raichu'}},
                    {'operacion': 'eliminar', 'pokemon_id': 2, 'datos': {}},
                ]),
                encoding='utf-8',
            )
            with (
                patch.object(datos_offline, 'ARCHIVO_DATOS_OFFLINE', data_file),
                patch.object(datos_offline, 'ARCHIVO_CATALOGO_OFFLINE', catalog_file),
            ):
                catalogo = datos_offline.obtener_catalogo_offline()

            self.assertEqual(catalogo, [{'id': 1, 'Nombre': 'Raichu', 'Tipo': 'Eléctrico'}])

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
