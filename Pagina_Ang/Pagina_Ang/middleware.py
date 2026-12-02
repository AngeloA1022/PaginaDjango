from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import AnonymousUser
from django.db import DatabaseError, InterfaceError, OperationalError, connections
from django.shortcuts import render

from Pagina_Ang.datos_offline import guardar_datos_offline
from Pokemon.forms import RegistroUsuarioForm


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

        if request.path == '/login/':
            form = AuthenticationForm(request, data=request.POST or None)
            return render(request, 'registration/login.html', {'form': form, 'base_de_datos_disponible': False}, status=503)

        if request.path == '/registro/':
            form = RegistroUsuarioForm(request.POST or None)
            return render(request, 'registration/registro.html', {'form': form, 'base_de_datos_disponible': False}, status=503)

        if request.path == '/' or request.path.startswith('/pokemon'):
            return render(request, 'Pokemon/inicio.html', {
                'pokemon': [],
                'login_form': AuthenticationForm(),
                'registro_form': RegistroUsuarioForm(),
                'base_de_datos_disponible': False,
            }, status=503)

        datos = request.POST.dict() if request.method == 'POST' else {}
        for campo in ('password', 'password1', 'password2', 'csrfmiddlewaretoken'):
            datos.pop(campo, None)
        if datos:
            guardar_datos_offline('error_base_de_datos', datos)
        return render(request, 'error_db.html', {'datos_guardados': bool(datos)}, status=503)
