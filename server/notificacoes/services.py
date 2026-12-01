"""Serviço único de notificações: todas as funcionalidades disparam por aqui.

Uso:
    Notificacao.para(inscricao.aluno).sucesso().titulo("Inscrição homologada").mensagem(
        f'Sua inscrição no projeto "{titulo}" foi homologada.'
    ).destino(Destino.ALUNO_INSCRICOES).enviar()

`para` aceita usuários, perfis (com `.usuario`), listas/querysets ou None (ignorado).
As notificações são gravadas na transação da view: se a ação falhar, nada é enviado.
Para avisos diferentes a vários destinatários, monte todos e grave de uma vez com
`Notificacao.enviar_todas([...])`.

Coordenadores de projeto e de área também recebem cada notificação por e-mail, enviado só
depois do commit da transação.
"""

import logging
from collections.abc import Iterable

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.db import transaction

from accounts.models import Usuario
from bolsas.models import TipoBolsa

from . import models
from .models import TomNotificacao

logger = logging.getLogger(__name__)

PERFIS_COM_EMAIL = {Usuario.Role.COORDENADOR_PROJETO, Usuario.Role.COORDENADOR_AREA}


class Destino:
    """Ids das abas de cada perfil que o clique na notificação abre."""

    ALUNO_INSCRICOES = "inscricoes"
    ALUNO_RECURSOS = "recursos"
    ALUNO_CONVITES = "convites"
    ALUNO_MINHA_BOLSA = "minha-bolsa"
    ALUNO_FREQUENCIA = "minha-frequencia"

    PROJETO_PROJETOS = "projetos"
    PROJETO_SELECAO = "selecao"
    PROJETO_CONVITES = "convites"
    PROJETO_BOLSISTAS = "bolsistas"
    PROJETO_FREQUENCIAS = "frequencias"
    PROJETO_FINALIZACAO = "finalizacao"

    AREA_SOLICITACOES = "solicitacoes"
    AREA_FREQUENCIAS = "frequencias"
    AREA_FINALIZACAO = "finalizacao"
    AREA_MOVIMENTACOES = "movimentacoes"

    ADMIN_BOLSAS = "bolsas"
    ADMIN_INSCRICOES = "inscricoes"
    ADMIN_AUDITORIA = "auditoria"


def _usuarios(destinatarios):
    vistos = {}
    pendentes = list(destinatarios)
    while pendentes:
        item = pendentes.pop(0)
        if item is None:
            continue
        if isinstance(item, Usuario):
            vistos.setdefault(item.pk, item)
        elif hasattr(item, "usuario"):
            pendentes.append(item.usuario)
        elif isinstance(item, Iterable) and not isinstance(item, str):
            pendentes.extend(item)
        else:
            raise TypeError(f"Destinatário inválido para notificação: {item!r}")
    return list(vistos.values())


class Notificacao:
    """Construtor de notificações: monte com os métodos encadeados e chame `enviar()`."""

    def __init__(self, destinatarios):
        self._destinatarios = _usuarios(destinatarios)
        self._tom = TomNotificacao.INFO
        self._titulo = ""
        self._mensagem = ""
        self._destino = ""
        self._chave = ""

    @classmethod
    def para(cls, *destinatarios):
        return cls(destinatarios)

    def _com_tom(self, tom):
        self._tom = tom
        return self

    def info(self):
        return self._com_tom(TomNotificacao.INFO)

    def sucesso(self):
        return self._com_tom(TomNotificacao.SUCESSO)

    def aviso(self):
        return self._com_tom(TomNotificacao.AVISO)

    def erro(self):
        return self._com_tom(TomNotificacao.ERRO)

    def titulo(self, titulo):
        self._titulo = titulo
        return self

    def mensagem(self, mensagem):
        self._mensagem = mensagem
        return self

    def destino(self, destino):
        self._destino = destino
        return self

    def chave(self, chave):
        """Avisos com chave não se repetem para quem já recebeu a mesma chave."""
        self._chave = chave
        return self

    def enviar(self):
        return Notificacao.enviar_todas([self])

    @staticmethod
    def enviar_todas(notificacoes):
        """Grava as notificações montadas num único insert e devolve as criadas."""
        registros = [registro for notificacao in notificacoes for registro in notificacao._montar()]
        # A restrição única de (destinatário, chave) barra o aviso que outra execução simultânea
        # já gravou; nesse caso ele é ignorado em vez de quebrar a requisição.
        com_chave = any(registro.chave for registro in registros)
        criadas = models.Notificacao.objects.bulk_create(registros, ignore_conflicts=com_chave)
        _agendar_emails(registros)
        return criadas

    def _montar(self):
        if not self._titulo or not self._mensagem:
            raise ValueError("Toda notificação precisa de título e mensagem.")

        destinatarios = self._destinatarios
        if self._chave:
            ja_avisados = set(
                models.Notificacao.objects.filter(
                    chave=self._chave, destinatario__in=destinatarios
                ).values_list("destinatario_id", flat=True)
            )
            destinatarios = [usuario for usuario in destinatarios if usuario.pk not in ja_avisados]

        return [
            models.Notificacao(
                destinatario=usuario,
                tom=self._tom,
                titulo=self._titulo,
                mensagem=self._mensagem,
                destino=self._destino,
                chave=self._chave,
            )
            for usuario in destinatarios
        ]


def _agendar_emails(registros):
    """Copia por e-mail as notificações dos coordenadores, só depois do commit da ação."""
    mensagens = [
        _email(registro)
        for registro in registros
        if registro.destinatario.role in PERFIS_COM_EMAIL and registro.destinatario.email
    ]
    if mensagens:
        transaction.on_commit(lambda: _enviar_emails(mensagens))


def _email(registro):
    usuario = registro.destinatario
    saudacao = f"Olá, {usuario.nome}." if usuario.nome else "Olá."
    corpo = (
        f"{saudacao}\n\n{registro.mensagem}\n\n"
        f"Acesse o Sistema de Bolsistas para mais detalhes: {settings.SISTEMA_URL}\n\n"
        "Este é um e-mail automático, não é preciso respondê-lo."
    )
    return EmailMessage(
        subject=f"[Sistema de Bolsistas] {registro.titulo}", body=corpo, to=[usuario.email]
    )


def _enviar_emails(mensagens):
    # A ação já foi gravada: uma falha no envio fica só no log, sem quebrar a requisição.
    try:
        get_connection().send_messages(mensagens)
    except Exception:
        logger.exception("Falha ao enviar %d e-mail(s) de notificação.", len(mensagens))


def coordenador_do_projeto(bolsa):
    return bolsa.projeto.coordenador_projeto.usuario


def coordenadores_da_area(tipo_bolsa):
    """Coordenadores de área que analisam bolsas do tipo; Indissociável vai para todos."""
    coordenadores = Usuario.objects.filter(
        role=Usuario.Role.COORDENADOR_AREA, is_active=True, perfil_coordenador_area__isnull=False
    )
    if tipo_bolsa != TipoBolsa.INDISSOCIAVEL:
        coordenadores = coordenadores.filter(perfil_coordenador_area__tipo_area=tipo_bolsa)
    return coordenadores


def coordenadores_da_bolsa(bolsa):
    """Quem decidiu a bolsa; antes da decisão, os coordenadores da área do tipo dela."""
    if bolsa.coordenador_area_id:
        return [bolsa.coordenador_area.usuario]
    return coordenadores_da_area(bolsa.tipo)


def administradores():
    return Usuario.objects.filter(role=Usuario.Role.ADMINISTRADOR, is_active=True)
