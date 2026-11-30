"""Comprovante do lançamento mensal: a avaliação do coordenador decide o pagamento."""

from django.utils import timezone

from .models import StatusPagamento, TipoPergunta

RODAPE = "Documento gerado eletronicamente pelo Sistema de Bolsistas."


def _moeda(valor):
    inteiro, centavos = f"{valor:,.2f}".split(".")
    return f"R$ {inteiro.replace(',', '.')},{centavos}"


def _data_hora(momento):
    return f"{timezone.localtime(momento):%d/%m/%Y às %H:%M}"


def declaracao_texto(vinculo, mes, registrada):
    """Texto que o coordenador do projeto aceita ao confirmar o lançamento."""
    aluno = vinculo.aluno.nome
    if registrada:
        return (
            "Declaro, como coordenador(a) do projeto, que as informações acima são verdadeiras e "
            f"autorizo, sob minha responsabilidade, o pagamento da bolsa de {aluno} referente a "
            f"{mes:%m/%Y}, no valor de {_moeda(vinculo.bolsa.valor_mensal)}."
        )
    return (
        "Declaro, como coordenador(a) do projeto, que as informações acima são verdadeiras e estou "
        f"ciente de que {aluno} não receberá o pagamento da bolsa referente a {mes:%m/%Y}."
    )


def declaracao(frequencia):
    return declaracao_texto(frequencia.vinculo, frequencia.mes_referencia, frequencia.registrada)


def situacao_do_prazo(frequencia):
    if not frequencia.fora_do_prazo:
        return "Lançada no prazo"
    if frequencia.solicitada_pela_area:
        return "Fora do prazo, a pedido da coordenação de área"
    if frequencia.autorizacao_area_em:
        return (
            f"Fora do prazo, autorizada por {frequencia.autorizacao_area_por.nome} em "
            f"{_data_hora(frequencia.autorizacao_area_em)}"
        )
    if frequencia.status_pagamento == StatusPagamento.PENDENTE:
        return "Fora do prazo, aguardando autorização da coordenação de área"
    # Lançamentos de antes da autorização da área: só ficaram marcados como fora do prazo.
    return "Fora do prazo"


def _selo(frequencia):
    valor = _moeda(frequencia.vinculo.bolsa.valor_mensal)
    if frequencia.status_pagamento == StatusPagamento.PENDENTE:
        resultado = (
            "pagamento será autorizado"
            if frequencia.registrada
            else "pagamento não será autorizado"
        )
        return {
            "tom": "warning",
            "texto": f"Aguardando autorização da coordenação de área · {resultado}",
        }
    if frequencia.registrada:
        return {"tom": "success", "texto": f"Frequência cumprida · Pagamento autorizado · {valor}"}
    return {"tom": "danger", "texto": "Frequência não cumprida · Pagamento não autorizado"}


def dados_do_comprovante_frequencia(frequencia):
    vinculo = frequencia.vinculo
    bolsa = vinculo.bolsa
    perfil = getattr(vinculo.aluno, "perfil_aluno", None)
    respostas = frequencia.respostas or []
    return {
        "titulo": (
            "Comprovante de autorização de pagamento"
            if frequencia.registrada
            else "Comprovante de não autorização de pagamento"
        ),
        "protocolo": frequencia.protocolo,
        "emitido_em": _data_hora(frequencia.lancada_em),
        "selo": _selo(frequencia),
        "linhas": [
            {"rotulo": "Bolsista", "valor": vinculo.aluno.nome},
            {"rotulo": "Matrícula", "valor": (perfil.matricula if perfil else "") or "—"},
            {
                "rotulo": "Bolsa",
                "valor": (
                    f"{bolsa.modalidade} · {bolsa.carga_horaria_semanal}h · "
                    f"{_moeda(bolsa.valor_mensal)}/mês"
                ),
            },
            {"rotulo": "Projeto", "valor": bolsa.projeto.titulo},
            {"rotulo": "Mês de referência", "valor": f"{frequencia.mes_referencia:%m/%Y}"},
            {"rotulo": "Prazo", "valor": situacao_do_prazo(frequencia)},
            *(
                [
                    {
                        "rotulo": "Documento anexado",
                        "valor": frequencia.nome_original_anexo or "anexo",
                    }
                ]
                if frequencia.anexo
                else []
            ),
        ],
        # Perguntas de sim ou não do formulário da área; as demais vão como respostas.
        "checklist": [
            {"rotulo": resposta["texto"], "ok": resposta["resposta"] == "SIM"}
            for resposta in respostas
            if resposta["tipo"] == TipoPergunta.SIM_NAO
        ],
        "observacoes": [
            {"titulo": resposta["texto"], "texto": resposta["resposta"]}
            for resposta in respostas
            if resposta["tipo"] != TipoPergunta.SIM_NAO
        ],
        "observacao": {
            "titulo": "Observações" if frequencia.registrada else "Justificativa",
            "texto": frequencia.observacoes,
        },
        "declaracao": {
            "texto": declaracao(frequencia),
            "por": frequencia.lancada_por.nome,
            "em": _data_hora(frequencia.lancada_em),
        },
        "anulado": (
            {
                "por": frequencia.anulada_por.nome,
                "em": _data_hora(frequencia.anulada_em),
                "motivo": frequencia.motivo_anulacao,
            }
            if frequencia.anulada_em
            else None
        ),
        "rodape": RODAPE,
    }
