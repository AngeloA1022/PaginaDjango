import json
import os
import tempfile
from datetime import datetime

from django.conf import settings


ARCHIVO_DATOS_OFFLINE = getattr(settings, "JSON_FALLBACK_FILE", settings.BASE_DIR / "datos_offline.json")
ARCHIVO_CATALOGO_OFFLINE = settings.BASE_DIR / "catalogo_offline.json"
MAX_OFFLINE_JSON_BYTES = 10 * 1024 * 1024
MAX_OFFLINE_RECORDS = 10000


class OfflineJSONError(ValueError):
    """Raised when offline JSON data is invalid or exceeds safe limits."""


def _leer_lista_json(path):
    try:
        if not path.exists():
            return []
        with open(path, "rb") as archivo:
            contenido = archivo.read(MAX_OFFLINE_JSON_BYTES + 1)
        if len(contenido) > MAX_OFFLINE_JSON_BYTES:
            raise OfflineJSONError("El archivo JSON offline supera el límite de 10 MiB.")
        registros = json.loads(contenido.decode("utf-8"))
    except OfflineJSONError:
        raise
    except (json.JSONDecodeError, UnicodeDecodeError, OSError, RecursionError) as error:
        raise OfflineJSONError("El archivo JSON offline no se pudo leer o no es válido.") from error

    if not isinstance(registros, list):
        raise OfflineJSONError("El archivo JSON offline debe contener una lista.")
    if len(registros) > MAX_OFFLINE_RECORDS:
        raise OfflineJSONError("El archivo JSON offline supera el límite de 10000 registros.")
    return registros


def _guardar_lista_json(path, registros):
    if len(registros) > MAX_OFFLINE_RECORDS:
        raise OfflineJSONError("El archivo JSON offline supera el límite de 10000 registros.")

    contenido = json.dumps(registros, ensure_ascii=False, indent=4)
    if len(contenido.encode("utf-8")) > MAX_OFFLINE_JSON_BYTES:
        raise OfflineJSONError("El archivo JSON offline superaría el límite de 10 MiB.")

    nombre_temporal = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as archivo:
            nombre_temporal = archivo.name
            archivo.write(contenido)
            archivo.flush()
            os.fsync(archivo.fileno())
        os.replace(nombre_temporal, path)
    except OSError:
        if nombre_temporal and os.path.exists(nombre_temporal):
            os.remove(nombre_temporal)
        raise

if not ARCHIVO_DATOS_OFFLINE.exists():
    with open(ARCHIVO_DATOS_OFFLINE, "w", encoding="utf-8") as archivo:
        json.dump([], archivo)

if not ARCHIVO_CATALOGO_OFFLINE.exists():
    with open(ARCHIVO_CATALOGO_OFFLINE, "w", encoding="utf-8") as archivo:
        json.dump([], archivo)


def leer_registros_offline():
    return _leer_lista_json(ARCHIVO_DATOS_OFFLINE)


def guardar_catalogo_offline(pokemones):
    catalogo = []
    for pokemon in pokemones:
        catalogo.append({
            "id": getattr(pokemon, "id", None),
            "Nombre": getattr(pokemon, "Nombre", ""),
            "Tipo": getattr(pokemon, "Tipo", "") or "",
            "Descripcion": getattr(pokemon, "Descripcion", ""),
            "Imagen": getattr(pokemon, "Imagen", "") or "",
        })

    _guardar_lista_json(ARCHIVO_CATALOGO_OFFLINE, catalogo)

    # Datos offline debe contener solo operaciones pendientes, nunca caché.
    pendientes = leer_registros_offline()
    pendientes = [registro for registro in pendientes if not isinstance(registro, dict) or registro.get("operacion") != "catalogo"]
    _guardar_lista_json(ARCHIVO_DATOS_OFFLINE, pendientes)


def obtener_catalogo_offline():
    catalogo = [dict(item) for item in _leer_lista_json(ARCHIVO_CATALOGO_OFFLINE) if isinstance(item, dict)]

    # Aplicar solamente operaciones pendientes, no registros de caché.
    for registro in leer_registros_offline():
        if not isinstance(registro, dict):
            continue
        operacion = registro.get("operacion")
        datos = registro.get("datos") or {}
        pokemon_id = registro.get("pokemon_id")
        if operacion == "crear" and isinstance(datos, dict):
            nuevo_id = max([item.get("id") or 0 for item in catalogo] or [0]) + 1
            catalogo.append({
                "id": nuevo_id,
                "Nombre": datos.get("Nombre", ""),
                "Tipo": datos.get("Tipo", "") or "",
                "Descripcion": datos.get("Descripcion", ""),
                "Imagen": datos.get("Imagen", "") or "",
            })
        elif operacion == "editar" and isinstance(datos, dict):
            for item in catalogo:
                if item.get("id") == pokemon_id:
                    item.update(datos)
        elif operacion == "eliminar":
            catalogo = [item for item in catalogo if item.get("id") != pokemon_id]
    return catalogo


def guardar_datos_offline(operacion, datos=None, pokemon_id=None):
    datos = dict(datos or {})

    if operacion == "error_base_de_datos" and not datos:
        return

    if operacion == "error_base_de_datos" and datos.get("username"):
        from django.contrib.auth.hashers import make_password

        password = datos.pop("password1", None)
        if password is None:
            password = datos.get("password")
        datos.pop("password", None)
        datos.pop("password2", None)
        if password:
            datos["password_hash"] = make_password(password)

    registros = _leer_lista_json(ARCHIVO_DATOS_OFFLINE)

    if operacion == "error_base_de_datos" and datos.get("username"):
        username = datos.get("username")
        registros = [
            registro for registro in registros
            if not (
                isinstance(registro, dict)
                and registro.get("operacion") == "error_base_de_datos"
                and (registro.get("datos") or {}).get("username") == username
            )
        ]

    registros.append(
        {
            "fecha": datetime.now().isoformat(timespec="seconds"),
            "operacion": operacion,
            "pokemon_id": pokemon_id,
            "datos": datos or {},
        }
    )

    _guardar_lista_json(ARCHIVO_DATOS_OFFLINE, registros)


def sincronizar_datos_offline():
    """Sincroniza los registros offline en la base principal usando inserción masiva."""
    from django.contrib.auth.models import User
    from django.db import DatabaseError, OperationalError, connections, transaction
    from Pokemon.models import Pokemon

    if not ARCHIVO_DATOS_OFFLINE.exists():
        return 0

    alias = "mysql_primary" if "mysql_primary" in connections else "default"
    connections[alias].ensure_connection()

    registros = _leer_lista_json(ARCHIVO_DATOS_OFFLINE)

    registros_pendientes = []
    cantidad_guardada = 0
    pokemones_a_crear = []
    registros_creacion = []

    for registro in registros:
        if not isinstance(registro, dict):
            registros_pendientes.append(registro)
            continue

        operacion = registro.get("operacion")
        datos = registro.get("datos")
        pokemon_id = registro.get("pokemon_id")

        # "catalogo" es una copia local de lectura y no debe sincronizarse
        # como una operación de alta en la base de datos.
        if operacion == "catalogo":
            continue

        if not isinstance(datos, dict):
            registros_pendientes.append(registro)
            continue

        datos_utiles = {
            clave: valor
            for clave, valor in datos.items()
            if clave not in ("csrfmiddlewaretoken", "password", "password1", "password2", "password_hash")
        }

        if operacion == "crear":
            try:
                existe = Pokemon.objects.using(alias).filter(
                    Nombre=datos_utiles.get("Nombre"),
                    Tipo=datos_utiles.get("Tipo"),
                    Descripcion=datos_utiles.get("Descripcion"),
                ).exists()
                if existe:
                    cantidad_guardada += 1
                else:
                    pokemones_a_crear.append(Pokemon(**datos_utiles))
                    registros_creacion.append(registro)
            except (TypeError, ValueError, DatabaseError, OperationalError):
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
                        from django.contrib.auth.hashers import identify_hasher

                        password_hash = datos.get("password_hash")
                        password = datos.get("password1") or datos.get("password")
                        if password_hash:
                            identify_hasher(password_hash)
                        with transaction.atomic(using=alias):
                            user = User.objects.using(alias).create(
                                username=username,
                                email=datos_utiles.get("email", ""),
                            )
                            if password_hash:
                                user.password = password_hash
                                user.save(using=alias, update_fields=["password"])
                            elif password:
                                user.set_password(password)
                                user.save(using=alias, update_fields=["password"])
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

    _guardar_lista_json(ARCHIVO_DATOS_OFFLINE, registros_pendientes)

    # Los datos existentes en MySQL no deben permanecer como caché duplicada.
    _guardar_lista_json(ARCHIVO_CATALOGO_OFFLINE, [])

    return cantidad_guardada
