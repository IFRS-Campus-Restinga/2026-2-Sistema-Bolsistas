from django.urls import path

from .views import (
    AnexoRecursoArquivoView,
    BolsaInscricaoDetailView,
    CancelarInscricaoView,
    CandidatoDetailView,
    CandidatoListView,
    ComprovanteInscricaoView,
    ComprovanteRecursoView,
    DecidirDocumentoView,
    DocumentoArquivoView,
    DocumentoDeleteView,
    DocumentoListCreateView,
    EditarRecursoView,
    EnviarInscricaoView,
    HomologarInscricaoView,
    IndeferirInscricaoView,
    InscricaoDetailView,
    InscricaoListCreateView,
    InscricoesAdministradorView,
    JulgarRecursoView,
    RecursosInscricaoView,
    RecursosListView,
    ReverterDecisaoInscricaoView,
)

app_name = "inscricoes"

urlpatterns = [
    path("recursos/", RecursosListView.as_view(), name="recursos-lista"),
    path("admin/", InscricoesAdministradorView.as_view(), name="admin-lista"),
    path("<int:pk>/bolsa/", BolsaInscricaoDetailView.as_view(), name="inscricao-bolsa"),
    path("<int:inscricao_pk>/recursos/", RecursosInscricaoView.as_view(), name="recursos"),
    path("recursos/<int:pk>/julgar/", JulgarRecursoView.as_view(), name="recurso-julgar"),
    path("recursos/<int:pk>/", EditarRecursoView.as_view(), name="recurso-editar"),
    path(
        "recursos/anexos/<int:pk>/arquivo/", AnexoRecursoArquivoView.as_view(), name="recurso-anexo"
    ),
    path("candidatos/<int:pk>/", CandidatoDetailView.as_view(), name="candidato-detalhe"),
    path("<int:pk>/homologar/", HomologarInscricaoView.as_view(), name="homologar"),
    path("<int:pk>/indeferir/", IndeferirInscricaoView.as_view(), name="indeferir"),
    path(
        "<int:pk>/reverter-decisao/",
        ReverterDecisaoInscricaoView.as_view(),
        name="reverter-decisao",
    ),
    path("documentos/<int:pk>/decisao/", DecidirDocumentoView.as_view(), name="documento-decisao"),
    path("documentos/<int:pk>/arquivo/", DocumentoArquivoView.as_view(), name="documento-arquivo"),
    path("", InscricaoListCreateView.as_view(), name="lista-criacao"),
    path("<int:pk>/", InscricaoDetailView.as_view(), name="detalhe"),
    path("<int:pk>/enviar/", EnviarInscricaoView.as_view(), name="enviar"),
    path("<int:pk>/comprovante.pdf", ComprovanteInscricaoView.as_view(), name="comprovante"),
    path(
        "recursos/<int:pk>/comprovante.pdf",
        ComprovanteRecursoView.as_view(),
        name="recurso-comprovante",
    ),
    path("<int:pk>/cancelar/", CancelarInscricaoView.as_view(), name="cancelar"),
    path("<int:inscricao_pk>/documentos/", DocumentoListCreateView.as_view(), name="documentos"),
    path("documentos/<int:pk>/", DocumentoDeleteView.as_view(), name="documento-detalhe"),
    path("bolsa/<int:bolsa_pk>/candidatos/", CandidatoListView.as_view(), name="candidatos"),
]
