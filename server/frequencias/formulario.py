"""Formulário de frequência definido por cada coordenação de área (#574).

Cada área monta as perguntas do lançamento mensal dos projetos da sua área: sim/não, texto
ou múltipla escolha. As de sim/não podem decidir o pagamento: um "Não" deixa o mês sem
pagamento. A área pode anexar um documento modelo, opcional ou obrigatório, que o
coordenador de projeto baixa, preenche e anexa no lançamento.
"""

from django.urls import reverse
from rest_framework import serializers

from accounts.models import TipoArea
from bolsas.models import TipoBolsa

from .models import FormularioFrequencia, TipoPergunta

# Começo de toda área (decisão do Ryan): os três critérios que valiam antes, todos decidindo
# o pagamento. Os ids são os mesmos dos lançamentos convertidos.
PERGUNTAS_PADRAO = [
    {
        "id": "atividades",
        "texto": "As atividades previstas para o mês foram cumpridas?",
        "tipo": TipoPergunta.SIM_NAO,
        "opcoes": [],
        "obrigatoria": True,
        "decide_pagamento": True,
    },
    {
        "id": "horas",
        "texto": "O bolsista cumpriu a carga horária semanal da bolsa?",
        "tipo": TipoPergunta.SIM_NAO,
        "opcoes": [],
        "obrigatoria": True,
        "decide_pagamento": True,
    },
    {
        "id": "desempenho",
        "texto": "O desempenho do bolsista no mês foi adequado?",
        "tipo": TipoPergunta.SIM_NAO,
        "opcoes": [],
        "obrigatoria": True,
        "decide_pagamento": True,
    },
]

SIM, NAO = "SIM", "NAO"
EXTENSOES_MODELO = ["pdf", "doc", "docx", "odt"]
EXTENSOES_ANEXO = ["pdf", "doc", "docx", "odt", "jpg", "jpeg", "png"]


def area_da_bolsa(bolsa):
    """Área cujo formulário vale para a bolsa; a indissociável usa a área de quem aprovou."""
    if bolsa.tipo != TipoBolsa.INDISSOCIAVEL:
        return bolsa.tipo
    if bolsa.coordenador_area_id:
        return bolsa.coordenador_area.tipo_area
    return TipoArea.EXTENSAO


def formulario_da_area(area):
    formulario, _ = FormularioFrequencia.objects.get_or_create(
        area=area, defaults={"perguntas": PERGUNTAS_PADRAO}
    )
    return formulario


def formulario_do_vinculo(vinculo):
    return formulario_da_area(area_da_bolsa(vinculo.bolsa))


def url_do_modelo(formulario, request=None):
    if not formulario.documento_modelo:
        return None
    caminho = reverse("frequencias:formulario-modelo-arquivo", kwargs={"area": formulario.area})
    return request.build_absolute_uri(caminho) if request else caminho


def representar_formulario(formulario, request=None):
    return {
        "area": formulario.area,
        "area_display": TipoArea(formulario.area).label,
        "perguntas": formulario.perguntas,
        "documento_obrigatorio": formulario.documento_obrigatorio,
        "modelo": (
            {
                "nome": formulario.nome_original_modelo or "modelo de frequência",
                "url": url_do_modelo(formulario, request),
            }
            if formulario.documento_modelo
            else None
        ),
        "atualizado_por": formulario.atualizado_por.nome if formulario.atualizado_por else "",
        "atualizado_em": formulario.atualizado_em,
    }


class PerguntaSerializer(serializers.Serializer):
    id = serializers.RegexField(r"^[A-Za-z0-9_-]{1,40}$")
    texto = serializers.CharField(max_length=500, trim_whitespace=True)
    tipo = serializers.ChoiceField(choices=TipoPergunta.choices)
    opcoes = serializers.ListField(
        child=serializers.CharField(max_length=120, trim_whitespace=True),
        required=False,
        default=list,
    )
    obrigatoria = serializers.BooleanField(default=True)
    decide_pagamento = serializers.BooleanField(default=False)

    def validate(self, attrs):
        if attrs["tipo"] == TipoPergunta.ESCOLHA:
            opcoes = [opcao for opcao in attrs["opcoes"] if opcao]
            if len(opcoes) < 2:
                raise serializers.ValidationError("A múltipla escolha precisa de duas opções.")
            if len(set(opcoes)) != len(opcoes):
                raise serializers.ValidationError("As opções não podem se repetir.")
            attrs["opcoes"] = opcoes
        else:
            attrs["opcoes"] = []
        if attrs["decide_pagamento"]:
            if attrs["tipo"] != TipoPergunta.SIM_NAO:
                raise serializers.ValidationError(
                    "Só perguntas de sim ou não podem decidir o pagamento."
                )
            # Sem resposta não há como decidir o pagamento.
            attrs["obrigatoria"] = True
        return attrs


class FormularioSerializer(serializers.Serializer):
    perguntas = PerguntaSerializer(many=True)
    documento_obrigatorio = serializers.BooleanField(default=False)

    def validate_perguntas(self, perguntas):
        if not perguntas:
            raise serializers.ValidationError("O formulário precisa de pelo menos uma pergunta.")
        if not any(pergunta["decide_pagamento"] for pergunta in perguntas):
            raise serializers.ValidationError(
                "Marque ao menos uma pergunta de sim ou não que decide o pagamento."
            )
        ids = [pergunta["id"] for pergunta in perguntas]
        if len(set(ids)) != len(ids):
            raise serializers.ValidationError("Há perguntas com o mesmo identificador.")
        return [dict(pergunta, tipo=str(pergunta["tipo"])) for pergunta in perguntas]


def respostas_do_lancamento(formulario, enviadas):
    """Confere as respostas com o formulário e as guarda com o texto de cada pergunta (o
    formulário pode mudar depois). Devolve (respostas, registrada, erros)."""
    por_id = {}
    for item in enviadas or []:
        if isinstance(item, dict) and item.get("pergunta_id"):
            por_id[str(item["pergunta_id"])] = str(item.get("resposta") or "").strip()

    respostas, erros = [], {}
    for pergunta in formulario.perguntas:
        resposta = por_id.get(pergunta["id"], "")
        tipo = pergunta["tipo"]
        if not resposta:
            if pergunta.get("obrigatoria"):
                erros[pergunta["id"]] = "Responda esta pergunta."
            continue
        if tipo == TipoPergunta.SIM_NAO and resposta not in (SIM, NAO):
            erros[pergunta["id"]] = "Responda sim ou não."
            continue
        if tipo == TipoPergunta.ESCOLHA and resposta not in pergunta.get("opcoes", []):
            erros[pergunta["id"]] = "Escolha uma das opções."
            continue
        if tipo == TipoPergunta.TEXTO and len(resposta) > 2000:
            erros[pergunta["id"]] = "Use no máximo 2000 caracteres."
            continue
        respostas.append(
            {
                "pergunta_id": pergunta["id"],
                "texto": pergunta["texto"],
                "tipo": tipo,
                "decide_pagamento": bool(pergunta.get("decide_pagamento")),
                "resposta": resposta,
            }
        )

    registrada = all(
        resposta["resposta"] == SIM
        for resposta in respostas
        if resposta["tipo"] == TipoPergunta.SIM_NAO and resposta["decide_pagamento"]
    )
    return respostas, registrada, erros
