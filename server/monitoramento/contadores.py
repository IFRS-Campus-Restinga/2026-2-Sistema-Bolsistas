"""Contadores de pendências exibidos ao lado dos itens da sidebar, por perfil.

As chaves são os ids das tabs do frontend; cada contagem usa o mesmo filtro da tela
correspondente, para o número bater com o que a tela mostra.
"""

from accounts.models import Aluno, Usuario
from bolsas.models import Bolsa, StatusBolsa, TipoBolsa
from bolsistas.models import (
    DocumentoCancelamento,
    RelatorioFinal,
    SituacaoRelatorio,
    SolicitacaoDesligamento,
    StatusCancelamento,
    StatusSolicitacaoDesligamento,
    StatusVinculo,
)
from dados_bancarios.models import DadosBancarios
from dados_bancarios.serializers import identificacao_completa
from inscricoes.models import Inscricao, Recurso, StatusInscricao, StatusRecurso
from vinculo_direto.models import ConviteVinculoDireto, StatusConvite


def _aluno(usuario):
    perfil = Aluno.objects.filter(usuario=usuario).first()
    dados = DadosBancarios.objects.filter(aluno__usuario=usuario).first()
    return {
        # Convites que esperam o aluno: responder ou enviar (ou reenviar) a documentação.
        "convites": ConviteVinculoDireto.objects.filter(
            aluno=usuario,
            status__in=[StatusConvite.PENDENTE, StatusConvite.EM_PREENCHIMENTO],
        ).count(),
        # Meu cadastro: 1 enquanto a parte estiver incompleta (é exigida para ser indicado).
        "identificacao": int(not (perfil and identificacao_completa(perfil))),
        "dados-bancarios": int(not (dados and dados.banco and dados.comprovante)),
    }


# Mesmas bolsas listadas em Seleção de candidatos.
STATUS_BOLSA_EM_SELECAO = [StatusBolsa.ABERTA, StatusBolsa.EM_SELECAO]


def _coordenador_projeto(usuario):
    do_coordenador = {"bolsa__projeto__coordenador_projeto__usuario": usuario}
    inscricoes = Inscricao.objects.filter(
        status=StatusInscricao.PENDENTE,
        bolsa__status__in=STATUS_BOLSA_EM_SELECAO,
        **do_coordenador,
    )
    recursos = Recurso.objects.filter(
        status=StatusRecurso.PENDENTE,
        inscricao__bolsa__projeto__coordenador_projeto__usuario=usuario,
        inscricao__bolsa__status__in=STATUS_BOLSA_EM_SELECAO,
    )
    return {
        "selecao": inscricoes.count() + recursos.count(),
        "convites": ConviteVinculoDireto.objects.filter(
            status=StatusConvite.ENVIADO, **do_coordenador
        ).count(),
        "finalizacao": RelatorioFinal.objects.filter(
            situacao=SituacaoRelatorio.AGUARDANDO_AVALIACAO,
            vinculo__status=StatusVinculo.ATIVO,
            vinculo__bolsa__projeto__coordenador_projeto__usuario=usuario,
        ).count(),
    }


def contadores_da_area(usuario, bolsas=None):
    tipos = [usuario.perfil_coordenador_area.tipo_area, TipoBolsa.INDISSOCIAVEL]
    if bolsas is None:
        bolsas = Bolsa.objects.all()
    da_area = {"vinculo__bolsa__coordenador_area__usuario": usuario}
    desligamentos = SolicitacaoDesligamento.objects.filter(
        status=StatusSolicitacaoDesligamento.APROVADA,
        ciencia_area_em__isnull=True,
        vinculo__bolsa__in=bolsas,
        **da_area,
    )
    # Documentos de cancelamento aguardando a avaliação da área (#575).
    cancelamentos = DocumentoCancelamento.objects.filter(
        status=StatusCancelamento.PENDENTE,
        processo__solicitacao__vinculo__bolsa__coordenador_area__usuario=usuario,
        processo__solicitacao__vinculo__bolsa__in=bolsas,
    )
    return {
        "solicitacoes": bolsas.filter(tipo__in=tipos, status=StatusBolsa.SOLICITADA).count(),
        "movimentacoes": desligamentos.count()
        + cancelamentos.count()
        + ConviteVinculoDireto.objects.filter(
            status=StatusConvite.APROVADO,
            ciencia_area_em__isnull=True,
            bolsa__coordenador_area__usuario=usuario,
            bolsa__in=bolsas,
        ).count(),
        "finalizacao": bolsas.filter(
            tipo__in=tipos,
            status=StatusBolsa.ENCERRADA,
            finalizada_em__isnull=False,
            ciencia_finalizacao_em__isnull=True,
        ).count(),
    }


CONTADORES_POR_PERFIL = {
    Usuario.Role.ALUNO: _aluno,
    Usuario.Role.COORDENADOR_PROJETO: _coordenador_projeto,
    Usuario.Role.COORDENADOR_AREA: contadores_da_area,
}


def contadores_do_menu(usuario):
    calcular = CONTADORES_POR_PERFIL.get(usuario.role)
    return calcular(usuario) if calcular else {}
