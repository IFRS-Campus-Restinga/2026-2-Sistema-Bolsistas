import json
import re
from datetime import date

from django.urls import reverse
from rest_framework import serializers

from server.validators import validar_upload

from .comprovantes import dados_do_comprovante_frequencia
from .formulario import EXTENSOES_ANEXO
from .models import Frequencia, SolicitacaoFrequencia


class MesReferenciaField(serializers.Field):
    """Mês no formato AAAA-MM; guardado como o primeiro dia do mês."""

    default_error_messages = {"invalido": "Informe o mês no formato AAAA-MM, como 2026-10."}

    def to_internal_value(self, valor):
        encontrado = re.fullmatch(r"(\d{4})-(\d{2})(?:-\d{2})?", str(valor).strip())
        if not encontrado:
            self.fail("invalido")
        ano, mes = int(encontrado[1]), int(encontrado[2])
        if not 1 <= mes <= 12:
            self.fail("invalido")
        return date(ano, mes, 1)

    def to_representation(self, valor):
        return f"{valor:%Y-%m}"


def representar_mes(mes):
    return f"{mes:%Y-%m}"


class RespostasField(serializers.Field):
    """Respostas ao formulário: uma lista, ou a mesma lista em JSON (envio com anexo)."""

    default_error_messages = {"invalido": "Envie as respostas como uma lista."}

    def to_internal_value(self, valor):
        if isinstance(valor, str):
            try:
                valor = json.loads(valor or "[]")
            except ValueError:
                self.fail("invalido")
        if not isinstance(valor, list):
            self.fail("invalido")
        return valor

    def to_representation(self, valor):
        return valor


class LancamentoFrequenciaSerializer(serializers.Serializer):
    """Avaliação do mês pelo formulário da área (#574); o formulário decide o pagamento.

    As respostas são conferidas na view, contra o formulário do vínculo."""

    vinculo = serializers.IntegerField()
    mes_referencia = MesReferenciaField()
    respostas = RespostasField()
    anexo = serializers.FileField(required=False, allow_null=True)
    observacoes = serializers.CharField(
        max_length=5000, required=False, allow_blank=True, default="", trim_whitespace=True
    )
    declaracao_aceita = serializers.BooleanField()

    def validate_anexo(self, arquivo):
        if arquivo:
            return validar_upload(arquivo, EXTENSOES_ANEXO)
        return arquivo

    def validate(self, attrs):
        attrs["observacoes"] = attrs["observacoes"].strip()
        if not attrs["declaracao_aceita"]:
            raise serializers.ValidationError(
                {"declaracao_aceita": "Aceite a declaração de responsabilidade para confirmar."}
            )
        return attrs


class MotivoReaberturaSerializer(serializers.Serializer):
    motivo = serializers.CharField(max_length=5000, trim_whitespace=True)


class CriacaoSolicitacaoFrequenciaSerializer(serializers.Serializer):
    vinculo = serializers.IntegerField()
    mes_referencia = MesReferenciaField()
    mensagem = serializers.CharField(
        max_length=5000, required=False, allow_blank=True, default="", trim_whitespace=True
    )


class FrequenciaSerializer(serializers.ModelSerializer):
    mes_referencia = MesReferenciaField(read_only=True)
    status = serializers.CharField(read_only=True)
    status_display = serializers.SerializerMethodField()
    status_pagamento_display = serializers.CharField(
        source="get_status_pagamento_display", read_only=True
    )
    lancada_por_nome = serializers.CharField(source="lancada_por.nome", read_only=True)
    protocolo = serializers.CharField(read_only=True)
    aguarda_area = serializers.BooleanField(read_only=True)
    comprovante = serializers.SerializerMethodField()
    anexo_url = serializers.SerializerMethodField()

    class Meta:
        model = Frequencia
        fields = [
            "id",
            "vinculo",
            "mes_referencia",
            "registrada",
            "status",
            "status_display",
            "observacoes",
            "lancada_por_nome",
            "lancada_em",
            "atualizada_em",
            "fora_do_prazo",
            "status_pagamento",
            "status_pagamento_display",
            "justificativa_pagamento",
            "pagamento_decidido_em",
            "respostas",
            "nome_original_anexo",
            "anexo_url",
            "solicitada_pela_area",
            "autorizacao_area_em",
            "protocolo",
            "aguarda_area",
            "comprovante",
        ]

    def get_status_display(self, frequencia):
        return frequencia.status.label

    def get_comprovante(self, frequencia):
        return dados_do_comprovante_frequencia(frequencia)

    def get_anexo_url(self, frequencia):
        if not frequencia.anexo:
            return None
        return reverse("frequencias:anexo", kwargs={"pk": frequencia.pk})


class SolicitacaoFrequenciaSerializer(serializers.ModelSerializer):
    mes_referencia = MesReferenciaField(read_only=True)
    aluno_nome = serializers.CharField(source="vinculo.aluno.nome", read_only=True)
    bolsa_id = serializers.IntegerField(source="vinculo.bolsa_id", read_only=True)
    projeto_titulo = serializers.CharField(source="vinculo.bolsa.projeto.titulo", read_only=True)
    solicitante_nome = serializers.CharField(source="solicitante.nome", read_only=True)

    class Meta:
        model = SolicitacaoFrequencia
        fields = [
            "id",
            "vinculo",
            "aluno_nome",
            "bolsa_id",
            "projeto_titulo",
            "mes_referencia",
            "solicitante_nome",
            "mensagem",
            "criada_em",
            "lida_em",
            "atendida_em",
        ]
