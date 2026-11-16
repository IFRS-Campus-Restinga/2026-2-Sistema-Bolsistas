"""Comprovante do desligamento: os mesmos dados na tela e no PDF."""

from django.utils import timezone

from inscricoes.comprovantes import RODAPE, pdf_de_comprovante

from .models import OrigemDesligamento, StatusSolicitacaoDesligamento


def protocolo_do_desligamento(solicitacao):
    """DES-AAAAMMDD-NNN: data do pedido e número da solicitação."""
    pedido = timezone.localtime(solicitacao.solicitada_em)
    return f"DES-{pedido:%Y%m%d}-{solicitacao.pk:03d}"


def declaracao_do_desligamento(vinculo):
    bolsa = vinculo.bolsa
    return (
        f"Declaro que solicito, por vontade própria, o desligamento da bolsa {bolsa.modalidade} "
        f'({bolsa.carga_horaria_semanal}h) do projeto "{bolsa.projeto.titulo}". Estou ciente de '
        "que, confirmado o desligamento pelo coordenador do projeto, o vínculo e o pagamento da "
        "bolsa se encerram na data da confirmação, e de que esta decisão não pode ser desfeita "
        "depois de confirmada."
    )


def _quando(momento):
    return f"{timezone.localtime(momento):%d/%m/%Y às %H:%M}"


def situacao_do_desligamento(solicitacao):
    """Status (para a cor do selo) e rótulo da situação no comprovante."""
    status = solicitacao.status
    if status == StatusSolicitacaoDesligamento.PENDENTE:
        return "PENDENTE", "Aguardando o coordenador"
    if status == StatusSolicitacaoDesligamento.APROVADA:
        quando = timezone.localtime(solicitacao.decidida_em)
        return "APROVADO", f"Desligamento efetivado em {quando:%d/%m/%Y}"
    if status == StatusSolicitacaoDesligamento.CANCELADA:
        return "CANCELADO", "Pedido cancelado pelo(a) bolsista"
    return "REJEITADO", "Pedido recusado"


def dados_do_comprovante_desligamento(solicitacao):
    vinculo = solicitacao.vinculo
    aluno = vinculo.aluno
    perfil = getattr(aluno, "perfil_aluno", None)
    bolsa = vinculo.bolsa
    do_aluno = solicitacao.origem == OrigemDesligamento.ALUNO
    status, rotulo = situacao_do_desligamento(solicitacao)

    linhas = [
        {"rotulo": "Bolsista", "valor": aluno.nome or aluno.username},
        {"rotulo": "Matrícula", "valor": (perfil.matricula if perfil else "") or "—"},
        {"rotulo": "Bolsa", "valor": f"{bolsa.modalidade} · {bolsa.carga_horaria_semanal}h"},
        {"rotulo": "Projeto", "valor": bolsa.projeto.titulo},
        {
            "rotulo": "Coordenador do projeto",
            "valor": bolsa.projeto.coordenador_projeto.usuario.nome,
        },
        {"rotulo": "Edital", "valor": bolsa.edital.ano_codigo},
        {
            "rotulo": "Pedido por" if do_aluno else "Desligado por",
            "valor": "Bolsista" if do_aluno else "Coordenador do projeto",
        },
        {
            "rotulo": "Pedido em" if do_aluno else "Registrado em",
            "valor": _quando(solicitacao.solicitada_em),
        },
    ]
    if solicitacao.categoria:
        linhas.append({"rotulo": "Motivo", "valor": solicitacao.get_categoria_display()})
    if do_aluno and solicitacao.decidida_em and solicitacao.decidido_por:
        linhas.append({"rotulo": "Confirmado por", "valor": solicitacao.decidido_por.nome})
    if solicitacao.cancelada_em:
        linhas.append({"rotulo": "Cancelado em", "valor": _quando(solicitacao.cancelada_em)})

    observacoes = [
        {
            "titulo": "Motivo informado" if do_aluno else "Motivo do desligamento",
            "texto": solicitacao.motivo,
        }
    ]
    if solicitacao.justificativa_decisao:
        observacoes.append(
            {"titulo": "Observação do coordenador", "texto": solicitacao.justificativa_decisao}
        )

    dados = {
        "titulo": "Comprovante de pedido de desligamento"
        if do_aluno
        else "Comprovante de desligamento",
        "protocolo": protocolo_do_desligamento(solicitacao),
        "emitido_em": timezone.localdate(),
        "linhas": linhas,
        "situacao": {"status": status, "rotulo": rotulo},
        "observacoes": observacoes,
        "rodape": RODAPE,
    }
    if do_aluno and solicitacao.declaracao_aceita_em:
        dados["declaracao"] = {
            "texto": declaracao_do_desligamento(vinculo),
            "por": aluno.nome,
            "em": _quando(solicitacao.declaracao_aceita_em),
        }
    return dados


def pdf_do_comprovante_desligamento(solicitacao):
    return pdf_de_comprovante(dados_do_comprovante_desligamento(solicitacao))
