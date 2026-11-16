from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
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
from auditoria.models import AcaoAuditoria, EntidadeAuditoria, LogAuditoria
from auditoria.services import (
    justificativa_obrigatoria,
    registrar_intervencao,
    registrar_log,
)
from bolsistas.models import StatusVinculo
from bolsistas.regras import motivo_bloqueio_finalizacao, pendencias_do_coordenador
from notificacoes.services import (
    Destino,
    Notificacao,
    coordenador_do_projeto,
    coordenadores_da_area,
    coordenadores_da_bolsa,
)

from .models import (
    Bolsa,
    EtapaAvaliacao,
    RevisaoBolsa,
    StatusBolsa,
    TipoBolsa,
    TipoRevisaoBolsa,
    motivo_bloqueio_revisao,
)
from .serializers import (
    BolsaDisponivelSerializer,
    BolsaEdicaoSerializer,
    BolsaSerializer,
    EtapaAvaliacaoSerializer,
    com_contagem_de_inscricoes,
)

STATUS_BLOQUEIAM_CANCELAMENTO = [
    StatusBolsa.CANCELADA,
    StatusBolsa.REJEITADA,
    StatusBolsa.ENCERRADA,
]


PREFIXO_JUSTIFICATIVA = "Justificativa: "
ACOES_DE_DECISAO = [AcaoAuditoria.APROVACAO, AcaoAuditoria.REJEICAO]


def _area_permitida(bolsa, usuario):
    perfil = getattr(usuario, "perfil_coordenador_area", None)
    return perfil is not None and bolsa.tipo in (perfil.tipo_area, TipoBolsa.INDISSOCIAVEL)


class BolsaListCreateView(generics.ListCreateAPIView):
    serializer_class = BolsaSerializer

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), IsCoordenadorProjeto()]
        return [IsAuthenticated(), (IsCoordenadorProjeto | IsCoordenadorArea | IsAdministrador)()]

    def get_queryset(self):
        user = self.request.user
        queryset = com_contagem_de_inscricoes(
            Bolsa.objects.select_related(
                "projeto__coordenador_projeto__usuario", "edital"
            ).prefetch_related("etapas", "vinculos__aluno", "revisoes__solicitada_por")
        )

        if user.role == Usuario.Role.COORDENADOR_PROJETO:
            return queryset.filter(projeto__coordenador_projeto__usuario=user)

        if user.role == Usuario.Role.COORDENADOR_AREA:
            perfil = user.perfil_coordenador_area
            return queryset.filter(tipo__in=[perfil.tipo_area, TipoBolsa.INDISSOCIAVEL])

        if user.role == Usuario.Role.ADMINISTRADOR:
            return queryset

        return queryset.none()

    # Grava e avisa juntos: se o aviso falhar, nada fica salvo pela metade.
    @transaction.atomic
    def perform_create(self, serializer):
        pendencias = pendencias_do_coordenador(self.request.user)
        if pendencias:
            raise ValidationError(
                {
                    "detail": (
                        "Resolva as pendências dos seus projetos antes de solicitar uma nova "
                        "bolsa: " + " ".join(pendencias)
                    ),
                    "pendencias": pendencias,
                }
            )

        bolsa = serializer.save()

        registrar_log(
            usuario=self.request.user,
            acao=AcaoAuditoria.CRIACAO,
            entidade=EntidadeAuditoria.BOLSA,
            entidade_id=bolsa.pk,
            descricao=f'Bolsa do projeto "{bolsa.projeto.titulo}" criada.',
        )

        Notificacao.para(coordenadores_da_area(bolsa.tipo)).info().titulo(
            "Nova solicitação de bolsa"
        ).mensagem(
            f"{self.request.user.nome} solicitou uma bolsa {bolsa.get_tipo_display()} para o "
            f'projeto "{bolsa.projeto.titulo}" (edital {bolsa.edital.nome}).'
        ).destino(Destino.AREA_SOLICITACOES).enviar()


class PendenciasDoCoordenadorView(APIView):
    """O que impede o coordenador de projeto logado de solicitar uma nova bolsa."""

    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]

    def get(self, request):
        return Response({"pendencias": pendencias_do_coordenador(request.user)})


def _bolsas_disponiveis_qs():
    hoje = timezone.localdate()
    return com_contagem_de_inscricoes(
        Bolsa.objects.select_related("projeto__coordenador_projeto__usuario", "edital")
        .prefetch_related("etapas")
        .filter(
            status=StatusBolsa.ABERTA,
            edital__data_abertura_inscricoes__lte=hoje,
            edital__data_fechamento_inscricoes__gte=hoje,
        )
    )


class BolsasDisponiveisView(generics.ListAPIView):
    serializer_class = BolsaDisponivelSerializer
    permission_classes = [IsAuthenticated, IsAluno]

    def get_queryset(self):
        return _bolsas_disponiveis_qs()


class BolsaDisponivelDetailView(generics.RetrieveAPIView):
    serializer_class = BolsaDisponivelSerializer
    permission_classes = [IsAuthenticated, IsAluno]

    def get_queryset(self):
        return _bolsas_disponiveis_qs()


class BolsaDetailView(generics.RetrieveUpdateAPIView):
    http_method_names = ["get", "patch", "head", "options"]

    def get_permissions(self):
        if self.request.method == "PATCH":
            return [IsAuthenticated(), IsCoordenadorProjeto()]
        return [IsAuthenticated(), (IsCoordenadorProjeto | IsCoordenadorArea)()]

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return BolsaEdicaoSerializer
        return BolsaSerializer

    def perform_update(self, serializer):
        motivo = serializer.instance.motivo_bloqueio_edicao()
        if motivo:
            raise ValidationError({"detail": motivo})
        bolsa = serializer.save()

        registrar_log(
            usuario=self.request.user,
            acao=AcaoAuditoria.ATUALIZACAO,
            entidade=EntidadeAuditoria.BOLSA,
            entidade_id=bolsa.pk,
            descricao=f'Bolsa do projeto "{bolsa.projeto.titulo}" atualizada.',
        )

    def get_queryset(self):
        user = self.request.user
        queryset = Bolsa.objects.select_related("projeto", "edital").prefetch_related("etapas")

        if user.role == Usuario.Role.COORDENADOR_PROJETO:
            return queryset.filter(projeto__coordenador_projeto__usuario=user)

        if user.role == Usuario.Role.COORDENADOR_AREA:
            perfil = user.perfil_coordenador_area
            return queryset.filter(tipo__in=[perfil.tipo_area, TipoBolsa.INDISSOCIAVEL])

        return queryset.none()


class AprovarBolsaView(APIView):
    permission_classes = [IsAuthenticated, IsCoordenadorArea]

    @transaction.atomic
    def post(self, request, pk):
        bolsa = get_object_or_404(Bolsa.objects.select_for_update(), pk=pk)

        if not _area_permitida(bolsa, request.user):
            raise PermissionDenied(
                "Esta bolsa pertence a outro tipo e não pode ser aprovada pelo seu perfil "
                "(bolsas Indissociáveis podem ser aprovadas por qualquer Coordenador de Área)."
            )

        if bolsa.status != StatusBolsa.SOLICITADA:
            raise ValidationError(
                {
                    "detail": f'Esta bolsa está com status "{bolsa.get_status_display()}" e só '
                    'pode ser aprovada enquanto estiver "Solicitada".'
                }
            )

        bolsa.status = StatusBolsa.ABERTA
        bolsa.coordenador_area = request.user.perfil_coordenador_area
        bolsa.data_decisao = timezone.now()
        bolsa.save(update_fields=["status", "coordenador_area", "data_decisao"])
        bolsa.revisoes.filter(resolvida_em__isnull=True).update(resolvida_em=timezone.now())

        registrar_log(
            usuario=request.user,
            acao=AcaoAuditoria.APROVACAO,
            entidade=EntidadeAuditoria.BOLSA,
            entidade_id=bolsa.pk,
            descricao=f'Bolsa do projeto "{bolsa.projeto.titulo}" aprovada.',
        )

        Notificacao.para(coordenador_do_projeto(bolsa)).sucesso().titulo("Bolsa aprovada").mensagem(
            f'A bolsa solicitada para o projeto "{bolsa.projeto.titulo}" foi aprovada e está '
            "aberta para inscrições."
        ).destino(Destino.PROJETO_PROJETOS).enviar()

        return Response(BolsaSerializer(bolsa, context={"request": request}).data)


class FinalizarBolsaView(APIView):
    """O coordenador do projeto encerra a bolsa quando todos os bolsistas tiverem o
    relatório final aprovado e não houver processos em aberto."""

    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]

    @transaction.atomic
    def post(self, request, pk):
        bolsa = get_object_or_404(
            Bolsa.objects.select_for_update().filter(
                projeto__coordenador_projeto__usuario=request.user
            ),
            pk=pk,
        )

        motivo = motivo_bloqueio_finalizacao(bolsa)
        if motivo:
            raise ValidationError({"detail": motivo})

        bolsa.status = StatusBolsa.ENCERRADA
        bolsa.finalizada_em = timezone.now()
        bolsa.finalizada_por = request.user
        bolsa.save(update_fields=["status", "finalizada_em", "finalizada_por"])

        registrar_log(
            usuario=request.user,
            acao=AcaoAuditoria.ENCERRAMENTO,
            entidade=EntidadeAuditoria.BOLSA,
            entidade_id=bolsa.pk,
            descricao=f'Bolsa do projeto "{bolsa.projeto.titulo}" finalizada.',
        )

        bolsistas = [
            vinculo.aluno
            for vinculo in bolsa.vinculos.filter(status=StatusVinculo.ATIVO).select_related("aluno")
        ]
        Notificacao.para(bolsistas).info().titulo("Bolsa finalizada").mensagem(
            f'A bolsa do projeto "{bolsa.projeto.titulo}" foi finalizada. Obrigado pela '
            "participação!"
        ).destino(Destino.ALUNO_MINHA_BOLSA).enviar()
        Notificacao.para(coordenadores_da_bolsa(bolsa)).info().titulo("Bolsa finalizada").mensagem(
            f'A bolsa do projeto "{bolsa.projeto.titulo}" foi finalizada pelo coordenador do '
            "projeto e aguarda sua ciência."
        ).destino(Destino.AREA_FINALIZACAO).enviar()

        return Response(BolsaSerializer(bolsa, context={"request": request}).data)


class CienciaFinalizacaoView(APIView):
    """A coordenação de área toma ciência de uma bolsa finalizada pelo coordenador do projeto."""

    permission_classes = [IsAuthenticated, IsCoordenadorArea]

    @transaction.atomic
    def post(self, request, pk):
        bolsa = get_object_or_404(
            Bolsa.objects.select_for_update(),
            pk=pk,
            status=StatusBolsa.ENCERRADA,
            finalizada_em__isnull=False,
        )
        if not _area_permitida(bolsa, request.user):
            raise PermissionDenied("Esta bolsa pertence a outra área.")

        if bolsa.ciencia_finalizacao_em is None:
            bolsa.ciencia_finalizacao_em = timezone.now()
            bolsa.ciencia_finalizacao_por = request.user
            bolsa.save(update_fields=["ciencia_finalizacao_em", "ciencia_finalizacao_por"])

        return Response(BolsaSerializer(bolsa, context={"request": request}).data)


class RejeitarBolsaView(APIView):
    permission_classes = [IsAuthenticated, IsCoordenadorArea]

    @transaction.atomic
    def post(self, request, pk):
        bolsa = get_object_or_404(Bolsa.objects.select_for_update(), pk=pk)

        if not _area_permitida(bolsa, request.user):
            raise PermissionDenied(
                "Esta bolsa pertence a outro tipo e não pode ser rejeitada pelo seu perfil "
                "(bolsas Indissociáveis podem ser rejeitadas por qualquer Coordenador de Área)."
            )

        if bolsa.status != StatusBolsa.SOLICITADA:
            raise ValidationError(
                {
                    "detail": f'Esta bolsa está com status "{bolsa.get_status_display()}" e só '
                    'pode ser rejeitada enquanto estiver "Solicitada".'
                }
            )

        justificativa = (request.data.get("justificativa") or "").strip()
        if not justificativa:
            raise ValidationError({"justificativa": ["Informe a justificativa da rejeição."]})

        bolsa.status = StatusBolsa.REJEITADA
        bolsa.coordenador_area = request.user.perfil_coordenador_area
        bolsa.data_decisao = timezone.now()
        bolsa.justificativa_decisao = justificativa
        bolsa.save(
            update_fields=["status", "coordenador_area", "data_decisao", "justificativa_decisao"]
        )
        bolsa.revisoes.filter(resolvida_em__isnull=True).update(resolvida_em=timezone.now())

        registrar_log(
            usuario=request.user,
            acao=AcaoAuditoria.REJEICAO,
            entidade=EntidadeAuditoria.BOLSA,
            entidade_id=bolsa.pk,
            descricao=(
                f'Bolsa do projeto "{bolsa.projeto.titulo}" rejeitada. '
                f"{PREFIXO_JUSTIFICATIVA}{justificativa}"
            ),
        )

        Notificacao.para(coordenador_do_projeto(bolsa)).erro().titulo("Bolsa rejeitada").mensagem(
            f'A bolsa solicitada para o projeto "{bolsa.projeto.titulo}" foi rejeitada. '
            f"Justificativa: {justificativa}"
        ).destino(Destino.PROJETO_PROJETOS).enviar()

        return Response(BolsaSerializer(bolsa, context={"request": request}).data)


class CancelarBolsaView(APIView):
    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]

    @transaction.atomic
    def post(self, request, pk):
        bolsa = get_object_or_404(Bolsa.objects.select_for_update(), pk=pk)

        if bolsa.projeto.coordenador_projeto.usuario_id != request.user.id:
            raise PermissionDenied("Você não é o coordenador desta bolsa.")

        if bolsa.status in STATUS_BLOQUEIAM_CANCELAMENTO:
            raise ValidationError(
                {"detail": f'Uma bolsa "{bolsa.get_status_display()}" não pode mais ser cancelada.'}
            )

        bolsa.status = StatusBolsa.CANCELADA
        bolsa.justificativa_decisao = (request.data.get("motivo") or "").strip()
        bolsa.save(update_fields=["status", "justificativa_decisao"])

        registrar_log(
            usuario=request.user,
            acao=AcaoAuditoria.CANCELAMENTO,
            entidade=EntidadeAuditoria.BOLSA,
            entidade_id=bolsa.pk,
            descricao=f'Bolsa do projeto "{bolsa.projeto.titulo}" cancelada.',
        )

        return Response(
            BolsaSerializer(bolsa, context={"request": request}).data, status=status.HTTP_200_OK
        )


class _EtapasDaBolsaMixin:
    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]

    def get_bolsa(self):
        if not hasattr(self, "_bolsa"):
            self._bolsa = get_object_or_404(
                Bolsa.objects.select_related("edital"),
                pk=self.kwargs["bolsa_pk"],
                projeto__coordenador_projeto__usuario=self.request.user,
            )
        return self._bolsa

    def garantir_editavel(self):
        motivo = self.get_bolsa().motivo_bloqueio_etapas()
        if motivo:
            raise ValidationError({"detail": motivo})

    def get_queryset(self):
        return EtapaAvaliacao.objects.filter(bolsa=self.get_bolsa())

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "bolsa": self.get_bolsa()}


class EtapaAvaliacaoListCreateView(_EtapasDaBolsaMixin, generics.ListCreateAPIView):
    serializer_class = EtapaAvaliacaoSerializer

    def perform_create(self, serializer):
        self.garantir_editavel()
        serializer.save(bolsa=self.get_bolsa())


class EtapaAvaliacaoDetailView(_EtapasDaBolsaMixin, generics.RetrieveUpdateDestroyAPIView):
    serializer_class = EtapaAvaliacaoSerializer
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def perform_update(self, serializer):
        self.garantir_editavel()
        serializer.save()

    def perform_destroy(self, instance):
        self.garantir_editavel()
        instance.delete()


def _justificativa_do_log(log, bolsa):
    """A rejeição grava a justificativa na descrição do log. Logs antigos não têm:
    usa a da bolsa, que é a mesma enquanto não existir reanálise."""
    if log.acao != AcaoAuditoria.REJEICAO:
        return ""
    if PREFIXO_JUSTIFICATIVA in log.descricao:
        return log.descricao.split(PREFIXO_JUSTIFICATIVA, 1)[1].strip()
    return bolsa.justificativa_decisao


class HistoricoDecisoesView(APIView):
    """Decisões (aprovação e rejeição) sobre as bolsas da área, lidas da auditoria.

    A auditoria preserva cada decisão mesmo que a bolsa mude depois. Filtro opcional
    por bolsa: ?bolsa=<id>.
    """

    permission_classes = [IsAuthenticated, IsCoordenadorArea]

    def get(self, request):
        perfil = request.user.perfil_coordenador_area
        bolsas = Bolsa.objects.select_related(
            "projeto__coordenador_projeto__usuario", "edital"
        ).filter(tipo__in=[perfil.tipo_area, TipoBolsa.INDISSOCIAVEL])

        filtro = request.query_params.get("bolsa")
        if filtro:
            if not filtro.isdigit():
                raise ValidationError({"bolsa": ["Informe o id numérico da bolsa."]})
            bolsas = bolsas.filter(pk=int(filtro))

        por_id = {str(bolsa.pk): bolsa for bolsa in bolsas}
        logs = LogAuditoria.objects.filter(
            entidade=EntidadeAuditoria.BOLSA,
            acao__in=ACOES_DE_DECISAO,
            entidade_id__in=list(por_id),
            # Antes os desligamentos eram registrados como BOLSA; ficam de fora.
        ).exclude(descricao__startswith="Pedido de desligamento")

        historico = []
        for log in logs:
            bolsa = por_id[log.entidade_id]
            historico.append(
                {
                    "id": log.pk,
                    "acao": log.acao,
                    "acao_display": log.get_acao_display(),
                    "data_hora": log.data_hora,
                    "usuario_nome": log.usuario_nome,
                    "justificativa": _justificativa_do_log(log, bolsa),
                    "bolsa": {
                        "id": bolsa.pk,
                        "projeto_titulo": bolsa.projeto.titulo,
                        "coordenador_projeto_nome": bolsa.projeto.coordenador_projeto.usuario.nome,
                        "modalidade": bolsa.modalidade,
                        "carga_horaria_semanal": bolsa.carga_horaria_semanal,
                        "tipo_display": bolsa.get_tipo_display(),
                        "edital_ano_codigo": bolsa.edital.ano_codigo,
                        "status": bolsa.status,
                    },
                }
            )
        return Response(historico)


class CancelarBolsaAdministradorView(APIView):
    """Ação corretiva: o administrador cancela a bolsa, com justificativa. Não cancela bolsa
    com bolsista ativo ou aguardando o termo (o desligamento vem antes)."""

    permission_classes = [IsAuthenticated, IsAdministrador]

    @transaction.atomic
    def post(self, request, pk):
        bolsa = get_object_or_404(
            Bolsa.objects.select_for_update().select_related("projeto"), pk=pk
        )
        if bolsa.status in STATUS_BLOQUEIAM_CANCELAMENTO:
            raise ValidationError(
                {"detail": f'Uma bolsa "{bolsa.get_status_display()}" não pode mais ser cancelada.'}
            )
        if bolsa.vinculos.filter(
            status__in=[StatusVinculo.ATIVO, StatusVinculo.AGUARDANDO_TERMO]
        ).exists():
            raise ValidationError(
                {
                    "detail": "A bolsa tem bolsistas vinculados. Eles precisam ser desligados "
                    "antes do cancelamento."
                }
            )
        justificativa = justificativa_obrigatoria(request)

        bolsa.status = StatusBolsa.CANCELADA
        bolsa.justificativa_decisao = justificativa
        bolsa.save(update_fields=["status", "justificativa_decisao"])

        registrar_intervencao(
            usuario=request.user,
            entidade=EntidadeAuditoria.BOLSA,
            entidade_id=bolsa.pk,
            descricao=f'Bolsa do projeto "{bolsa.projeto.titulo}" cancelada pelo administrador.',
            justificativa=justificativa,
        )
        Notificacao.para(coordenador_do_projeto(bolsa)).erro().titulo("Bolsa cancelada").mensagem(
            f'O administrador cancelou a bolsa do projeto "{bolsa.projeto.titulo}". '
            f"Justificativa: {justificativa}"
        ).destino(Destino.PROJETO_PROJETOS).enviar()
        return Response(BolsaSerializer(bolsa, context={"request": request}).data)


class RevisaoBolsaView(APIView):
    """US102: o administrador cobra a análise (bolsa solicitada) ou pede a reanálise (bolsa
    rejeitada, ou aberta sem inscritos nem bolsistas: a decisão é desfeita e a bolsa volta
    para solicitada). Mensagem obrigatória; só a coordenação de área é avisada."""

    permission_classes = [IsAuthenticated, IsAdministrador]

    @transaction.atomic
    def post(self, request, pk):
        bolsa = get_object_or_404(
            Bolsa.objects.select_for_update().select_related(
                "projeto", "coordenador_area__usuario"
            ),
            pk=pk,
        )
        motivo = motivo_bloqueio_revisao(bolsa)
        if motivo:
            raise ValidationError({"detail": motivo})
        mensagem = str(request.data.get("mensagem") or "").strip()
        if not mensagem:
            raise ValidationError({"mensagem": ["Escreva a mensagem para a coordenação de área."]})

        cobranca = bolsa.status == StatusBolsa.SOLICITADA
        revisao = RevisaoBolsa(
            bolsa=bolsa,
            tipo=TipoRevisaoBolsa.COBRANCA if cobranca else TipoRevisaoBolsa.REANALISE,
            mensagem=mensagem,
            solicitada_por=request.user,
        )
        if not cobranca:
            revisao.decisao_anterior_status = bolsa.status
            revisao.decisao_anterior_por = (
                bolsa.coordenador_area.usuario.nome if bolsa.coordenador_area else ""
            )
            revisao.decisao_anterior_em = bolsa.data_decisao
            revisao.decisao_anterior_justificativa = bolsa.justificativa_decisao
            bolsa.status = StatusBolsa.SOLICITADA
            bolsa.coordenador_area = None
            bolsa.data_decisao = None
            bolsa.justificativa_decisao = ""
            bolsa.save(
                update_fields=[
                    "status",
                    "coordenador_area",
                    "data_decisao",
                    "justificativa_decisao",
                ]
            )
        revisao.save()

        descricao = f'bolsa do projeto "{bolsa.projeto.titulo}"'
        registrar_log(
            usuario=request.user,
            acao=AcaoAuditoria.INTERVENCAO,
            entidade=EntidadeAuditoria.BOLSA,
            entidade_id=bolsa.pk,
            descricao=(
                f"{'Cobrou a análise' if cobranca else 'Pediu a reanálise'} da {descricao}. "
                f"Mensagem: {mensagem}"
            ),
        )
        Notificacao.para(coordenadores_da_area(bolsa.tipo)).aviso().titulo(
            "Administrador cobra análise de solicitação"
            if cobranca
            else "Administrador pede reanálise de bolsa"
        ).mensagem(f"{descricao[0].upper()}{descricao[1:]}: {mensagem}").destino(
            Destino.AREA_SOLICITACOES
        ).enviar()
        return Response(BolsaSerializer(bolsa, context={"request": request}).data)
