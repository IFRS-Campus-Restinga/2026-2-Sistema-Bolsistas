from django.conf import settings
from django.core.validators import MaxValueValidator, MinLengthValidator, MinValueValidator
from django.db import models
from django.utils import timezone

# Fases do cronograma do edital, como no protótipo: (rótulo, campo do fim).
FASES_DO_EDITAL = [
    ("Inscrições", "data_fechamento_inscricoes"),
    ("Homologação", "data_homologacao"),
    ("Recursos", "data_recurso_homologacao_fim"),
    ("Resultado", "data_resultado"),
    ("Vigência", "data_fim_vigencia"),
]


EXTENSOES_MODELO_TERMO_DESLIGAMENTO = ["pdf", "doc", "docx", "odt"]


def caminho_modelo_termo_desligamento(instance, filename):
    return f"editais/{instance.pk}/termo_desligamento/{filename}"


class Edital(models.Model):
    class Status(models.TextChoices):
        RASCUNHO = "RASCUNHO", "Rascunho"
        EM_VIGOR = "EM_VIGOR", "Em vigor"
        ENCERRADO = "ENCERRADO", "Encerrado"
        ARQUIVADO = "ARQUIVADO", "Arquivado"

    nome = models.CharField(
        max_length=200,
        validators=[MinLengthValidator(3)],
        help_text="Nome do edital (mínimo de 3 caracteres)",
    )
    ano_codigo = models.CharField(
        max_length=8,
        unique=True,
        help_text="Ano e código do edital (ex: 2026-005)",
    )
    link_documento_oficial = models.URLField(
        max_length=500, help_text="Link para o documento oficial do edital"
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.RASCUNHO,
        help_text="Status do edital",
    )

    # Datas importantes do edital, podem ser nulas se ainda não foram definidas
    data_abertura_inscricoes = models.DateField(
        null=True,
        blank=True,
        help_text="Data de abertura das inscrições",
    )
    data_fechamento_inscricoes = models.DateField(
        null=True,
        blank=True,
        help_text="Data de fechamento das inscrições",
    )
    data_homologacao = models.DateField(
        null=True,
        blank=True,
        help_text="Data de homologação do edital",
    )
    data_recurso_homologacao_inicio = models.DateField(
        null=True,
        blank=True,
        help_text="Data de início dos recursos de homologação",
    )
    data_recurso_homologacao_fim = models.DateField(
        null=True,
        blank=True,
        help_text="Data de fim dos recursos de homologação",
    )
    data_resultado = models.DateField(
        null=True,
        blank=True,
        help_text="Data de divulgação do resultado final",
    )
    data_entrega_relatorios = models.DateField(
        null=True,
        blank=True,
        help_text="Data de entrega dos relatórios finais",
    )
    # Vigência das bolsas do edital; uma bolsa pode ter datas próprias como exceção.
    data_inicio_vigencia = models.DateField(
        null=True,
        blank=True,
        help_text="Início da vigência das bolsas do edital",
    )
    data_fim_vigencia = models.DateField(
        null=True,
        blank=True,
        help_text="Fim da vigência das bolsas do edital",
    )
    dia_limite_frequencia = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(31)],
        help_text=(
            "Dia do mês seguinte até o qual a frequência do mês deve ser lançada. "
            "Em meses mais curtos, vale o último dia."
        ),
    )
    # Modelo do termo de desligamento das bolsas do edital (#575): o bolsista desligado
    # baixa, assina e envia.
    modelo_termo_desligamento = models.FileField(
        upload_to=caminho_modelo_termo_desligamento, blank=True
    )
    nome_original_modelo_termo_desligamento = models.CharField(
        max_length=255, blank=True, default=""
    )

    def __str__(self):
        return f"{self.nome} ({self.ano_codigo})"

    def inscricoes_encerradas(self):
        fechamento = self.data_fechamento_inscricoes
        return bool(fechamento and timezone.localdate() > fechamento)

    def janela_inscricao_aberta(self):
        abertura = self.data_abertura_inscricoes
        fechamento = self.data_fechamento_inscricoes
        if not abertura or not fechamento:
            return False
        return abertura <= timezone.localdate() <= fechamento

    def recursos_homologacao_encerrados(self):
        fim = self.data_recurso_homologacao_fim
        return bool(fim and timezone.localdate() > fim)

    def janela_recurso_homologacao_aberta(self):
        inicio = self.data_recurso_homologacao_inicio
        fim = self.data_recurso_homologacao_fim
        if not inicio or not fim:
            return False
        return inicio <= timezone.localdate() <= fim

    def fases_do_cronograma(self, fim_vigencia=None):
        """Fases com a data de fim e a atual. `fim_vigencia` substitui a do edital (exceção
        da bolsa)."""
        hoje = timezone.localdate()
        fases = [
            {"rotulo": rotulo, "fim": getattr(self, campo)} for rotulo, campo in FASES_DO_EDITAL
        ]
        if fim_vigencia is not None:
            fases[-1]["fim"] = fim_vigencia
        # Fase atual: a primeira que ainda não terminou (sem data conta como não terminada).
        atual = next(
            (i for i, fase in enumerate(fases) if fase["fim"] is None or fase["fim"] >= hoje),
            len(fases),
        )
        return {"fases": fases, "atual": atual}


class AlteracaoCronograma(models.Model):
    edital = models.ForeignKey(
        Edital,
        on_delete=models.PROTECT,
        related_name="historico_cronograma",
    )
    campo = models.CharField(max_length=50)
    data_anterior = models.DateField(null=True, blank=True)
    data_nova = models.DateField(null=True, blank=True)
    responsavel = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="alteracoes_cronograma",
    )
    alterado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-alterado_em", "-id"]

    def __str__(self):
        return f"{self.edital_id}: {self.campo}"
