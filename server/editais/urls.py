from django.urls import path

from .views import (
    ArquivarEditalView,
    ArquivoModeloTermoDesligamentoView,
    CatalogoBolsasView,
    CronogramaConsolidadoView,
    EditalCronogramaUpdateView,
    EditalDetailView,
    EditalListCreateView,
    EncerrarEditalView,
    HistoricoCronogramaView,
    ModeloTermoDesligamentoView,
    PublicarEditalView,
    ReabrirEditalView,
    ValoresBolsaEditalView,
)

app_name = "editais"

urlpatterns = [
    path("", EditalListCreateView.as_view(), name="lista-criacao"),
    path("cronograma/", CronogramaConsolidadoView.as_view(), name="cronograma-consolidado"),
    path("catalogo-bolsas/", CatalogoBolsasView.as_view(), name="catalogo-bolsas"),
    path(
        "historico-cronograma/",
        HistoricoCronogramaView.as_view(),
        name="historico-cronograma",
    ),
    path("<int:pk>/cronograma/", EditalCronogramaUpdateView.as_view(), name="cronograma"),
    path("<int:pk>/", EditalDetailView.as_view(), name="detalhe"),
    path("<int:pk>/publicar/", PublicarEditalView.as_view(), name="publicar"),
    path("<int:pk>/encerrar/", EncerrarEditalView.as_view(), name="encerrar"),
    path("<int:pk>/arquivar/", ArquivarEditalView.as_view(), name="arquivar"),
    path("<int:pk>/reabrir/", ReabrirEditalView.as_view(), name="reabrir"),
    path(
        "<int:pk>/modelo-termo-desligamento/",
        ModeloTermoDesligamentoView.as_view(),
        name="modelo-termo-desligamento",
    ),
    path(
        "<int:pk>/modelo-termo-desligamento/arquivo/",
        ArquivoModeloTermoDesligamentoView.as_view(),
        name="modelo-termo-desligamento-arquivo",
    ),
    path("<int:pk>/valores-bolsa/", ValoresBolsaEditalView.as_view(), name="valores-bolsa"),
]
