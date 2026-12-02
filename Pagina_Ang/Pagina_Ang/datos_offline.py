import json
from datetime import datetime

from django.conf import settings


ARCHIVO_DATOS_OFFLINE = getattr(settings, "JSON_FALLBACK_FILE", settings.BASE_DIR / "datos_offline.json")

if not ARCHIVO_DATOS_OFFLINE.exists():
    with open(ARCHIVO_DATOS_OFFLINE, "w", encoding="utf-8") as archivo:
        json.dump([], archivo)


def guardar_datos_offline(operacion, datos=None, pokemon_id=None):
    datos = datos or {}

    if operacion == "error_base_de_datos" and not datos:
        return

    registros = []

    if ARCHIVO_DATOS_OFFLINE.exists():
        try:
            with open(ARCHIVO_DATOS_OFFLINE, "r", encoding="utf-8") as archivo:
                registros = json.load(archivo)
        except (json.JSONDecodeError, OSError):
            registros = []

    registros.append(
        {
            "fecha": datetime.now().isoformat(timespec="seconds"),
            "operacion": operacion,
            "pokemon_id": pokemon_id,
            "datos": datos or {},
        }
    )

    with open(ARCHIVO_DATOS_OFFLINE, "w", encoding="utf-8") as archivo:
        json.dump(registros, archivo, ensure_ascii=False, indent=4)


def sincronizar_datos_offline():
    """Sincroniza los registros offline en la base principal usando inserción masiva."""
    from django.contrib.auth.models import User
    from django.db import DatabaseError, OperationalError, connections, transaction
    from Pokemon.models import Pokemon

    if not ARCHIVO_DATOS_OFFLINE.exists():
        return 0

    try:
        alias = "mysql_primary" if "mysql_primary" in connections else "default"
        connections[alias].ensure_connection()
    except (DatabaseError, OperationalError):
        return 0

    try:
        with open(ARCHIVO_DATOS_OFFLINE, "r", encoding="utf-8") as archivo:
            registros = json.load(archivo)
    except (json.JSONDecodeError, OSError):
        return 0

    registros_pendientes = []
    cantidad_guardada = 0
    pokemones_a_crear = []
    registros_creacion = []

    for registro in registros:
        operacion = registro.get("operacion")
        datos = registro.get("datos") or {}
        pokemon_id = registro.get("pokemon_id")

        datos_utiles = {
            clave: valor
            for clave, valor in datos.items()
            if clave not in ("csrfmiddlewaretoken", "password", "password1", "password2")
        }

        if operacion == "crear":
            try:
                pokemones_a_crear.append(Pokemon(**datos_utiles))
                registros_creacion.append(registro)
            except (TypeError, ValueError):
                registros_pendientes.append(registro)

        elif operacion == "editar":
            try:
                pokemon = Pokemon.objects.using(alias).filter(pk=pokemon_id).first()
                if pokemon:
                    for campo, valor in datos_utiles.items():
                        setattr(pokemon, campo, valor)
                    pokemon.save(using=alias)
                    cantidad_guardada += 1
                else:
                    registros_pendientes.append(registro)
            except (DatabaseError, OperationalError, TypeError, ValueError):
                registros_pendientes.append(registro)

        elif operacion == "eliminar":
            try:
                Pokemon.objects.using(alias).filter(pk=pokemon_id).delete()
                cantidad_guardada += 1
            except (DatabaseError, OperationalError):
                registros_pendientes.append(registro)

        elif operacion == "error_base_de_datos" and datos_utiles:
            if "username" in datos_utiles:
                try:
                    username = datos_utiles["username"]
                    if not User.objects.using(alias).filter(username=username).exists():
                        password = datos_utiles.get("password1") or datos_utiles.get("password")
                        user = User.objects.using(alias).create(
                            username=username,
                            email=datos_utiles.get("email", ""),
                        )
                        if password:
                            user.set_password(password)
                            user.save(using=alias)
                    cantidad_guardada += 1
                except (DatabaseError, OperationalError, TypeError, ValueError):
                    registros_pendientes.append(registro)
            elif "Nombre" in datos_utiles:
                try:
                    pokemones_a_crear.append(Pokemon(
                        Nombre=datos_utiles.get("Nombre"),
                        Tipo=datos_utiles.get("Tipo") or None,
                        Descripcion=datos_utiles.get("Descripcion"),
                        Imagen=datos_utiles.get("Imagen") or None,
                    ))
                    registros_creacion.append(registro)
                except (TypeError, ValueError):
                    registros_pendientes.append(registro)
            else:
                registros_pendientes.append(registro)
        else:
            registros_pendientes.append(registro)

    # Inserción masiva optimizada: procesa los Pokémon creados offline por lotes.
    for indice in range(0, len(pokemones_a_crear), 500):
        lote = pokemones_a_crear[indice:indice + 500]
        lote_registros = registros_creacion[indice:indice + 500]
        try:
            with transaction.atomic(using=alias):
                Pokemon.objects.using(alias).bulk_create(lote, batch_size=500)
            cantidad_guardada += len(lote)
        except (DatabaseError, OperationalError, TypeError, ValueError):
            registros_pendientes.extend(lote_registros)

    with open(ARCHIVO_DATOS_OFFLINE, "w", encoding="utf-8") as archivo:
        json.dump(registros_pendientes, archivo, ensure_ascii=False, indent=4)

    return cantidad_guardada
