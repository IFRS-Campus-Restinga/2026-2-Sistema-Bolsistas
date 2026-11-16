from django.urls import path

from .views import (
    AprovarBolsaView,
    BolsaDetailView,
    BolsaDisponivelDetailView,
    BolsaListCreateView,
    BolsasDisponiveisView,
    CancelarBolsaAdministradorView,
    CancelarBolsaView,
    CienciaFinalizacaoView,
    EtapaAvaliacaoDetailView,
    EtapaAvaliacaoListCreateView,
    FinalizarBolsaView,
    HistoricoDecisoesView,
    PendenciasDoCoordenadorView,
    RejeitarBolsaView,
    RevisaoBolsaView,
)

app_name = "bolsas"

urlpatterns = [
    path("", BolsaListCreateView.as_view(), name="lista-criacao"),
    path("disponiveis/", BolsasDisponiveisView.as_view(), name="disponiveis"),
    path("pendencias/", PendenciasDoCoordenadorView.as_view(), name="pendencias"),
    path("historico-decisoes/", HistoricoDecisoesView.as_view(), name="historico-decisoes"),
    path("disponiveis/<int:pk>/", BolsaDisponivelDetailView.as_view(), name="disponivel-detalhe"),
    path("<int:pk>/", BolsaDetailView.as_view(), name="detalhe"),
    path("<int:pk>/aprovar/", AprovarBolsaView.as_view(), name="aprovar"),
    path("<int:pk>/rejeitar/", RejeitarBolsaView.as_view(), name="rejeitar"),
    path("<int:pk>/revisao/", RevisaoBolsaView.as_view(), name="revisao"),
    path("<int:pk>/finalizar/", FinalizarBolsaView.as_view(), name="finalizar"),
    path(
        "<int:pk>/ciencia-finalizacao/",
        CienciaFinalizacaoView.as_view(),
        name="ciencia-finalizacao",
    ),
    path("<int:bolsa_pk>/etapas/", EtapaAvaliacaoListCreateView.as_view(), name="etapas"),
    path(
        "<int:bolsa_pk>/etapas/<int:pk>/",
        EtapaAvaliacaoDetailView.as_view(),
        name="etapa-detalhe",
    ),
    path("<int:pk>/cancelar/", CancelarBolsaView.as_view(), name="cancelar"),
    path(
        "<int:pk>/cancelar-admin/",
        CancelarBolsaAdministradorView.as_view(),
        name="cancelar-admin",
    ),
]
