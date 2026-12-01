"""Autorização do aluno para o uso dos dados pessoais e bancários.

Ao salvar pela primeira vez a identificação ou os dados bancários, o aluno autoriza o uso
do CPF, da matrícula e da conta para o pagamento da bolsa e os relatórios. O aceite fica
no perfil (data e hora) e na auditoria; depois disso as telas só mostram quando foi dado.
"""

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from auditoria.models import AcaoAuditoria, EntidadeAuditoria
from auditoria.services import registrar_log

TEXTO_AUTORIZACAO_DADOS = (
    "Autorizo o IFRS Campus Restinga a usar meus dados pessoais e bancários (CPF, matrícula, "
    "banco, agência e conta) para o pagamento da bolsa, os relatórios do programa e a "
    "prestação de contas, nos termos da Lei Geral de Proteção de Dados (Lei 13.709/2018)."
)

VERDADEIROS = {True, "true", "True", "1", "on"}


def representar_autorizacao(perfil):
    return {
        "autorizacao_dados_em": perfil.autorizacao_dados_em if perfil else None,
        "texto_autorizacao_dados": TEXTO_AUTORIZACAO_DADOS,
    }


def exigir_autorizacao(perfil, dados):
    """Na primeira vez, o salvamento só passa com o aceite marcado."""
    if perfil.autorizacao_dados_em is None and dados.get("autoriza_uso_dados") not in VERDADEIROS:
        raise ValidationError(
            {
                "autoriza_uso_dados": [
                    "Para salvar, autorize o uso dos seus dados para o pagamento e os relatórios."
                ]
            }
        )


def registrar_autorizacao(perfil, usuario):
    """Grava o aceite (uma vez) e o registro na auditoria."""
    if perfil.autorizacao_dados_em is not None:
        return
    perfil.autorizacao_dados_em = timezone.now()
    perfil.save(update_fields=["autorizacao_dados_em"])
    registrar_log(
        usuario=usuario,
        acao=AcaoAuditoria.CRIACAO,
        entidade=EntidadeAuditoria.USUARIO,
        entidade_id=usuario.pk,
        descricao=f"Aluno autorizou o uso dos dados: {TEXTO_AUTORIZACAO_DADOS}",
    )
