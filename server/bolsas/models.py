from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Coalesce

from editais.models import Edital
from projetos.models import Projeto


class Modalidade(models.TextChoices):
    BICT = "BICT", "Bolsa de Iniciação Científica"
    BIDTI = "BIDTI", "Bolsa de Iniciação ao Desenvolvimento Tecnológico e Inovação"
    BAT = "BAT", "Bolsa de Apoio Técnico"


class TipoBolsa(models.TextChoices):
    ENSINO = "ENSINO", "Ensino"
    PESQUISA = "PESQUISA", "Pesquisa"
    EXTENSAO = "EXTENSAO", "Extensão"
    INDISSOCIAVEL = "INDISSOCIAVEL", "Indissociável"


class StatusBolsa(models.TextChoices):
    # Aprovada pela coordenação de área, a bolsa vai direto de SOLICITADA para ABERTA.
    SOLICITADA = "SOLICITADA", "Solicitada"
    REJEITADA = "REJEITADA", "Rejeitada"
    ABERTA = "ABERTA", "Aberta"
    EM_SELECAO = "EM_SELECAO", "Em Seleção"
    PREENCHIDA = "PREENCHIDA", "Preenchida"
    ENCERRADA = "ENCERRADA", "Encerrada"
    CANCELADA = "CANCELADA", "Cancelada"


# Depois da aprovação da coordenação de área, a bolsa não muda mais; só as etapas.
STATUS_EDITAVEIS = [StatusBolsa.SOLICITADA]
STATUS_BOLSA_FINALIZADOS = [StatusBolsa.REJEITADA, StatusBolsa.ENCERRADA, StatusBolsa.CANCELADA]


class TipoBolsaModalidade(models.Model):
    """Catálogo institucional fixo: cada modalidade + carga horária e seu valor máximo."""

    modalidade = models.CharField(max_length=10, choices=Modalidade.choices)
    carga_horaria_semanal = models.PositiveIntegerField()
    valor_maximo = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ["id"]
        verbose_name = "tipo de bolsa (modalidade + CH)"
        verbose_name_plural = "tipos de bolsa (modalidade + CH)"
        constraints = [
            models.UniqueConstraint(
                fields=["modalidade", "carga_horaria_semanal"],
                name="uniq_tipo_bolsa_modalidade_ch",
            )
        ]

    def __str__(self):
        return f"{self.modalidade} - {self.carga_horaria_semanal}h"


class EditalValorBolsa(models.Model):
    """Combinação do catálogo disponível em um edital, com o valor mensal daquele edital."""

    edital = models.ForeignKey(Edital, on_delete=models.CASCADE, related_name="valores_bolsa")
    tipo_bolsa_modalidade = models.ForeignKey(
        TipoBolsaModalidade, on_delete=models.PROTECT, related_name="valores_edital"
    )
    valor_mensal = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )

    class Meta:
        ordering = ["tipo_bolsa_modalidade_id"]
        verbose_name = "valor de bolsa do edital"
        verbose_name_plural = "valores de bolsa do edital"
        constraints = [
            models.UniqueConstraint(
                fields=["edital", "tipo_bolsa_modalidade"],
                name="uniq_valor_bolsa_por_edital",
            )
        ]

    def __str__(self):
        return f"{self.edital} - {self.tipo_bolsa_modalidade}: R$ {self.valor_mensal}"


PESO_TOTAL = Decimal("100")


def caminho_arquivo_bolsa(instance, filename):
    return f"bolsas/{instance.pk}/{filename}"


class Bolsa(models.Model):
    projeto = models.ForeignKey(Projeto, on_delete=models.CASCADE, related_name="bolsas")
    edital = models.ForeignKey(Edital, on_delete=models.PROTECT, related_name="bolsas")
    tipo = models.CharField(
        max_length=20,
        choices=TipoBolsa.choices,
        help_text="Define qual Coordenador de Área aprova/rejeita esta bolsa.",
    )
    modalidade = models.CharField(max_length=10, choices=Modalidade.choices)
    carga_horaria_semanal = models.PositiveIntegerField()
    valor_mensal = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Copiado da tabela de valores do edital (modalidade + carga horária).",
    )
    quantidade_vagas = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
        help_text="Quantidade de vagas (titulares) ofertadas nesta bolsa.",
    )
    prerequisitos = models.TextField(blank=True, default="")
    metodologia_avaliacao = models.TextField(blank=True, default="")
    nota_minima = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        null=True,
        blank=True,
    )
    # Exceção: só preenchidas quando a bolsa tem vigência diferente da do edital.
    data_inicio_vigencia = models.DateField(null=True, blank=True)
    data_fim_vigencia = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=15,
        choices=StatusBolsa.choices,
        default=StatusBolsa.SOLICITADA,
    )
    data_solicitacao = models.DateTimeField(auto_now_add=True)
    data_decisao = models.DateTimeField(null=True, blank=True)
    justificativa_decisao = models.TextField(blank=True, default="")
    coordenador_area = models.ForeignKey(
        "accounts.CoordenadorArea",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="bolsas_avaliadas",
        help_text="Coordenador de Área que aprovou/rejeitou esta bolsa.",
    )
    # Finalização feita pelo coordenador do projeto; a coordenação de área só toma ciência.
    finalizada_em = models.DateTimeField(null=True, blank=True)
    finalizada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="bolsas_finalizadas",
    )
    ciencia_finalizacao_em = models.DateTimeField(null=True, blank=True)
    ciencia_finalizacao_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="ciencias_de_finalizacao",
    )

    class Meta:
        ordering = ["-data_solicitacao"]

    def __str__(self):
        return f"{self.get_tipo_display()} - {self.carga_horaria_semanal}h ({self.get_status_display()})"

    @property
    def inicio_vigencia(self):
        """Início da vigência: o da própria bolsa (exceção) ou o do edital."""
        return self.data_inicio_vigencia or self.edital.data_inicio_vigencia

    @property
    def fim_vigencia(self):
        """Fim da vigência: o da própria bolsa (exceção) ou o do edital."""
        return self.data_fim_vigencia or self.edital.data_fim_vigencia

    def _motivo_inscricoes_encerradas(self, o_que):
        if self.edital.inscricoes_encerradas():
            return (
                "O prazo de inscrições do edital terminou em "
                f"{self.edital.data_fechamento_inscricoes:%d/%m/%Y}; "
                f"{o_que} não pode mais ser alterada."
            )
        return ""

    def motivo_bloqueio_edicao(self):
        """Só a bolsa solicitada (ainda não aprovada pela área) pode ser editada."""
        if self.status not in STATUS_EDITAVEIS:
            return (
                f'Uma bolsa "{self.get_status_display()}" não pode mais ser editada; '
                "só a bolsa solicitada, antes da aprovação, pode ser alterada."
            )
        return self._motivo_inscricoes_encerradas("a bolsa")

    def motivo_bloqueio_etapas(self):
        """Etapas só na bolsa aberta (aprovada) e até o fim das inscrições."""
        if self.status == StatusBolsa.SOLICITADA:
            return (
                "As etapas de avaliação só podem ser cadastradas depois que a bolsa for aprovada."
            )
        if self.status != StatusBolsa.ABERTA:
            return f'As etapas de uma bolsa "{self.get_status_display()}" não podem mais ser alteradas.'
        return self._motivo_inscricoes_encerradas("a etapa")

    def pesos_efetivos_etapas(self):
        etapas = list(self.etapas.all())
        indefinidas = [etapa for etapa in etapas if etapa.peso is None]
        soma_definidos = sum((e.peso for e in etapas if e.peso is not None), Decimal("0"))
        cota = None
        if indefinidas:
            resto = max(PESO_TOTAL - soma_definidos, Decimal("0"))
            cota = (resto / len(indefinidas)).quantize(Decimal("0.01"), ROUND_HALF_UP)
        return {etapa.id: etapa.peso if etapa.peso is not None else cota for etapa in etapas}

    def aviso_pesos_etapas(self):
        etapas = list(self.etapas.all())
        if not etapas:
            return ""
        indefinidas = sum(1 for etapa in etapas if etapa.peso is None)
        soma = sum((e.peso for e in etapas if e.peso is not None), Decimal("0"))
        if indefinidas and soma >= PESO_TOTAL:
            return (
                f"Os pesos definidos já somam {soma}%; as etapas sem peso ficariam com 0%. "
                "Ajuste os pesos ou remova essas etapas."
            )
        if not indefinidas and soma != PESO_TOTAL:
            return f"A soma dos pesos é {soma}%, mas precisa fechar 100%."
        return ""


class EtapaAvaliacao(models.Model):
    bolsa = models.ForeignKey(Bolsa, on_delete=models.CASCADE, related_name="etapas")
    nome = models.CharField(max_length=100)
    peso = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01")), MaxValueValidator(PESO_TOTAL)],
        help_text="Peso da etapa em %. Vazio = divide igualmente o que sobra de 100%.",
    )
    data_hora = models.DateTimeField(
        null=True, blank=True, help_text="Data e hora em que a etapa acontece."
    )
    local = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Local (ex.: Sala 204) ou link da reunião online.",
    )

    class Meta:
        ordering = ["id"]
        verbose_name = "etapa de avaliação"
        verbose_name_plural = "etapas de avaliação"

    def __str__(self):
        return f"{self.nome} ({self.peso if self.peso is not None else 'peso igual'})"


def fim_vigencia_efetivo():
    """Expressão do fim da vigência para filtrar e ordenar no banco (bolsa ou edital)."""
    return Coalesce("data_fim_vigencia", "edital__data_fim_vigencia")


class TipoRevisaoBolsa(models.TextChoices):
    COBRANCA = "COBRANCA", "Análise cobrada"
    REANALISE = "REANALISE", "Reanálise pedida"


class RevisaoBolsa(models.Model):
    """Revisão pedida pelo administrador à coordenação de área (US102).

    Cobrança: a bolsa continua solicitada. Reanálise: a decisão anterior (guardada aqui) foi
    desfeita e a bolsa voltou para solicitada. A revisão fica ativa até a área decidir.
    """

    bolsa = models.ForeignKey(Bolsa, on_delete=models.CASCADE, related_name="revisoes")
    tipo = models.CharField(max_length=10, choices=TipoRevisaoBolsa.choices)
    mensagem = models.TextField()
    solicitada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="revisoes_de_bolsa"
    )
    solicitada_em = models.DateTimeField(auto_now_add=True)
    decisao_anterior_status = models.CharField(max_length=20, blank=True, default="")
    decisao_anterior_por = models.CharField(max_length=150, blank=True, default="")
    decisao_anterior_em = models.DateTimeField(null=True, blank=True)
    decisao_anterior_justificativa = models.TextField(blank=True, default="")
    resolvida_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-solicitada_em", "-id"]
        verbose_name = "revisão de bolsa"
        verbose_name_plural = "revisões de bolsa"

    def __str__(self):
        return f"{self.get_tipo_display()} · bolsa {self.bolsa_id}"


def revisao_ativa(bolsa):
    """Revisão pedida pelo administrador que ainda espera a coordenação de área."""
    return next((revisao for revisao in bolsa.revisoes.all() if revisao.resolvida_em is None), None)


def motivo_bloqueio_revisao(bolsa, total_inscritos=None):
    """Por que o administrador não pode cobrar nem pedir reanálise (vazio quando pode)."""
    if bolsa.status == StatusBolsa.SOLICITADA:
        if revisao_ativa(bolsa):
            return "A revisão já foi solicitada e aguarda a coordenação de área."
        return ""
    if bolsa.status == StatusBolsa.REJEITADA:
        return ""
    if bolsa.status == StatusBolsa.ABERTA:
        if total_inscritos is None:
            total_inscritos = bolsa.inscricoes.exclude(status__in=["RASCUNHO", "CANCELADA"]).count()
        if total_inscritos or bolsa.vinculos.exists():
            return (
                "A bolsa já tem inscritos ou bolsistas; reabrir a análise deixaria esses "
                "candidatos sem bolsa."
            )
        return ""
    return "Só bolsas solicitadas, rejeitadas ou abertas sem inscritos podem ser revistas."
