from django.urls import reverse
from django.utils import timezone
from rest_framework import serializers

from bolsas.models import StatusBolsa
from selecao.models import DesistenciaVaga, IndicacaoBolsista, PublicacaoResultado
from server.validators import validar_upload

from .comprovantes import (
    dados_do_comprovante,
    dados_do_comprovante_recurso,
    protocolo_da_inscricao,
    protocolo_do_recurso,
)
from .models import (
    EXTENSOES_DOCUMENTO,
    AnexoRecurso,
    DecisaoDocumento,
    Documento,
    Inscricao,
    Recurso,
    StatusInscricao,
    StatusRecurso,
    TipoDocumento,
)

MAX_INSCRICOES_ATIVAS_POR_EDITAL = 3


class DocumentoSerializer(serializers.ModelSerializer):
    tipo_display = serializers.CharField(source="get_tipo_display", read_only=True)
    decisao_display = serializers.CharField(source="get_decisao_display", read_only=True)

    class Meta:
        model = Documento
        fields = [
            "id",
            "tipo",
            "tipo_display",
            "nome_original",
            "arquivo",
            "enviado_em",
            "decisao",
            "decisao_display",
            "motivo_recusa",
            "decidido_em",
        ]
        read_only_fields = [
            "id",
            "nome_original",
            "enviado_em",
            "decisao",
            "motivo_recusa",
            "decidido_em",
        ]

    def validate_arquivo(self, arquivo):
        return validar_upload(arquivo, EXTENSOES_DOCUMENTO)

    def to_representation(self, instance):
        dados = super().to_representation(instance)
        caminho = reverse("inscricoes:documento-arquivo", kwargs={"pk": instance.pk})
        request = self.context.get("request")
        dados["arquivo"] = request.build_absolute_uri(caminho) if request else caminho
        return dados


class InscricaoSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    bolsa_tipo_display = serializers.CharField(source="bolsa.get_tipo_display", read_only=True)
    projeto_titulo = serializers.CharField(source="bolsa.projeto.titulo", read_only=True)
    edital_nome = serializers.CharField(source="bolsa.edital.nome", read_only=True)
    edital_ano_codigo = serializers.CharField(source="bolsa.edital.ano_codigo", read_only=True)
    bolsa_modalidade = serializers.CharField(source="bolsa.modalidade", read_only=True)
    bolsa_carga_horaria_semanal = serializers.IntegerField(
        source="bolsa.carga_horaria_semanal", read_only=True
    )
    bolsa_valor_mensal = serializers.DecimalField(
        source="bolsa.valor_mensal", max_digits=10, decimal_places=2, read_only=True
    )
    documentos = DocumentoSerializer(many=True, read_only=True)
    recurso = serializers.SerializerMethodField()
    prazo_recurso = serializers.SerializerMethodField()
    prazo_inscricao_encerrado = serializers.SerializerMethodField()
    resultado_selecao = serializers.SerializerMethodField()
    protocolo = serializers.SerializerMethodField()
    comprovante = serializers.SerializerMethodField()

    class Meta:
        model = Inscricao
        fields = [
            "id",
            "bolsa",
            "projeto_titulo",
            "edital_nome",
            "edital_ano_codigo",
            "bolsa_tipo_display",
            "bolsa_modalidade",
            "bolsa_carga_horaria_semanal",
            "bolsa_valor_mensal",
            "status",
            "status_display",
            "termos_aceitos",
            "link_lattes",
            "data_criacao",
            "data_envio",
            "data_cancelamento",
            "documentos",
            "recurso",
            "prazo_recurso",
            "justificativa_indeferimento",
            "data_decisao",
            "prazo_inscricao_encerrado",
            "resultado_selecao",
            "protocolo",
            "comprovante",
        ]
        read_only_fields = [
            "id",
            "status",
            "data_criacao",
            "data_envio",
            "data_cancelamento",
            "justificativa_indeferimento",
            "data_decisao",
        ]

    def get_recurso(self, inscricao):
        """Último recurso contra o indeferimento, para o card mostrar a situação."""
        recursos = sorted(inscricao.recursos.all(), key=lambda recurso: recurso.criado_em)
        if not recursos:
            return None
        ultimo = recursos[-1]
        return {"id": ultimo.id, "status": ultimo.status}

    def get_prazo_recurso(self, inscricao):
        """Janela de recurso contra o indeferimento, com os dias contados pelo servidor."""
        edital = inscricao.bolsa.edital
        fim = edital.data_recurso_homologacao_fim
        if inscricao.status != StatusInscricao.INDEFERIDA or fim is None:
            return None
        return {
            "fim": fim,
            "aberto": edital.janela_recurso_homologacao_aberta(),
            "dias": (fim - timezone.localdate()).days,
        }

    def get_protocolo(self, inscricao):
        return protocolo_da_inscricao(inscricao)

    def get_comprovante(self, inscricao):
        """Dados do comprovante (US91), os mesmos do PDF; só depois do envio."""
        return dados_do_comprovante(inscricao) if inscricao.data_envio else None

    def get_prazo_inscricao_encerrado(self, inscricao):
        return inscricao.bolsa.edital.inscricoes_encerradas()

    def get_resultado_selecao(self, inscricao):
        publicacao = PublicacaoResultado.objects.filter(bolsa_id=inscricao.bolsa_id).first()
        if publicacao is None:
            return None
        resultado = publicacao.resultados.filter(inscricao=inscricao).first()
        return {
            "publicado_em": publicacao.publicado_em,
            "situacao": resultado.situacao if resultado else None,
            "posicao": resultado.posicao if resultado else None,
            "indicado": IndicacaoBolsista.objects.filter(inscricao=inscricao).exists(),
            "nao_assumiu": DesistenciaVaga.objects.filter(inscricao=inscricao).exists(),
        }

    def validate_bolsa(self, bolsa):
        if self.instance and bolsa != self.instance.bolsa:
            raise serializers.ValidationError(
                "Não é possível trocar a bolsa de uma inscrição já criada."
            )

        if self.instance is None:
            if bolsa.status != StatusBolsa.ABERTA:
                raise serializers.ValidationError("Esta bolsa não está com inscrições abertas.")
            if not bolsa.edital.janela_inscricao_aberta():
                raise serializers.ValidationError(
                    "O prazo de inscrição deste edital não está aberto."
                )

            aluno = self.context["request"].user

            if (
                Inscricao.objects.filter(aluno=aluno, bolsa=bolsa)
                .exclude(status=StatusInscricao.CANCELADA)
                .exists()
            ):
                raise serializers.ValidationError(
                    "Você já tem uma inscrição ativa para esta bolsa."
                )

            ativas_no_edital = Inscricao.objects.filter(
                aluno=aluno,
                bolsa__edital=bolsa.edital,
                status__in=[StatusInscricao.PENDENTE, StatusInscricao.HOMOLOGADA],
            )
            if ativas_no_edital.count() >= MAX_INSCRICOES_ATIVAS_POR_EDITAL:
                raise serializers.ValidationError(
                    f"Você já atingiu o limite de {MAX_INSCRICOES_ATIVAS_POR_EDITAL} "
                    "inscrições simultâneas neste edital."
                )

        return bolsa


class CandidatoSerializer(serializers.ModelSerializer):
    aluno_nome = serializers.SerializerMethodField()
    aluno_email = serializers.EmailField(source="aluno.email", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    documentacao_completa = serializers.SerializerMethodField()
    aluno_curso = serializers.SerializerMethodField()
    aluno_periodo = serializers.SerializerMethodField()
    aluno_matricula = serializers.SerializerMethodField()
    decisoes_documentos = serializers.SerializerMethodField()

    class Meta:
        model = Inscricao
        fields = [
            "id",
            "aluno_nome",
            "aluno_email",
            "aluno_curso",
            "aluno_periodo",
            "aluno_matricula",
            "status",
            "status_display",
            "data_envio",
            "documentacao_completa",
            "decisoes_documentos",
        ]
        read_only_fields = fields

    def get_aluno_nome(self, obj):
        return obj.aluno.nome or obj.aluno.get_full_name() or obj.aluno.username

    def get_aluno_periodo(self, obj):
        perfil = getattr(obj.aluno, "perfil_aluno", None)
        return perfil.periodo if perfil else None

    def get_aluno_curso(self, obj):
        perfil = getattr(obj.aluno, "perfil_aluno", None)
        return perfil.curso if perfil else ""

    def get_aluno_matricula(self, obj):
        perfil = getattr(obj.aluno, "perfil_aluno", None)
        return perfil.matricula if perfil else ""

    def get_decisoes_documentos(self, obj):
        """Resumo para a lista de candidatos: a decisão de cada documento, na ordem de envio."""
        return [
            {"id": d.id, "tipo_display": d.get_tipo_display(), "decisao": d.decisao}
            for d in sorted(obj.documentos.all(), key=lambda d: (d.enviado_em, d.id))
        ]

    def get_documentacao_completa(self, obj):
        obrigatorios = {
            TipoDocumento.HISTORICO_ESCOLAR,
            TipoDocumento.COMPROVANTE_MATRICULA,
        }
        enviados = {documento.tipo for documento in obj.documentos.all()}
        return obrigatorios.issubset(enviados)


class CandidatoDetalheSerializer(CandidatoSerializer):
    documentos = DocumentoSerializer(many=True, read_only=True)

    class Meta(CandidatoSerializer.Meta):
        fields = CandidatoSerializer.Meta.fields + [
            "documentos",
            "link_lattes",
            "justificativa_indeferimento",
            "data_decisao",
        ]
        read_only_fields = fields


class InscricaoAdministradorSerializer(CandidatoDetalheSerializer):
    """Inscrição vista pelo administrador (só consulta e ação corretiva)."""

    bolsa_id = serializers.IntegerField(source="bolsa.id", read_only=True)
    projeto_titulo = serializers.CharField(source="bolsa.projeto.titulo", read_only=True)
    coordenador_nome = serializers.CharField(
        source="bolsa.projeto.coordenador_projeto.usuario.nome", read_only=True
    )
    bolsa_modalidade = serializers.CharField(source="bolsa.modalidade", read_only=True)
    bolsa_carga_horaria_semanal = serializers.IntegerField(
        source="bolsa.carga_horaria_semanal", read_only=True
    )
    edital_ano_codigo = serializers.CharField(source="bolsa.edital.ano_codigo", read_only=True)
    motivo_bloqueio_reversao = serializers.SerializerMethodField()

    class Meta(CandidatoDetalheSerializer.Meta):
        fields = CandidatoDetalheSerializer.Meta.fields + [
            "bolsa_id",
            "projeto_titulo",
            "coordenador_nome",
            "bolsa_modalidade",
            "bolsa_carga_horaria_semanal",
            "edital_ano_codigo",
            "motivo_bloqueio_reversao",
        ]
        read_only_fields = fields

    def get_motivo_bloqueio_reversao(self, inscricao):
        from .views import motivo_bloqueio_reversao

        return motivo_bloqueio_reversao(inscricao)


class IndeferimentoSerializer(serializers.Serializer):
    justificativa = serializers.CharField(allow_blank=False, max_length=5000, trim_whitespace=True)


class DecisaoDocumentoSerializer(serializers.Serializer):
    decisao = serializers.ChoiceField(
        choices=[DecisaoDocumento.APROVADO, DecisaoDocumento.REJEITADO]
    )
    motivo_recusa = serializers.CharField(
        max_length=5000, required=False, allow_blank=True, default="", trim_whitespace=True
    )

    def validate(self, attrs):
        if attrs["decisao"] == DecisaoDocumento.REJEITADO and not attrs["motivo_recusa"]:
            raise serializers.ValidationError(
                {"motivo_recusa": "Informe o motivo da recusa do documento."}
            )
        return attrs


MAX_ANEXOS_RECURSO = 5


class EnvioRecursoSerializer(serializers.Serializer):
    justificativa = serializers.CharField(max_length=5000, allow_blank=False, trim_whitespace=True)
    anexos = serializers.ListField(
        child=serializers.FileField(max_length=255),
        max_length=MAX_ANEXOS_RECURSO,
        required=False,
        default=list,
    )

    def validate_anexos(self, anexos):
        return [validar_upload(anexo, EXTENSOES_DOCUMENTO) for anexo in anexos]


class EdicaoRecursoSerializer(EnvioRecursoSerializer):
    remover_anexos = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, default=list
    )

    def validate(self, attrs):
        existentes = set(self.instance.anexos.values_list("pk", flat=True))
        remover = set(attrs["remover_anexos"])
        if remover - existentes:
            raise serializers.ValidationError({"remover_anexos": "Há anexos inválidos."})
        if len(existentes - remover) + len(attrs["anexos"]) > MAX_ANEXOS_RECURSO:
            raise serializers.ValidationError({"anexos": "São permitidos até cinco anexos."})
        return attrs


class JulgamentoRecursoSerializer(serializers.Serializer):
    decisao = serializers.ChoiceField(choices=[StatusRecurso.DEFERIDO, StatusRecurso.INDEFERIDO])
    justificativa = serializers.CharField(
        max_length=5000, required=False, allow_blank=True, default="", trim_whitespace=True
    )

    def validate(self, attrs):
        if attrs["decisao"] == StatusRecurso.INDEFERIDO and not attrs["justificativa"]:
            raise serializers.ValidationError(
                {"justificativa": "Informe o motivo do indeferimento do recurso."}
            )
        return attrs


class AnexoRecursoSerializer(serializers.ModelSerializer):
    arquivo = serializers.SerializerMethodField()

    class Meta:
        model = AnexoRecurso
        fields = ["id", "nome_original", "arquivo"]
        read_only_fields = fields

    def get_arquivo(self, obj):
        url = reverse("inscricoes:recurso-anexo", kwargs={"pk": obj.pk})
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url


class RecursoSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    pode_editar = serializers.SerializerMethodField()
    inscricao = serializers.IntegerField(source="inscricao_id", read_only=True)
    projeto_titulo = serializers.CharField(source="inscricao.bolsa.projeto.titulo", read_only=True)
    edital_nome = serializers.CharField(source="inscricao.bolsa.edital.nome", read_only=True)
    bolsa_modalidade = serializers.CharField(source="inscricao.bolsa.modalidade", read_only=True)
    bolsa_carga_horaria_semanal = serializers.IntegerField(
        source="inscricao.bolsa.carga_horaria_semanal", read_only=True
    )
    aluno_nome = serializers.SerializerMethodField()
    protocolo = serializers.SerializerMethodField()
    comprovante = serializers.SerializerMethodField()

    def get_protocolo(self, recurso):
        return protocolo_do_recurso(recurso)

    def get_comprovante(self, recurso):
        return dados_do_comprovante_recurso(recurso)

    def get_status(self, recurso):
        # Expiração é derivada do prazo; o recurso continua aguardando julgamento.
        if recurso.status == StatusRecurso.PENDENTE and (
            recurso.inscricao.bolsa.edital.recursos_homologacao_encerrados()
        ):
            return "EXPIRADO"
        return recurso.status

    def get_pode_editar(self, recurso):
        request = self.context.get("request")
        return bool(
            request and request.user.pk == recurso.inscricao.aluno_id and recurso.pode_editar()
        )

    def get_aluno_nome(self, recurso):
        aluno = recurso.inscricao.aluno
        return aluno.nome or aluno.get_full_name() or aluno.username

    anexos = AnexoRecursoSerializer(many=True, read_only=True)

    bolsa_id = serializers.IntegerField(source="inscricao.bolsa_id", read_only=True)

    class Meta:
        model = Recurso
        fields = [
            "id",
            "inscricao",
            "bolsa_id",
            "projeto_titulo",
            "edital_nome",
            "bolsa_modalidade",
            "bolsa_carga_horaria_semanal",
            "aluno_nome",
            "protocolo",
            "comprovante",
            "etapa",
            "justificativa",
            "motivo_contestado",
            "status",
            "pode_editar",
            "criado_em",
            "editado_em",
            "julgado_em",
            "justificativa_julgamento",
            "anexos",
        ]
        read_only_fields = fields
