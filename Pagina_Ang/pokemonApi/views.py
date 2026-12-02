from django.shortcuts import render
from django.http import JsonResponse
from django.db import DatabaseError, OperationalError

from rest_framework import status, viewsets
from rest_framework.decorators import api_view
from rest_framework.response import Response

from Pokemon.models import Pokemon
from Pagina_Ang.datos_offline import guardar_datos_offline
from pokemonApi.serializers import PokemonSerializer


class PokemonViewSet(viewsets.ModelViewSet):
    """CRUD RESTful convencional para la entidad Pokemon."""
    queryset = Pokemon.objects.all()
    serializer_class = PokemonSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            self.perform_create(serializer)
            headers = self.get_success_headers(serializer.data)
            return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)
        except (DatabaseError, OperationalError):
            guardar_datos_offline("crear", dict(serializer.validated_data))
            return Response(
                {"detail": "Información guardada en datos_offline"},
                status=status.HTTP_202_ACCEPTED,
            )

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        try:
            self.perform_update(serializer)
            return Response(serializer.data)
        except (DatabaseError, OperationalError):
            guardar_datos_offline("editar", dict(serializer.validated_data), instance.pk)
            return Response(
                {"detail": "Información guardada en datos_offline"},
                status=status.HTTP_202_ACCEPTED,
            )

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            self.perform_destroy(instance)
            return Response(status=status.HTTP_204_NO_CONTENT)
        except (DatabaseError, OperationalError):
            guardar_datos_offline("eliminar", {}, instance.pk)
            return Response(
                {"detail": "Información guardada en datos_offline"},
                status=status.HTTP_202_ACCEPTED,
            )


def pokemonesApi(request):
    pokemones = Pokemon.objects.all()
    data = {
        'pokemones': list(
            pokemones.values('id', 'Nombre', 'Tipo', 'Descripcion', 'Imagen')
        )
    }
    return JsonResponse(data)


@api_view(['GET', 'POST'])
def pokemon_listado(request):
    if request.method == 'GET':
        pokemones = Pokemon.objects.all()
        serializer = PokemonSerializer(pokemones, many=True)
        return Response(serializer.data)

    serializer = PokemonSerializer(data=request.data)
    if serializer.is_valid():
        try:
            pokemon = serializer.save()
            return Response(PokemonSerializer(pokemon).data, status=status.HTTP_201_CREATED)
        except (DatabaseError, OperationalError):
            guardar_datos_offline("crear", dict(serializer.validated_data))
            return Response(
                {"detail": "Información guardada en datos_offline"},
                status=status.HTTP_202_ACCEPTED,
            )
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET', 'PUT', 'DELETE'])
def pokemon_detalle(request, pk):
    try:
        pokemon = Pokemon.objects.get(pk=pk)
    except Pokemon.DoesNotExist:
        return Response(status=status.HTTP_404_NOT_FOUND)
    except (DatabaseError, OperationalError):
        if request.method in ('PUT', 'DELETE'):
            if request.method == 'PUT':
                serializer = PokemonSerializer(data=request.data)
            else:
                serializer = None
            if serializer is None or serializer.is_valid():
                operacion = "editar" if request.method == 'PUT' else "eliminar"
                datos = dict(serializer.validated_data) if serializer else {}
                guardar_datos_offline(operacion, datos, pk)
                return Response(
                    {"detail": "Información guardada en datos_offline"},
                    status=status.HTTP_202_ACCEPTED,
                )
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_503_SERVICE_UNAVAILABLE)

    if request.method == 'GET':
        return Response(PokemonSerializer(pokemon).data)

    if request.method == 'PUT':
        serializer = PokemonSerializer(pokemon, data=request.data)
        if serializer.is_valid():
            try:
                pokemon = serializer.save()
                return Response(PokemonSerializer(pokemon).data)
            except (DatabaseError, OperationalError):
                guardar_datos_offline("editar", dict(serializer.validated_data), pk)
                return Response(
                    {"detail": "Información guardada en datos_offline"},
                    status=status.HTTP_202_ACCEPTED,
                )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    try:
        pokemon.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    except (DatabaseError, OperationalError):
        guardar_datos_offline("eliminar", {}, pk)
        return Response(
            {"detail": "Información guardada en datos_offline"},
            status=status.HTTP_202_ACCEPTED,
        )