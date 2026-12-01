from django.urls import reverse
from django.utils import timezone
from rest_framework import serializers

from accounts.models import Aluno
from bolsas.models import Bolsa, StatusBolsa
from server.validators import validar_upload

from .comprovantes import (
    dados_do_comprovante_desligamento,
    declaracao_do_desligamento,
    protocolo_do_desligamento,
)
from .encerramento import processo_do_vinculo, representar_processo
from .models import (
    EXTENSOES_MODELO_RELATORIO,
    EXTENSOES_RELATORIO,
    EXTENSOES_TERMO_ALUNO,
    EXTENSOES_TERMO_FINAL,
    TAMANHO_MAX_RELATORIO_MB,
    TAMANHO_MAX_TERMO_MB,
    CancelamentoVaga,
    MotivoDesligamento,
    RelatorioFinal,
    SituacaoRelatorio,
    SolicitacaoDesligamento,
    StatusVinculo,
    TermoCompromisso,
    VinculoBolsista,
)
from .regras import (
    fora_do_prazo,
    motivo_bloqueio_envio,
    motivo_bloqueio_lembrete_termo,
    motivo_bloqueio_solicitacao,
    motivos_bloqueio_finalizacao,
    prazo_relatorio_encerrado,
    relatorio_do_vinculo,
)
from .termos import calcular_idade, menor_de_idade, motivo_dados_termo_incompletos


class DadosTermoAlunoSerializer(serializers.ModelSerializer):
    """Dados que definem o modelo do termo. `hoje` vem do servidor para a tela saber, enquanto
    o aluno digita, se ele é menor de idade."""

    completos = serializers.SerializerMethodField()
    menor_de_idade = serializers.SerializerMethodField()
    hoje = serializers.SerializerMethodField()

    class Meta:
        model = Aluno
        fields = [
            "data_nascimento",
            "nome_responsavel_legal",
            "completos",
            "menor_de_idade",
            "hoje",
        ]

    def get_completos(self, perfil):
        return not motivo_dados_termo_incompletos(perfil)

    def get_menor_de_idade(self, perfil):
        return menor_de_idade(perfil)

    def get_hoje(self, perfil):
        return timezone.localdate()

    def validate_data_nascimento(self, valor):
        if valor is None:
            raise serializers.ValidationError("Informe a data de nascimento.")
        if valor > timezone.localdate():
            raise serializers.ValidationError("A data de nascimento não pode estar no futuro.")
        return valor

    def validate(self, attrs):
        nascimento = attrs.get("data_nascimento", getattr(self.instance, "data_nascimento", None))
        responsavel = attrs.get(
            "nome_responsavel_legal", getattr(self.instance, "nome_responsavel_legal", "")
        ).strip()
        if nascimento and calcular_idade(nascimento) < 18 and not responsavel:
            raise serializers.ValidationError(
                {
                    "nome_responsavel_legal": [
                        "Informe o responsável legal: você é menor de 18 anos."
                    ]
                }
            )
        if "nome_responsavel_legal" in attrs:
            attrs["nome_responsavel_legal"] = responsavel
        return attrs


class EnvioTermoAlunoSerializer(serializers.Serializer):
    arquivo = serializers.FileField()

    def validate_arquivo(self, arquivo):
        return validar_upload(arquivo, EXTENSOES_TERMO_ALUNO, TAMANHO_MAX_TERMO_MB)


class EnvioTermoFinalSerializer(serializers.Serializer):
    arquivo = serializers.FileField()

    def validate_arquivo(self, arquivo):
        return validar_upload(arquivo, EXTENSOES_TERMO_FINAL, TAMANHO_MAX_TERMO_MB)


class TermoCompromissoSerializer(serializers.ModelSerializer):
    tipo_display = serializers.CharField(source="get_tipo_display", read_only=True)
    arquivo_gerado_url = serializers.SerializerMethodField()
    arquivo_assinado_aluno_url = serializers.SerializerMethodField()
    arquivo_assinado_url = serializers.SerializerMethodField()
    aluno_assinou = serializers.BooleanField(read_only=True)
    assinado = serializers.BooleanField(read_only=True)

    class Meta:
        model = TermoCompromisso
        fields = [
            "id",
            "tipo",
            "tipo_display",
            "gerado_em",
            "aluno_assinou",
            "nome_original_assinado_aluno",
            "enviado_aluno_em",
            "motivo_recusa_aluno",
            "assinado",
            "nome_original_assinado",
            "enviado_em",
            "arquivo_gerado_url",
            "arquivo_assinado_aluno_url",
            "arquivo_assinado_url",
        ]

    def _url(self, nome, termo):
        caminho = reverse(nome, kwargs={"pk": termo.vinculo_id})
        request = self.context.get("request")
        return request.build_absolute_uri(caminho) if request else caminho

    def get_arquivo_gerado_url(self, termo):
        return self._url("bolsistas:termo-download", termo) if termo.arquivo_gerado else None

    def get_arquivo_assinado_aluno_url(self, termo):
        return (
            self._url("bolsistas:termo-aluno-download", termo)
            if termo.arquivo_assinado_aluno
            else None
        )

    def get_arquivo_assinado_url(self, termo):
        return (
            self._url("bolsistas:termo-assinado-download", termo)
            if termo.arquivo_assinado
            else None
        )


def termo_do_vinculo(vinculo):
    try:
        return vinculo.termo_compromisso
    except TermoCompromisso.DoesNotExist:
        return None


class SolicitacaoRelatorioSerializer(serializers.Serializer):
    modelo = serializers.FileField(required=False, allow_null=True)

    def validate_modelo(self, modelo):
        if modelo is None:
            return None
        return validar_upload(modelo, EXTENSOES_MODELO_RELATORIO, TAMANHO_MAX_RELATORIO_MB)


class EnvioRelatorioSerializer(serializers.Serializer):
    arquivo = serializers.FileField()

    def validate_arquivo(self, arquivo):
        return validar_upload(arquivo, EXTENSOES_RELATORIO, TAMANHO_MAX_RELATORIO_MB)


class ParecerSerializer(serializers.Serializer):
    situacao = serializers.ChoiceField(
        choices=[SituacaoRelatorio.APROVADO, SituacaoRelatorio.REPROVADO]
    )
    justificativa = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        attrs["justificativa"] = attrs["justificativa"].strip()
        if attrs["situacao"] == SituacaoRelatorio.REPROVADO and not attrs["justificativa"]:
            raise serializers.ValidationError(
                {"justificativa": "Informe a justificativa da reprovação."}
            )
        return attrs


class RelatorioFinalSerializer(serializers.ModelSerializer):
    situacao_display = serializers.CharField(source="get_situacao_display", read_only=True)
    arquivo = serializers.SerializerMethodField()
    modelo = serializers.SerializerMethodField()

    class Meta:
        model = RelatorioFinal
        fields = [
            "id",
            "situacao",
            "situacao_display",
            "solicitado_em",
            "modelo",
            "nome_original_modelo",
            "fora_do_prazo",
            "nome_original",
            "arquivo",
            "enviado_em",
            "justificativa",
            "avaliado_em",
        ]

    def _url(self, nome_rota, relatorio):
        caminho = reverse(nome_rota, kwargs={"pk": relatorio.vinculo_id})
        request = self.context.get("request")
        return request.build_absolute_uri(caminho) if request else caminho

    def get_arquivo(self, relatorio):
        if not relatorio.arquivo:
            return None
        return self._url("bolsistas:relatorio-final-arquivo", relatorio)

    def get_modelo(self, relatorio):
        if not relatorio.modelo:
            return None
        return self._url("bolsistas:relatorio-final-modelo", relatorio)


class MotivoDesligamentoSerializer(serializers.Serializer):
    motivo = serializers.CharField(max_length=5000, trim_whitespace=True)

    def validate_motivo(self, motivo):
        if not motivo.strip():
            raise serializers.ValidationError("Informe o motivo do desligamento.")
        return motivo.strip()


class PedidoDesligamentoSerializer(MotivoDesligamentoSerializer):
    """Pedido do bolsista: motivo em categoria, detalhe e a declaração aceita."""

    categoria = serializers.ChoiceField(choices=MotivoDesligamento.choices)
    declaracao_aceita = serializers.BooleanField()

    def validate_declaracao_aceita(self, aceita):
        if not aceita:
            raise serializers.ValidationError(
                "Aceite a declaração para enviar o pedido de desligamento."
            )
        return aceita


class ConfirmacaoDesligamentoSerializer(serializers.Serializer):
    """O coordenador só confirma o pedido do bolsista; a observação é opcional."""

    observacao = serializers.CharField(
        max_length=5000, required=False, allow_blank=True, default="", trim_whitespace=True
    )


class SolicitacaoDesligamentoSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    origem_display = serializers.CharField(source="get_origem_display", read_only=True)
    aluno_nome = serializers.CharField(source="vinculo.aluno.nome", read_only=True)
    bolsa_id = serializers.IntegerField(source="vinculo.bolsa_id", read_only=True)
    projeto_titulo = serializers.CharField(source="vinculo.bolsa.projeto.titulo", read_only=True)
    solicitante_nome = serializers.CharField(source="solicitante.nome", read_only=True)
    categoria_display = serializers.CharField(source="get_categoria_display", read_only=True)
    decidido_por_nome = serializers.CharField(
        source="decidido_por.nome", read_only=True, default=""
    )
    protocolo = serializers.SerializerMethodField()
    comprovante = serializers.SerializerMethodField()
    processo = serializers.SerializerMethodField()

    class Meta:
        model = SolicitacaoDesligamento
        fields = [
            "id",
            "vinculo",
            "aluno_nome",
            "bolsa_id",
            "projeto_titulo",
            "solicitante_nome",
            "origem",
            "origem_display",
            "categoria",
            "categoria_display",
            "motivo",
            "status",
            "status_display",
            "protocolo",
            "solicitada_em",
            "declaracao_aceita_em",
            "decidida_em",
            "decidido_por_nome",
            "justificativa_decisao",
            "cancelada_em",
            "notificada_area_em",
            "ciencia_area_em",
            "comprovante",
            "processo",
        ]

    def get_protocolo(self, solicitacao):
        return protocolo_do_desligamento(solicitacao)

    def get_comprovante(self, solicitacao):
        return dados_do_comprovante_desligamento(solicitacao)

    def get_processo(self, solicitacao):
        processo = getattr(solicitacao, "processo", None)
        return representar_processo(processo, self.context.get("request"))


class CancelamentoVagaSerializer(serializers.ModelSerializer):
    aluno_nome = serializers.CharField(source="vinculo.aluno.nome", read_only=True)
    bolsa_id = serializers.IntegerField(source="vinculo.bolsa_id", read_only=True)
    projeto_titulo = serializers.CharField(source="vinculo.bolsa.projeto.titulo", read_only=True)
    solicitado_por_nome = serializers.CharField(source="solicitado_por.nome", read_only=True)

    class Meta:
        model = CancelamentoVaga
        fields = [
            "id",
            "vinculo",
            "aluno_nome",
            "bolsa_id",
            "projeto_titulo",
            "solicitado_por_nome",
            "justificativa",
            "cancelada_em",
            "ciencia_area_em",
        ]


class MeuVinculoSerializer(serializers.ModelSerializer):
    """Vínculo visto pelo próprio bolsista, com o que ele precisa para o relatório final."""

    origem_display = serializers.CharField(source="get_origem_display", read_only=True)
    bolsa_id = serializers.IntegerField(source="bolsa.id", read_only=True)
    bolsa_status = serializers.CharField(source="bolsa.status", read_only=True)
    bolsa_tipo_display = serializers.CharField(source="bolsa.get_tipo_display", read_only=True)
    bolsa_modalidade = serializers.CharField(source="bolsa.modalidade", read_only=True)
    hoje = serializers.SerializerMethodField()
    # Texto que o bolsista aceita ao pedir desligamento (o mesmo do comprovante).
    declaracao_desligamento = serializers.SerializerMethodField()
    bolsa_modalidade_display = serializers.CharField(
        source="bolsa.get_modalidade_display", read_only=True
    )
    carga_horaria_semanal = serializers.IntegerField(
        source="bolsa.carga_horaria_semanal", read_only=True
    )
    valor_mensal = serializers.DecimalField(
        source="bolsa.valor_mensal", max_digits=10, decimal_places=2, read_only=True
    )
    data_inicio_vigencia = serializers.DateField(source="bolsa.inicio_vigencia", read_only=True)
    data_fim_vigencia = serializers.DateField(source="bolsa.fim_vigencia", read_only=True)
    projeto_titulo = serializers.CharField(source="bolsa.projeto.titulo", read_only=True)
    coordenador_nome = serializers.CharField(
        source="bolsa.projeto.coordenador_projeto.usuario.nome", read_only=True
    )
    edital_nome = serializers.CharField(source="bolsa.edital.nome", read_only=True)
    edital_ano_codigo = serializers.CharField(source="bolsa.edital.ano_codigo", read_only=True)
    prazo_relatorio = serializers.DateField(
        source="bolsa.edital.data_entrega_relatorios", read_only=True
    )
    prazo_relatorio_encerrado = serializers.SerializerMethodField()
    relatorio = serializers.SerializerMethodField()
    termo = serializers.SerializerMethodField()
    termo_para_assinar_url = serializers.SerializerMethodField()
    pode_enviar_relatorio = serializers.SerializerMethodField()
    motivo_bloqueio = serializers.SerializerMethodField()
    desligamento = serializers.SerializerMethodField()

    class Meta:
        model = VinculoBolsista
        fields = [
            "id",
            "origem",
            "origem_display",
            "status",
            "desligado_em",
            "criado_em",
            "bolsa_id",
            "bolsa_status",
            "bolsa_tipo_display",
            "bolsa_modalidade",
            "bolsa_modalidade_display",
            "hoje",
            "declaracao_desligamento",
            "carga_horaria_semanal",
            "valor_mensal",
            "data_inicio_vigencia",
            "data_fim_vigencia",
            "projeto_titulo",
            "coordenador_nome",
            "edital_nome",
            "edital_ano_codigo",
            "prazo_relatorio",
            "prazo_relatorio_encerrado",
            "relatorio",
            "termo",
            "termo_para_assinar_url",
            "pode_enviar_relatorio",
            "motivo_bloqueio",
            "desligamento",
        ]

    def get_termo(self, vinculo):
        termo = termo_do_vinculo(vinculo)
        return TermoCompromissoSerializer(termo, context=self.context).data if termo else None

    def get_termo_para_assinar_url(self, vinculo):
        """O termo é gerado na hora do download, com os dados atuais do aluno."""
        if vinculo.status != StatusVinculo.AGUARDANDO_TERMO:
            return None
        caminho = reverse("bolsistas:termo-download", kwargs={"pk": vinculo.pk})
        request = self.context.get("request")
        return request.build_absolute_uri(caminho) if request else caminho

    def get_declaracao_desligamento(self, vinculo):
        return declaracao_do_desligamento(vinculo)

    def get_hoje(self, vinculo):
        """Data do servidor, para a tela contar os dias da vigência sem usar o relógio local."""
        return timezone.localdate()

    def get_relatorio(self, vinculo):
        relatorio = relatorio_do_vinculo(vinculo)
        if relatorio is None:
            return None
        return RelatorioFinalSerializer(relatorio, context=self.context).data

    def get_prazo_relatorio_encerrado(self, vinculo):
        return fora_do_prazo(vinculo.bolsa.edital)

    def get_pode_enviar_relatorio(self, vinculo):
        return not motivo_bloqueio_envio(vinculo)

    def get_motivo_bloqueio(self, vinculo):
        return motivo_bloqueio_envio(vinculo)

    def get_desligamento(self, vinculo):
        return _desligamento(vinculo, self.context.get("request"))


class VinculoDaAreaSerializer(serializers.ModelSerializer):
    aluno_nome = serializers.CharField(source="aluno.nome", read_only=True)
    projeto_id = serializers.IntegerField(source="bolsa.projeto_id", read_only=True)
    projeto_titulo = serializers.CharField(source="bolsa.projeto.titulo", read_only=True)
    edital_id = serializers.IntegerField(source="bolsa.edital_id", read_only=True)
    edital_codigo = serializers.CharField(source="bolsa.edital.ano_codigo", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = VinculoBolsista
        fields = [
            "id",
            "aluno_nome",
            "projeto_id",
            "projeto_titulo",
            "edital_id",
            "edital_codigo",
            "status",
            "status_display",
        ]


class VinculoDoCoordenadorSerializer(serializers.ModelSerializer):
    """Bolsista visto pelo coordenador do projeto, com a situação do relatório final."""

    aluno_nome = serializers.CharField(source="aluno.nome", read_only=True)
    aluno_email = serializers.EmailField(source="aluno.email", read_only=True)
    aluno_curso = serializers.SerializerMethodField()
    aluno_periodo = serializers.SerializerMethodField()
    frequencias_recentes = serializers.SerializerMethodField()
    origem_display = serializers.CharField(source="get_origem_display", read_only=True)
    bolsa_id = serializers.IntegerField(source="bolsa.id", read_only=True)
    bolsa_status = serializers.CharField(source="bolsa.status", read_only=True)
    bolsa_tipo_display = serializers.CharField(source="bolsa.get_tipo_display", read_only=True)
    projeto_titulo = serializers.CharField(source="bolsa.projeto.titulo", read_only=True)
    edital_nome = serializers.CharField(source="bolsa.edital.nome", read_only=True)
    edital_ano_codigo = serializers.CharField(source="bolsa.edital.ano_codigo", read_only=True)
    prazo_relatorio = serializers.DateField(
        source="bolsa.edital.data_entrega_relatorios", read_only=True
    )
    prazo_relatorio_encerrado = serializers.SerializerMethodField()
    relatorio = serializers.SerializerMethodField()
    termo = serializers.SerializerMethodField()
    pode_lembrar_termo = serializers.SerializerMethodField()
    motivo_bloqueio_lembrete = serializers.SerializerMethodField()
    pode_solicitar_relatorio = serializers.SerializerMethodField()
    motivo_bloqueio_solicitacao = serializers.SerializerMethodField()
    vaga_cancelada = serializers.SerializerMethodField()
    desligamento = serializers.SerializerMethodField()

    class Meta:
        model = VinculoBolsista
        fields = [
            "id",
            "aluno_nome",
            "aluno_email",
            "aluno_curso",
            "aluno_periodo",
            "data_inicio",
            "criado_em",
            "frequencias_recentes",
            "origem",
            "origem_display",
            "status",
            "desligado_em",
            "bolsa_id",
            "bolsa_status",
            "bolsa_tipo_display",
            "projeto_titulo",
            "edital_nome",
            "edital_ano_codigo",
            "prazo_relatorio",
            "prazo_relatorio_encerrado",
            "relatorio",
            "termo",
            "lembrete_termo_em",
            "pode_lembrar_termo",
            "motivo_bloqueio_lembrete",
            "pode_solicitar_relatorio",
            "motivo_bloqueio_solicitacao",
            "vaga_cancelada",
            "desligamento",
        ]

    def get_aluno_periodo(self, vinculo):
        perfil = getattr(vinculo.aluno, "perfil_aluno", None)
        return perfil.periodo if perfil else None

    def get_aluno_curso(self, vinculo):
        perfil = getattr(vinculo.aluno, "perfil_aluno", None)
        return perfil.curso if perfil else ""

    def get_frequencias_recentes(self, vinculo):
        """Os últimos quatro meses lançados, do mais antigo ao mais recente."""
        lancadas = sorted(vinculo.frequencias.all(), key=lambda f: f.mes_referencia)[-4:]
        return [{"mes": f.mes_referencia, "registrada": f.registrada} for f in lancadas]

    def get_termo(self, vinculo):
        termo = termo_do_vinculo(vinculo)
        return TermoCompromissoSerializer(termo, context=self.context).data if termo else None

    def get_motivo_bloqueio_lembrete(self, vinculo):
        return motivo_bloqueio_lembrete_termo(vinculo, termo_do_vinculo(vinculo))

    def get_pode_lembrar_termo(self, vinculo):
        return not self.get_motivo_bloqueio_lembrete(vinculo)

    def get_relatorio(self, vinculo):
        relatorio = relatorio_do_vinculo(vinculo)
        if relatorio is None:
            return None
        return RelatorioFinalSerializer(relatorio, context=self.context).data

    def get_prazo_relatorio_encerrado(self, vinculo):
        return fora_do_prazo(vinculo.bolsa.edital)

    def get_pode_solicitar_relatorio(self, vinculo):
        return not motivo_bloqueio_solicitacao(vinculo)

    def get_motivo_bloqueio_solicitacao(self, vinculo):
        return motivo_bloqueio_solicitacao(vinculo)

    def get_vaga_cancelada(self, vinculo):
        return getattr(vinculo, "cancelamento_vaga", None) is not None

    def get_desligamento(self, vinculo):
        return _desligamento(vinculo, self.context.get("request"))


def _desligamento(vinculo, request):
    """Etapas de encerramento do vínculo desligado (#575), com o motivo e o protocolo."""
    if vinculo.status != StatusVinculo.DESLIGADO:
        return None
    processo = processo_do_vinculo(vinculo)
    if processo is None:
        return None
    solicitacao = processo.solicitacao
    return {
        **representar_processo(processo, request),
        "protocolo": protocolo_do_desligamento(solicitacao),
        "motivo": solicitacao.motivo,
        "origem": solicitacao.origem,
        "efetivado_em": solicitacao.decidida_em,
    }


def _motivos_em_cache(serializer, bolsa):
    """Motivos de bloqueio da finalização, calculados uma vez por bolsa e serializer:
    `motivos_bloqueio` e `pode_finalizar` usam o mesmo resultado."""
    cache = serializer.__dict__.setdefault("_motivos_por_bolsa", {})
    if bolsa.pk not in cache:
        cache[bolsa.pk] = (
            [] if bolsa.status == StatusBolsa.ENCERRADA else motivos_bloqueio_finalizacao(bolsa)
        )
    return cache[bolsa.pk]


class BolsaParaFinalizarSerializer(serializers.ModelSerializer):
    """Bolsa vista pela coordenação de área, só para acompanhar: quem finaliza é o
    coordenador do projeto, e a área toma ciência das finalizadas."""

    status_display = serializers.CharField(source="get_status_display", read_only=True)
    tipo_display = serializers.CharField(source="get_tipo_display", read_only=True)
    modalidade_display = serializers.CharField(source="get_modalidade_display", read_only=True)
    projeto_titulo = serializers.CharField(source="projeto.titulo", read_only=True)
    coordenador_projeto_nome = serializers.CharField(
        source="projeto.coordenador_projeto.usuario.nome", read_only=True
    )
    edital_nome = serializers.CharField(source="edital.nome", read_only=True)
    edital_ano_codigo = serializers.CharField(source="edital.ano_codigo", read_only=True)
    total_bolsistas = serializers.IntegerField(read_only=True)
    relatorios_aprovados = serializers.IntegerField(read_only=True)
    prazo_relatorio_encerrado = serializers.SerializerMethodField()
    bolsistas_nomes = serializers.SerializerMethodField()
    relatorios_fora_do_prazo = serializers.SerializerMethodField()
    pode_finalizar = serializers.SerializerMethodField()
    motivos_bloqueio = serializers.SerializerMethodField()
    finalizada_por_nome = serializers.CharField(
        source="finalizada_por.nome", read_only=True, default=""
    )
    dias_ate_fim_vigencia = serializers.SerializerMethodField()

    # Vigência efetiva: a da bolsa (exceção) ou a do edital.
    data_inicio_vigencia = serializers.DateField(source="inicio_vigencia", read_only=True)
    data_fim_vigencia = serializers.DateField(source="fim_vigencia", read_only=True)

    class Meta:
        model = Bolsa
        fields = [
            "id",
            "status",
            "status_display",
            "tipo_display",
            "modalidade",
            "modalidade_display",
            "carga_horaria_semanal",
            "data_inicio_vigencia",
            "data_fim_vigencia",
            "dias_ate_fim_vigencia",
            "prazo_relatorio_encerrado",
            "bolsistas_nomes",
            "relatorios_fora_do_prazo",
            "projeto_titulo",
            "coordenador_projeto_nome",
            "edital_nome",
            "edital_ano_codigo",
            "total_bolsistas",
            "relatorios_aprovados",
            "pode_finalizar",
            "motivos_bloqueio",
            "finalizada_em",
            "finalizada_por_nome",
            "ciencia_finalizacao_em",
        ]

    def get_prazo_relatorio_encerrado(self, bolsa):
        return prazo_relatorio_encerrado(bolsa)

    def get_dias_ate_fim_vigencia(self, bolsa):
        """Dias até o fim da vigência, contados pelo servidor (negativo depois do fim)."""
        fim = bolsa.fim_vigencia
        return (fim - timezone.localdate()).days if fim else None

    def get_bolsistas_nomes(self, bolsa):
        # Na bolsa encerrada, os bolsistas que concluíram; em andamento, os ativos.
        return [v.aluno.nome for v in bolsa.vinculos.all() if v.status == StatusVinculo.ATIVO]

    def get_relatorios_fora_do_prazo(self, bolsa):
        """Bolsistas cujo relatório final foi entregue depois do prazo do edital."""
        return [
            v.aluno.nome
            for v in bolsa.vinculos.all()
            if v.status == StatusVinculo.ATIVO
            and (relatorio := relatorio_do_vinculo(v))
            and relatorio.fora_do_prazo
        ]

    def get_motivos_bloqueio(self, bolsa):
        return _motivos_em_cache(self, bolsa)

    def get_pode_finalizar(self, bolsa):
        """Pronta para o coordenador do projeto finalizar; a área só acompanha."""
        return bolsa.status != StatusBolsa.ENCERRADA and not self.get_motivos_bloqueio(bolsa)


class BolsaDoCoordenadorProjetoSerializer(serializers.ModelSerializer):
    """Bolsa vista pelo coordenador do projeto na Finalização: bolsistas ativos com o
    relatório final, o que impede finalizar e a ciência da coordenação de área."""

    status_display = serializers.CharField(source="get_status_display", read_only=True)
    tipo_display = serializers.CharField(source="get_tipo_display", read_only=True)
    modalidade_display = serializers.CharField(source="get_modalidade_display", read_only=True)
    projeto_titulo = serializers.CharField(source="projeto.titulo", read_only=True)
    edital_nome = serializers.CharField(source="edital.nome", read_only=True)
    edital_ano_codigo = serializers.CharField(source="edital.ano_codigo", read_only=True)
    prazo_relatorio = serializers.DateField(source="edital.data_entrega_relatorios", read_only=True)
    prazo_relatorio_encerrado = serializers.SerializerMethodField()
    finalizada_por_nome = serializers.CharField(
        source="finalizada_por.nome", read_only=True, default=""
    )
    bolsistas = serializers.SerializerMethodField()
    motivos_bloqueio = serializers.SerializerMethodField()
    pode_finalizar = serializers.SerializerMethodField()

    # Vigência efetiva: a da bolsa (exceção) ou a do edital.
    data_inicio_vigencia = serializers.DateField(source="inicio_vigencia", read_only=True)
    data_fim_vigencia = serializers.DateField(source="fim_vigencia", read_only=True)
    dias_ate_fim_vigencia = serializers.SerializerMethodField()

    class Meta:
        model = Bolsa
        fields = [
            "id",
            "status",
            "status_display",
            "tipo_display",
            "modalidade",
            "modalidade_display",
            "carga_horaria_semanal",
            "projeto_titulo",
            "edital_nome",
            "edital_ano_codigo",
            "data_inicio_vigencia",
            "data_fim_vigencia",
            "dias_ate_fim_vigencia",
            "prazo_relatorio",
            "prazo_relatorio_encerrado",
            "finalizada_em",
            "finalizada_por_nome",
            "ciencia_finalizacao_em",
            "bolsistas",
            "motivos_bloqueio",
            "pode_finalizar",
        ]

    def get_prazo_relatorio_encerrado(self, bolsa):
        return prazo_relatorio_encerrado(bolsa)

    def get_bolsistas(self, bolsa):
        ativos = [v for v in bolsa.vinculos.all() if v.status == StatusVinculo.ATIVO]
        return VinculoDoCoordenadorSerializer(ativos, many=True, context=self.context).data

    def get_dias_ate_fim_vigencia(self, bolsa):
        """Dias até o fim da vigência, contados pelo servidor (negativo depois do fim)."""
        fim = bolsa.fim_vigencia
        return (fim - timezone.localdate()).days if fim else None

    def get_motivos_bloqueio(self, bolsa):
        return _motivos_em_cache(self, bolsa)

    def get_pode_finalizar(self, bolsa):
        return bolsa.status != StatusBolsa.ENCERRADA and not self.get_motivos_bloqueio(bolsa)


class VinculoDiretoDaAreaSerializer(serializers.Serializer):
    """Vínculo direto aprovado, visto pela coordenação de área em Movimentações."""

    id = serializers.IntegerField()
    aluno_nome = serializers.CharField(source="aluno.nome")
    projeto_titulo = serializers.CharField(source="bolsa.projeto.titulo")
    modalidade = serializers.CharField(source="bolsa.modalidade")
    carga_horaria_semanal = serializers.IntegerField(source="bolsa.carga_horaria_semanal")
    coordenador_nome = serializers.CharField(source="coordenador_solicitante.nome")
    data_decisao = serializers.DateTimeField()
    ciencia_area_em = serializers.DateTimeField()
