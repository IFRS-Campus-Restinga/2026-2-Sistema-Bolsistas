from django.urls import path

from .views import (
    ComprovanteBancarioView,
    DadosBancariosAlunoView,
    IdentificacaoView,
    MeusDadosBancariosView,
)

app_name = "dados_bancarios"

urlpatterns = [
    path("", MeusDadosBancariosView.as_view(), name="meus"),
    path("identificacao/", IdentificacaoView.as_view(), name="identificacao"),
    path(
        "alunos/<uuid:aluno_id>/",
        DadosBancariosAlunoView.as_view(),
        name="aluno",
    ),
    path(
        "<int:pk>/comprovante/",
        ComprovanteBancarioView.as_view(),
        name="comprovante",
    ),
]
