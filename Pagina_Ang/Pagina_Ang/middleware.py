from django.contrib import messages
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import AnonymousUser
from django.db import DatabaseError, InterfaceError, OperationalError, connections
from django.shortcuts import redirect, render
from types import SimpleNamespace

from Pagina_Ang.datos_offline import guardar_datos_offline, obtener_catalogo_offline
from Pokemon.forms import PokemonForm, RegistroUsuarioForm


class DatabaseErrorMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            connections['default'].ensure_connection()
            request._database_available = True
        except (DatabaseError, OperationalError, InterfaceError):
            request._database_available = False
            request.user = AnonymousUser()

        return self.get_response(request)

    def process_exception(self, request, exception):
        if not isinstance(exception, (DatabaseError, OperationalError, InterfaceError)):
            return None

        request._database_available = False
        request.user = AnonymousUser()

        if request.path == '/login/':
            form = AuthenticationForm(request, data=request.POST or None)
            form.add_error(None, 'La base de datos no está disponible. Los datos ingresados se conservaron.')
            return render(request, 'registration/login.html', {
                'form': form,
                'base_de_datos_disponible': False,
            })

        if request.path == '/registro/':
            form = RegistroUsuarioForm(request.POST or None)
            formulario_valido = form.is_valid()

            if formulario_valido:
                datos = {
                    'username': request.POST.get('username', ''),
                    'email': request.POST.get('email', ''),
                    'password1': request.POST.get('password1', ''),
                }
                guardar_datos_offline('error_base_de_datos', datos)
                messages.success(request, 'Tu información fue guardada correctamente en modo pendiente.')
            else:
                messages.error(request, 'Corrige los errores de la contraseña antes de guardar la información.')

            form.add_error(None, 'La base de datos no está disponible. Los datos válidos se conservarán.')
            return render(request, 'registration/registro.html', {
                'form': form,
                'base_de_datos_disponible': False,
            })

        if request.path == '/':
            return render(request, 'Pokemon/inicio.html', {
                'pokemon': obtener_catalogo_offline(),
                'login_form': AuthenticationForm(request, data=request.POST if request.method == 'POST' else None),
                'registro_form': RegistroUsuarioForm(request.POST if request.method == 'POST' else None),
                'base_de_datos_disponible': False,
            })

        if request.path == '/pokemones/' or request.path == '/pokemon/':
            return render(request, 'Pokemon/pokemon.html', {
                'pokemones': obtener_catalogo_offline(),
                'base_de_datos_disponible': False,
            })

        if request.path == '/pokemonAdd/':
            form = PokemonForm(request.POST or None, request.FILES or None)
            if request.method == 'POST' and form.is_valid():
                pokemon = form.save(commit=False)
                guardar_datos_offline('crear', {
                    'Nombre': pokemon.Nombre,
                    'Tipo': pokemon.Tipo,
                    'Descripcion': pokemon.Descripcion,
                    'Imagen': getattr(pokemon, 'Imagen', '') or '',
                })
                messages.success(request, 'Tus datos fueron guardados correctamente en modo pendiente. Se sincronizarán cuando vuelva la base de datos.')
                return redirect('inicio')
            else:
                messages.warning(request, 'La base de datos no está disponible. Corrige o conserva los datos del formulario.')

            return render(request, 'Pokemon/pokemonAdd.html', {
                'form': form,
                'accion': 'Agregar Pokémon',
                'boton': 'Guardar',
                'base_de_datos_disponible': False,
            })

        if request.path == '/inicioadmin/':
            return render(request, 'Pokemon/inicioadmin.html', {'base_de_datos_disponible': False})

        if request.path.startswith('/pokemonEdit/') or request.path.startswith('/pokemonEditado/'):
            pokemon_id = int(request.path.rstrip('/').split('/')[-1])
            datos = next((item for item in obtener_catalogo_offline() if item.get('id') == pokemon_id), None)
            pokemon = SimpleNamespace(**(datos or {'id': pokemon_id, 'Nombre': '', 'Tipo': '', 'Descripcion': '', 'Imagen': ''}))
            form = PokemonForm(request.POST or None, request.FILES or None, instance=pokemon)

            if request.method == 'POST' and form.is_valid():
                pokemon_editado = form.save(commit=False)
                guardar_datos_offline('editar', {
                    'Nombre': pokemon_editado.Nombre,
                    'Tipo': pokemon_editado.Tipo,
                    'Descripcion': pokemon_editado.Descripcion,
                    'Imagen': getattr(pokemon_editado, 'Imagen', '') or getattr(pokemon, 'Imagen', '') or '',
                }, pokemon_id)
                messages.success(request, 'Los cambios fueron guardados correctamente en modo pendiente. Se sincronizarán cuando vuelva la base de datos.')
                return redirect('inicio')

            return render(request, 'Pokemon/pokemonEdit.html', {
                'form': form,
                'pokemon': pokemon,
                'base_de_datos_disponible': False,
            })

        if request.path.startswith('/pokemonDel/'):
            pokemon_id = int(request.path.rstrip('/').split('/')[-1])
            datos = next((item for item in obtener_catalogo_offline() if item.get('id') == pokemon_id), None)
            pokemon = SimpleNamespace(**(datos or {'id': pokemon_id, 'Nombre': '', 'Tipo': '', 'Descripcion': '', 'Imagen': ''}))

            if request.method == 'POST':
                guardar_datos_offline('eliminar', {
                    'Nombre': getattr(pokemon, 'Nombre', ''),
                    'Tipo': getattr(pokemon, 'Tipo', ''),
                    'Descripcion': getattr(pokemon, 'Descripcion', ''),
                    'Imagen': getattr(pokemon, 'Imagen', '') or '',
                }, pokemon_id)
                messages.success(request, 'La eliminación fue guardada correctamente en modo pendiente. Se sincronizará cuando vuelva la base de datos.')
                return redirect('inicio')

            return render(request, 'Pokemon/pokemonDel.html', {
                'pokemon': pokemon,
                'base_de_datos_disponible': False,
            })

        datos = request.POST.dict() if request.method == 'POST' else {}
        for campo in ('password', 'password1', 'password2', 'csrfmiddlewaretoken'):
            datos.pop(campo, None)
        if datos:
            guardar_datos_offline('error_base_de_datos', datos)
        return redirect('/')  # Redirigir a la página principal en caso de error de base de datos
