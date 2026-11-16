from django.urls import path

from .views import (
    AutorizarLancamentoView,
    CienciaSolicitacaoView,
    ComprovantesDoMesView,
    ExportarAcompanhamentoView,
    ExportarFrequenciasAreaView,
    FrequenciasDaAreaView,
    FrequenciasDoMesView,
    LancarFrequenciaView,
    MinhasFrequenciasView,
    PendenciasAreaView,
    ReabrirFrequenciaView,
    SolicitacoesRecebidasView,
    SolicitarFrequenciaView,
)

app_name = "frequencias"

urlpatterns = [
    path("", FrequenciasDoMesView.as_view(), name="do-mes"),
    path("lancamentos/", LancarFrequenciaView.as_view(), name="lancar"),
    path(
        "<int:pk>/autorizar-lancamento/",
        AutorizarLancamentoView.as_view(),
        name="autorizar-lancamento",
    ),
    path("<int:pk>/reabrir/", ReabrirFrequenciaView.as_view(), name="reabrir"),
    path("comprovantes/", ComprovantesDoMesView.as_view(), name="comprovantes"),
    path("exportar/", ExportarAcompanhamentoView.as_view(), name="exportar"),
    path("solicitacoes/", SolicitarFrequenciaView.as_view(), name="solicitar"),
    path(
        "solicitacoes/recebidas/",
        SolicitacoesRecebidasView.as_view(),
        name="solicitacoes-recebidas",
    ),
    path(
        "solicitacoes/<int:pk>/ciencia/",
        CienciaSolicitacaoView.as_view(),
        name="ciencia-solicitacao",
    ),
    path("area/", FrequenciasDaAreaView.as_view(), name="area"),
    path("area/exportar/", ExportarFrequenciasAreaView.as_view(), name="exportar-area"),
    path("area/pendencias/", PendenciasAreaView.as_view(), name="pendencias-area"),
    path("minhas/", MinhasFrequenciasView.as_view(), name="minhas"),
]
