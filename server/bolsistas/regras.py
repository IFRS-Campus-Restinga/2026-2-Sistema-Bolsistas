from django.db.models import Exists, OuterRef
from django.utils import timezone

from bolsas.models import Bolsa, StatusBolsa, fim_vigencia_efetivo
from inscricoes.models import Recurso, StatusInscricao, StatusRecurso
from selecao.models import PublicacaoResultado
from vinculo_direto.models import STATUS_ATIVOS as STATUS_CONVITE_ATIVOS

from .models import (
    ProcessoDesligamento,
    RelatorioFinal,
    SituacaoRelatorio,
    StatusSolicitacaoDesligamento,
    StatusVinculo,
    VinculoBolsista,
)

STATUS_NAO_FINALIZAVEIS = [
    StatusBolsa.SOLICITADA,
    StatusBolsa.REJEITADA,
    StatusBolsa.CANCELADA,
    StatusBolsa.ENCERRADA,
]

MOTIVO_BOLSA_ENCERRADA = "A bolsa foi encerrada e não aceita mais ações de acompanhamento."


def bolsa_aceita_acompanhamento(bolsa):
    return bolsa.status != StatusBolsa.ENCERRADA


def relatorio_do_vinculo(vinculo):
    try:
        return vinculo.relatorio_final
    except RelatorioFinal.DoesNotExist:
        return None


def _motivo_prazo(vinculo):
    """O edital precisa definir o prazo de entrega. Passado o prazo, a solicitação e o
    envio continuam permitidos, mas o relatório fica marcado como entregue fora do prazo."""
    if vinculo.bolsa.edital.data_entrega_relatorios is None:
        return "O edital não define o prazo de entrega dos relatórios."
    return ""


def fora_do_prazo(edital):
    """O prazo de entrega dos relatórios do edital já passou; usa a data do servidor."""
    prazo = edital.data_entrega_relatorios
    return prazo is not None and timezone.localdate() > prazo


def _motivo_vinculo_inativo(vinculo, de_quem):
    if vinculo.status == StatusVinculo.AGUARDANDO_TERMO:
        return f"O vínculo {de_quem} aguarda o termo de compromisso."
    return f"O vínculo {de_quem} foi desligado."


def motivo_bloqueio_lembrete_termo(vinculo, termo):
    """Por que o coordenador não pode lembrar o aluno do termo agora; vazio quando pode."""
    if vinculo.status != StatusVinculo.AGUARDANDO_TERMO:
        return "Este vínculo não está aguardando o termo."
    if termo is not None and termo.aluno_assinou:
        return "O aluno já enviou o termo assinado; falta a sua revisão."
    ultimo = vinculo.lembrete_termo_em
    if ultimo and timezone.localdate(ultimo) == timezone.localdate():
        return "Um lembrete já foi enviado hoje."
    return ""


def motivo_bloqueio_solicitacao(vinculo):
    """Por que o coordenador não pode solicitar o relatório agora; vazio quando pode."""
    if vinculo.status != StatusVinculo.ATIVO:
        return _motivo_vinculo_inativo(vinculo, "deste bolsista")
    if not bolsa_aceita_acompanhamento(vinculo.bolsa):
        return MOTIVO_BOLSA_ENCERRADA
    if relatorio_do_vinculo(vinculo):
        return "O relatório final já foi solicitado."
    return _motivo_prazo(vinculo)


def motivo_bloqueio_envio(vinculo):
    """Por que o aluno não pode enviar o relatório agora; vazio quando pode. Depois do
    desligamento o relatório final é uma das etapas de encerramento (#575)."""
    if vinculo.status == StatusVinculo.DESLIGADO:
        relatorio = relatorio_do_vinculo(vinculo)
        if relatorio is None:
            return _motivo_vinculo_inativo(vinculo, "desta bolsa")
        return "" if relatorio.aceita_envio else "O relatório final já foi aprovado."
    if vinculo.status != StatusVinculo.ATIVO:
        return _motivo_vinculo_inativo(vinculo, "desta bolsa")
    if not bolsa_aceita_acompanhamento(vinculo.bolsa):
        return MOTIVO_BOLSA_ENCERRADA

    relatorio = relatorio_do_vinculo(vinculo)
    if relatorio is None:
        return "O coordenador do projeto ainda não solicitou o relatório final."
    if not relatorio.aceita_envio:
        return "O relatório final já foi aprovado."
    return _motivo_prazo(vinculo)


def pendencias_para_finalizar(bolsa):
    """Bolsistas sem relatório final aprovado, com a situação de cada um."""
    pendentes = []
    for vinculo in bolsa.vinculos.filter(status=StatusVinculo.ATIVO).select_related(
        "aluno", "relatorio_final"
    ):
        relatorio = relatorio_do_vinculo(vinculo)
        if relatorio is None:
            pendentes.append(f"{vinculo.aluno.nome} (não solicitado)")
        elif relatorio.situacao == SituacaoRelatorio.SOLICITADO:
            pendentes.append(f"{vinculo.aluno.nome} (não enviado)")
        elif relatorio.situacao != SituacaoRelatorio.APROVADO:
            pendentes.append(f"{vinculo.aluno.nome} ({relatorio.get_situacao_display().lower()})")
    return pendentes


def _quantidade(total, singular, plural):
    return f"{total} {singular if total == 1 else plural}"


def processos_em_aberto(bolsa):
    """O que ainda está em andamento na bolsa e impede encerrá-la.

    Rascunhos de inscrição não contam: só o aluno resolve, e um rascunho abandonado
    travaria a bolsa para sempre.
    """
    abertos = []

    pendentes = bolsa.inscricoes.filter(status=StatusInscricao.PENDENTE).count()
    if pendentes:
        abertos.append(
            _quantidade(
                pendentes,
                "inscrição aguardando homologação",
                "inscrições aguardando homologação",
            )
        )

    recursos = Recurso.objects.filter(inscricao__bolsa=bolsa, status=StatusRecurso.PENDENTE).count()
    if recursos:
        abertos.append(_quantidade(recursos, "recurso sem julgamento", "recursos sem julgamento"))

    convites = bolsa.convites_vinculo_direto.filter(status__in=STATUS_CONVITE_ATIVOS).count()
    if convites:
        abertos.append(
            _quantidade(
                convites,
                "convite de vínculo direto em andamento",
                "convites de vínculo direto em andamento",
            )
        )

    tem_homologados = bolsa.inscricoes.filter(status=StatusInscricao.HOMOLOGADA).exists()
    if tem_homologados and not PublicacaoResultado.objects.filter(bolsa=bolsa).exists():
        abertos.append("seleção sem resultado publicado")

    return abertos


def motivos_bloqueio_finalizacao(bolsa):
    """Tudo o que falta resolver para finalizar a bolsa, um item por pendência."""
    if bolsa.status in STATUS_NAO_FINALIZAVEIS:
        return [
            f'Esta bolsa está com status "{bolsa.get_status_display()}" e não pode ser finalizada.'
        ]
    if not bolsa.vinculos.exclude(status=StatusVinculo.DESLIGADO).exists():
        return ["A bolsa não tem bolsistas vinculados."]

    motivos = [f"Processo em aberto: {processo}." for processo in processos_em_aberto(bolsa)]
    motivos += [
        f"Termo de compromisso de {vinculo.aluno.nome} não finalizado."
        for vinculo in bolsa.vinculos.filter(status=StatusVinculo.AGUARDANDO_TERMO).select_related(
            "aluno"
        )
    ]
    motivos += [f"Relatório final de {pendente}." for pendente in pendencias_para_finalizar(bolsa)]
    motivos += [
        f"Desligamento de {nome} com etapas de encerramento em aberto."
        for nome in desligamentos_em_encerramento(bolsa)
    ]
    return motivos


def desligamentos_em_encerramento(bolsa):
    """Bolsistas desligados cujas etapas (#575) ainda não terminaram."""
    from .encerramento import etapas

    processos = ProcessoDesligamento.objects.filter(
        solicitacao__vinculo__bolsa=bolsa,
        solicitacao__status=StatusSolicitacaoDesligamento.APROVADA,
    ).select_related("solicitacao__vinculo__aluno")
    return [
        processo.solicitacao.vinculo.aluno.nome
        for processo in processos
        if not etapas(processo)["concluido"]
    ]


def prazo_relatorio_encerrado(bolsa):
    """O prazo de entrega do edital passou; a bolsa fica vencida até ser finalizada."""
    return bolsa.status != StatusBolsa.ENCERRADA and fora_do_prazo(bolsa.edital)


def motivo_bloqueio_finalizacao(bolsa):
    """Por que a bolsa ainda não pode ser finalizada, em uma frase (para o endpoint); vazio
    quando pode. Usa a mesma regra da lista de `motivos_bloqueio_finalizacao`."""
    return " ".join(motivos_bloqueio_finalizacao(bolsa))


STATUS_BOLSA_EM_ANDAMENTO = [StatusBolsa.ABERTA, StatusBolsa.EM_SELECAO, StatusBolsa.PREENCHIDA]


def _rotulo_bolsa(bolsa):
    return f'{bolsa.modalidade} {bolsa.carga_horaria_semanal}h do projeto "{bolsa.projeto.titulo}"'


def bolsas_vencidas(bolsas, hoje=None):
    """Bolsas em andamento vencidas e não finalizadas, com o texto da pendência: a vigência
    terminou, ou o prazo dos relatórios passou com bolsista ativo."""
    hoje = hoje or timezone.localdate()
    bolsas = (
        bolsas.filter(status__in=STATUS_BOLSA_EM_ANDAMENTO)
        .select_related("projeto", "edital")
        .annotate(
            tem_bolsista_ativo=Exists(
                VinculoBolsista.objects.filter(bolsa=OuterRef("pk"), status=StatusVinculo.ATIVO)
            )
        )
        .order_by(fim_vigencia_efetivo(), "id")
    )
    vencidas = []
    for bolsa in bolsas:
        fim = bolsa.fim_vigencia
        prazo = bolsa.edital.data_entrega_relatorios
        if fim is not None and fim < hoje:
            vencidas.append(
                (
                    bolsa,
                    f"A bolsa {_rotulo_bolsa(bolsa)} venceu em {fim:%d/%m/%Y} e não foi finalizada.",
                )
            )
        elif prazo is not None and prazo < hoje and bolsa.tem_bolsista_ativo:
            # Combinado: passou o prazo do relatório, a bolsa fica vencida até ser finalizada.
            vencidas.append(
                (
                    bolsa,
                    f"O prazo dos relatórios finais da bolsa {_rotulo_bolsa(bolsa)} terminou em "
                    f"{prazo:%d/%m/%Y} e a bolsa não foi finalizada.",
                )
            )
    return vencidas


def pendencias_do_coordenador(usuario):
    """O que o coordenador de projeto precisa resolver, em qualquer projeto dele, antes de
    solicitar uma nova bolsa; vazio quando pode. A coordenação de área pode liberar cada
    pendência com justificativa (#576)."""
    from frequencias.regras import frequencia_pendente
    from frequencias.services import frequencias_indexadas, meses_do_vinculo

    from .encerramento import etapas

    hoje = timezone.localdate()
    do_coordenador = {"projeto__coordenador_projeto__usuario": usuario}
    pendencias = [
        texto for _, texto in bolsas_vencidas(Bolsa.objects.filter(**do_coordenador), hoje)
    ]

    vinculos = list(
        VinculoBolsista.objects.filter(
            bolsa__projeto__coordenador_projeto__usuario=usuario,
            status__in=[StatusVinculo.ATIVO, StatusVinculo.DESLIGADO],
        )
        .exclude(bolsa__status=StatusBolsa.ENCERRADA)
        .select_related("aluno", "bolsa__projeto", "bolsa__edital")
        .order_by("aluno__nome", "id")
    )
    liberados = set(
        VinculoBolsista.objects.filter(
            pk__in=[vinculo.pk for vinculo in vinculos], liberacoes__tipo="RELATORIO"
        ).values_list("pk", flat=True)
    )
    relatorios = {
        relatorio.vinculo_id: relatorio
        for relatorio in RelatorioFinal.objects.filter(vinculo__in=vinculos)
    }
    for vinculo in vinculos:
        relatorio = relatorios.get(vinculo.pk)
        if relatorio is None or vinculo.pk in liberados:
            continue
        projeto = f'(projeto "{vinculo.bolsa.projeto.titulo}")'
        if relatorio.situacao == SituacaoRelatorio.AGUARDANDO_AVALIACAO:
            pendencias.append(
                f"O relatório final de {vinculo.aluno.nome} {projeto} aguarda seu parecer."
            )
        elif vinculo.status == StatusVinculo.DESLIGADO and relatorio.aceita_envio:
            pendencias.append(
                f"O relatório final de {vinculo.aluno.nome} (desligado) {projeto} não foi enviado."
            )

    processos = ProcessoDesligamento.objects.filter(
        solicitacao__vinculo__in=vinculos,
        solicitacao__status=StatusSolicitacaoDesligamento.APROVADA,
    ).select_related("solicitacao__vinculo__aluno")
    for processo in processos:
        if etapas(processo)["termo"] in ("ALUNO", "COORDENADOR"):
            pendencias.append(
                f"O termo de desligamento de {processo.solicitacao.vinculo.aluno.nome} "
                "não foi finalizado."
            )

    frequencias = frequencias_indexadas(vinculos)
    for vinculo in vinculos:
        meses = [
            mes
            for mes in meses_do_vinculo(vinculo, hoje)
            if frequencia_pendente(vinculo, mes, frequencias.get((vinculo.id, mes)), hoje)
        ]
        if meses:
            rotulo = ", ".join(f"{mes:%m/%Y}" for mes in meses)
            pendencias.append(
                f"A frequência de {vinculo.aluno.nome} não foi lançada depois do prazo ({rotulo})."
            )
    return pendencias
