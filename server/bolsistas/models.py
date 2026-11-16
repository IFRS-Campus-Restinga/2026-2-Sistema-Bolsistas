from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models import Q
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.utils import timezone

from bolsas.models import Bolsa


class OrigemVinculo(models.TextChoices):
    SELECAO = "SELECAO", "Seleção"
    VINCULO_DIRETO = "VINCULO_DIRETO", "Vínculo direto"


class StatusVinculo(models.TextChoices):
    AGUARDANDO_TERMO = "AGUARDANDO_TERMO", "Aguardando termo"
    ATIVO = "ATIVO", "Ativo"
    DESLIGADO = "DESLIGADO", "Desligado"


class VinculoBolsista(models.Model):
    """O aluno como bolsista de uma bolsa, venha ele da seleção ou do vínculo direto."""

    bolsa = models.ForeignKey(Bolsa, on_delete=models.PROTECT, related_name="vinculos")
    aluno = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="vinculos_bolsista"
    )
    origem = models.CharField(max_length=15, choices=OrigemVinculo.choices)
    indicacao = models.OneToOneField(
        "selecao.IndicacaoBolsista",
        on_delete=models.PROTECT,
        related_name="vinculo",
        null=True,
        blank=True,
    )
    convite = models.OneToOneField(
        "vinculo_direto.ConviteVinculoDireto",
        on_delete=models.PROTECT,
        related_name="vinculo",
        null=True,
        blank=True,
    )
    status = models.CharField(
        max_length=20,
        choices=StatusVinculo.choices,
        default=StatusVinculo.ATIVO,
    )
    data_inicio = models.DateField(null=True, blank=True)
    lembrete_termo_em = models.DateTimeField(null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    desligado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["criado_em", "id"]
        verbose_name = "vínculo de bolsista"
        verbose_name_plural = "vínculos de bolsista"
        constraints = [
            models.UniqueConstraint(
                fields=["bolsa", "aluno"], name="uniq_vinculo_por_bolsa_e_aluno"
            ),
            models.CheckConstraint(
                condition=(
                    Q(origem="SELECAO", indicacao__isnull=False, convite__isnull=True)
                    | Q(origem="VINCULO_DIRETO", indicacao__isnull=True, convite__isnull=False)
                ),
                name="vinculo_origem_coerente",
            ),
        ]

    def __str__(self):
        return f"{self.aluno} na bolsa {self.bolsa_id} ({self.get_origem_display()})"


EXTENSOES_TERMO_ALUNO = ["docx"]
EXTENSOES_TERMO_FINAL = ["pdf"]
TAMANHO_MAX_TERMO_MB = 10


def caminho_termo_gerado(instance, filename):
    return f"termos_compromisso/{instance.vinculo_id}/gerado/{filename}"


def caminho_termo_assinado(instance, filename):
    return f"termos_compromisso/{instance.vinculo_id}/assinado/{filename}"


def caminho_termo_assinado_aluno(instance, filename):
    return f"termos_compromisso/{instance.vinculo_id}/aluno/{filename}"


class TipoTermo(models.TextChoices):
    MAIOR = "MAIOR", "Estudante maior de idade"
    MENOR = "MENOR", "Estudante menor de idade"


class TermoCompromisso(models.Model):
    vinculo = models.OneToOneField(
        VinculoBolsista, on_delete=models.CASCADE, related_name="termo_compromisso"
    )
    tipo = models.CharField(max_length=10, choices=TipoTermo.choices)
    data_nascimento = models.DateField()
    nome_responsavel_legal = models.CharField(max_length=150, blank=True, default="")
    arquivo_gerado = models.FileField(upload_to=caminho_termo_gerado)
    gerado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="termos_gerados",
    )
    gerado_em = models.DateTimeField(auto_now_add=True)
    arquivo_assinado_aluno = models.FileField(
        upload_to=caminho_termo_assinado_aluno,
        blank=True,
    )
    nome_original_assinado_aluno = models.CharField(max_length=255, blank=True, default="")
    enviado_aluno_em = models.DateTimeField(null=True, blank=True)
    motivo_recusa_aluno = models.TextField(blank=True, default="")
    arquivo_assinado = models.FileField(upload_to=caminho_termo_assinado, blank=True)
    nome_original_assinado = models.CharField(max_length=255, blank=True, default="")
    enviado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="termos_assinados_enviados",
    )
    enviado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "termo de compromisso"
        verbose_name_plural = "termos de compromisso"

    def __str__(self):
        return f"Termo do vínculo {self.vinculo_id}"

    @property
    def assinado(self):
        return bool(self.arquivo_assinado)

    @property
    def aluno_assinou(self):
        return bool(self.arquivo_assinado_aluno)


@receiver(pre_delete, sender=TermoCompromisso)
def _remover_arquivos_termo(sender, instance, **kwargs):
    instance.arquivo_gerado.delete(save=False)
    instance.arquivo_assinado_aluno.delete(save=False)
    instance.arquivo_assinado.delete(save=False)


class OrigemDesligamento(models.TextChoices):
    ALUNO = "ALUNO", "Aluno"
    COORDENADOR_PROJETO = "COORDENADOR_PROJETO", "Coordenador de Projeto"


class StatusSolicitacaoDesligamento(models.TextChoices):
    PENDENTE = "PENDENTE", "Pendente"
    APROVADA = "APROVADA", "Aprovada"
    # Só pedidos antigos: o coordenador não recusa mais o pedido do bolsista.
    REJEITADA = "REJEITADA", "Rejeitada"
    CANCELADA = "CANCELADA", "Cancelada"


class MotivoDesligamento(models.TextChoices):
    CONCLUSAO_CURSO = "CONCLUSAO_CURSO", "Conclusão, trancamento ou troca de curso"
    OUTRA_BOLSA = "OUTRA_BOLSA", "Outra bolsa ou estágio"
    TRABALHO = "TRABALHO", "Trabalho"
    SAUDE = "SAUDE", "Saúde"
    PESSOAL = "PESSOAL", "Motivos pessoais ou familiares"
    OUTRO = "OUTRO", "Outro"


class SolicitacaoDesligamento(models.Model):
    vinculo = models.ForeignKey(
        VinculoBolsista,
        on_delete=models.PROTECT,
        related_name="solicitacoes_desligamento",
    )
    solicitante = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="desligamentos_solicitados",
    )
    origem = models.CharField(max_length=25, choices=OrigemDesligamento.choices)
    # Categoria do motivo: obrigatória no pedido do bolsista; vazia nos antigos.
    categoria = models.CharField(
        max_length=20, choices=MotivoDesligamento.choices, blank=True, default=""
    )
    motivo = models.TextField()
    # O bolsista aceita a declaração de ciência ao enviar o pedido.
    declaracao_aceita_em = models.DateTimeField(null=True, blank=True)
    cancelada_em = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=10,
        choices=StatusSolicitacaoDesligamento.choices,
        default=StatusSolicitacaoDesligamento.PENDENTE,
    )
    solicitada_em = models.DateTimeField(auto_now_add=True)
    decidido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="desligamentos_decididos",
    )
    decidida_em = models.DateTimeField(null=True, blank=True)
    justificativa_decisao = models.TextField(blank=True, default="")
    notificada_area_em = models.DateTimeField(null=True, blank=True)
    ciencia_area_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-solicitada_em", "-id"]
        verbose_name = "solicitação de desligamento"
        verbose_name_plural = "solicitações de desligamento"
        constraints = [
            models.UniqueConstraint(
                fields=["vinculo"],
                condition=Q(status="PENDENTE"),
                name="uniq_desligamento_pendente_por_vinculo",
            )
        ]

    def __str__(self):
        return f"Desligamento do vínculo {self.vinculo_id} ({self.get_status_display()})"


class CancelamentoVaga(models.Model):
    vinculo = models.OneToOneField(
        VinculoBolsista,
        on_delete=models.PROTECT,
        related_name="cancelamento_vaga",
    )
    solicitado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="vagas_canceladas",
    )
    justificativa = models.TextField()
    cancelada_em = models.DateTimeField(auto_now_add=True)
    ciencia_area_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-cancelada_em", "-id"]
        verbose_name = "cancelamento de vaga"
        verbose_name_plural = "cancelamentos de vagas"

    def __str__(self):
        return f"Vaga cancelada a partir do vínculo {self.vinculo_id}"


class SituacaoRelatorio(models.TextChoices):
    SOLICITADO = "SOLICITADO", "Solicitado"
    AGUARDANDO_AVALIACAO = "AGUARDANDO_AVALIACAO", "Aguardando avaliação"
    APROVADO = "APROVADO", "Aprovado"
    REPROVADO = "REPROVADO", "Reprovado"


SITUACOES_QUE_ACEITAM_ENVIO = [
    SituacaoRelatorio.SOLICITADO,
    SituacaoRelatorio.AGUARDANDO_AVALIACAO,
    SituacaoRelatorio.REPROVADO,
]

EXTENSOES_RELATORIO = ["pdf"]
TAMANHO_MAX_RELATORIO_MB = 10

# Modelo opcional que o coordenador anexa ao solicitar, para o bolsista seguir o formato.
EXTENSOES_MODELO_RELATORIO = ["pdf", "doc", "docx", "odt"]


def caminho_relatorio(instance, filename):
    return f"relatorios_finais/{instance.vinculo_id}/{filename}"


def caminho_modelo_relatorio(instance, filename):
    return f"relatorios_finais/{instance.vinculo_id}/modelo/{filename}"


class RelatorioFinal(models.Model):
    """Relatório final do bolsista.

    Nasce quando o coordenador do projeto o solicita; o aluno envia o arquivo, e um reenvio
    substitui o arquivo e volta para avaliação.
    """

    vinculo = models.OneToOneField(
        VinculoBolsista, on_delete=models.CASCADE, related_name="relatorio_final"
    )
    solicitado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="relatorios_solicitados"
    )
    solicitado_em = models.DateTimeField(default=timezone.now)
    modelo = models.FileField(
        upload_to=caminho_modelo_relatorio,
        validators=[FileExtensionValidator(EXTENSOES_MODELO_RELATORIO)],
        blank=True,
    )
    nome_original_modelo = models.CharField(max_length=255, blank=True, default="")
    arquivo = models.FileField(
        upload_to=caminho_relatorio,
        validators=[FileExtensionValidator(EXTENSOES_RELATORIO)],
        blank=True,
    )
    nome_original = models.CharField(max_length=255, blank=True, default="")
    enviado_em = models.DateTimeField(null=True, blank=True)
    fora_do_prazo = models.BooleanField(
        default=False, help_text="Enviado depois do prazo de entrega do edital."
    )
    situacao = models.CharField(
        max_length=25,
        choices=SituacaoRelatorio.choices,
        default=SituacaoRelatorio.SOLICITADO,
    )
    justificativa = models.TextField(blank=True, default="")
    avaliado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="relatorios_avaliados",
        null=True,
        blank=True,
    )
    avaliado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "relatório final"
        verbose_name_plural = "relatórios finais"
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(situacao="SOLICITADO", arquivo="", enviado_em__isnull=True)
                    | (~Q(situacao="SOLICITADO") & ~Q(arquivo="") & Q(enviado_em__isnull=False))
                ),
                name="relatorio_arquivo_coerente_com_situacao",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        situacao__in=["SOLICITADO", "AGUARDANDO_AVALIACAO"],
                        avaliado_por__isnull=True,
                        avaliado_em__isnull=True,
                    )
                    | Q(
                        situacao__in=["APROVADO", "REPROVADO"],
                        avaliado_por__isnull=False,
                        avaliado_em__isnull=False,
                    )
                ),
                name="relatorio_parecer_coerente_com_situacao",
            ),
            models.CheckConstraint(
                condition=~Q(situacao="REPROVADO", justificativa=""),
                name="relatorio_reprovado_exige_justificativa",
            ),
        ]

    def __str__(self):
        return f"Relatório final do vínculo {self.vinculo_id} ({self.get_situacao_display()})"

    @property
    def aceita_envio(self):
        return self.situacao in SITUACOES_QUE_ACEITAM_ENVIO


@receiver(pre_delete, sender=RelatorioFinal)
def _remover_relatorio_do_disco(sender, instance, **kwargs):
    instance.arquivo.delete(save=False)
    instance.modelo.delete(save=False)
