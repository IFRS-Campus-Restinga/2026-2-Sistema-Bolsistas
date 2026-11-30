from django.conf import settings
from django.db import models
from django.db.models import Q

from accounts.models import TipoArea
from bolsistas.models import VinculoBolsista


class StatusFrequencia(models.TextChoices):
    """Situação de um bolsista em um mês, vista no painel do coordenador de área."""

    REGISTRADA = "REGISTRADA", "Registrada"
    NAO_REGISTRADA = "NAO_REGISTRADA", "Não Registrada"
    NAO_INFORMADO = "NAO_INFORMADO", "Não Informado"


class StatusPagamento(models.TextChoices):
    PENDENTE = "PENDENTE", "Pendente"
    AUTORIZADO = "AUTORIZADO", "Autorizado"
    NEGADO = "NEGADO", "Negado"


class TipoPergunta(models.TextChoices):
    SIM_NAO = "SIM_NAO", "Sim ou não"
    TEXTO = "TEXTO", "Texto"
    ESCOLHA = "ESCOLHA", "Múltipla escolha"


def caminho_modelo_frequencia(instance, filename):
    return f"frequencias/modelos/{instance.area.lower()}/{filename}"


def caminho_anexo_frequencia(instance, filename):
    return f"frequencias/anexos/{instance.vinculo_id}/{filename}"


class FormularioFrequencia(models.Model):
    """Perguntas do lançamento mensal de uma área (#574); ver frequencias/formulario.py.

    `perguntas` = lista de {id, texto, tipo, opcoes, obrigatoria, decide_pagamento}.
    """

    area = models.CharField(max_length=20, choices=TipoArea.choices, unique=True)
    perguntas = models.JSONField(default=list)
    documento_modelo = models.FileField(upload_to=caminho_modelo_frequencia, blank=True)
    nome_original_modelo = models.CharField(max_length=255, blank=True, default="")
    documento_obrigatorio = models.BooleanField(default=False)
    atualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="formularios_frequencia",
    )
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "formulário de frequência"
        verbose_name_plural = "formulários de frequência"

    def __str__(self):
        return f"Formulário de frequência · {self.get_area_display()}"


class FrequenciaVigenteManager(models.Manager):
    """Esconde os lançamentos anulados (mês reaberto), que ficam só no histórico."""

    def get_queryset(self):
        return super().get_queryset().filter(anulada_em__isnull=True)


class Frequencia(models.Model):
    """Frequência mensal de um bolsista, lançada pelo coordenador do projeto.

    O lançamento é a avaliação do mês pelo formulário da área e já decide o pagamento, com um
    comprovante. Fora do prazo, sem pedido da coordenação de área, o pagamento fica pendente
    até a área autorizar o lançamento. O pagamento é só um status interno: o processamento
    financeiro continua fora do sistema.
    """

    vinculo = models.ForeignKey(
        VinculoBolsista, on_delete=models.PROTECT, related_name="frequencias"
    )
    mes_referencia = models.DateField(help_text="Sempre o primeiro dia do mês de referência.")
    registrada = models.BooleanField()
    # Respostas ao formulário da área, com o texto de cada pergunta no momento do lançamento
    # (lista de {pergunta_id, texto, tipo, decide_pagamento, resposta}); vazia nos lançamentos
    # anteriores ao checklist e nos liberados pela área.
    respostas = models.JSONField(default=list, blank=True)
    # Documento complementar da área, preenchido pelo coordenador do projeto.
    anexo = models.FileField(upload_to=caminho_anexo_frequencia, blank=True)
    nome_original_anexo = models.CharField(max_length=255, blank=True, default="")
    observacoes = models.TextField(blank=True, default="")
    lancada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="frequencias_lancadas"
    )
    lancada_em = models.DateTimeField(auto_now_add=True)
    atualizada_em = models.DateTimeField(auto_now=True)
    # Calculado no primeiro lançamento: mudar o prazo do edital depois não reescreve o passado.
    fora_do_prazo = models.BooleanField(default=False)
    # Lançamento pedido (ou reaberto) pela área: vale sem nova autorização.
    solicitada_pela_area = models.BooleanField(default=False)
    autorizacao_area_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="lancamentos_autorizados",
        null=True,
        blank=True,
    )
    autorizacao_area_em = models.DateTimeField(null=True, blank=True)
    anulada_em = models.DateTimeField(null=True, blank=True)
    anulada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="frequencias_anuladas",
        null=True,
        blank=True,
    )
    motivo_anulacao = models.TextField(blank=True, default="")
    status_pagamento = models.CharField(
        max_length=10,
        choices=StatusPagamento.choices,
        default=StatusPagamento.PENDENTE,
    )
    justificativa_pagamento = models.TextField(blank=True, default="")
    pagamento_decidido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="pagamentos_decididos",
        null=True,
        blank=True,
    )
    pagamento_decidido_em = models.DateTimeField(null=True, blank=True)

    com_anuladas = models.Manager()
    objects = FrequenciaVigenteManager()

    class Meta:
        default_manager_name = "objects"
        ordering = ["-mes_referencia", "vinculo__aluno__nome"]
        verbose_name = "frequência"
        verbose_name_plural = "frequências"
        constraints = [
            models.UniqueConstraint(
                fields=["vinculo", "mes_referencia"],
                condition=Q(anulada_em__isnull=True),
                name="uniq_frequencia_vigente_por_vinculo_e_mes",
            ),
            models.CheckConstraint(
                condition=Q(mes_referencia__day=1),
                name="frequencia_mes_no_primeiro_dia",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status_pagamento="PENDENTE",
                        pagamento_decidido_por__isnull=True,
                        pagamento_decidido_em__isnull=True,
                    )
                    | Q(
                        status_pagamento__in=["AUTORIZADO", "NEGADO"],
                        pagamento_decidido_por__isnull=False,
                        pagamento_decidido_em__isnull=False,
                    )
                ),
                name="frequencia_decisao_coerente_com_pagamento",
            ),
            models.CheckConstraint(
                condition=~Q(status_pagamento="NEGADO", justificativa_pagamento=""),
                name="frequencia_pagamento_negado_exige_justificativa",
            ),
        ]

    def __str__(self):
        return f"Frequência de {self.vinculo.aluno} em {self.mes_referencia:%m/%Y}"

    @property
    def status(self):
        return StatusFrequencia.REGISTRADA if self.registrada else StatusFrequencia.NAO_REGISTRADA

    @property
    def protocolo(self):
        """FRQ-AAAAMM-NNN: mês de referência e número do lançamento."""
        return f"FRQ-{self.mes_referencia:%Y%m}-{self.pk:03d}"

    @property
    def aguarda_area(self):
        return self.status_pagamento == StatusPagamento.PENDENTE


class SolicitacaoFrequencia(models.Model):
    """Cobrança do coordenador de área para o lançamento de uma frequência em atraso.

    Também é a notificação do coordenador do projeto: `lida_em` marca a ciência e
    `atendida_em` é preenchido quando a frequência do mês é lançada.
    """

    vinculo = models.ForeignKey(
        VinculoBolsista, on_delete=models.PROTECT, related_name="solicitacoes_frequencia"
    )
    mes_referencia = models.DateField()
    solicitante = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="frequencias_solicitadas",
    )
    mensagem = models.TextField(blank=True, default="")
    criada_em = models.DateTimeField(auto_now_add=True)
    lida_em = models.DateTimeField(null=True, blank=True)
    atendida_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-criada_em", "-id"]
        verbose_name = "solicitação de frequência"
        verbose_name_plural = "solicitações de frequência"
        constraints = [
            models.UniqueConstraint(
                fields=["vinculo", "mes_referencia"],
                condition=Q(atendida_em__isnull=True),
                name="uniq_solicitacao_frequencia_aberta",
            ),
            models.CheckConstraint(
                condition=Q(mes_referencia__day=1),
                name="solicitacao_frequencia_mes_no_primeiro_dia",
            ),
        ]

    def __str__(self):
        return (
            f"Solicitação de frequência do vínculo {self.vinculo_id} em {self.mes_referencia:%m/%Y}"
        )


class TipoLiberacao(models.TextChoices):
    FREQUENCIA = "FREQUENCIA", "Frequência não lançada"
    RELATORIO = "RELATORIO", "Relatório final"
    TERMO_COMPROMISSO = "TERMO_COMPROMISSO", "Termo de compromisso"
    TERMO_DESLIGAMENTO = "TERMO_DESLIGAMENTO", "Termo de desligamento"
    BOLSA_VENCIDA = "BOLSA_VENCIDA", "Bolsa vencida não finalizada"


class LiberacaoPendencia(models.Model):
    """A coordenação de área resolve uma pendência com justificativa (#576). O efeito depende
    do tipo: a frequência é lançada pela área, o termo de compromisso deixa de ser exigido e
    o vínculo é efetivado, a bolsa vencida é encerrada; o relatório final e o termo de
    desligamento só deixam de ser exigidos."""

    tipo = models.CharField(max_length=20, choices=TipoLiberacao.choices)
    vinculo = models.ForeignKey(
        VinculoBolsista,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="liberacoes",
    )
    processo = models.ForeignKey(
        "bolsistas.ProcessoDesligamento",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="liberacoes",
    )
    bolsa = models.ForeignKey(
        "bolsas.Bolsa",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="liberacoes",
    )
    frequencia = models.OneToOneField(
        Frequencia,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="liberacao",
    )
    mes_referencia = models.DateField(null=True, blank=True)
    pagar = models.BooleanField(null=True, blank=True)
    justificativa = models.TextField()
    liberada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="pendencias_liberadas"
    )
    liberada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-liberada_em", "-id"]
        verbose_name = "liberação de pendência"
        verbose_name_plural = "liberações de pendências"

    def __str__(self):
        return f"{self.get_tipo_display()} liberada em {self.liberada_em:%d/%m/%Y}"
