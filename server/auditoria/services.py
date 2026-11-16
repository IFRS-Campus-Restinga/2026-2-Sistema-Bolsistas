from .models import AcaoAuditoria, EntidadeAuditoria, LogAuditoria


def registrar_log(
    *,
    usuario,
    acao,
    entidade,
    entidade_id="",
    descricao="",
):
    # Os choices do model não são validados no .create(); sem isto um código digitado
    # errado seria gravado e sumiria dos filtros.
    acao = AcaoAuditoria(acao)
    entidade = EntidadeAuditoria(entidade)
    responsavel = usuario if usuario is not None and usuario.is_authenticated else None

    return LogAuditoria.objects.create(
        usuario=responsavel,
        usuario_nome=responsavel.nome if responsavel else "",
        usuario_email=(responsavel.email or "") if responsavel else "",
        acao=acao,
        entidade=entidade,
        entidade_id=str(entidade_id) if entidade_id else "",
        descricao=descricao,
    )


def justificativa_obrigatoria(request):
    """Texto da justificativa de uma ação corretiva; 400 se vier vazio."""
    from rest_framework.exceptions import ValidationError

    justificativa = str(request.data.get("justificativa") or "").strip()
    if not justificativa:
        raise ValidationError({"justificativa": ["Informe a justificativa da intervenção."]})
    return justificativa


def registrar_intervencao(*, usuario, entidade, entidade_id, descricao, justificativa):
    """Ação corretiva do administrador: fica na auditoria como Intervenção, com a justificativa."""
    return registrar_log(
        usuario=usuario,
        acao=AcaoAuditoria.INTERVENCAO,
        entidade=entidade,
        entidade_id=entidade_id,
        descricao=f"{descricao} Justificativa: {justificativa}",
    )
