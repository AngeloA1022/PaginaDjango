from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from Pokemon import views
from pokemonApi import views as vistasApi

handler500 = 'Pagina_Ang.views.error_db_view'
handler404 = 'Pagina_Ang.views.error_404_view'

router = DefaultRouter()
router.register(r'api/pokemones', vistasApi.PokemonViewSet, basename='pokemon-api')

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('api/token/sesion-admin/', views.token_para_sesion_admin, name='token_sesion_admin'),
    path('accounts/', include('django.contrib.auth.urls')),
    path('registro/', views.registro, name='registro'),
    path('login/', views.login_view, name='login'),
    path('estado-base-datos/', views.estado_base_datos, name='estado_base_datos'),
    path('logout/', views.cerrar_sesion, name='logout'),
    path('', views.inicio, name='inicio'),
    path('pokemon/', views.pokemon, name='pokemon'),
    path('inicioadmin/', views.inicioadmin, name='inicioadmin'),
    path('pokemonAdd/', views.crear_pokemon, name='crearPokemon'),
    path('pokemones/', views.todos_pokemon, name='pokemones'),
    path('pokemonEdit/<int:pokemon_id>/', views.cargar_editar_pokemon, name='editarPokemon'),
    path('pokemonEditado/<int:pokemon_id>/', views.editar_pokemon, name='pokemonEditado'),
    path('pokemonDel/<int:pokemon_id>/', views.eliminar_pokemon, name='eliminarPokemon'),

    # Rutas RESTful generadas por el router (CRUD automático)
    path('', include(router.urls)),

    # Rutas API tradicionales conservadas por compatibilidad
    path('pokemonesApi/', vistasApi.pokemonesApi, name='pokemonesApi'),
    path('pokemonesListApi/', vistasApi.pokemon_listado, name='pokemonesListoApi'),
    path('pokemonesListApi/<int:pk>/', vistasApi.pokemon_detalle, name='pokemonDetalleApi'),
    path('sincronizar-datos/', views.sincronizar_datos, name='sincronizarDatos'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
