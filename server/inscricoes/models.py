from django.conf import settings
from django.db import models, transaction
from django.db.models import Q
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.utils import timezone

from bolsas.models import Bolsa


class StatusInscricao(models.TextChoices):
    RASCUNHO = "RASCUNHO", "Rascunho"
    PENDENTE = "PENDENTE", "Pendente"
    CANCELADA = "CANCELADA", "Cancelada"
    HOMOLOGADA = "HOMOLOGADA", "Homologada"
    INDEFERIDA = "INDEFERIDA", "Indeferida"


class Inscricao(models.Model):
    aluno = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="inscricoes"
    )
    bolsa = models.ForeignKey(Bolsa, on_delete=models.PROTECT, related_name="inscricoes")
    status = models.CharField(
        max_length=15, choices=StatusInscricao.choices, default=StatusInscricao.RASCUNHO
    )
    termos_aceitos = models.BooleanField(default=False)
    link_lattes = models.URLField(blank=True, default="")
    data_criacao = models.DateTimeField(auto_now_add=True)
    data_envio = models.DateTimeField(null=True, blank=True)
    data_cancelamento = models.DateTimeField(null=True, blank=True)
    justificativa_indeferimento = models.TextField(blank=True, default="")
    data_decisao = models.DateTimeField(null=True, blank=True)
    responsavel_decisao = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="inscricoes_analisadas",
    )

    class Meta:
        ordering = ["-data_criacao"]
        constraints = [
            models.UniqueConstraint(
                fields=["aluno", "bolsa"],
                condition=~Q(status=StatusInscricao.CANCELADA),
                name="uniq_inscricao_ativa_por_aluno_e_bolsa",
            )
        ]

    def __str__(self):
        return f"{self.aluno} -> {self.bolsa} ({self.get_status_display()})"


class TipoDocumento(models.TextChoices):
    HISTORICO_ESCOLAR = "HISTORICO_ESCOLAR", "Histórico Escolar"
    COMPROVANTE_MATRICULA = "COMPROVANTE_MATRICULA", "Comprovante de Matrícula"
    IDENTIDADE = "IDENTIDADE", "Documento de identidade"
    ADICIONAL = "ADICIONAL", "Documento adicional"


EXTENSOES_DOCUMENTO = ["pdf", "jpg", "jpeg", "png"]


class DecisaoDocumento(models.TextChoices):
    PENDENTE = "PENDENTE", "Pendente"
    APROVADO = "APROVADO", "Aprovado"
    REJEITADO = "REJEITADO", "Recusado"


def caminho_documento(instance, filename):
    if instance.inscricao_id:
        return f"inscricoes/{instance.inscricao_id}/{instance.tipo}/{filename}"
    return f"convites/{instance.convite_id}/{instance.tipo}/{filename}"


class Documento(models.Model):
    inscricao = models.ForeignKey(
        Inscricao, on_delete=models.CASCADE, related_name="documentos", null=True, blank=True
    )
    convite = models.ForeignKey(
        "vinculo_direto.ConviteVinculoDireto",
        on_delete=models.CASCADE,
        related_name="documentos",
        null=True,
        blank=True,
    )
    tipo = models.CharField(max_length=25, choices=TipoDocumento.choices)
    nome_original = models.CharField(max_length=255, blank=True, default="")
    arquivo = models.FileField(upload_to=caminho_documento)
    enviado_em = models.DateTimeField(auto_now_add=True)
    # Revisão do coordenador, documento a documento (US89).
    decisao = models.CharField(
        max_length=10, choices=DecisaoDocumento.choices, default=DecisaoDocumento.PENDENTE
    )
    motivo_recusa = models.TextField(blank=True, default="")
    decidido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="documentos_decididos",
    )
    decidido_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~Q(decisao="REJEITADO", motivo_recusa=""),
                name="documento_recusado_exige_motivo",
            ),
            models.CheckConstraint(
                condition=Q(decisao="PENDENTE", decidido_em__isnull=True)
                | (~Q(decisao="PENDENTE") & Q(decidido_em__isnull=False)),
                name="documento_decisao_coerente_com_data",
            ),
            models.CheckConstraint(
                condition=(
                    Q(inscricao__isnull=False, convite__isnull=True)
                    | Q(inscricao__isnull=True, convite__isnull=False)
                ),
                name="documento_pertence_a_inscricao_xor_convite",
            ),
        ]

    def __str__(self):
        return f"{self.get_tipo_display()} - {self.inscricao_id or self.convite_id}"

    def decidir(self, decisao, motivo_recusa, usuario):
        """Registra a aprovação ou a recusa do documento pelo coordenador."""
        self.decisao = decisao
        self.motivo_recusa = motivo_recusa if decisao == DecisaoDocumento.REJEITADO else ""
        self.decidido_por = usuario
        self.decidido_em = timezone.now()
        self.save(update_fields=["decisao", "motivo_recusa", "decidido_por", "decidido_em"])


def motivo_documentos_nao_aprovados(documentos):
    """Texto do bloqueio quando algum documento não foi aprovado; vazio se todos foram."""
    recusados = documentos.filter(decisao=DecisaoDocumento.REJEITADO).count()
    pendentes = documentos.filter(decisao=DecisaoDocumento.PENDENTE).count()
    partes = []
    if pendentes:
        partes.append(f"{pendentes} {'pendente' if pendentes == 1 else 'pendentes'} de análise")
    if recusados:
        partes.append(f"{recusados} {'recusado' if recusados == 1 else 'recusados'}")
    if not partes:
        return ""
    return "Todos os documentos precisam estar aprovados: " + " e ".join(partes) + "."


@receiver(pre_delete, sender=Documento)
def _remover_arquivo_do_disco(sender, instance, **kwargs):
    instance.arquivo.delete(save=False)


class EtapaRecurso(models.TextChoices):
    HOMOLOGACAO = "HOMOLOGACAO", "Homologação"


class StatusRecurso(models.TextChoices):
    PENDENTE = "PENDENTE", "Pendente"
    DEFERIDO = "DEFERIDO", "Deferido"
    INDEFERIDO = "INDEFERIDO", "Indeferido"


class Recurso(models.Model):
    inscricao = models.ForeignKey(Inscricao, on_delete=models.PROTECT, related_name="recursos")
    etapa = models.CharField(
        max_length=20, choices=EtapaRecurso.choices, default=EtapaRecurso.HOMOLOGACAO
    )
    justificativa = models.TextField()
    motivo_contestado = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=15, choices=StatusRecurso.choices, default=StatusRecurso.PENDENTE
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    # Última edição pelo aluno (#578); o histórico de cada edição fica na auditoria.
    editado_em = models.DateTimeField(null=True, blank=True)
    julgado_em = models.DateTimeField(null=True, blank=True)
    justificativa_julgamento = models.TextField(blank=True, default="")
    responsavel_julgamento = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="recursos_julgados",
    )

    class Meta:
        ordering = ["-criado_em", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["inscricao", "etapa"],
                condition=Q(status=StatusRecurso.PENDENTE),
                name="uniq_recurso_pendente_inscricao_etapa",
            )
        ]

    def __str__(self):
        return f"Recurso {self.pk} da inscrição {self.inscricao_id}"

    def pode_editar(self):
        return (
            self.etapa == EtapaRecurso.HOMOLOGACAO
            and self.status == StatusRecurso.PENDENTE
            and self.julgado_em is None
            and self.inscricao.bolsa.edital.janela_recurso_homologacao_aberta()
        )


def caminho_anexo_recurso(instance, filename):
    return f"recursos/{instance.recurso_id}/{filename}"


class AnexoRecurso(models.Model):
    recurso = models.ForeignKey(Recurso, on_delete=models.CASCADE, related_name="anexos")
    nome_original = models.CharField(max_length=255)
    arquivo = models.FileField(upload_to=caminho_anexo_recurso)

    def __str__(self):
        return self.nome_original


@receiver(pre_delete, sender=AnexoRecurso)
def _remover_anexo_recurso_do_disco(sender, instance, **kwargs):
    arquivo = instance.arquivo
    transaction.on_commit(lambda: arquivo.delete(save=False), using=kwargs["using"], robust=True)
