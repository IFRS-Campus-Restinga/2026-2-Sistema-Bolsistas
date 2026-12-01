"""Rotas das etapas de encerramento do desligamento (#575)."""

from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Usuario
from accounts.permissions import (
    IsAdministrador,
    IsAluno,
    IsCoordenadorArea,
    IsCoordenadorProjeto,
)
from auditoria.models import AcaoAuditoria, EntidadeAuditoria
from auditoria.services import registrar_log
from notificacoes.services import (
    Destino,
    Notificacao,
    coordenador_do_projeto,
    coordenadores_da_bolsa,
)
from server.validators import validar_upload

from .encerramento import (
    cancelamento_do_processo,
    pdf_do_documento_cancelamento,
    protocolo_do_cancelamento,
    representar_cancelamento,
    representar_processo,
)
from .models import (
    EXTENSOES_TERMO_DESLIGAMENTO_ALUNO,
    EXTENSOES_TERMO_DESLIGAMENTO_FINAL,
    CancelamentoVaga,
    DestinoVaga,
    DocumentoCancelamento,
    ProcessoDesligamento,
    StatusCancelamento,
)
from .services import atualizar_status_preenchimento

RELACOES = [
    "solicitacao__vinculo__aluno",
    "solicitacao__vinculo__bolsa__projeto__coordenador_projeto__usuario",
    "solicitacao__vinculo__bolsa__coordenador_area__usuario",
    "solicitacao__vinculo__bolsa__edital",
]


def _escopo(usuario, prefixo="solicitacao__vinculo__"):
    """O que cada perfil enxerga: o próprio vínculo, os do projeto, os da área, tudo."""
    if usuario.role == Usuario.Role.ALUNO:
        return Q(**{f"{prefixo}aluno": usuario})
    if usuario.role == Usuario.Role.COORDENADOR_PROJETO:
        return Q(**{f"{prefixo}bolsa__projeto__coordenador_projeto__usuario": usuario})
    if usuario.role == Usuario.Role.COORDENADOR_AREA:
        return Q(**{f"{prefixo}bolsa__coordenador_area__usuario": usuario})
    return Q()


def _processo(request, pk, travar=False):
    queryset = ProcessoDesligamento.objects.select_related(*RELACOES).filter(_escopo(request.user))
    if travar:
        queryset = queryset.select_for_update(of=("self",))
    return get_object_or_404(queryset, solicitacao_id=pk)


def _arquivo_enviado(request, extensoes):
    arquivo = request.FILES.get("arquivo")
    if not arquivo:
        raise ValidationError({"arquivo": ["Envie o arquivo."]})
    try:
        return validar_upload(arquivo, extensoes)
    except serializers.ValidationError as erro:
        raise ValidationError({"arquivo": erro.detail}) from None


def _resposta(processo, request):
    return Response(representar_processo(processo, request))


def _rotulo(vinculo):
    return f'{vinculo.aluno.nome} (projeto "{vinculo.bolsa.projeto.titulo}")'


class ProcessoDesligamentoView(APIView):
    """As etapas de um desligamento efetivado."""

    permission_classes = [
        IsAuthenticated,
        IsAluno | IsCoordenadorProjeto | IsCoordenadorArea | IsAdministrador,
    ]

    def get(self, request, pk):
        return _resposta(_processo(request, pk), request)


class EnviarTermoDesligamentoView(APIView):
    """O bolsista envia o termo de desligamento assinado."""

    permission_classes = [IsAuthenticated, IsAluno]
    parser_classes = [MultiPartParser, FormParser]

    @transaction.atomic
    def post(self, request, pk):
        processo = _processo(request, pk, travar=True)
        if processo.termo_final:
            raise ValidationError({"detail": "O termo de desligamento já foi finalizado."})
        arquivo = _arquivo_enviado(request, EXTENSOES_TERMO_DESLIGAMENTO_ALUNO)
        anterior = processo.termo_aluno.name
        processo.termo_aluno.save(arquivo.name, arquivo, save=False)
        processo.nome_original_termo_aluno = arquivo.name
        processo.termo_enviado_em = timezone.now()
        processo.termo_motivo_recusa = ""
        processo.save()
        if anterior and anterior != processo.termo_aluno.name:
            storage = processo.termo_aluno.storage
            transaction.on_commit(lambda: storage.delete(anterior))

        vinculo = processo.solicitacao.vinculo
        Notificacao.para(coordenador_do_projeto(vinculo.bolsa)).info().titulo(
            "Termo de desligamento enviado"
        ).mensagem(
            f"{vinculo.aluno.nome} enviou o termo de desligamento assinado. Revise e envie o "
            "termo final."
        ).destino(Destino.PROJETO_BOLSISTAS).enviar()
        return _resposta(processo, request)


class RecusarTermoDesligamentoView(APIView):
    """O coordenador recusa o termo enviado; o bolsista envia de novo."""

    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]

    @transaction.atomic
    def post(self, request, pk):
        processo = _processo(request, pk, travar=True)
        motivo = str(request.data.get("motivo") or "").strip()
        if not motivo:
            raise ValidationError({"motivo": ["Informe o motivo da recusa."]})
        if not processo.termo_aluno or processo.termo_final:
            raise ValidationError({"detail": "Não há termo aguardando sua revisão."})
        processo.termo_aluno.delete(save=False)
        processo.nome_original_termo_aluno = ""
        processo.termo_enviado_em = None
        processo.termo_motivo_recusa = motivo
        processo.save()

        vinculo = processo.solicitacao.vinculo
        Notificacao.para(vinculo.aluno).erro().titulo("Termo de desligamento recusado").mensagem(
            f"Envie o termo de novo. Motivo: {motivo}"
        ).destino(Destino.ALUNO_MINHA_BOLSA).enviar()
        registrar_log(
            usuario=request.user,
            acao=AcaoAuditoria.REJEICAO,
            entidade=EntidadeAuditoria.DESLIGAMENTO,
            entidade_id=processo.solicitacao_id,
            descricao=f"Termo de desligamento de {_rotulo(vinculo)} recusado: {motivo}",
        )
        return _resposta(processo, request)


class FinalizarTermoDesligamentoView(APIView):
    """O coordenador envia o termo de desligamento final, assinado pelos dois."""

    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]
    parser_classes = [MultiPartParser, FormParser]

    @transaction.atomic
    def post(self, request, pk):
        processo = _processo(request, pk, travar=True)
        if processo.termo_final:
            raise ValidationError({"detail": "O termo de desligamento já foi finalizado."})
        if not processo.termo_aluno:
            raise ValidationError({"detail": "O bolsista ainda não enviou o termo assinado."})
        arquivo = _arquivo_enviado(request, EXTENSOES_TERMO_DESLIGAMENTO_FINAL)
        processo.termo_final.save(arquivo.name, arquivo, save=False)
        processo.nome_original_termo_final = arquivo.name
        processo.termo_finalizado_em = timezone.now()
        processo.termo_finalizado_por = request.user
        processo.save()

        vinculo = processo.solicitacao.vinculo
        Notificacao.para(vinculo.aluno).info().titulo("Termo de desligamento finalizado").mensagem(
            "O coordenador enviou o termo de desligamento assinado."
        ).destino(Destino.ALUNO_MINHA_BOLSA).enviar()
        registrar_log(
            usuario=request.user,
            acao=AcaoAuditoria.ENCERRAMENTO,
            entidade=EntidadeAuditoria.DESLIGAMENTO,
            entidade_id=processo.solicitacao_id,
            descricao=f"Termo de desligamento de {_rotulo(vinculo)} finalizado.",
        )
        return _resposta(processo, request)


class ArquivoTermoDesligamentoView(APIView):
    """Baixa o termo enviado pelo bolsista ou o termo final."""

    permission_classes = [
        IsAuthenticated,
        IsAluno | IsCoordenadorProjeto | IsCoordenadorArea | IsAdministrador,
    ]

    def get(self, request, pk, qual):
        processo = _processo(request, pk)
        if qual == "aluno":
            campo, nome = processo.termo_aluno, processo.nome_original_termo_aluno
        elif qual == "final":
            campo, nome = processo.termo_final, processo.nome_original_termo_final
        else:
            raise Http404
        return _arquivo(campo, nome or "termo-de-desligamento")


class DestinoVagaSerializer(serializers.Serializer):
    destino = serializers.ChoiceField(choices=[DestinoVaga.MANTER, DestinoVaga.CANCELAR])
    justificativa = serializers.CharField(
        max_length=5000, required=False, allow_blank=True, default="", trim_whitespace=True
    )

    def validate(self, attrs):
        if attrs["destino"] == DestinoVaga.CANCELAR and not attrs["justificativa"]:
            raise serializers.ValidationError(
                {"justificativa": "Justifique por que não seguir com a bolsa."}
            )
        return attrs


class DestinoVagaView(APIView):
    """O coordenador decide a vaga: manter (reabre) ou não seguir com a bolsa (documento de
    cancelamento para a área avaliar)."""

    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]
    parser_classes = [JSONParser, FormParser]

    @transaction.atomic
    def post(self, request, pk):
        processo = _processo(request, pk, travar=True)
        if processo.destino != DestinoVaga.PENDENTE:
            raise ValidationError({"detail": "O destino da vaga já foi definido."})
        serializer = DestinoVagaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        dados = serializer.validated_data

        processo.destino = dados["destino"]
        processo.destino_definido_em = timezone.now()
        processo.destino_definido_por = request.user
        processo.save()

        vinculo = processo.solicitacao.vinculo
        bolsa = vinculo.bolsa
        rotulo_bolsa = (
            f'{bolsa.modalidade} {bolsa.carga_horaria_semanal}h do projeto "{bolsa.projeto.titulo}"'
        )
        if processo.destino == DestinoVaga.MANTER:
            atualizar_status_preenchimento(bolsa)
            registrar_log(
                usuario=request.user,
                acao=AcaoAuditoria.ATUALIZACAO,
                entidade=EntidadeAuditoria.BOLSA,
                entidade_id=bolsa.pk,
                descricao=f"Vaga da bolsa {rotulo_bolsa} reaberta após o desligamento.",
            )
        else:
            cancelamento = DocumentoCancelamento.objects.create(
                processo=processo,
                justificativa=dados["justificativa"],
                solicitado_por=request.user,
            )
            protocolo = protocolo_do_cancelamento(cancelamento)
            Notificacao.para(coordenadores_da_bolsa(bolsa)).aviso().titulo(
                "Documento de cancelamento para avaliar"
            ).mensagem(
                f"{request.user.nome} pediu para não seguir com a bolsa {rotulo_bolsa} "
                f"({protocolo})."
            ).destino(Destino.AREA_MOVIMENTACOES).enviar()
            registrar_log(
                usuario=request.user,
                acao=AcaoAuditoria.CANCELAMENTO,
                entidade=EntidadeAuditoria.BOLSA,
                entidade_id=bolsa.pk,
                descricao=(
                    f"Cancelamento da bolsa {rotulo_bolsa} enviado à coordenação de área "
                    f"({protocolo}): {cancelamento.justificativa}"
                ),
            )
        return _resposta(processo, request)


class DocumentoCancelamentoPdfView(APIView):
    """PDF do documento de cancelamento (protocolo CAN)."""

    permission_classes = [
        IsAuthenticated,
        IsCoordenadorProjeto | IsCoordenadorArea | IsAdministrador,
    ]

    def get(self, request, pk):
        processo = _processo(request, pk)
        cancelamento = cancelamento_do_processo(processo)
        if cancelamento is None:
            raise Http404("Este desligamento não tem documento de cancelamento.")
        resposta = HttpResponse(
            pdf_do_documento_cancelamento(cancelamento), content_type="application/pdf"
        )
        nome = f"{protocolo_do_cancelamento(cancelamento)}.pdf"
        resposta["Content-Disposition"] = f'attachment; filename="{nome}"'
        return resposta


class CancelamentosDaAreaView(APIView):
    """Documentos de cancelamento das bolsas da área, os pendentes primeiro."""

    permission_classes = [IsAuthenticated, IsCoordenadorArea]

    def get(self, request):
        documentos = (
            DocumentoCancelamento.objects.filter(
                processo__solicitacao__vinculo__bolsa__coordenador_area__usuario=request.user
            )
            .select_related(
                "solicitado_por",
                "decidido_por",
                *(f"processo__{relacao}" for relacao in RELACOES),
            )
            .order_by("-solicitado_em", "-id")
        )
        linhas = []
        for documento in documentos:
            vinculo = documento.processo.solicitacao.vinculo
            bolsa = vinculo.bolsa
            linhas.append(
                {
                    **representar_cancelamento(documento, request),
                    "solicitacao_id": documento.processo.solicitacao_id,
                    "aluno_nome": vinculo.aluno.nome,
                    "bolsa_id": bolsa.pk,
                    "bolsa_rotulo": f"{bolsa.modalidade} · {bolsa.carga_horaria_semanal}h",
                    "projeto_titulo": bolsa.projeto.titulo,
                }
            )
        linhas.sort(key=lambda linha: linha["status"] != StatusCancelamento.PENDENTE)
        return Response(linhas)


class AvaliacaoCancelamentoSerializer(serializers.Serializer):
    aprovar = serializers.BooleanField()
    parecer = serializers.CharField(
        max_length=5000, required=False, allow_blank=True, default="", trim_whitespace=True
    )

    def validate(self, attrs):
        if not attrs["aprovar"] and not attrs["parecer"]:
            raise serializers.ValidationError({"parecer": "Informe o parecer para recusar."})
        return attrs


class AvaliarCancelamentoView(APIView):
    """A área aprova (a vaga deixa de existir, ou a bolsa é cancelada se era a última) ou
    recusa (a vaga é reaberta) o documento de cancelamento."""

    permission_classes = [IsAuthenticated, IsCoordenadorArea]

    @transaction.atomic
    def post(self, request, pk):
        documento = get_object_or_404(
            DocumentoCancelamento.objects.select_for_update(of=("self",)).select_related(
                *(f"processo__{relacao}" for relacao in RELACOES)
            ),
            pk=pk,
            processo__solicitacao__vinculo__bolsa__coordenador_area__usuario=request.user,
        )
        if documento.status != StatusCancelamento.PENDENTE:
            raise ValidationError({"detail": "Este documento já foi avaliado."})
        serializer = AvaliacaoCancelamentoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        aprovar = serializer.validated_data["aprovar"]
        agora = timezone.now()

        documento.status = StatusCancelamento.APROVADO if aprovar else StatusCancelamento.RECUSADO
        documento.parecer = serializer.validated_data["parecer"]
        documento.decidido_por = request.user
        documento.decidido_em = agora
        documento.save()

        solicitacao = documento.processo.solicitacao
        vinculo = solicitacao.vinculo
        bolsa = vinculo.bolsa
        if aprovar:
            # A vaga deixa de contar; sem vagas, a bolsa fica cancelada.
            CancelamentoVaga.objects.create(
                vinculo=vinculo,
                solicitado_por=documento.solicitado_por,
                justificativa=documento.justificativa,
                ciencia_area_em=agora,
            )
        if solicitacao.ciencia_area_em is None:
            solicitacao.ciencia_area_em = agora
            solicitacao.save(update_fields=["ciencia_area_em"])
        atualizar_status_preenchimento(bolsa)

        protocolo = protocolo_do_cancelamento(documento)
        aviso = Notificacao.para(coordenador_do_projeto(bolsa))
        (aviso.info() if aprovar else aviso.aviso()).titulo(
            "Cancelamento aprovado" if aprovar else "Cancelamento recusado"
        ).mensagem(
            f"A coordenação de área aprovou o cancelamento ({protocolo})."
            if aprovar
            else f"A bolsa continua e a vaga foi reaberta ({protocolo}): {documento.parecer}"
        ).destino(Destino.PROJETO_BOLSISTAS).enviar()
        registrar_log(
            usuario=request.user,
            acao=AcaoAuditoria.APROVACAO if aprovar else AcaoAuditoria.REJEICAO,
            entidade=EntidadeAuditoria.BOLSA,
            entidade_id=bolsa.pk,
            descricao=(
                f"Cancelamento {protocolo} {'aprovado' if aprovar else 'recusado'}"
                + (f": {documento.parecer}" if documento.parecer else ".")
            ),
        )
        return Response(representar_cancelamento(documento, request))


def _arquivo(campo, nome):
    if not campo:
        raise Http404("Arquivo não encontrado.")
    try:
        aberto = campo.open("rb")
    except (FileNotFoundError, OSError):
        raise Http404("Arquivo não encontrado.") from None
    return FileResponse(aberto, as_attachment=True, filename=nome)
