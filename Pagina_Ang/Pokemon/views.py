import os
import json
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
from Pagina_Ang.datos_offline import guardar_datos_offline, sincronizar_datos_offline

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
        pokemon_list = Pokemon.objects.all()
        base_de_datos_disponible = True
    except (DatabaseError, InterfaceError, OperationalError):
        pokemon_list = []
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
        if getattr(request, '_database_available', True) is False:
            guardar_datos_offline('error_base_de_datos', {
                'username': request.POST.get('username', ''),
                'email': request.POST.get('email', ''),
                'password1': request.POST.get('password1', ''),
            })
            messages.warning(request, 'La base de datos no está disponible. El formulario se conservó y los datos quedaron pendientes.')
        else:
            try:
                if form.is_valid():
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
                form.add_error(None, 'La base de datos no está disponible. Intenta nuevamente al restablecerse.')
    else:
        form = RegistroUsuarioForm()
    return render(request, 'registration/registro.html', {'form': form, 'base_de_datos_disponible': getattr(request, '_database_available', True)})


def login_view(request):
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
                form.add_error(None, 'No se pudo consultar la base de datos. Intenta nuevamente.')
    else:
        form = AuthenticationForm()
    return render(request, 'registration/login.html', {'form': form, 'base_de_datos_disponible': getattr(request, '_database_available', True)})


@require_POST
def cerrar_sesion(request):
    logout(request)
    return redirect('inicio')


@login_required(login_url='login')
def inicioadmin(request):
    return render(request, 'Pokemon/inicioadmin.html')


@login_required(login_url='login')
def crear_pokemon(request):
    if request.method == 'POST':
        form = PokemonForm(request.POST, request.FILES)
        if form.is_valid():
            pokemon = form.save(commit=False)
            archivo = request.FILES.get('Imagen')
            if archivo:
                pokemon.Imagen = default_storage.save(
                    f'images/{archivo.name}',
                    archivo,
                )

            try:
                pokemon.save()
                return redirect('pokemones')
            except (DatabaseError, OperationalError):
                guardar_datos_offline("crear", {
                    "Nombre": pokemon.Nombre,
                    "Tipo": pokemon.Tipo,
                    "Descripcion": pokemon.Descripcion,
                    "Imagen": pokemon.Imagen,
                })
                messages.success(request, 'Información guardada en datos_offline.')
                return redirect('pokemones')
    else:
        form = PokemonForm()
    return render(request, 'Pokemon/pokemonAdd.html', {
        'form': form,
        'accion': 'Agregar Pokémon',
        'boton': 'Guardar',
    })


@login_required(login_url='login')
def cargar_editar_pokemon(request, pokemon_id):
    pokemon = get_object_or_404(Pokemon, id=pokemon_id)
    form = PokemonForm(instance=pokemon)

    return render(request, 'Pokemon/pokemonEdit.html', {'form': form, 'pokemon': pokemon})


@login_required(login_url='login')
def editar_pokemon(request, pokemon_id):
    pokemon = get_object_or_404(Pokemon, id=pokemon_id)

    if request.method == 'POST':
        imagen_actual = pokemon.Imagen
        form = PokemonForm(request.POST, request.FILES, instance=pokemon)
        if form.is_valid():
            pokemon = form.save(commit=False)
            archivo = request.FILES.get('Imagen')
            if archivo:
                pokemon.Imagen = default_storage.save(
                    f'images/{archivo.name}',
                    archivo,
                )
            else:
                pokemon.Imagen = imagen_actual
            try:
                pokemon.save()
                return redirect('pokemones')
            except (DatabaseError, OperationalError):
                guardar_datos_offline("editar", {
                    "Nombre": pokemon.Nombre,
                    "Tipo": pokemon.Tipo,
                    "Descripcion": pokemon.Descripcion,
                    "Imagen": pokemon.Imagen,
                }, pokemon_id)
                messages.success(request, 'Información guardada en datos_offline.')
                return redirect('pokemones')
    else:
        form = PokemonForm(instance=pokemon)

    return render(request, 'Pokemon/pokemonEdit.html', {'form': form, 'pokemon': pokemon})


@login_required(login_url='login')
def eliminar_pokemon(request, pokemon_id):
    pokemon = get_object_or_404(Pokemon, id=pokemon_id)
    if request.method == 'POST':
        try:
            pokemon.delete()
            return redirect('pokemones')
        except (DatabaseError, OperationalError):
            guardar_datos_offline("eliminar", {
                "Nombre": pokemon.Nombre,
                "Tipo": pokemon.Tipo,
                "Descripcion": pokemon.Descripcion,
                "Imagen": pokemon.Imagen,
            }, pokemon_id)
            messages.success(request, 'Información guardada en datos_offline.')
            return redirect('pokemones')
    return render(request, 'Pokemon/pokemonDel.html', {'pokemon': pokemon})


def pokemon(request):
    return redirect('pokemones')


@login_required(login_url='login')
def sincronizar_datos(request):
    if not request.user.is_staff:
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
        pokemones = Pokemon.objects.all()
        base_de_datos_disponible = True
    except (DatabaseError, InterfaceError, OperationalError):
        pokemones = []
        base_de_datos_disponible = False

    data = {
        'pokemones': pokemones,
        'base_de_datos_disponible': base_de_datos_disponible,
    }
    return render(request, 'Pokemon/pokemon.html', data)