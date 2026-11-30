from datetime import date

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from bolsas.models import Bolsa, StatusBolsa, TipoBolsa
from bolsistas.comprovantes import protocolo_do_desligamento
from bolsistas.encerramento import etapas
from bolsistas.models import (
    OrigemDesligamento,
    ProcessoDesligamento,
    SituacaoRelatorio,
    SolicitacaoDesligamento,
    StatusSolicitacaoDesligamento,
    StatusVinculo,
    VinculoBolsista,
)
from bolsistas.regras import bolsas_vencidas, relatorio_do_vinculo
from editais.models import Edital

from .comprovantes import declaracao_texto, situacao_do_prazo
from .models import Frequencia, SolicitacaoFrequencia, TipoLiberacao
from .regras import (
    SituacaoNaArea,
    frequencia_pendente,
    meses_do_vinculo,
    motivo_bloqueio_lancamento,
    prazo_do_mes,
    prazo_vencido,
    situacao_na_area,
    status_do_mes,
)
from .serializers import FrequenciaSerializer, representar_mes


def vinculos_da_area(usuario):
    area = usuario.perfil_coordenador_area.tipo_area
    return VinculoBolsista.objects.filter(
        bolsa__tipo__in=[area, TipoBolsa.INDISSOCIAVEL]
    ).select_related(
        "aluno",
        "bolsa__edital",
        "bolsa__projeto__coordenador_projeto__usuario",
    )


def frequencias_indexadas(vinculos):
    """Frequências vigentes dos vínculos, por (vínculo, mês), em uma consulta só."""
    frequencias = Frequencia.objects.filter(vinculo__in=vinculos).select_related(
        "lancada_por",
        "autorizacao_area_por",
        "vinculo__aluno__perfil_aluno",
        "vinculo__bolsa__projeto",
    )
    return {(f.vinculo_id, f.mes_referencia): f for f in frequencias}


def solicitacoes_abertas_indexadas(vinculos):
    solicitacoes = SolicitacaoFrequencia.objects.filter(
        vinculo__in=vinculos, atendida_em__isnull=True
    ).select_related("solicitante")
    return {(s.vinculo_id, s.mes_referencia): s for s in solicitacoes}


def _formatar_data(data):
    return data.isoformat() if data else None


def _bolsa_resumida(bolsa):
    return {
        "modalidade": bolsa.modalidade,
        "carga_horaria_semanal": bolsa.carga_horaria_semanal,
        "valor_mensal": f"{bolsa.valor_mensal:.2f}",
    }


def editais_da_area(usuario):
    """Editais com bolsistas na área, para o filtro da tela de frequências."""
    return (
        Edital.objects.filter(bolsas__vinculos__in=vinculos_da_area(usuario))
        .distinct()
        .order_by("-id")
    )


def frequencias_da_area(usuario, edital_id, mes, hoje=None):
    """Situação de cada bolsista da área num edital e mês, com o lançamento e o comprovante."""
    hoje = hoje or timezone.localdate()
    vinculos = [
        vinculo
        for vinculo in vinculos_da_area(usuario)
        .filter(bolsa__edital_id=edital_id)
        .select_related("aluno__perfil_aluno")
        .order_by("bolsa__projeto__titulo", "aluno__nome")
        if mes in meses_do_vinculo(vinculo, hoje)
    ]
    frequencias = frequencias_indexadas(vinculos)
    solicitacoes = solicitacoes_abertas_indexadas(vinculos)
    linhas = []
    for vinculo in vinculos:
        frequencia = frequencias.get((vinculo.id, mes))
        solicitacao = solicitacoes.get((vinculo.id, mes))
        perfil = getattr(vinculo.aluno, "perfil_aluno", None)
        situacao = situacao_na_area(vinculo, mes, frequencia, solicitacao, hoje)
        linhas.append(
            {
                "vinculo_id": vinculo.id,
                "aluno_nome": vinculo.aluno.nome,
                "aluno_matricula": (perfil.matricula if perfil else "") or "",
                "projeto_titulo": vinculo.bolsa.projeto.titulo,
                "coordenador_projeto_nome": vinculo.bolsa.projeto.coordenador_projeto.usuario.nome,
                "bolsa": _bolsa_resumida(vinculo.bolsa),
                "mes_referencia": representar_mes(mes),
                "prazo": _formatar_data(prazo_do_mes(vinculo.bolsa.edital, mes)),
                "situacao": situacao,
                "situacao_display": SituacaoNaArea.ROTULOS[situacao],
                "solicitada_em": solicitacao.criada_em if solicitacao else None,
                "frequencia": FrequenciaSerializer(frequencia).data if frequencia else None,
            }
        )
    return linhas


COLUNAS_DA_AREA = [
    ("Edital", 12),
    ("Mês", 10),
    ("Bolsista", 30),
    ("Matrícula", 14),
    ("Projeto", 36),
    ("Coordenador do projeto", 28),
    ("Bolsa", 14),
    ("Valor mensal", 14),
    ("Situação", 26),
    ("Pagamento", 22),
    ("Prazo", 12),
    ("Lançada em", 18),
    ("Lançada por", 26),
    ("Protocolo", 18),
    ("Observação de prazo", 48),
]


def planilha_da_area(edital, mes, linhas):
    """Extrato da situação dos bolsistas da área num edital e mês, para o Excel."""
    planilha = Workbook()
    aba = planilha.active
    aba.title = f"Frequências {mes:%m-%Y}"
    aba.append([titulo for titulo, _ in COLUNAS_DA_AREA])
    for celula in aba[1]:
        celula.font = Font(bold=True)
    for indice, (_, largura) in enumerate(COLUNAS_DA_AREA, start=1):
        aba.column_dimensions[get_column_letter(indice)].width = largura

    pagamentos = {"AUTORIZADO": "Autorizado", "NEGADO": "Não autorizado"}
    for linha in linhas:
        frequencia = linha["frequencia"]
        registro = Frequencia.objects.get(pk=frequencia["id"]) if frequencia else None
        aba.append(
            [
                edital.ano_codigo,
                f"{mes:%m/%Y}",
                linha["aluno_nome"],
                linha["aluno_matricula"],
                linha["projeto_titulo"],
                linha["coordenador_projeto_nome"],
                f"{linha['bolsa']['modalidade']} {linha['bolsa']['carga_horaria_semanal']}h",
                float(linha["bolsa"]["valor_mensal"]),
                linha["situacao_display"],
                (
                    pagamentos.get(frequencia["status_pagamento"], "Aguardando autorização")
                    if frequencia
                    else ""
                ),
                date.fromisoformat(linha["prazo"]) if linha["prazo"] else None,
                (
                    timezone.localtime(registro.lancada_em).replace(tzinfo=None)
                    if registro
                    else None
                ),
                frequencia["lancada_por_nome"] if frequencia else "",
                frequencia["protocolo"] if frequencia else "",
                situacao_do_prazo(registro) if registro else "",
            ]
        )
        aba.cell(row=aba.max_row, column=8).number_format = '"R$" #,##0.00'
        aba.cell(row=aba.max_row, column=11).number_format = "dd/mm/yyyy"
        aba.cell(row=aba.max_row, column=12).number_format = "dd/mm/yyyy hh:mm"

    aba.freeze_panes = "A2"
    aba.auto_filter.ref = aba.dimensions
    return planilha


def _relatorio_pendente(vinculo, hoje):
    """Relatório final pendente; None quando em dia ou liberado pela área (#576). Conta o
    relatório sem parecer, o do bolsista desligado não enviado e o do ativo não enviado
    depois do prazo do edital."""
    if vinculo.liberacoes.filter(tipo=TipoLiberacao.RELATORIO).exists():
        return None
    relatorio = relatorio_do_vinculo(vinculo)
    prazo = vinculo.bolsa.edital.data_entrega_relatorios
    base = {
        "vinculo_id": vinculo.id,
        "aluno_nome": vinculo.aluno.nome,
        "prazo": _formatar_data(prazo) if prazo else None,
    }
    if relatorio is not None and relatorio.situacao == SituacaoRelatorio.AGUARDANDO_AVALIACAO:
        return {
            **base,
            "situacao": relatorio.situacao,
            "situacao_display": "Enviado, aguarda o parecer do coordenador",
        }
    if vinculo.status == StatusVinculo.DESLIGADO:
        if relatorio is not None and relatorio.aceita_envio:
            return {
                **base,
                "situacao": "DESLIGADO_NAO_ENVIADO",
                "situacao_display": "Bolsista desligado(a) não enviou",
            }
        return None
    if vinculo.status != StatusVinculo.ATIVO or prazo is None or hoje <= prazo:
        return None
    if relatorio is None:
        situacao, rotulo = "NAO_SOLICITADO", "Não solicitado"
    elif relatorio.situacao == SituacaoRelatorio.SOLICITADO:
        situacao, rotulo = relatorio.situacao, "Não enviado"
    else:
        return None
    return {
        "vinculo_id": vinculo.id,
        "aluno_nome": vinculo.aluno.nome,
        "situacao": situacao,
        "situacao_display": rotulo,
        "prazo": _formatar_data(prazo),
    }


# Pedido de desligamento sem confirmação do coordenador há mais que isto vira pendência.
DIAS_PARA_COBRAR_DESLIGAMENTO = 3


def _desligamentos_parados(vinculos, hoje):
    """Pedidos do bolsista aguardando o coordenador há mais de DIAS_PARA_COBRAR_DESLIGAMENTO."""
    pedidos = SolicitacaoDesligamento.objects.filter(
        vinculo__in=vinculos,
        origem=OrigemDesligamento.ALUNO,
        status=StatusSolicitacaoDesligamento.PENDENTE,
    )
    parados = {}
    for pedido in pedidos:
        dias = (hoje - timezone.localtime(pedido.solicitada_em).date()).days
        if dias > DIAS_PARA_COBRAR_DESLIGAMENTO:
            parados[pedido.vinculo_id] = {
                "id": pedido.pk,
                "protocolo": protocolo_do_desligamento(pedido),
                "aluno_nome": next(v.aluno.nome for v in vinculos if v.id == pedido.vinculo_id),
                "solicitada_em": pedido.solicitada_em,
                "dias": dias,
            }
    return parados


def pendencias_da_area(usuario, hoje=None):
    """Frequências e relatórios em atraso, agrupados por bolsa e coordenador (US58)."""
    hoje = hoje or timezone.localdate()
    vinculos = list(
        vinculos_da_area(usuario)
        .exclude(bolsa__status=StatusBolsa.ENCERRADA)
        .select_related("relatorio_final")
        .order_by("bolsa__projeto__coordenador_projeto__usuario__nome", "bolsa__projeto__titulo")
    )
    frequencias = frequencias_indexadas(vinculos)
    solicitacoes = solicitacoes_abertas_indexadas(vinculos)
    desligamentos = _desligamentos_parados(vinculos, hoje)
    grupos = {}

    for vinculo in vinculos:
        bolsa = vinculo.bolsa
        pendentes = [
            mes
            for mes in meses_do_vinculo(vinculo, hoje)
            if frequencia_pendente(vinculo, mes, frequencias.get((vinculo.id, mes)), hoje)
        ]
        relatorio = _relatorio_pendente(vinculo, hoje)
        desligamento = desligamentos.get(vinculo.id)
        if not pendentes and relatorio is None and desligamento is None:
            continue

        grupo = grupos.setdefault(
            bolsa.id,
            {
                "bolsa_id": bolsa.id,
                "projeto_titulo": bolsa.projeto.titulo,
                "coordenador_projeto_nome": bolsa.projeto.coordenador_projeto.usuario.nome,
                "edital_ano_codigo": bolsa.edital.ano_codigo,
                "tipo_display": bolsa.get_tipo_display(),
                "frequencias": [],
                "relatorios": [],
                "desligamentos": [],
            },
        )
        for mes in pendentes:
            solicitacao = solicitacoes.get((vinculo.id, mes))
            grupo["frequencias"].append(
                {
                    "vinculo_id": vinculo.id,
                    "aluno_nome": vinculo.aluno.nome,
                    "mes_referencia": representar_mes(mes),
                    "prazo": _formatar_data(prazo_do_mes(bolsa.edital, mes)),
                    "solicitada_em": solicitacao.criada_em if solicitacao else None,
                    "lida_em": solicitacao.lida_em if solicitacao else None,
                }
            )
        if relatorio:
            grupo["relatorios"].append(relatorio)
        if desligamento:
            grupo["desligamentos"].append(desligamento)

    return list(grupos.values())


def pendencias_por_tipo(usuario, hoje=None):
    """Pendências da área agrupadas por tipo, como na tela (CA4): frequências não lançadas,
    termos de compromisso pendentes, relatórios finais atrasados e pedidos de desligamento
    parados com o coordenador. Cada item traz o projeto e o coordenador."""
    hoje = hoje or timezone.localdate()
    tipos = {
        "frequencias": [],
        "termos": [],
        "relatorios": [],
        "termos_desligamento": [],
        "bolsas_vencidas": [],
        "desligamentos": [],
    }
    for grupo in pendencias_da_area(usuario, hoje):
        projeto = {
            "bolsa_id": grupo["bolsa_id"],
            "projeto_titulo": grupo["projeto_titulo"],
            "coordenador_projeto_nome": grupo["coordenador_projeto_nome"],
        }
        for tipo in ("frequencias", "relatorios", "desligamentos"):
            tipos[tipo].extend({**item, **projeto} for item in grupo[tipo])

    aguardando = (
        vinculos_da_area(usuario)
        .filter(status=StatusVinculo.AGUARDANDO_TERMO)
        .exclude(bolsa__status=StatusBolsa.ENCERRADA)
        .select_related("termo_compromisso")
        .order_by("criado_em")
    )
    for vinculo in aguardando:
        termo = getattr(vinculo, "termo_compromisso", None)
        enviado = bool(termo and termo.aluno_assinou)
        tipos["termos"].append(
            {
                "vinculo_id": vinculo.id,
                "aluno_nome": vinculo.aluno.nome,
                "bolsa_id": vinculo.bolsa_id,
                "projeto_titulo": vinculo.bolsa.projeto.titulo,
                "coordenador_projeto_nome": vinculo.bolsa.projeto.coordenador_projeto.usuario.nome,
                "situacao": "A_REVISAR" if enviado else "NAO_ENVIADO",
                "situacao_display": (
                    "Enviado, aguardando o coordenador" if enviado else "Não enviado pelo bolsista"
                ),
                "desde": vinculo.criado_em,
            }
        )

    # Termos de desligamento não finalizados (#575), salvo os liberados.
    processos = ProcessoDesligamento.objects.filter(
        solicitacao__vinculo__in=vinculos_da_area(usuario),
        solicitacao__status=StatusSolicitacaoDesligamento.APROVADA,
    ).select_related(
        "solicitacao__vinculo__aluno",
        "solicitacao__vinculo__bolsa__projeto__coordenador_projeto__usuario",
    )
    for processo in processos:
        etapa = etapas(processo)["termo"]
        if etapa not in ("ALUNO", "COORDENADOR"):
            continue
        vinculo = processo.solicitacao.vinculo
        tipos["termos_desligamento"].append(
            {
                "solicitacao_id": processo.solicitacao_id,
                "vinculo_id": vinculo.id,
                "aluno_nome": vinculo.aluno.nome,
                "bolsa_id": vinculo.bolsa_id,
                "projeto_titulo": vinculo.bolsa.projeto.titulo,
                "coordenador_projeto_nome": vinculo.bolsa.projeto.coordenador_projeto.usuario.nome,
                "protocolo": protocolo_do_desligamento(processo.solicitacao),
                "situacao_display": (
                    "Aguardando o bolsista" if etapa == "ALUNO" else "Aguardando o coordenador"
                ),
            }
        )

    area = usuario.perfil_coordenador_area.tipo_area
    for bolsa, texto in bolsas_vencidas(
        Bolsa.objects.filter(tipo__in=[area, TipoBolsa.INDISSOCIAVEL]), hoje
    ):
        tipos["bolsas_vencidas"].append(
            {
                "bolsa_id": bolsa.id,
                "bolsa_rotulo": f"{bolsa.modalidade} · {bolsa.carga_horaria_semanal}h",
                "projeto_titulo": bolsa.projeto.titulo,
                "coordenador_projeto_nome": bolsa.projeto.coordenador_projeto.usuario.nome,
                "situacao_display": texto,
            }
        )
    return tipos


def mes_do_coordenador(vinculo, mes, frequencia, solicitacao, hoje=None):
    """Linha do formulário de frequência do coordenador do projeto para um mês."""
    motivo = motivo_bloqueio_lancamento(vinculo, mes, frequencia, hoje)
    return {
        "vinculo_id": vinculo.id,
        "aluno_nome": vinculo.aluno.nome,
        "aluno_email": vinculo.aluno.email,
        "status_vinculo": vinculo.status,
        "projeto_titulo": vinculo.bolsa.projeto.titulo,
        "edital_ano_codigo": vinculo.bolsa.edital.ano_codigo,
        "bolsa_tipo_display": vinculo.bolsa.get_tipo_display(),
        "mes_referencia": representar_mes(mes),
        "prazo": _formatar_data(prazo_do_mes(vinculo.bolsa.edital, mes)),
        "status": status_do_mes(frequencia),
        "pendente": frequencia_pendente(vinculo, mes, frequencia, hoje),
        "frequencia": FrequenciaSerializer(frequencia).data if frequencia else None,
        "solicitada_em": solicitacao.criada_em if solicitacao else None,
        "bolsa": _bolsa_resumida(vinculo.bolsa),
        "fora_do_prazo": prazo_vencido(vinculo.bolsa.edital, mes, hoje),
        "declaracoes": {
            "cumprida": declaracao_texto(vinculo, mes, True),
            "nao_cumprida": declaracao_texto(vinculo, mes, False),
        },
        "pode_lancar": not motivo,
        "motivo_bloqueio": motivo,
    }


def historico_do_aluno(usuario, hoje=None):
    """Mês a mês de cada bolsa do aluno, com as observações e os pareceres (US60)."""
    hoje = hoje or timezone.localdate()
    vinculos = list(
        VinculoBolsista.objects.filter(aluno=usuario)
        .select_related(
            "bolsa__edital",
            "bolsa__projeto__coordenador_projeto__usuario",
            "relatorio_final",
        )
        .order_by("-criado_em", "-id")
    )
    frequencias = frequencias_indexadas(vinculos)
    historico = []

    for vinculo in vinculos:
        meses = []
        for mes in reversed(meses_do_vinculo(vinculo, hoje)):
            frequencia = frequencias.get((vinculo.id, mes))
            status = status_do_mes(frequencia)
            meses.append(
                {
                    "mes_referencia": representar_mes(mes),
                    "status": status,
                    "status_display": status.label,
                    "observacoes": frequencia.observacoes if frequencia else "",
                    "lancada_em": frequencia.lancada_em if frequencia else None,
                    "fora_do_prazo": bool(frequencia and frequencia.fora_do_prazo),
                    "status_pagamento": frequencia.status_pagamento if frequencia else None,
                    "status_pagamento_display": (
                        frequencia.get_status_pagamento_display() if frequencia else ""
                    ),
                    "justificativa_pagamento": (
                        frequencia.justificativa_pagamento if frequencia else ""
                    ),
                    "aguarda_area": bool(frequencia and frequencia.aguarda_area),
                    "frequencia_id": frequencia.id if frequencia else None,
                    "comprovante": (
                        FrequenciaSerializer(frequencia).data["comprovante"]
                        if frequencia and not frequencia.aguarda_area
                        else None
                    ),
                }
            )
        relatorio = relatorio_do_vinculo(vinculo)
        historico.append(
            {
                "vinculo_id": vinculo.id,
                "status_vinculo": vinculo.status,
                "projeto_titulo": vinculo.bolsa.projeto.titulo,
                "coordenador_nome": vinculo.bolsa.projeto.coordenador_projeto.usuario.nome,
                "edital_ano_codigo": vinculo.bolsa.edital.ano_codigo,
                "edital_nome": vinculo.bolsa.edital.nome,
                "valor_mensal": f"{vinculo.bolsa.valor_mensal:.2f}",
                "dia_limite_frequencia": vinculo.bolsa.edital.dia_limite_frequencia,
                "relatorio": (
                    {
                        "situacao": relatorio.situacao,
                        "situacao_display": relatorio.get_situacao_display(),
                        "justificativa": relatorio.justificativa,
                    }
                    if relatorio
                    else None
                ),
                "meses": meses,
            }
        )
    return historico


COLUNAS_EXPORTACAO = [
    ("Projeto", 36),
    ("Edital", 12),
    ("Bolsista", 30),
    ("E-mail", 30),
    ("Vínculo", 12),
    ("Mês", 10),
    ("Frequência", 16),
    ("Prazo de lançamento", 18),
    ("Lançada em", 18),
    ("Fora do prazo", 13),
    ("Observações", 40),
    ("Pagamento", 13),
    ("Justificativa do pagamento", 40),
    ("Relatório final", 22),
]


def planilha_de_acompanhamento(vinculos, hoje=None):
    """Planilha com a frequência e os status de cada bolsista, mês a mês (US59)."""
    hoje = hoje or timezone.localdate()
    vinculos = list(vinculos)
    frequencias = frequencias_indexadas(vinculos)

    planilha = Workbook()
    aba = planilha.active
    aba.title = "Acompanhamento"
    aba.append([titulo for titulo, _ in COLUNAS_EXPORTACAO])
    for celula in aba[1]:
        celula.font = Font(bold=True)
    for indice, (_, largura) in enumerate(COLUNAS_EXPORTACAO, start=1):
        aba.column_dimensions[get_column_letter(indice)].width = largura

    for vinculo in vinculos:
        relatorio = relatorio_do_vinculo(vinculo)
        situacao_relatorio = relatorio.get_situacao_display() if relatorio else "Não solicitado"
        for mes in meses_do_vinculo(vinculo, hoje):
            frequencia = frequencias.get((vinculo.id, mes))
            aba.append(
                [
                    vinculo.bolsa.projeto.titulo,
                    vinculo.bolsa.edital.ano_codigo,
                    vinculo.aluno.nome,
                    vinculo.aluno.email or "",
                    vinculo.get_status_display(),
                    f"{mes:%m/%Y}",
                    status_do_mes(frequencia).label,
                    prazo_do_mes(vinculo.bolsa.edital, mes),
                    (
                        timezone.localtime(frequencia.lancada_em).replace(tzinfo=None)
                        if frequencia
                        else None
                    ),
                    ("Sim" if frequencia.fora_do_prazo else "Não") if frequencia else "",
                    frequencia.observacoes if frequencia else "",
                    frequencia.get_status_pagamento_display() if frequencia else "",
                    frequencia.justificativa_pagamento if frequencia else "",
                    situacao_relatorio,
                ]
            )
            aba.cell(row=aba.max_row, column=8).number_format = "dd/mm/yyyy"
            aba.cell(row=aba.max_row, column=9).number_format = "dd/mm/yyyy hh:mm"

    aba.freeze_panes = "A2"
    aba.auto_filter.ref = aba.dimensions
    return planilha
