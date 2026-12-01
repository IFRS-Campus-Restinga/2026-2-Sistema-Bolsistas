from django.urls import path

from .views import (
    BolsasDoCoordenadorProjetoView,
    BolsasParaFinalizarView,
    BolsistasDoCoordenadorView,
    CancelarMeuDesligamentoView,
    CienciaDesligamentoView,
    CienciaVinculoDiretoView,
    ComprovanteDesligamentoView,
    ConfirmarDesligamentoView,
    DadosTermoAlunoView,
    DesligamentosRecentesAreaView,
    DocumentosVinculoDaAreaView,
    LembreteTermoView,
    MeusPedidosDesligamentoView,
    MeusVinculosView,
    ModeloRelatorioArquivoView,
    ParecerRelatorioView,
    PedidosDesligamentoPendentesView,
    RecusarTermoAlunoView,
    RelatorioFinalArquivoView,
    RelatorioFinalView,
    SolicitarDesligamentoCoordenadorView,
    SolicitarMeuDesligamentoView,
    SolicitarRelatorioView,
    TermoAssinadoAlunoDownloadView,
    TermoAssinadoDownloadView,
    TermoAssinadoView,
    TermoDownloadView,
    VinculosDaAreaView,
    VinculosDiretosAreaView,
)
from .views_encerramento import (
    ArquivoTermoDesligamentoView,
    AvaliarCancelamentoView,
    CancelamentosDaAreaView,
    DestinoVagaView,
    DocumentoCancelamentoPdfView,
    EnviarTermoDesligamentoView,
    FinalizarTermoDesligamentoView,
    ProcessoDesligamentoView,
    RecusarTermoDesligamentoView,
)

app_name = "bolsistas"

urlpatterns = [
    # Etapas de encerramento do desligamento (#575).
    path(
        "desligamentos/<int:pk>/processo/",
        ProcessoDesligamentoView.as_view(),
        name="processo-desligamento",
    ),
    path(
        "desligamentos/<int:pk>/termo/",
        EnviarTermoDesligamentoView.as_view(),
        name="termo-desligamento",
    ),
    path(
        "desligamentos/<int:pk>/termo/recusar/",
        RecusarTermoDesligamentoView.as_view(),
        name="termo-desligamento-recusar",
    ),
    path(
        "desligamentos/<int:pk>/termo/final/",
        FinalizarTermoDesligamentoView.as_view(),
        name="termo-desligamento-final",
    ),
    path(
        "desligamentos/<int:pk>/termo/<str:qual>/arquivo/",
        ArquivoTermoDesligamentoView.as_view(),
        name="termo-desligamento-arquivo",
    ),
    path("desligamentos/<int:pk>/destino/", DestinoVagaView.as_view(), name="destino-vaga"),
    path(
        "desligamentos/<int:pk>/cancelamento.pdf",
        DocumentoCancelamentoPdfView.as_view(),
        name="documento-cancelamento",
    ),
    path("area/cancelamentos/", CancelamentosDaAreaView.as_view(), name="cancelamentos-area"),
    path("area/vinculos/", VinculosDaAreaView.as_view(), name="vinculos-area"),
    path(
        "area/vinculos/<int:pk>/documentos/",
        DocumentosVinculoDaAreaView.as_view(),
        name="documentos-vinculo-area",
    ),
    path(
        "area/vinculos/<int:pk>/documentos/<str:tipo>/arquivo/",
        DocumentosVinculoDaAreaView.as_view(),
        name="documento-vinculo-area",
    ),
    path(
        "area/cancelamentos/<int:pk>/avaliar/",
        AvaliarCancelamentoView.as_view(),
        name="avaliar-cancelamento",
    ),
    path("meus-dados-termo/", DadosTermoAlunoView.as_view(), name="meus-dados-termo"),
    path("meus-vinculos/", MeusVinculosView.as_view(), name="meus-vinculos"),
    path(
        "meus-desligamentos/",
        MeusPedidosDesligamentoView.as_view(),
        name="meus-desligamentos",
    ),
    path(
        "meus-vinculos/<int:pk>/desligamento/",
        SolicitarMeuDesligamentoView.as_view(),
        name="solicitar-meu-desligamento",
    ),
    path("vinculos/", BolsistasDoCoordenadorView.as_view(), name="vinculos"),
    path("vinculos/<int:pk>/termo/lembrete/", LembreteTermoView.as_view(), name="termo-lembrete"),
    path("vinculos/<int:pk>/termo/recusar/", RecusarTermoAlunoView.as_view(), name="termo-recusar"),
    path("vinculos/<int:pk>/termo/", TermoDownloadView.as_view(), name="termo-download"),
    path("vinculos/<int:pk>/termo/assinado/", TermoAssinadoView.as_view(), name="termo-assinado"),
    path(
        "vinculos/<int:pk>/termo/aluno/arquivo/",
        TermoAssinadoAlunoDownloadView.as_view(),
        name="termo-aluno-download",
    ),
    path(
        "vinculos/<int:pk>/termo/assinado/arquivo/",
        TermoAssinadoDownloadView.as_view(),
        name="termo-assinado-download",
    ),
    path(
        "vinculos/<int:pk>/desligamento/",
        SolicitarDesligamentoCoordenadorView.as_view(),
        name="desligar-vinculo",
    ),
    path(
        "desligamentos/pendentes/",
        PedidosDesligamentoPendentesView.as_view(),
        name="desligamentos-pendentes",
    ),
    path(
        "desligamentos/<int:pk>/confirmar/",
        ConfirmarDesligamentoView.as_view(),
        name="confirmar-desligamento",
    ),
    path(
        "desligamentos/<int:pk>/cancelar/",
        CancelarMeuDesligamentoView.as_view(),
        name="cancelar-meu-desligamento",
    ),
    path(
        "desligamentos/<int:pk>/comprovante.pdf",
        ComprovanteDesligamentoView.as_view(),
        name="comprovante-desligamento",
    ),
    path(
        "area/desligamentos/",
        DesligamentosRecentesAreaView.as_view(),
        name="desligamentos-area",
    ),
    path(
        "area/desligamentos/<int:pk>/ciencia/",
        CienciaDesligamentoView.as_view(),
        name="ciencia-desligamento",
    ),
    path(
        "area/vinculos-diretos/",
        VinculosDiretosAreaView.as_view(),
        name="vinculos-diretos-area",
    ),
    path(
        "area/vinculos-diretos/<int:pk>/ciencia/",
        CienciaVinculoDiretoView.as_view(),
        name="ciencia-vinculo-direto",
    ),
    path("bolsas/", BolsasParaFinalizarView.as_view(), name="bolsas-para-finalizar"),
    path(
        "projeto/bolsas/",
        BolsasDoCoordenadorProjetoView.as_view(),
        name="bolsas-do-coordenador-projeto",
    ),
    path(
        "vinculos/<int:pk>/solicitar-relatorio/",
        SolicitarRelatorioView.as_view(),
        name="solicitar-relatorio",
    ),
    path(
        "vinculos/<int:pk>/relatorio-final/",
        RelatorioFinalView.as_view(),
        name="relatorio-final",
    ),
    path(
        "vinculos/<int:pk>/relatorio-final/arquivo/",
        RelatorioFinalArquivoView.as_view(),
        name="relatorio-final-arquivo",
    ),
    path(
        "vinculos/<int:pk>/relatorio-final/modelo/",
        ModeloRelatorioArquivoView.as_view(),
        name="relatorio-final-modelo",
    ),
    path("vinculos/<int:pk>/parecer/", ParecerRelatorioView.as_view(), name="parecer"),
]
