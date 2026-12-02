import os
import json
from types import SimpleNamespace
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.core.files.storage import default_storage
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from Pokemon.forms import PokemonForm, RegistroUsuarioForm
from Pokemon.models import Pokemon
from django.db import DatabaseError, InterfaceError, OperationalError
from Pagina_Ang.datos_offline import (
    guardar_datos_offline,
    sincronizar_datos_offline,
    guardar_catalogo_offline,
    obtener_catalogo_offline,
)

# Create your views here.


def es_admin(user):
    return user.is_authenticated and user.is_staff


def puede_gestionar_pokemon(user):
    return user.is_authenticated




def normalizar_imagenes():
    try:
        pokemones = list(Pokemon.objects.all())
        for pokemon in pokemones:
            if not pokemon.Imagen:
                continue

            valor = pokemon.Imagen.strip().replace('\\', '/')
            nombre = os.path.basename(valor)

            static_path = os.path.join(settings.BASE_DIR, 'static', 'images', nombre)
            media_path = os.path.join(settings.MEDIA_ROOT, 'images', nombre)
            media_root_path = os.path.join(settings.MEDIA_ROOT, nombre)

            if os.path.exists(static_path):
                pokemon.Imagen = nombre
                pokemon.save(update_fields=['Imagen'])
            elif os.path.exists(media_path):
                pokemon.Imagen = f"images/{nombre}"
                pokemon.save(update_fields=['Imagen'])
            elif os.path.exists(media_root_path):
                pokemon.Imagen = nombre
                pokemon.save(update_fields=['Imagen'])
    except (DatabaseError, InterfaceError, OperationalError):
        return


def inicio(request):
    try:
        normalizar_imagenes()
        pokemon_list = list(Pokemon.objects.all())
        guardar_catalogo_offline(pokemon_list)
        base_de_datos_disponible = True
    except (DatabaseError, InterfaceError, OperationalError):
        pokemon_list = obtener_catalogo_offline()
        base_de_datos_disponible = False

    data = {
        'pokemon': pokemon_list,
        'login_form': AuthenticationForm(),
        'registro_form': RegistroUsuarioForm(),
        'base_de_datos_disponible': base_de_datos_disponible,
    }
    return render(request, 'Pokemon/inicio.html', data)


def registro(request):
    if request.method == 'POST':
        form = RegistroUsuarioForm(request.POST)
        formulario_valido = form.is_valid()

        if getattr(request, '_database_available', True) is False:
            if formulario_valido:
                guardar_datos_offline('error_base_de_datos', {
                    'username': request.POST.get('username', ''),
                    'email': request.POST.get('email', ''),
                    'password1': request.POST.get('password1', ''),
                })
                messages.success(request, 'Tu información fue guardada correctamente en modo pendiente y se conservará hasta que se restablezca la base de datos.')
            else:
                messages.error(request, 'Corrige los errores de la contraseña antes de guardar la información.')
        else:
            try:
                if formulario_valido:
                    user = form.save()
                    auth_login(request, user)
                    messages.success(request, 'Usuario registrado correctamente.')
                    return redirect('inicio')
            except (DatabaseError, InterfaceError, OperationalError):
                guardar_datos_offline('error_base_de_datos', {
                    'username': request.POST.get('username', ''),
                    'email': request.POST.get('email', ''),
                    'password1': request.POST.get('password1', ''),
                })
                messages.success(request, 'Tu información fue guardada correctamente en modo pendiente.')
                form.add_error(None, 'La base de datos no está disponible. Intenta nuevamente al restablecerse.')
    else:
        form = RegistroUsuarioForm()

    return render(request, 'registration/registro.html', {
        'form': form,
        'base_de_datos_disponible': getattr(request, '_database_available', True),
    })


def login_view(request):
    try:
        if request.method == 'POST':
            form = AuthenticationForm(request, data=request.POST)
            if getattr(request, '_database_available', True) is False:
                form.add_error(None, 'La base de datos no está disponible. El formulario permanece activo.')
            else:
                try:
                    if form.is_valid():
                        auth_login(request, form.get_user())
                        return redirect('inicio')
                except (DatabaseError, InterfaceError, OperationalError):
                    form.add_error(None, 'No se pudo consultar la base de datos. Los datos permanecen en el formulario.')
        else:
            form = AuthenticationForm()
    except (DatabaseError, InterfaceError, OperationalError):
        datos = request.POST if request.method == 'POST' else None
        form = AuthenticationForm(request, data=datos)
        form.add_error(None, 'La base de datos no está disponible. Los datos permanecen en el formulario.')

    return render(request, 'registration/login.html', {
        'form': form,
        'base_de_datos_disponible': getattr(request, '_database_available', True),
    })


@require_POST
def cerrar_sesion(request):
    logout(request)
    return redirect('inicio')


def inicioadmin(request):
    disponible = getattr(request, '_database_available', True)
    return render(request, 'Pokemon/inicioadmin.html', {
        'base_de_datos_disponible': disponible,
    })


def crear_pokemon(request):
    if request.method == 'POST':
        form = PokemonForm(request.POST, request.FILES)
        if form.is_valid():
            pokemon = form.save(commit=False)
            archivo = request.FILES.get('Imagen')
            if archivo:
                pokemon.Imagen = default_storage.save(f'images/{archivo.name}', archivo)

            if getattr(request, '_database_available', True) is False:
                guardar_datos_offline('crear', {
                    'Nombre': pokemon.Nombre,
                    'Tipo': pokemon.Tipo,
                    'Descripcion': pokemon.Descripcion,
                    'Imagen': pokemon.Imagen,
                })
                messages.success(request, 'Tu información fue guardada correctamente en modo pendiente.')
                form.add_error(None, 'La base de datos no está disponible. Intenta nuevamente al restablecerse.')
                return redirect('pokemones')

            try:
                pokemon.save()
                return redirect('pokemones')
            except (DatabaseError, OperationalError):
                guardar_datos_offline('crear', {
                    'Nombre': pokemon.Nombre,
                    'Tipo': pokemon.Tipo,
                    'Descripcion': pokemon.Descripcion,
                    'Imagen': pokemon.Imagen,
                })
                messages.success(request, 'Información guardada en datos_offline.')
                return redirect('pokemones')
    else:
        form = PokemonForm()
    return render(request, 'Pokemon/pokemonAdd.html', {
        'form': form,
        'accion': 'Agregar Pokémon',
        'boton': 'Guardar',
        'base_de_datos_disponible': getattr(request, '_database_available', True),
    })


def cargar_editar_pokemon(request, pokemon_id):
    try:
        pokemon = get_object_or_404(Pokemon, id=pokemon_id)
    except (DatabaseError, InterfaceError, OperationalError):
        datos = next((item for item in obtener_catalogo_offline() if item.get('id') == pokemon_id), None)
        if datos is None:
            datos = {'id': pokemon_id, 'Nombre': '', 'Tipo': '', 'Descripcion': '', 'Imagen': ''}
        pokemon = SimpleNamespace(**datos)
    form = PokemonForm(instance=pokemon)
    return render(request, 'Pokemon/pokemonEdit.html', {
        'form': form,
        'pokemon': pokemon,
        'base_de_datos_disponible': getattr(request, '_database_available', True),
    })


def editar_pokemon(request, pokemon_id):
    try:
        pokemon = get_object_or_404(Pokemon, id=pokemon_id)
    except (DatabaseError, InterfaceError, OperationalError):
        datos = next((item for item in obtener_catalogo_offline() if item.get('id') == pokemon_id), None)
        if datos is None:
            datos = {'id': pokemon_id, 'Nombre': '', 'Tipo': '', 'Descripcion': '', 'Imagen': ''}
        pokemon = SimpleNamespace(**datos)

    if request.method == 'POST':
        imagen_actual = pokemon.Imagen
        form = PokemonForm(request.POST, request.FILES, instance=pokemon)
        if form.is_valid():
            pokemon_editado = form.save(commit=False)
            archivo = request.FILES.get('Imagen')
            if archivo:
                pokemon_editado.Imagen = default_storage.save(f'images/{archivo.name}', archivo)
            else:
                pokemon_editado.Imagen = imagen_actual
            try:
                if getattr(request, '_database_available', True):
                    pokemon_editado.save()
                    return redirect('pokemones')
                raise OperationalError('Base de datos no disponible')
            except (DatabaseError, OperationalError):
                guardar_datos_offline('editar', {
                    'Nombre': pokemon_editado.Nombre,
                    'Tipo': pokemon_editado.Tipo,
                    'Descripcion': pokemon_editado.Descripcion,
                    'Imagen': pokemon_editado.Imagen,
                }, pokemon_id)
                messages.success(request, 'Información guardada offline; el formulario permanece disponible.')
                return redirect('pokemones')
    else:
        form = PokemonForm(instance=pokemon)

    return render(request, 'Pokemon/pokemonEdit.html', {
        'form': form,
        'pokemon': pokemon,
        'base_de_datos_disponible': getattr(request, '_database_available', True),
    })


def eliminar_pokemon(request, pokemon_id):
    try:
        pokemon = get_object_or_404(Pokemon, id=pokemon_id)
    except (DatabaseError, InterfaceError, OperationalError):
        datos = next((item for item in obtener_catalogo_offline() if item.get('id') == pokemon_id), None)
        if datos is None:
            datos = {'id': pokemon_id, 'Nombre': '', 'Tipo': '', 'Descripcion': '', 'Imagen': ''}
        pokemon = SimpleNamespace(**datos)

    if request.method == 'POST':
        try:
            if getattr(request, '_database_available', True):
                pokemon.delete()
                return redirect('pokemones')
            raise OperationalError('Base de datos no disponible')
        except (DatabaseError, OperationalError):
            guardar_datos_offline('eliminar', {
                'Nombre': getattr(pokemon, 'Nombre', ''),
                'Tipo': getattr(pokemon, 'Tipo', ''),
                'Descripcion': getattr(pokemon, 'Descripcion', ''),
                'Imagen': getattr(pokemon, 'Imagen', ''),
            }, pokemon_id)
            messages.success(request, 'Eliminación guardada offline; la página permanece disponible.')
            return redirect('pokemones')

    return render(request, 'Pokemon/pokemonDel.html', {
        'pokemon': pokemon,
        'base_de_datos_disponible': getattr(request, '_database_available', True),
    })


def pokemon(request):
    return redirect('pokemones')


def sincronizar_datos(request):
    if getattr(request, '_database_available', True) is False:
        messages.error(request, 'No se pudo sincronizar: la base de datos sigue no disponible.')
        return redirect('inicioadmin')

    if request.method == 'POST':
        try:
            cantidad = sincronizar_datos_offline()
            if cantidad:
                messages.success(request, f'Se guardaron {cantidad} registros offline.')
            else:
                try:
                    with open(settings.JSON_FALLBACK_FILE, 'r', encoding='utf-8') as archivo:
                        pendientes = json.load(archivo)
                    if pendientes:
                        messages.warning(request, 'Hay registros offline pendientes.')
                    else:
                        messages.info(request, 'No hay registros offline pendientes.')
                except (json.JSONDecodeError, OSError):
                    messages.warning(request, 'No se pudo leer datos_offline.json.')
        except (DatabaseError, OperationalError):
            messages.error(request, 'No se pudo conectar a la base de datos.')

    return redirect('inicioadmin')


def todos_pokemon(request):
    try:
        normalizar_imagenes()
        pokemones = list(Pokemon.objects.all())
        guardar_catalogo_offline(pokemones)
        base_de_datos_disponible = True
    except (DatabaseError, InterfaceError, OperationalError):
        pokemones = obtener_catalogo_offline()
        base_de_datos_disponible = False

    data = {
        'pokemones': pokemones,
        'base_de_datos_disponible': base_de_datos_disponible,
    }
    return render(request, 'Pokemon/pokemon.html', data)