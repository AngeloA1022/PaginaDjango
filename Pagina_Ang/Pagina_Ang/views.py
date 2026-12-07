from django.shortcuts import render


def error_db_view(request, exception=None):
    return render(
        request,
        'error_db.html',
        {'base_de_datos_disponible': False},
        status=503,
    )


def error_404_view(request, exception=None):
    return render(
        request,
        'error_db.html',
        {'base_de_datos_disponible': False},
        status=404,
    )
