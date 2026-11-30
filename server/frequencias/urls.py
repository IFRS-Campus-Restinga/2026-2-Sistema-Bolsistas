from django.urls import path

from .views import (
    AnexoDaFrequenciaView,
    ArquivoDoModeloView,
    AutorizarLancamentoView,
    CienciaSolicitacaoView,
    ComprovantesDoMesView,
    ExportarAcompanhamentoView,
    ExportarFrequenciasAreaView,
    FormularioDaAreaView,
    FrequenciasDaAreaView,
    FrequenciasDoMesView,
    LancarFrequenciaView,
    LiberarPendenciaView,
    MinhasFrequenciasView,
    ModeloDoFormularioView,
    PendenciasAreaView,
    ReabrirFrequenciaView,
    SolicitacoesRecebidasView,
    SolicitarFrequenciaView,
)

app_name = "frequencias"

urlpatterns = [
    path("pendencias/liberar/", LiberarPendenciaView.as_view(), name="liberar-pendencia"),
    path("formulario/", FormularioDaAreaView.as_view(), name="formulario"),
    path("formulario/modelo/", ModeloDoFormularioView.as_view(), name="formulario-modelo"),
    path(
        "formulario/<str:area>/modelo/arquivo/",
        ArquivoDoModeloView.as_view(),
        name="formulario-modelo-arquivo",
    ),
    path("<int:pk>/anexo/", AnexoDaFrequenciaView.as_view(), name="anexo"),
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
