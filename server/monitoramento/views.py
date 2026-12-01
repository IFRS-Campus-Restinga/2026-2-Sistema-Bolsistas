from collections import Counter
from re import fullmatch

from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Usuario
from accounts.permissions import IsAdministrador, IsAluno, IsCoordenadorArea, IsCoordenadorProjeto
from auditoria.models import LogAuditoria
from auditoria.serializers import LogAuditoriaSerializer
from bolsas.models import Bolsa, StatusBolsa, TipoBolsa
from editais.models import Edital
from inscricoes.models import Inscricao, Recurso, StatusInscricao, StatusRecurso
from projetos.models import Projeto
from selecao.models import IndicacaoBolsista, ResultadoInscricao, SituacaoClassificacao
from vinculo_direto.models import ConviteVinculoDireto, StatusConvite

from .contadores import contadores_do_menu
from .paineis import (
    painel_da_area,
    painel_do_admin,
    painel_do_aluno,
    painel_do_coordenador_projeto,
)


class ContadoresMenuView(APIView):
    """Pendências do usuário logado por tab da sidebar ({id_da_tab: quantidade})."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(contadores_do_menu(request.user))


def _ano_do_filtro(request):
    ano = request.query_params.get("ano", "").strip()
    if ano and not fullmatch(r"[0-9]{4}", ano):
        raise ValidationError({"ano": "Informe o ano com quatro dígitos."})
    return ano or None


def _anos_dos_editais():
    codigos = Edital.objects.values_list("ano_codigo", flat=True)
    return sorted(
        {codigo[:4] for codigo in codigos if fullmatch(r"[0-9]{4}", codigo[:4])}, reverse=True
    )


class PainelAreaView(APIView):
    """Início do coordenador de área: indicadores, pendências e próximos prazos (US92)."""

    permission_classes = [IsAuthenticated, IsCoordenadorArea]

    def get(self, request):
        ano = _ano_do_filtro(request)
        editais = Edital.objects.filter(ano_codigo__startswith=f"{ano}-") if ano else None
        return Response(
            {**painel_da_area(request.user, editais=editais), "anos": _anos_dos_editais()}
        )


class PainelCoordenadorProjetoView(APIView):
    """Início do coordenador de projeto: indicadores, pendências e agenda (US92)."""

    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]

    def get(self, request):
        return Response(painel_do_coordenador_projeto(request.user))


class PainelAlunoView(APIView):
    """Início do aluno: indicadores, minha bolsa e próximos passos (US92)."""

    permission_classes = [IsAuthenticated, IsAluno]

    def get(self, request):
        return Response(painel_do_aluno(request.user))


class MonitoramentoGlobalView(APIView):
    permission_classes = [IsAuthenticated, IsAdministrador]

    def get(self, request):
        editais_ativos = list(
            Edital.objects.filter(
                status=Edital.Status.EM_VIGOR,
            ).order_by("ano_codigo")
        )

        projetos_cadastrados = list(
            Projeto.objects.select_related("coordenador_projeto__usuario").order_by("titulo")
        )

        usuarios_ativos = list(Usuario.objects.filter(is_active=True).order_by("nome"))
        usuarios_inativos = list(Usuario.objects.filter(is_active=False).order_by("nome"))

        bolsas_ativas = list(
            Bolsa.objects.filter(
                status__in=[
                    StatusBolsa.ABERTA,
                    StatusBolsa.EM_SELECAO,
                ]
            )
            .select_related("projeto", "edital")
            .order_by("projeto__titulo")
        )

        inscricoes_ativas = list(
            Inscricao.objects.filter(
                status=StatusInscricao.HOMOLOGADA,
            )
            .select_related("aluno", "bolsa__projeto", "bolsa__edital")
            .order_by("aluno__nome")
        )

        inscricoes_encerradas = list(
            Inscricao.objects.filter(
                status__in=[
                    StatusInscricao.CANCELADA,
                    StatusInscricao.INDEFERIDA,
                ]
            )
            .select_related("aluno", "bolsa__projeto", "bolsa__edital")
            .order_by("aluno__nome")
        )

        return Response(
            {
                "totais": {
                    "editais_ativos": len(editais_ativos),
                    "projetos_cadastrados": len(projetos_cadastrados),
                    "usuarios_ativos": len(usuarios_ativos),
                    "usuarios_inativos": len(usuarios_inativos),
                    "bolsas_ativas": len(bolsas_ativas),
                    "inscricoes_ativas": len(inscricoes_ativas),
                    "inscricoes_encerradas": len(inscricoes_encerradas),
                },
                "detalhes": {
                    "editais_ativos": [
                        {
                            "nome": edital.nome,
                            "ano_codigo": edital.ano_codigo,
                            "status": edital.status,
                        }
                        for edital in editais_ativos
                    ],
                    "projetos_cadastrados": [
                        {
                            "titulo": projeto.titulo,
                            "coordenador": projeto.coordenador_projeto.usuario.nome,
                            "status": projeto.status,
                        }
                        for projeto in projetos_cadastrados
                    ],
                    "usuarios_ativos": [
                        {
                            "nome": usuario.nome,
                            "email": usuario.email,
                            "perfil": usuario.get_role_display(),
                            "status": "ATIVO",
                        }
                        for usuario in usuarios_ativos
                    ],
                    "usuarios_inativos": [
                        {
                            "nome": usuario.nome,
                            "email": usuario.email,
                            "perfil": usuario.get_role_display(),
                            "status": "INATIVO",
                        }
                        for usuario in usuarios_inativos
                    ],
                    "bolsas_ativas": [
                        {
                            "projeto": bolsa.projeto.titulo,
                            "edital": bolsa.edital.nome,
                            "tipo": bolsa.get_tipo_display(),
                            "status": bolsa.status,
                        }
                        for bolsa in bolsas_ativas
                    ],
                    "inscricoes_ativas": [
                        {
                            "aluno": inscricao.aluno.nome,
                            "projeto": inscricao.bolsa.projeto.titulo,
                            "edital": inscricao.bolsa.edital.nome,
                            "status": inscricao.status,
                        }
                        for inscricao in inscricoes_ativas
                    ],
                    "inscricoes_encerradas": [
                        {
                            "aluno": inscricao.aluno.nome,
                            "projeto": inscricao.bolsa.projeto.titulo,
                            "edital": inscricao.bolsa.edital.nome,
                            "status": inscricao.status,
                        }
                        for inscricao in inscricoes_encerradas
                    ],
                },
            }
        )


STATUS_BOLSA_OFERTADA = [
    StatusBolsa.ABERTA,
    StatusBolsa.EM_SELECAO,
    StatusBolsa.PREENCHIDA,
    StatusBolsa.ENCERRADA,
]

QUANTIDADE_ATIVIDADES_RECENTES = 5


def _edital_do_filtro(request, editais):
    texto = request.query_params.get("edital", "").strip()
    if not texto:
        return None
    edital = next((edital for edital in editais if str(edital.pk) == texto), None)
    if edital is None:
        raise ValidationError({"edital": "Edital inválido."})
    return edital


def _vagas_por_tipo(bolsas, ocupadas_por_bolsa):
    vagas = {tipo: {"ocupadas": 0, "total": 0} for tipo in TipoBolsa.values}
    for bolsa in bolsas:
        vagas[bolsa.tipo]["total"] += bolsa.quantidade_vagas
        vagas[bolsa.tipo]["ocupadas"] += ocupadas_por_bolsa.get(bolsa.pk, 0)
    return [{"tipo": tipo, "rotulo": rotulo, **vagas[tipo]} for tipo, rotulo in TipoBolsa.choices]


class PainelAdministrativoView(APIView):
    """Contagens do dashboard do administrador; o filtro opcional `edital` restringe tudo menos a atividade recente."""

    permission_classes = [IsAuthenticated, IsAdministrador]

    def get(self, request):
        ano = _ano_do_filtro(request)
        editais_do_ano = Edital.objects.filter(ano_codigo__startswith=f"{ano}-") if ano else None
        queryset = editais_do_ano if ano else Edital.objects.all()
        editais = list(
            queryset.exclude(status=Edital.Status.RASCUNHO).order_by("-ano_codigo", "-pk")
        )
        edital = _edital_do_filtro(request, editais)

        bolsas = Bolsa.objects.all()
        if ano:
            bolsas = bolsas.filter(edital__in=editais_do_ano)
        if edital:
            bolsas = bolsas.filter(edital=edital)

        ofertadas = list(bolsas.filter(status__in=STATUS_BOLSA_OFERTADA))
        ocupadas_por_bolsa = Counter(
            IndicacaoBolsista.objects.filter(bolsa__in=ofertadas).values_list("bolsa_id", flat=True)
        )
        ocupadas_por_bolsa.update(
            ConviteVinculoDireto.objects.filter(
                bolsa__in=ofertadas, status=StatusConvite.APROVADO
            ).values_list("bolsa_id", flat=True)
        )
        vagas_por_tipo = _vagas_por_tipo(ofertadas, ocupadas_por_bolsa)

        enviadas = Inscricao.objects.filter(bolsa__in=bolsas).exclude(
            status=StatusInscricao.RASCUNHO
        )

        logs = LogAuditoria.objects.all()[:QUANTIDADE_ATIVIDADES_RECENTES]

        return Response(
            {
                "anos": _anos_dos_editais(),
                "editais": [
                    {
                        "id": item.pk,
                        "nome": item.nome,
                        "ano_codigo": item.ano_codigo,
                        "status": item.status,
                        "status_display": item.get_status_display(),
                    }
                    for item in editais
                ],
                "edital": edital.pk if edital else None,
                "editais_em_vigor": sum(
                    1 for item in editais if item.status == Edital.Status.EM_VIGOR
                ),
                "bolsas": {
                    "ofertadas": len(ofertadas),
                    "projetos": len({bolsa.projeto_id for bolsa in ofertadas}),
                },
                "vagas": {
                    "ocupadas": sum(item["ocupadas"] for item in vagas_por_tipo),
                    "total": sum(item["total"] for item in vagas_por_tipo),
                    "por_tipo": vagas_por_tipo,
                },
                "funil": {
                    "enviadas": enviadas.count(),
                    "homologadas": enviadas.filter(status=StatusInscricao.HOMOLOGADA).count(),
                    "classificadas": ResultadoInscricao.objects.filter(
                        inscricao__in=enviadas,
                        situacao__in=[
                            SituacaoClassificacao.TITULAR,
                            SituacaoClassificacao.SUPLENTE,
                        ],
                    ).count(),
                    "vinculadas": IndicacaoBolsista.objects.filter(bolsa__in=bolsas).count(),
                },
                "pendencias": {
                    "bolsas_aguardando_aprovacao": bolsas.filter(
                        status=StatusBolsa.SOLICITADA
                    ).count(),
                    "recursos_sem_julgamento": Recurso.objects.filter(
                        inscricao__bolsa__in=bolsas, status=StatusRecurso.PENDENTE
                    ).count(),
                    "convites_aguardando_analise": ConviteVinculoDireto.objects.filter(
                        bolsa__in=bolsas, status=StatusConvite.ENVIADO
                    ).count(),
                },
                "atividade_recente": LogAuditoriaSerializer(logs, many=True).data,
                "visao_geral": painel_do_admin(
                    editais=editais_do_ano, bolsas=bolsas if ano else None
                ),
            }
        )
