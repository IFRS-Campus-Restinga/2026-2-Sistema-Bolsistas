from datetime import timedelta
from io import BytesIO

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Usuario
from accounts.permissions import IsAluno, IsCoordenadorArea, IsCoordenadorProjeto
from auditoria.models import AcaoAuditoria, EntidadeAuditoria
from auditoria.services import registrar_log
from bolsistas.models import VinculoBolsista
from bolsistas.regras import MOTIVO_BOLSA_ENCERRADA, bolsa_aceita_acompanhamento
from editais.models import Edital
from notificacoes.services import (
    Destino,
    Notificacao,
    coordenador_do_projeto,
    coordenadores_da_bolsa,
)

from .comprovantes import dados_do_comprovante_frequencia
from .models import Frequencia, SolicitacaoFrequencia, StatusPagamento
from .regras import frequencia_pendente, meses_do_vinculo, motivo_bloqueio_lancamento
from .serializers import (
    CriacaoSolicitacaoFrequenciaSerializer,
    FrequenciaSerializer,
    LancamentoFrequenciaSerializer,
    MesReferenciaField,
    MotivoReaberturaSerializer,
    SolicitacaoFrequenciaSerializer,
)
from .services import (
    editais_da_area,
    frequencias_da_area,
    frequencias_indexadas,
    historico_do_aluno,
    mes_do_coordenador,
    pendencias_por_tipo,
    planilha_da_area,
    planilha_de_acompanhamento,
    solicitacoes_abertas_indexadas,
    vinculos_da_area,
)


def vinculos_do_coordenador(usuario):
    return VinculoBolsista.objects.filter(
        bolsa__projeto__coordenador_projeto__usuario=usuario
    ).select_related("aluno", "bolsa__edital", "bolsa__projeto")


def _mes_da_consulta(request):
    valor = request.query_params.get("mes")
    if not valor:
        hoje = timezone.localdate()
        return hoje.replace(day=1)
    try:
        return MesReferenciaField().to_internal_value(valor)
    except ValidationError:
        raise ValidationError({"mes": "Informe o mês no formato AAAA-MM, como 2026-10."}) from None


def _descricao(vinculo, mes):
    return (
        f"Frequência de {vinculo.aluno.nome} em {mes:%m/%Y} na bolsa do projeto "
        f'"{vinculo.bolsa.projeto.titulo}"'
    )


class FrequenciasDoMesView(APIView):
    """Bolsistas do coordenador no mês consultado, com a frequência de cada um."""

    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]

    def get(self, request):
        mes = _mes_da_consulta(request)
        hoje = timezone.localdate()
        vinculos = [
            vinculo
            for vinculo in vinculos_do_coordenador(request.user).order_by(
                "bolsa__projeto__titulo", "aluno__nome"
            )
            if mes in meses_do_vinculo(vinculo, hoje)
        ]
        frequencias = frequencias_indexadas(vinculos)
        solicitacoes = solicitacoes_abertas_indexadas(vinculos)
        linhas = [
            mes_do_coordenador(
                vinculo,
                mes,
                frequencias.get((vinculo.id, mes)),
                solicitacoes.get((vinculo.id, mes)),
                hoje,
            )
            for vinculo in vinculos
        ]
        return Response({"mes": f"{mes:%Y-%m}", "bolsistas": linhas})


class LancarFrequenciaView(APIView):
    """O coordenador do projeto avalia o mês: os critérios decidem a frequência e o pagamento.

    O lançamento é definitivo e emite um comprovante; só a coordenação de área reabre o mês.
    Fora do prazo, sem pedido da área, o pagamento aguarda a área autorizar o lançamento.
    """

    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]

    @transaction.atomic
    def post(self, request):
        serializer = LancamentoFrequenciaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        dados = serializer.validated_data
        mes = dados["mes_referencia"]

        vinculo = get_object_or_404(
            vinculos_do_coordenador(request.user).select_for_update(), pk=dados["vinculo"]
        )
        frequencia = Frequencia.objects.filter(vinculo=vinculo, mes_referencia=mes).first()
        motivo = motivo_bloqueio_lancamento(vinculo, mes, frequencia)
        if motivo:
            raise ValidationError({"detail": motivo})

        solicitacoes = SolicitacaoFrequencia.objects.filter(
            vinculo=vinculo, mes_referencia=mes, atendida_em__isnull=True
        )
        fora_do_prazo = frequencia_pendente(vinculo, mes, None)
        solicitada = solicitacoes.exists()
        aguarda_area = fora_do_prazo and not solicitada
        registrada = dados["registrada"]
        agora = timezone.now()

        frequencia = Frequencia(
            vinculo=vinculo,
            mes_referencia=mes,
            registrada=registrada,
            criterio_atividades=dados["criterio_atividades"],
            criterio_horas=dados["criterio_horas"],
            criterio_desempenho=dados["criterio_desempenho"],
            observacoes=dados["observacoes"],
            lancada_por=request.user,
            fora_do_prazo=fora_do_prazo,
            solicitada_pela_area=solicitada,
        )
        if not aguarda_area:
            _decidir_pagamento(frequencia, request.user, agora)
        frequencia.save()
        solicitacoes.update(atendida_em=agora)

        resultado = (
            "cumprida, pagamento autorizado"
            if registrada
            else "não cumprida, pagamento não autorizado"
        )
        espera = "; fora do prazo, aguardando a coordenação de área" if aguarda_area else ""
        registrar_log(
            usuario=request.user,
            acao=AcaoAuditoria.APROVACAO if registrada else AcaoAuditoria.REJEICAO,
            entidade=EntidadeAuditoria.FREQUENCIA,
            entidade_id=frequencia.pk,
            descricao=(
                f"{_descricao(vinculo, mes)} lançada: {resultado}{espera}. "
                f"Protocolo {frequencia.protocolo}."
            ),
        )
        if aguarda_area:
            Notificacao.para(coordenadores_da_bolsa(vinculo.bolsa)).aviso().titulo(
                "Lançamento fora do prazo"
            ).mensagem(
                f"{request.user.nome} lançou a frequência de {vinculo.aluno.nome} "
                f"({mes:%m/%Y}) depois do dia-limite. Autorize para liberar a decisão de "
                "pagamento."
            ).destino(Destino.AREA_FREQUENCIAS).enviar()
        else:
            _avisar_aluno(frequencia)
        return Response(FrequenciaSerializer(frequencia).data, status=status.HTTP_201_CREATED)


def _decidir_pagamento(frequencia, responsavel, momento):
    """O pagamento segue a frequência; quem responde é o coordenador que lançou."""
    frequencia.status_pagamento = (
        StatusPagamento.AUTORIZADO if frequencia.registrada else StatusPagamento.NEGADO
    )
    frequencia.pagamento_decidido_por = responsavel
    frequencia.pagamento_decidido_em = momento
    frequencia.justificativa_pagamento = "" if frequencia.registrada else frequencia.observacoes


def _avisar_aluno(frequencia):
    mes = f"{frequencia.mes_referencia:%m/%Y}"
    aviso = Notificacao.para(frequencia.vinculo.aluno).destino(Destino.ALUNO_FREQUENCIA)
    if frequencia.registrada:
        aviso.sucesso().titulo(f"Pagamento de {mes} autorizado").mensagem(
            "Frequência cumprida. Veja o comprovante em Minha frequência."
        ).enviar()
    else:
        aviso.erro().titulo(f"Pagamento de {mes} não autorizado").mensagem(
            "Frequência não cumprida. Veja a justificativa no comprovante em Minha frequência."
        ).enviar()


def _frequencia_da_area(usuario, pk):
    return get_object_or_404(
        Frequencia.objects.select_for_update().select_related(
            "vinculo__aluno", "vinculo__bolsa__projeto", "lancada_por"
        ),
        pk=pk,
        vinculo__in=vinculos_da_area(usuario),
    )


class AutorizarLancamentoView(APIView):
    """A coordenação de área autoriza um lançamento fora do prazo: o pagamento passa a valer
    conforme a avaliação do coordenador do projeto."""

    permission_classes = [IsAuthenticated, IsCoordenadorArea]

    @transaction.atomic
    def post(self, request, pk):
        frequencia = _frequencia_da_area(request.user, pk)
        if not frequencia.aguarda_area:
            raise ValidationError({"detail": "Este lançamento não aguarda autorização."})
        agora = timezone.now()
        frequencia.autorizacao_area_por = request.user
        frequencia.autorizacao_area_em = agora
        _decidir_pagamento(frequencia, frequencia.lancada_por, agora)
        frequencia.save()

        vinculo = frequencia.vinculo
        registrar_log(
            usuario=request.user,
            acao=AcaoAuditoria.APROVACAO,
            entidade=EntidadeAuditoria.FREQUENCIA,
            entidade_id=frequencia.pk,
            descricao=(
                f"Lançamento fora do prazo autorizado: {_descricao(vinculo, frequencia.mes_referencia)}"
                f", protocolo {frequencia.protocolo}."
            ),
        )
        Notificacao.para(coordenador_do_projeto(vinculo.bolsa)).sucesso().titulo(
            "Lançamento fora do prazo autorizado"
        ).mensagem(
            f"{request.user.nome} autorizou o lançamento de {vinculo.aluno.nome} "
            f"({frequencia.mes_referencia:%m/%Y})."
        ).destino(Destino.PROJETO_FREQUENCIAS).enviar()
        _avisar_aluno(frequencia)
        return Response(FrequenciaSerializer(frequencia).data)


class ReabrirFrequenciaView(APIView):
    """A coordenação de área reabre o mês: o comprovante é anulado (fica no histórico) e o
    coordenador do projeto pode lançar de novo, sem precisar de nova autorização."""

    permission_classes = [IsAuthenticated, IsCoordenadorArea]

    @transaction.atomic
    def post(self, request, pk):
        frequencia = _frequencia_da_area(request.user, pk)
        serializer = MotivoReaberturaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        motivo = serializer.validated_data["motivo"]

        frequencia.anulada_em = timezone.now()
        frequencia.anulada_por = request.user
        frequencia.motivo_anulacao = motivo
        frequencia.save(update_fields=["anulada_em", "anulada_por", "motivo_anulacao"])

        vinculo = frequencia.vinculo
        mes = frequencia.mes_referencia
        # A reabertura conta como pedido da área: o novo lançamento vale sem autorização.
        if not SolicitacaoFrequencia.objects.filter(
            vinculo=vinculo, mes_referencia=mes, atendida_em__isnull=True
        ).exists():
            SolicitacaoFrequencia.objects.create(
                vinculo=vinculo,
                mes_referencia=mes,
                solicitante=request.user,
                mensagem=f"Mês reaberto: {motivo}",
            )
        registrar_log(
            usuario=request.user,
            acao=AcaoAuditoria.CANCELAMENTO,
            entidade=EntidadeAuditoria.FREQUENCIA,
            entidade_id=frequencia.pk,
            descricao=(
                f"Comprovante {frequencia.protocolo} anulado e mês reaberto: "
                f"{_descricao(vinculo, mes)}. Motivo: {motivo}"
            ),
        )
        Notificacao.para(coordenador_do_projeto(vinculo.bolsa)).aviso().titulo(
            "Mês reaberto pela coordenação de área"
        ).mensagem(
            f"A frequência de {vinculo.aluno.nome} ({mes:%m/%Y}) foi reaberta: {motivo}. "
            "Lance novamente."
        ).destino(Destino.PROJETO_FREQUENCIAS).enviar()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ComprovantesDoMesView(APIView):
    """Comprovante vigente do mês e os anulados (meses reabertos). Vê quem acompanha o
    vínculo: o aluno, o coordenador do projeto e a coordenação de área."""

    permission_classes = [IsAuthenticated, IsAluno | IsCoordenadorProjeto | IsCoordenadorArea]

    def get(self, request):
        mes = _mes_da_consulta(request)
        vinculo_id = request.query_params.get("vinculo", "")
        if not (vinculo_id.isascii() and vinculo_id.isdigit()):
            raise ValidationError({"vinculo": "Informe o id numérico do vínculo."})
        papel = request.user.role
        if papel == Usuario.Role.ALUNO:
            vinculos = VinculoBolsista.objects.filter(aluno=request.user)
        elif papel == Usuario.Role.COORDENADOR_PROJETO:
            vinculos = vinculos_do_coordenador(request.user)
        else:
            vinculos = vinculos_da_area(request.user)
        vinculo = get_object_or_404(vinculos, pk=vinculo_id)

        lancamentos = (
            Frequencia.com_anuladas.filter(vinculo=vinculo, mes_referencia=mes)
            .select_related(
                "lancada_por",
                "anulada_por",
                "autorizacao_area_por",
                "vinculo__aluno__perfil_aluno",
                "vinculo__bolsa__projeto",
            )
            .order_by("-id")
        )
        vigente = next((f for f in lancamentos if f.anulada_em is None), None)
        # O aluno só vê o comprovante depois que o pagamento é decidido.
        if vigente and papel == Usuario.Role.ALUNO and vigente.aguarda_area:
            vigente = None
        return Response(
            {
                "vigente": dados_do_comprovante_frequencia(vigente) if vigente else None,
                "anulados": [
                    dados_do_comprovante_frequencia(f) for f in lancamentos if f.anulada_em
                ],
            }
        )


class SolicitacoesRecebidasView(generics.ListAPIView):
    """Cobranças de frequência em aberto que o coordenador de área enviou ao coordenador logado."""

    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]
    serializer_class = SolicitacaoFrequenciaSerializer
    pagination_class = None

    def get_queryset(self):
        return SolicitacaoFrequencia.objects.filter(
            vinculo__bolsa__projeto__coordenador_projeto__usuario=self.request.user,
            atendida_em__isnull=True,
        ).select_related("vinculo__aluno", "vinculo__bolsa__projeto", "solicitante")


class CienciaSolicitacaoView(APIView):
    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]

    def post(self, request, pk):
        solicitacao = get_object_or_404(
            SolicitacaoFrequencia.objects.select_related(
                "vinculo__aluno", "vinculo__bolsa__projeto", "solicitante"
            ),
            pk=pk,
            vinculo__bolsa__projeto__coordenador_projeto__usuario=request.user,
        )
        if solicitacao.lida_em is None:
            solicitacao.lida_em = timezone.now()
            solicitacao.save(update_fields=["lida_em"])
        return Response(SolicitacaoFrequenciaSerializer(solicitacao).data)


class ExportarAcompanhamentoView(APIView):
    """Planilha de acompanhamento dos bolsistas do coordenador, para prestação de contas."""

    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]

    def get(self, request):
        vinculos = (
            vinculos_do_coordenador(request.user)
            .select_related("relatorio_final")
            .order_by("bolsa__projeto__titulo", "aluno__nome")
        )
        conteudo = BytesIO()
        planilha_de_acompanhamento(vinculos).save(conteudo)

        resposta = HttpResponse(
            conteudo.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        hoje = timezone.localdate().isoformat()
        resposta["Content-Disposition"] = f'attachment; filename="acompanhamento-{hoje}.xlsx"'
        return resposta


def _edital_e_mes_da_area(request):
    """Edital (padrão: o primeiro em vigor) e mês (padrão: o anterior) da consulta da área."""
    editais = list(editais_da_area(request.user))
    edital_id = request.query_params.get("edital", "")
    if edital_id:
        if not (edital_id.isascii() and edital_id.isdigit()):
            raise ValidationError({"edital": "Informe o id numérico do edital."})
        edital = next((e for e in editais if e.id == int(edital_id)), None)
        if edital is None:
            raise ValidationError({"edital": "Edital sem bolsistas na sua área."})
    else:
        em_vigor = [e for e in editais if e.status == Edital.Status.EM_VIGOR]
        edital = (em_vigor or editais or [None])[0]
    hoje = timezone.localdate()
    if request.query_params.get("mes"):
        mes = _mes_da_consulta(request)
    else:
        mes = (hoje.replace(day=1) - timedelta(days=1)).replace(day=1)
    return editais, edital, mes, hoje


class FrequenciasDaAreaView(APIView):
    """Frequências dos bolsistas da área num edital e mês: situação, pagamento e comprovante."""

    permission_classes = [IsAuthenticated, IsCoordenadorArea]

    def get(self, request):
        editais, edital, mes, hoje = _edital_e_mes_da_area(request)
        linhas = frequencias_da_area(request.user, edital.id, mes, hoje) if edital else []
        return Response(
            {
                "editais": [
                    {
                        "id": e.id,
                        "ano_codigo": e.ano_codigo,
                        "nome": e.nome,
                        "status": e.status,
                        "dia_limite_frequencia": e.dia_limite_frequencia,
                    }
                    for e in editais
                ],
                "edital": edital.id if edital else None,
                "mes": f"{mes:%Y-%m}",
                "mes_atual": f"{hoje:%Y-%m}",
                "bolsistas": linhas,
            }
        )


class ExportarFrequenciasAreaView(APIView):
    """Extrato em Excel das frequências da área no edital e mês escolhidos."""

    permission_classes = [IsAuthenticated, IsCoordenadorArea]

    def get(self, request):
        _, edital, mes, hoje = _edital_e_mes_da_area(request)
        if edital is None:
            raise ValidationError({"edital": "Não há editais com bolsistas na sua área."})
        linhas = frequencias_da_area(request.user, edital.id, mes, hoje)
        situacao = request.query_params.get("situacao", "")
        if situacao:
            linhas = [linha for linha in linhas if linha["situacao"] == situacao]
        conteudo = BytesIO()
        planilha_da_area(edital, mes, linhas).save(conteudo)
        resposta = HttpResponse(
            conteudo.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        nome = f"frequencias-{edital.ano_codigo}-{mes:%Y-%m}.xlsx"
        resposta["Content-Disposition"] = f'attachment; filename="{nome}"'
        return resposta


class PendenciasAreaView(APIView):
    permission_classes = [IsAuthenticated, IsCoordenadorArea]

    def get(self, request):
        return Response(pendencias_por_tipo(request.user))


class SolicitarFrequenciaView(APIView):
    """O coordenador de área cobra do coordenador do projeto uma frequência em atraso."""

    permission_classes = [IsAuthenticated, IsCoordenadorArea]

    @transaction.atomic
    def post(self, request):
        serializer = CriacaoSolicitacaoFrequenciaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        dados = serializer.validated_data
        mes = dados["mes_referencia"]

        vinculo = get_object_or_404(
            vinculos_da_area(request.user).select_for_update(), pk=dados["vinculo"]
        )
        if not bolsa_aceita_acompanhamento(vinculo.bolsa):
            raise ValidationError({"detail": MOTIVO_BOLSA_ENCERRADA})
        if mes not in meses_do_vinculo(vinculo):
            raise ValidationError(
                {"detail": f"{mes:%m/%Y} está fora do período deste bolsista na bolsa."}
            )
        frequencia = Frequencia.objects.filter(vinculo=vinculo, mes_referencia=mes).first()
        if not frequencia_pendente(vinculo, mes, frequencia):
            raise ValidationError(
                {"detail": "Só é possível solicitar frequências não lançadas após o prazo."}
            )
        if SolicitacaoFrequencia.objects.filter(
            vinculo=vinculo, mes_referencia=mes, atendida_em__isnull=True
        ).exists():
            raise ValidationError(
                {"detail": "Já existe uma solicitação em aberto para este bolsista neste mês."}
            )

        solicitacao = SolicitacaoFrequencia.objects.create(
            vinculo=vinculo,
            mes_referencia=mes,
            solicitante=request.user,
            mensagem=dados["mensagem"],
        )
        registrar_log(
            usuario=request.user,
            acao=AcaoAuditoria.CRIACAO,
            entidade=EntidadeAuditoria.FREQUENCIA,
            entidade_id=solicitacao.pk,
            descricao=f"Lançamento solicitado ao coordenador do projeto: {_descricao(vinculo, mes)}.",
        )
        complemento = f" Mensagem: {solicitacao.mensagem}" if solicitacao.mensagem else ""
        Notificacao.para(coordenador_do_projeto(vinculo.bolsa)).aviso().titulo(
            "Frequência em atraso"
        ).mensagem(
            f"A coordenação de área solicitou o lançamento da frequência de {mes:%m/%Y} de "
            f'{vinculo.aluno.nome} na bolsa do projeto "{vinculo.bolsa.projeto.titulo}".'
            f"{complemento}"
        ).destino(Destino.PROJETO_FREQUENCIAS).enviar()
        return Response(
            SolicitacaoFrequenciaSerializer(solicitacao).data, status=status.HTTP_201_CREATED
        )


class MinhasFrequenciasView(APIView):
    permission_classes = [IsAuthenticated, IsAluno]

    def get(self, request):
        return Response(historico_do_aluno(request.user))
