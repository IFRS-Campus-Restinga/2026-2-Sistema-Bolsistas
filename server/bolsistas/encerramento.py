"""Desligamento em etapas (#575).

Efetivado o desligamento, o vínculo e o pagamento se encerram na hora e abrem-se três
etapas: o termo de desligamento, o relatório final e o destino da vaga. Enquanto o destino
não é definido (ou o cancelamento aguarda a área), a vaga fica reservada: ninguém a ocupa e
a bolsa não é cancelada por engano.
"""

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from inscricoes.comprovantes import RODAPE, pdf_de_comprovante

from .models import (
    DestinoVaga,
    DocumentoCancelamento,
    ProcessoDesligamento,
    RelatorioFinal,
    SituacaoRelatorio,
    StatusCancelamento,
    StatusSolicitacaoDesligamento,
)

# Quem precisa agir em cada etapa; OK quando concluída.
ALUNO, COORDENADOR, AREA, OK = "ALUNO", "COORDENADOR", "AREA", "OK"
# Dispensada pela coordenação de área (#576).
LIBERADO = "LIBERADO"
CONCLUIDAS = {OK, LIBERADO}


def termo_liberado(processo):
    return processo.liberacoes.filter(tipo="TERMO_DESLIGAMENTO").exists()


def relatorio_liberado(vinculo):
    return vinculo.liberacoes.filter(tipo="RELATORIO").exists()


def abrir_processo(solicitacao, responsavel):
    """Abre as etapas e solicita o relatório final (se ainda não foi solicitado)."""
    processo, _ = ProcessoDesligamento.objects.get_or_create(solicitacao=solicitacao)
    RelatorioFinal.objects.get_or_create(
        vinculo=solicitacao.vinculo, defaults={"solicitado_por": responsavel}
    )
    return processo


def processo_do_vinculo(vinculo):
    """O processo do desligamento efetivado do vínculo, se houver."""
    return (
        ProcessoDesligamento.objects.filter(
            solicitacao__vinculo=vinculo,
            solicitacao__status=StatusSolicitacaoDesligamento.APROVADA,
        )
        .select_related("solicitacao", "cancelamento")
        .order_by("-id")
        .first()
    )


def cancelamento_do_processo(processo):
    try:
        return processo.cancelamento
    except DocumentoCancelamento.DoesNotExist:
        return None


def _etapa_termo(processo):
    if processo.termo_final:
        return OK
    if termo_liberado(processo):
        return LIBERADO
    return COORDENADOR if processo.termo_aluno else ALUNO


def _etapa_relatorio(vinculo):
    if relatorio_liberado(vinculo):
        return LIBERADO
    try:
        relatorio = vinculo.relatorio_final
    except RelatorioFinal.DoesNotExist:
        return ALUNO
    if relatorio.situacao == SituacaoRelatorio.APROVADO:
        return OK
    if relatorio.situacao == SituacaoRelatorio.AGUARDANDO_AVALIACAO:
        return COORDENADOR
    return ALUNO


def _etapa_vaga(processo):
    if processo.destino == DestinoVaga.PENDENTE:
        return COORDENADOR
    cancelamento = cancelamento_do_processo(processo)
    if cancelamento and cancelamento.status == StatusCancelamento.PENDENTE:
        return AREA
    return OK


def etapas(processo):
    vinculo = processo.solicitacao.vinculo
    situacao = {
        "termo": _etapa_termo(processo),
        "relatorio": _etapa_relatorio(vinculo),
        "vaga": _etapa_vaga(processo),
    }
    situacao["concluido"] = all(valor in CONCLUIDAS for valor in situacao.values())
    return situacao


def filtro_vaga_reservada(prefixo=""):
    """Processos cuja vaga ainda não tem destino final."""
    return Q(**{f"{prefixo}destino": DestinoVaga.PENDENTE}) | Q(
        **{
            f"{prefixo}destino": DestinoVaga.CANCELAR,
            f"{prefixo}cancelamento__status": StatusCancelamento.PENDENTE,
        }
    )


def vagas_reservadas(bolsa):
    return (
        ProcessoDesligamento.objects.filter(solicitacao__vinculo__bolsa=bolsa)
        .filter(filtro_vaga_reservada())
        .count()
    )


def _url(request, nome, **kwargs):
    caminho = reverse(nome, kwargs=kwargs)
    return request.build_absolute_uri(caminho) if request else caminho


def representar_modelo(edital, request=None):
    """Modelo do termo de desligamento do edital, ou None quando não há."""
    if edital is None or not edital.modelo_termo_desligamento:
        return None
    return {
        "nome": edital.nome_original_modelo_termo_desligamento or "modelo do termo de desligamento",
        "url": _url(request, "editais:modelo-termo-desligamento-arquivo", pk=edital.pk),
    }


def protocolo_do_cancelamento(cancelamento):
    """CAN-AAAA-NNN: ano do pedido e número do documento."""
    return f"CAN-{timezone.localtime(cancelamento.solicitado_em):%Y}-{cancelamento.pk:03d}"


def representar_cancelamento(cancelamento, request=None):
    if cancelamento is None:
        return None
    return {
        "id": cancelamento.pk,
        "protocolo": protocolo_do_cancelamento(cancelamento),
        "justificativa": cancelamento.justificativa,
        "solicitado_por_nome": cancelamento.solicitado_por.nome,
        "solicitado_em": cancelamento.solicitado_em,
        "status": cancelamento.status,
        "status_display": cancelamento.get_status_display(),
        "parecer": cancelamento.parecer,
        "decidido_por_nome": cancelamento.decidido_por.nome if cancelamento.decidido_por else "",
        "decidido_em": cancelamento.decidido_em,
        "documento": dados_do_documento_cancelamento(cancelamento),
        "pdf_url": _url(
            request, "bolsistas:documento-cancelamento", pk=cancelamento.processo.solicitacao_id
        ),
    }


def representar_processo(processo, request=None):
    """O processo como as telas precisam: etapas, termo, destino e cancelamento."""
    if processo is None:
        return None
    solicitacao = processo.solicitacao
    pk = solicitacao.pk
    return {
        "id": processo.pk,
        "solicitacao_id": pk,
        "etapas": etapas(processo),
        "termo": {
            "modelo": representar_modelo(solicitacao.vinculo.bolsa.edital, request),
            "aluno": (
                {
                    "nome": processo.nome_original_termo_aluno or "termo assinado",
                    "url": _url(
                        request, "bolsistas:termo-desligamento-arquivo", pk=pk, qual="aluno"
                    ),
                    "enviado_em": processo.termo_enviado_em,
                }
                if processo.termo_aluno
                else None
            ),
            "motivo_recusa": processo.termo_motivo_recusa,
            "final": (
                {
                    "nome": processo.nome_original_termo_final or "termo de desligamento",
                    "url": _url(
                        request, "bolsistas:termo-desligamento-arquivo", pk=pk, qual="final"
                    ),
                    "enviado_em": processo.termo_finalizado_em,
                }
                if processo.termo_final
                else None
            ),
        },
        "destino": processo.destino,
        "destino_display": processo.get_destino_display(),
        "destino_definido_em": processo.destino_definido_em,
        "cancelamento": representar_cancelamento(cancelamento_do_processo(processo), request),
    }


def _quando(momento):
    return f"{timezone.localtime(momento):%d/%m/%Y às %H:%M}"


def dados_do_documento_cancelamento(cancelamento):
    """Documento de cancelamento: os mesmos dados na tela e no PDF."""
    solicitacao = cancelamento.processo.solicitacao
    vinculo = solicitacao.vinculo
    bolsa = vinculo.bolsa
    tons = {
        StatusCancelamento.PENDENTE: "PENDENTE",
        StatusCancelamento.APROVADO: "APROVADO",
        StatusCancelamento.RECUSADO: "REJEITADO",
    }
    linhas = [
        {"rotulo": "Bolsa", "valor": f"{bolsa.modalidade} · {bolsa.carga_horaria_semanal}h"},
        {"rotulo": "Projeto", "valor": bolsa.projeto.titulo},
        {"rotulo": "Edital", "valor": bolsa.edital.ano_codigo},
        {"rotulo": "Vagas da bolsa", "valor": str(bolsa.quantidade_vagas)},
        {"rotulo": "Bolsista desligado", "valor": vinculo.aluno.nome},
        {"rotulo": "Solicitado por", "valor": cancelamento.solicitado_por.nome},
        {"rotulo": "Solicitado em", "valor": _quando(cancelamento.solicitado_em)},
    ]
    if cancelamento.decidido_em and cancelamento.decidido_por:
        linhas.append({"rotulo": "Avaliado por", "valor": cancelamento.decidido_por.nome})
        linhas.append({"rotulo": "Avaliado em", "valor": _quando(cancelamento.decidido_em)})
    observacoes = [{"titulo": "Justificativa", "texto": cancelamento.justificativa}]
    if cancelamento.parecer:
        observacoes.append(
            {"titulo": "Parecer da coordenação de área", "texto": cancelamento.parecer}
        )
    return {
        "titulo": "Documento de cancelamento de bolsa",
        "protocolo": protocolo_do_cancelamento(cancelamento),
        "emitido_em": timezone.localdate(),
        "linhas": linhas,
        "situacao": {
            "status": tons[cancelamento.status],
            "rotulo": cancelamento.get_status_display(),
        },
        "observacoes": observacoes,
        "rodape": RODAPE,
    }


def pdf_do_documento_cancelamento(cancelamento):
    return pdf_de_comprovante(dados_do_documento_cancelamento(cancelamento))
