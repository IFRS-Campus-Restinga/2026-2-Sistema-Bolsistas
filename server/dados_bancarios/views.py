from pathlib import Path

from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.autorizacao import (
    exigir_autorizacao,
    registrar_autorizacao,
    representar_autorizacao,
)
from accounts.models import Aluno, Usuario
from accounts.permissions import IsAdministrador, IsAluno, IsCoordenadorProjeto
from auditoria.models import AcaoAuditoria, EntidadeAuditoria
from auditoria.services import registrar_log
from notificacoes.services import Destino, Notificacao, administradores

from .models import DadosBancarios
from .serializers import DadosBancariosSerializer, IdentificacaoSerializer


def dados_bancarios_acessiveis(usuario):
    dados = DadosBancarios.objects.select_related("aluno__usuario")

    if usuario.role == Usuario.Role.ALUNO:
        return dados.filter(aluno__usuario=usuario)

    if usuario.role == Usuario.Role.ADMINISTRADOR:
        return dados

    if usuario.role == Usuario.Role.COORDENADOR_PROJETO:
        return dados.filter(
            aluno__usuario__inscricoes__bolsa__projeto__coordenador_projeto__usuario=usuario,
            aluno__usuario__inscricoes__data_envio__isnull=False,
        ).distinct()

    return dados.none()


class MeusDadosBancariosView(APIView):
    permission_classes = [IsAuthenticated, IsAluno]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        dados = DadosBancarios.objects.filter(
            aluno__usuario=request.user,
        ).first()

        if dados is None:
            aluno = request.user.perfil_aluno

            return Response(
                {
                    "id": None,
                    "aluno_id": request.user.id,
                    "aluno_nome": request.user.nome,
                    "matricula": aluno.matricula or "",
                    "curso": aluno.curso,
                    "periodo": aluno.periodo,
                    "cpf": aluno.cpf or "",
                    "banco": "",
                    "agencia": "",
                    "conta": "",
                    "comprovante_url": None,
                    "cadastro_completo": False,
                    **representar_autorizacao(aluno),
                }
            )

        serializer = DadosBancariosSerializer(
            dados,
            context={"request": request},
        )
        return Response({**serializer.data, **representar_autorizacao(dados.aluno)})

    @transaction.atomic
    def put(self, request):
        dados = DadosBancarios.objects.filter(
            aluno__usuario=request.user,
        ).first()
        criado = dados is None

        serializer = DadosBancariosSerializer(
            dados,
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        perfil = request.user.perfil_aluno
        exigir_autorizacao(perfil, request.data)
        serializer.save(aluno=perfil)
        registrar_autorizacao(perfil, request.user)

        acao = AcaoAuditoria.CRIACAO if criado else AcaoAuditoria.ATUALIZACAO

        registrar_log(
            usuario=request.user,
            acao=acao,
            entidade=EntidadeAuditoria.DADOS_BANCARIOS,
            entidade_id=serializer.instance.pk,
            descricao=(
                "Dados bancários cadastrados pelo aluno."
                if criado
                else "Dados bancários atualizados pelo aluno."
            ),
        )

        if not criado:
            Notificacao.para(administradores()).aviso().titulo(
                "Dados bancários alterados"
            ).mensagem(f"{request.user.nome} alterou os próprios dados bancários.").destino(
                Destino.ADMIN_AUDITORIA
            ).enviar()

        return Response(
            {**serializer.data, **representar_autorizacao(perfil)},
            status=status.HTTP_201_CREATED if criado else status.HTTP_200_OK,
        )


class DadosBancariosAlunoView(APIView):
    permission_classes = [
        IsAuthenticated,
        IsCoordenadorProjeto | IsAdministrador,
    ]

    def get(self, request, aluno_id):
        dados = get_object_or_404(
            dados_bancarios_acessiveis(request.user),
            aluno__usuario_id=aluno_id,
        )
        serializer = DadosBancariosSerializer(
            dados,
            context={"request": request},
        )
        return Response(serializer.data)


class ComprovanteBancarioView(APIView):
    permission_classes = [
        IsAuthenticated,
        IsAluno | IsCoordenadorProjeto | IsAdministrador,
    ]

    def get(self, request, pk):
        dados = get_object_or_404(
            dados_bancarios_acessiveis(request.user),
            pk=pk,
        )

        if not dados.comprovante:
            raise Http404("Comprovante bancário não encontrado.")

        try:
            arquivo = dados.comprovante.open("rb")
        except (FileNotFoundError, OSError, ValueError):
            raise Http404("Arquivo não encontrado.") from None

        return FileResponse(
            arquivo,
            as_attachment=True,
            filename=Path(dados.comprovante.name).name,
        )


class IdentificacaoView(APIView):
    """Identificação do aluno logado (Meu cadastro), separada da conta bancária."""

    permission_classes = [IsAuthenticated, IsAluno]

    def _perfil(self, request):
        perfil, _ = Aluno.objects.get_or_create(usuario=request.user)
        return perfil

    def get(self, request):
        perfil = self._perfil(request)
        return Response({**IdentificacaoSerializer(perfil).data, **representar_autorizacao(perfil)})

    @transaction.atomic
    def patch(self, request):
        perfil = self._perfil(request)
        serializer = IdentificacaoSerializer(perfil, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        exigir_autorizacao(perfil, request.data)
        serializer.save()
        registrar_autorizacao(perfil, request.user)
        registrar_log(
            usuario=request.user,
            acao=AcaoAuditoria.ATUALIZACAO,
            entidade=EntidadeAuditoria.USUARIO,
            entidade_id=request.user.pk,
            descricao="Identificação atualizada pelo aluno.",
        )
        return Response({**serializer.data, **representar_autorizacao(perfil)})
