from datetime import timedelta
from io import BytesIO

from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, serializers, status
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
from bolsas.models import Bolsa, StatusBolsa, TipoBolsa
from bolsistas.encerramento import etapas
from bolsistas.models import (
    ProcessoDesligamento,
    SituacaoRelatorio,
    StatusVinculo,
    VinculoBolsista,
)
from bolsistas.regras import (
    MOTIVO_BOLSA_ENCERRADA,
    bolsa_aceita_acompanhamento,
    bolsas_vencidas,
    relatorio_do_vinculo,
)
from bolsistas.services import atualizar_status_preenchimento
from editais.models import Edital
from notificacoes.services import (
    Destino,
    Notificacao,
    coordenador_do_projeto,
    coordenadores_da_bolsa,
)
from server.validators import validar_upload

from .comprovantes import dados_do_comprovante_frequencia
from .formulario import (
    EXTENSOES_MODELO,
    FormularioSerializer,
    area_da_bolsa,
    formulario_da_area,
    formulario_do_vinculo,
    representar_formulario,
    respostas_do_lancamento,
)
from .models import (
    FormularioFrequencia,
    Frequencia,
    LiberacaoPendencia,
    SolicitacaoFrequencia,
    StatusPagamento,
    TipoLiberacao,
)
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
        formularios = {}
        for vinculo, linha in zip(vinculos, linhas, strict=True):
            area = area_da_bolsa(vinculo.bolsa)
            if area not in formularios:
                formularios[area] = representar_formulario(formulario_da_area(area), request)
            linha["formulario"] = formularios[area]
        return Response({"mes": f"{mes:%Y-%m}", "bolsistas": linhas})


class LancarFrequenciaView(APIView):
    """O coordenador do projeto avalia o mês: os critérios decidem a frequência e o pagamento.

    O lançamento é definitivo e emite um comprovante; só a coordenação de área reabre o mês.
    Fora do prazo, sem pedido da área, o pagamento aguarda a área autorizar o lançamento.
    """

    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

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

        formulario = formulario_do_vinculo(vinculo)
        respostas, registrada, erros = respostas_do_lancamento(formulario, dados["respostas"])
        if erros:
            raise ValidationError({"respostas": erros})
        anexo = dados.get("anexo")
        if formulario.documento_modelo and formulario.documento_obrigatorio and not anexo:
            raise ValidationError({"anexo": ["Anexe o documento de frequência preenchido."]})
        if not registrada and not dados["observacoes"]:
            raise ValidationError(
                {"observacoes": ["Justifique as respostas que não autorizam o pagamento."]}
            )

        solicitacoes = SolicitacaoFrequencia.objects.filter(
            vinculo=vinculo, mes_referencia=mes, atendida_em__isnull=True
        )
        fora_do_prazo = frequencia_pendente(vinculo, mes, None)
        solicitada = solicitacoes.exists()
        aguarda_area = fora_do_prazo and not solicitada
        agora = timezone.now()

        frequencia = Frequencia(
            vinculo=vinculo,
            mes_referencia=mes,
            registrada=registrada,
            respostas=respostas,
            nome_original_anexo=anexo.name if anexo else "",
            observacoes=dados["observacoes"],
            lancada_por=request.user,
            fora_do_prazo=fora_do_prazo,
            solicitada_pela_area=solicitada,
        )
        if not aguarda_area:
            _decidir_pagamento(frequencia, request.user, agora)
        if anexo:
            frequencia.anexo.save(anexo.name, anexo, save=False)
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


class FormularioDaAreaView(APIView):
    """A coordenação de área consulta e edita o formulário de frequência da sua área."""

    permission_classes = [IsAuthenticated, IsCoordenadorArea]

    def _formulario(self, request):
        return formulario_da_area(request.user.perfil_coordenador_area.tipo_area)

    def get(self, request):
        return Response(representar_formulario(self._formulario(request), request))

    @transaction.atomic
    def put(self, request):
        formulario = self._formulario(request)
        serializer = FormularioSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        dados = serializer.validated_data
        if dados["documento_obrigatorio"] and not formulario.documento_modelo:
            raise ValidationError(
                {
                    "documento_obrigatorio": [
                        "Envie o documento modelo antes de torná-lo obrigatório."
                    ]
                }
            )
        formulario.perguntas = dados["perguntas"]
        formulario.documento_obrigatorio = dados["documento_obrigatorio"]
        formulario.atualizado_por = request.user
        formulario.save()
        registrar_log(
            usuario=request.user,
            acao=AcaoAuditoria.ATUALIZACAO,
            entidade=EntidadeAuditoria.FREQUENCIA,
            entidade_id=formulario.area,
            descricao=(
                f"Formulário de frequência da área {formulario.get_area_display()} atualizado "
                f"({len(formulario.perguntas)} perguntas)."
            ),
        )
        return Response(representar_formulario(formulario, request))


class ModeloDoFormularioView(APIView):
    """Documento modelo da área: enviar (substitui o anterior) ou remover."""

    permission_classes = [IsAuthenticated, IsCoordenadorArea]
    parser_classes = [MultiPartParser, FormParser]

    def _formulario(self, request):
        return formulario_da_area(request.user.perfil_coordenador_area.tipo_area)

    @transaction.atomic
    def post(self, request):
        arquivo = request.FILES.get("arquivo")
        if not arquivo:
            raise ValidationError({"arquivo": ["Envie o documento modelo."]})
        arquivo = validar_upload(arquivo, EXTENSOES_MODELO)
        formulario = self._formulario(request)
        anterior = formulario.documento_modelo.name
        formulario.documento_modelo.save(arquivo.name, arquivo, save=False)
        formulario.nome_original_modelo = arquivo.name
        formulario.atualizado_por = request.user
        formulario.save()
        if anterior and anterior != formulario.documento_modelo.name:
            formulario.documento_modelo.storage.delete(anterior)
        return Response(representar_formulario(formulario, request))

    @transaction.atomic
    def delete(self, request):
        formulario = self._formulario(request)
        if formulario.documento_modelo:
            formulario.documento_modelo.delete(save=False)
        formulario.nome_original_modelo = ""
        formulario.documento_obrigatorio = False
        formulario.atualizado_por = request.user
        formulario.save()
        return Response(representar_formulario(formulario, request))


class ArquivoDoModeloView(APIView):
    """Baixa o documento modelo de uma área (coordenadores e administrador)."""

    permission_classes = [
        IsAuthenticated,
        IsCoordenadorProjeto | IsCoordenadorArea | IsAdministrador,
    ]

    def get(self, request, area):
        formulario = FormularioFrequencia.objects.filter(area=area.upper()).first()
        if formulario is None or not formulario.documento_modelo:
            raise Http404("A área não tem documento modelo.")
        return _arquivo(formulario.documento_modelo, formulario.nome_original_modelo)


class AnexoDaFrequenciaView(APIView):
    """Documento anexado ao lançamento: coordenador do projeto, área da bolsa e admin."""

    permission_classes = [
        IsAuthenticated,
        IsCoordenadorProjeto | IsCoordenadorArea | IsAdministrador,
    ]

    def get(self, request, pk):
        usuario = request.user
        if usuario.role == Usuario.Role.COORDENADOR_PROJETO:
            vinculos = vinculos_do_coordenador(usuario)
        elif usuario.role == Usuario.Role.COORDENADOR_AREA:
            vinculos = vinculos_da_area(usuario)
        else:
            vinculos = VinculoBolsista.objects.all()
        frequencia = get_object_or_404(Frequencia.com_anuladas.filter(vinculo__in=vinculos), pk=pk)
        if not frequencia.anexo:
            raise Http404("O lançamento não tem anexo.")
        return _arquivo(frequencia.anexo, frequencia.nome_original_anexo)


def _arquivo(campo, nome):
    try:
        aberto = campo.open("rb")
    except (FileNotFoundError, OSError):
        raise Http404("Arquivo não encontrado.") from None
    return FileResponse(aberto, as_attachment=True, filename=nome or "documento")


class LiberacaoSerializer(serializers.Serializer):
    tipo = serializers.ChoiceField(choices=TipoLiberacao.choices)
    vinculo = serializers.IntegerField(required=False)
    solicitacao = serializers.IntegerField(required=False)
    bolsa = serializers.IntegerField(required=False)
    mes_referencia = MesReferenciaField(required=False)
    pagar = serializers.BooleanField(required=False, allow_null=True, default=None)
    justificativa = serializers.CharField(max_length=5000, trim_whitespace=True)

    def validate(self, attrs):
        exigidos = {
            TipoLiberacao.FREQUENCIA: ["vinculo", "mes_referencia"],
            TipoLiberacao.RELATORIO: ["vinculo"],
            TipoLiberacao.TERMO_COMPROMISSO: ["vinculo"],
            TipoLiberacao.TERMO_DESLIGAMENTO: ["solicitacao"],
            TipoLiberacao.BOLSA_VENCIDA: ["bolsa"],
        }[attrs["tipo"]]
        faltando = {campo: "Obrigatório." for campo in exigidos if attrs.get(campo) is None}
        if attrs["tipo"] == TipoLiberacao.FREQUENCIA and attrs.get("pagar") is None:
            faltando["pagar"] = "Decida se o pagamento do mês é autorizado."
        if faltando:
            raise serializers.ValidationError(faltando)
        return attrs


class LiberarPendenciaView(APIView):
    """A coordenação de área resolve uma pendência com justificativa (#576). Fica na
    auditoria (ação Liberação) e o coordenador do projeto é avisado."""

    permission_classes = [IsAuthenticated, IsCoordenadorArea]

    @transaction.atomic
    def post(self, request):
        serializer = LiberacaoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        dados = serializer.validated_data
        tipo = dados["tipo"]
        liberacao = LiberacaoPendencia(
            tipo=tipo, justificativa=dados["justificativa"], liberada_por=request.user
        )
        acao = {
            TipoLiberacao.FREQUENCIA: self._frequencia,
            TipoLiberacao.RELATORIO: self._relatorio,
            TipoLiberacao.TERMO_COMPROMISSO: self._termo_compromisso,
            TipoLiberacao.TERMO_DESLIGAMENTO: self._termo_desligamento,
            TipoLiberacao.BOLSA_VENCIDA: self._bolsa_vencida,
        }[tipo]
        entidade, entidade_id, descricao, bolsa = acao(request, dados, liberacao)
        liberacao.save()
        registrar_log(
            usuario=request.user,
            acao=AcaoAuditoria.LIBERACAO,
            entidade=entidade,
            entidade_id=entidade_id,
            descricao=f"{descricao} Justificativa: {liberacao.justificativa}",
        )
        Notificacao.para(bolsa.projeto.coordenador_projeto.usuario).info().titulo(
            "Pendência liberada pela coordenação de área"
        ).mensagem(f"{descricao} Justificativa: {liberacao.justificativa}").destino(
            Destino.PROJETO_BOLSISTAS
        ).enviar()
        return Response(
            {"id": liberacao.pk, "tipo": tipo, "descricao": descricao},
            status=status.HTTP_201_CREATED,
        )

    def _vinculo(self, request, pk):
        return get_object_or_404(vinculos_da_area(request.user).select_for_update(), pk=pk)

    def _frequencia(self, request, dados, liberacao):
        vinculo = self._vinculo(request, dados["vinculo"])
        mes = dados["mes_referencia"]
        existente = Frequencia.objects.filter(vinculo=vinculo, mes_referencia=mes).first()
        if mes not in meses_do_vinculo(vinculo) or not frequencia_pendente(vinculo, mes, existente):
            raise ValidationError({"detail": "Este mês não está pendente de lançamento."})
        agora = timezone.now()
        frequencia = Frequencia(
            vinculo=vinculo,
            mes_referencia=mes,
            registrada=dados["pagar"],
            observacoes=liberacao.justificativa,
            lancada_por=request.user,
            fora_do_prazo=True,
        )
        _decidir_pagamento(frequencia, request.user, agora)
        frequencia.save()
        SolicitacaoFrequencia.objects.filter(
            vinculo=vinculo, mes_referencia=mes, atendida_em__isnull=True
        ).update(atendida_em=agora)
        _avisar_aluno(frequencia)
        liberacao.vinculo = vinculo
        liberacao.frequencia = frequencia
        liberacao.mes_referencia = mes
        liberacao.pagar = dados["pagar"]
        pagamento = "autorizado" if dados["pagar"] else "não autorizado"
        return (
            EntidadeAuditoria.FREQUENCIA,
            frequencia.pk,
            f"{_descricao(vinculo, mes)} lançada pela coordenação de área; pagamento {pagamento}.",
            vinculo.bolsa,
        )

    def _relatorio(self, request, dados, liberacao):
        vinculo = self._vinculo(request, dados["vinculo"])
        relatorio = relatorio_do_vinculo(vinculo)
        if relatorio is not None and relatorio.situacao == SituacaoRelatorio.APROVADO:
            raise ValidationError({"detail": "O relatório final já foi aprovado."})
        if vinculo.liberacoes.filter(tipo=TipoLiberacao.RELATORIO).exists():
            raise ValidationError({"detail": "O relatório final já foi liberado."})
        liberacao.vinculo = vinculo
        return (
            EntidadeAuditoria.RELATORIO_FINAL,
            relatorio.pk if relatorio else vinculo.pk,
            f"Relatório final de {vinculo.aluno.nome} dispensado pela coordenação de área.",
            vinculo.bolsa,
        )

    def _termo_compromisso(self, request, dados, liberacao):
        vinculo = self._vinculo(request, dados["vinculo"])
        if vinculo.status != StatusVinculo.AGUARDANDO_TERMO:
            raise ValidationError({"detail": "Este vínculo não está aguardando o termo."})
        vinculo.status = StatusVinculo.ATIVO
        if vinculo.data_inicio is None:
            vinculo.data_inicio = timezone.localdate()
        vinculo.save(update_fields=["status", "data_inicio"])
        atualizar_status_preenchimento(vinculo.bolsa)
        Notificacao.para(vinculo.aluno).sucesso().titulo("Vínculo efetivado").mensagem(
            f"A coordenação de área dispensou o termo de compromisso do projeto "
            f'"{vinculo.bolsa.projeto.titulo}". Seu vínculo está ativo.'
        ).destino(Destino.ALUNO_MINHA_BOLSA).enviar()
        liberacao.vinculo = vinculo
        return (
            EntidadeAuditoria.BOLSA,
            vinculo.bolsa_id,
            f"Termo de compromisso de {vinculo.aluno.nome} dispensado pela coordenação de "
            "área; vínculo efetivado.",
            vinculo.bolsa,
        )

    def _termo_desligamento(self, request, dados, liberacao):
        processo = get_object_or_404(
            ProcessoDesligamento.objects.select_related("solicitacao__vinculo__aluno"),
            solicitacao_id=dados["solicitacao"],
            solicitacao__vinculo__in=vinculos_da_area(request.user),
        )
        if etapas(processo)["termo"] not in ("ALUNO", "COORDENADOR"):
            raise ValidationError({"detail": "O termo de desligamento já foi concluído."})
        vinculo = processo.solicitacao.vinculo
        liberacao.processo = processo
        liberacao.vinculo = vinculo
        return (
            EntidadeAuditoria.DESLIGAMENTO,
            processo.solicitacao_id,
            f"Termo de desligamento de {vinculo.aluno.nome} dispensado pela coordenação de área.",
            vinculo.bolsa,
        )

    def _bolsa_vencida(self, request, dados, liberacao):
        area = request.user.perfil_coordenador_area.tipo_area
        bolsas = Bolsa.objects.filter(
            pk=dados["bolsa"], tipo__in=[area, TipoBolsa.INDISSOCIAVEL]
        ).select_for_update()
        vencidas = [bolsa for bolsa, _ in bolsas_vencidas(bolsas)]
        if not vencidas:
            raise ValidationError({"detail": "Esta bolsa não está vencida."})
        bolsa = vencidas[0]
        agora = timezone.now()
        bolsa.status = StatusBolsa.ENCERRADA
        bolsa.finalizada_em = agora
        bolsa.finalizada_por = request.user
        bolsa.ciencia_finalizacao_em = agora
        bolsa.ciencia_finalizacao_por = request.user
        bolsa.save(
            update_fields=[
                "status",
                "finalizada_em",
                "finalizada_por",
                "ciencia_finalizacao_em",
                "ciencia_finalizacao_por",
            ]
        )
        liberacao.bolsa = bolsa
        return (
            EntidadeAuditoria.BOLSA,
            bolsa.pk,
            f"Bolsa {bolsa.modalidade} {bolsa.carga_horaria_semanal}h do projeto "
            f'"{bolsa.projeto.titulo}" encerrada pela coordenação de área.',
            bolsa,
        )
