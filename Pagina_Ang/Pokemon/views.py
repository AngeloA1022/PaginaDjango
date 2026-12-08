import os
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import redirect_to_login
from django.core.files.storage import default_storage
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.authentication import SessionAuthentication
from rest_framework_simplejwt.tokens import RefreshToken
from Pokemon.forms import PokemonForm, RegistroUsuarioForm
from Pokemon.models import Pokemon
from django.db import DatabaseError, InterfaceError, OperationalError, connections
from Pagina_Ang.datos_offline import (
    guardar_datos_offline,
    sincronizar_datos_offline,
    guardar_catalogo_offline,
    obtener_catalogo_offline,
    OfflineJSONError,
)
from Pagina_Ang.middleware import verificar_base_de_datos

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
        verificar_base_de_datos()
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
        'pokemon_guardado': request.GET.get('pokemon_guardado'),
        'registro_estado': request.GET.get('registro'),
    }
    return render(request, 'Pokemon/inicio.html', data)


def registro(request):
    error_registro = None
    if request.method == 'POST':
        form = RegistroUsuarioForm(request.POST)

        try:
            formulario_valido = form.is_valid()

            if getattr(request, '_database_available', True) is False:
                if formulario_valido:
                    guardar_datos_offline('error_base_de_datos', {
                        'username': request.POST.get('username', ''),
                        'email': request.POST.get('email', ''),
                        'password1': request.POST.get('password1', ''),
                    })
                    messages.success(request, 'Tu información fue guardada correctamente en modo pendiente y se conservará hasta que se restablezca la base de datos.')
                    return redirect('/?registro=pendiente')
                else:
                    messages.error(request, 'Corrige los errores de la contraseña antes de guardar la información.')
                    return redirect('/?registro=sin_conexion')
            else:
                if formulario_valido:
                    user = form.save()
                    auth_login(request, user)
                    messages.success(request, 'Usuario registrado correctamente.')
                    return redirect('inicio')
        except (DatabaseError, InterfaceError, OperationalError):
            request._database_available = False
            guardar_datos_offline('error_base_de_datos', {
                'username': request.POST.get('username', ''),
                'email': request.POST.get('email', ''),
                'password1': request.POST.get('password1', ''),
            })
            messages.success(request, 'Tu información fue guardada correctamente en modo pendiente.')
            return redirect('inicio')
    else:
        form = RegistroUsuarioForm()

    return render(request, 'registration/registro.html', {
        'form': form,
        'error_registro': error_registro,
        'base_de_datos_disponible': getattr(request, '_database_available', True),
    })


def login_view(request):
    error_login = None
    try:
        if request.method == 'POST':
            form = AuthenticationForm(request, data=request.POST)
            if getattr(request, '_database_available', True) is False:
                error_login = 'No se pudo iniciar sesión porque la base de datos no está disponible. Inténtalo nuevamente en unos minutos.'
            else:
                try:
                    if form.is_valid():
                        auth_login(request, form.get_user())
                        next_url = request.POST.get('next') or request.GET.get('next')
                        if next_url and url_has_allowed_host_and_scheme(
                            next_url,
                            allowed_hosts={request.get_host()},
                            require_https=request.is_secure(),
                        ):
                            return redirect(next_url)
                        return redirect('inicio')
                except (DatabaseError, InterfaceError, OperationalError):
                    request._database_available = False
                    error_login = 'No se pudo consultar la base de datos para iniciar sesión. Tus datos siguen en el formulario; inténtalo nuevamente en unos minutos.'
        else:
            form = AuthenticationForm()
            if getattr(request, '_database_available', True) is False:
                error_login = 'El inicio de sesión no está disponible temporalmente porque no hay conexión con la base de datos. Inténtalo nuevamente en unos minutos.'
    except (DatabaseError, InterfaceError, OperationalError):
        request._database_available = False
        datos = request.POST if request.method == 'POST' else None
        form = AuthenticationForm(request, data=datos)
        error_login = 'El servicio de inicio de sesión no está disponible temporalmente. Inténtalo nuevamente en unos minutos.'

    return render(request, 'registration/login.html', {
        'form': form,
        'error_login': error_login,
        'next_url': request.POST.get('next') or request.GET.get('next', ''),
        'base_de_datos_disponible': getattr(request, '_database_available', True),
    })


@require_GET
@never_cache
def estado_base_datos(request):
    try:
        verificar_base_de_datos()
    except (DatabaseError, InterfaceError, OperationalError):
        request._database_available = False
        return JsonResponse({'disponible': False})

    request._database_available = True
    return JsonResponse({'disponible': True})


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
    if not request.user.is_authenticated:
        if getattr(request, '_database_available', True):
            try:
                with connections['default'].cursor() as cursor:
                    cursor.execute('SELECT 1')
            except (DatabaseError, InterfaceError, OperationalError):
                request._database_available = False

        if getattr(request, '_database_available', True):
            return redirect_to_login(request.get_full_path(), reverse('login'))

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
                return redirect(
                    f"{reverse('inicio')}?pokemon_guardado=pendiente"
                )

            try:
                pokemon.save()
                return redirect(f"{reverse('inicio')}?pokemon_guardado=guardado")
            except (DatabaseError, InterfaceError, OperationalError):
                request._database_available = False
                guardar_datos_offline('crear', {
                    'Nombre': pokemon.Nombre,
                    'Tipo': pokemon.Tipo,
                    'Descripcion': pokemon.Descripcion,
                    'Imagen': pokemon.Imagen,
                })
                return redirect(
                    f"{reverse('inicio')}?pokemon_guardado=pendiente"
                )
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
        request._database_available = False
        datos = next((item for item in obtener_catalogo_offline() if item.get('id') == pokemon_id), None)
        if datos is None:
            datos = {'id': pokemon_id, 'Nombre': '', 'Tipo': '', 'Descripcion': '', 'Imagen': ''}
        pokemon = Pokemon(**datos)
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
        request._database_available = False
        datos = next((item for item in obtener_catalogo_offline() if item.get('id') == pokemon_id), None)
        if datos is None:
            datos = {'id': pokemon_id, 'Nombre': '', 'Tipo': '', 'Descripcion': '', 'Imagen': ''}
        pokemon = Pokemon(**datos)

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
            except (DatabaseError, InterfaceError, OperationalError):
                request._database_available = False
                guardar_datos_offline('editar', {
                    'Nombre': pokemon_editado.Nombre,
                    'Tipo': pokemon_editado.Tipo,
                    'Descripcion': pokemon_editado.Descripcion,
                    'Imagen': pokemon_editado.Imagen,
                }, pokemon_id)
                messages.success(request, 'Información guardada offline; el formulario permanece disponible.')
                return redirect('inicio')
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
        request._database_available = False
        datos = next((item for item in obtener_catalogo_offline() if item.get('id') == pokemon_id), None)
        if datos is None:
            datos = {'id': pokemon_id, 'Nombre': '', 'Tipo': '', 'Descripcion': '', 'Imagen': ''}
        pokemon = Pokemon(**datos)

    if request.method == 'POST':
        try:
            if getattr(request, '_database_available', True):
                pokemon.delete()
                return redirect('pokemones')
            raise OperationalError('Base de datos no disponible')
        except (DatabaseError, InterfaceError, OperationalError):
            request._database_available = False
            guardar_datos_offline('eliminar', {
                'Nombre': getattr(pokemon, 'Nombre', ''),
                'Tipo': getattr(pokemon, 'Tipo', ''),
                'Descripcion': getattr(pokemon, 'Descripcion', ''),
                'Imagen': getattr(pokemon, 'Imagen', ''),
            }, pokemon_id)
            messages.success(request, 'Eliminación guardada offline; la página permanece disponible.')
            return redirect('inicio')

    return render(request, 'Pokemon/pokemonDel.html', {
        'pokemon': pokemon,
        'base_de_datos_disponible': getattr(request, '_database_available', True),
    })


def pokemon(request):
    return redirect('pokemones')


@api_view(['POST'])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAdminUser])
def token_para_sesion_admin(request):
    """Genera un access token temporal para un administrador con sesión activa."""
    refresh = RefreshToken.for_user(request.user)
    return Response({'access': str(refresh.access_token)})


@api_view(['POST'])
@permission_classes([IsAdminUser])
def sincronizar_datos(request):
    if getattr(request, '_database_available', True) is False:
        return Response(
            {'detail': 'No se pudo sincronizar: la base de datos sigue no disponible.'},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    try:
        cantidad = sincronizar_datos_offline()
    except OfflineJSONError as error:
        return Response({'detail': str(error)}, status=status.HTTP_400_BAD_REQUEST)
    except (DatabaseError, InterfaceError, OperationalError):
        return Response(
            {'detail': 'No se pudo conectar a la base de datos.'},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    return Response({'detail': 'Sincronización completada.', 'registros_guardados': cantidad})


def todos_pokemon(request):
    try:
        verificar_base_de_datos()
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