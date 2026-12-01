import re

from django.urls import reverse
from rest_framework import serializers

from accounts.models import Aluno
from bolsistas.serializers import DadosTermoAlunoSerializer
from server.validators import validar_upload

from .models import DadosBancarios

EXTENSOES_COMPROVANTE = ["pdf", "jpg", "jpeg", "png"]
FORMATO_CONTA = r"^\d+(?:-[0-9Xx])?$"


def validar_matricula(valor, aluno_id):
    matricula = valor.strip()
    if not matricula:
        raise serializers.ValidationError("Informe a matrícula.")
    if Aluno.objects.exclude(pk=aluno_id).filter(matricula=matricula).exists():
        raise serializers.ValidationError("Esta matrícula já está cadastrada.")
    return matricula


def validar_curso(valor):
    curso = valor.strip()
    if not curso:
        raise serializers.ValidationError("Informe o curso.")
    return curso


def validar_cpf(valor, aluno_id):
    cpf = valor.strip().replace(".", "").replace("-", "")
    if not cpf.isdigit():
        raise serializers.ValidationError("O CPF deve conter apenas números, pontos e hífen.")
    if len(cpf) != 11:
        raise serializers.ValidationError("O CPF deve conter 11 números.")
    if Aluno.objects.exclude(pk=aluno_id).filter(cpf=cpf).exists():
        raise serializers.ValidationError("Este CPF já está cadastrado.")
    return cpf


def identificacao_completa(aluno):
    """Matrícula, curso e CPF: exigidos (com a conta) para o aluno poder ser indicado."""
    return all(valor and valor.strip() for valor in [aluno.matricula, aluno.curso, aluno.cpf])


CAMPOS_IDENTIFICACAO = ["matricula", "curso", "periodo", "cpf"]


def _gravar_identificacao(aluno, validated_data):
    campos = [campo for campo in CAMPOS_IDENTIFICACAO if campo in validated_data]
    for campo in campos:
        setattr(aluno, campo, validated_data.pop(campo))
    if campos:
        aluno.save(update_fields=campos)


class DadosBancariosSerializer(serializers.ModelSerializer):
    matricula = serializers.CharField(max_length=11, write_only=True, required=False)
    curso = serializers.CharField(max_length=150, write_only=True, required=False)
    periodo = serializers.IntegerField(
        min_value=1, max_value=20, write_only=True, required=False, allow_null=True
    )
    cpf = serializers.CharField(max_length=14, write_only=True, required=False)
    aluno_id = serializers.UUIDField(source="aluno.usuario_id", read_only=True)
    aluno_nome = serializers.CharField(source="aluno.usuario.nome", read_only=True)
    comprovante = serializers.FileField(write_only=True, required=False)
    comprovante_url = serializers.SerializerMethodField()
    cadastro_completo = serializers.SerializerMethodField()

    class Meta:
        model = DadosBancarios
        fields = [
            "id",
            "aluno_id",
            "aluno_nome",
            "matricula",
            "curso",
            "periodo",
            "cpf",
            "banco",
            "agencia",
            "conta",
            "comprovante",
            "comprovante_url",
            "cadastro_completo",
        ]
        read_only_fields = [
            "id",
            "aluno_id",
            "aluno_nome",
            "comprovante_url",
            "cadastro_completo",
        ]

    def _aluno_atual_id(self):
        if self.instance:
            return self.instance.aluno_id

        request = self.context.get("request")
        perfil = getattr(request.user, "perfil_aluno", None) if request else None
        return perfil.pk if perfil else None

    def validate_matricula(self, valor):
        return validar_matricula(valor, self._aluno_atual_id())

    def validate_curso(self, valor):
        return validar_curso(valor)

    def _validar_numero_bancario(self, valor, campo):
        valor = valor.strip()
        if not valor:
            raise serializers.ValidationError(f"Informe a {campo}.")

        if not re.fullmatch(FORMATO_CONTA, valor):
            raise serializers.ValidationError(
                "Use somente números e, se necessário, hífen antes do dígito."
            )

        return valor.upper()

    def validate_cpf(self, valor):
        return validar_cpf(valor, self._aluno_atual_id())

    def validate_agencia(self, valor):
        return self._validar_numero_bancario(valor, "agência")

    def validate_conta(self, valor):
        return self._validar_numero_bancario(valor, "conta")

    def validate_comprovante(self, arquivo):
        return validar_upload(arquivo, EXTENSOES_COMPROVANTE)

    def validate(self, attrs):
        comprovante_atual = self.instance.comprovante if self.instance else None
        if not attrs.get("comprovante") and not comprovante_atual:
            raise serializers.ValidationError({"comprovante": "Envie um comprovante bancário."})

        return attrs

    def get_comprovante_url(self, dados):
        if not dados.comprovante:
            return None

        caminho = reverse(
            "dados_bancarios:comprovante",
            kwargs={"pk": dados.pk},
        )
        request = self.context.get("request")
        return request.build_absolute_uri(caminho) if request else caminho

    def get_cadastro_completo(self, dados):
        return identificacao_completa(dados.aluno) and all(
            valor and valor.strip()
            for valor in [
                dados.banco,
                dados.agencia,
                dados.conta,
                dados.comprovante.name if dados.comprovante else "",
            ]
        )

    def to_representation(self, instance):
        dados = super().to_representation(instance)
        dados["matricula"] = instance.aluno.matricula or ""
        dados["curso"] = instance.aluno.curso
        dados["periodo"] = instance.aluno.periodo
        dados["cpf"] = instance.aluno.cpf or ""
        return dados

    def create(self, validated_data):
        aluno = validated_data.pop("aluno")
        _gravar_identificacao(aluno, validated_data)

        return DadosBancarios.objects.create(
            aluno=aluno,
            **validated_data,
        )

    def update(self, instance, validated_data):
        # A view passa o perfil do usuário em `aluno`; usa o mesmo objeto para a resposta
        # não sair com os valores antigos.
        aluno = validated_data.pop("aluno", instance.aluno)
        instance.aluno = aluno
        _gravar_identificacao(aluno, validated_data)

        novo_comprovante = validated_data.get("comprovante")
        nome_anterior = None
        storage = None

        if novo_comprovante and instance.comprovante:
            nome_anterior = instance.comprovante.name
            storage = instance.comprovante.storage

        instance = super().update(instance, validated_data)

        if nome_anterior and nome_anterior != instance.comprovante.name:
            storage.delete(nome_anterior)

        return instance


class IdentificacaoSerializer(DadosTermoAlunoSerializer):
    """Identificação do aluno (Meu cadastro): matrícula, CPF, curso, período e os dados do
    termo (data de nascimento e responsável legal, quando menor)."""

    matricula = serializers.CharField(max_length=11, allow_null=True, required=False)
    cpf = serializers.CharField(max_length=14, allow_null=True, required=False)
    curso = serializers.CharField(max_length=150, required=False)
    periodo = serializers.IntegerField(min_value=1, max_value=20, required=False, allow_null=True)
    identificacao_completa = serializers.SerializerMethodField()

    class Meta(DadosTermoAlunoSerializer.Meta):
        fields = [
            "matricula",
            "cpf",
            "curso",
            "periodo",
            "identificacao_completa",
            *DadosTermoAlunoSerializer.Meta.fields,
        ]

    def get_identificacao_completa(self, perfil):
        return identificacao_completa(perfil)

    def validate_matricula(self, valor):
        return validar_matricula(valor or "", self.instance.pk if self.instance else None)

    def validate_curso(self, valor):
        return validar_curso(valor)

    def validate_cpf(self, valor):
        return validar_cpf(valor or "", self.instance.pk if self.instance else None)

    def to_representation(self, perfil):
        dados = super().to_representation(perfil)
        dados["matricula"] = perfil.matricula or ""
        dados["cpf"] = perfil.cpf or ""
        return dados
