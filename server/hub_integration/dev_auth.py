"""Login de teste: entra como um dos usuários de demonstração sem passar pelo HUB.

Só existe com DEBUG=True. Os mesmos usuários são usados pelo banco de apresentação
(`manage.py popular_apresentacao`), então trocar de perfil no menu do avatar mostra os
cenários de cada um.
"""

import uuid
from dataclasses import dataclass

import jwt
from django.conf import settings
from django.http import Http404
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.authentication import PREFIXO_USUARIO_DEV, HubJWTAuthentication
from accounts.models import TipoArea, Usuario


@dataclass(frozen=True)
class UsuarioDev:
    slug: str
    numero: int
    nome: str
    email: str
    role: str
    tipo_area: str | None = None

    @property
    def id(self):
        return uuid.UUID(f"{PREFIXO_USUARIO_DEV}{self.numero:012d}")

    @property
    def grupos_hub(self):
        if self.role == Usuario.Role.ADMINISTRADOR:
            return ["admin"]
        if self.role == Usuario.Role.ALUNO:
            return ["user"]
        return ["coord", "user"]


_ROLE = Usuario.Role
USUARIOS_DEV = [
    UsuarioDev("admin", 1, "Mariana Costa", "mariana.costa@restinga.demo", _ROLE.ADMINISTRADOR),
    UsuarioDev(
        "coordenador-area-ensino",
        5,
        "Ricardo Almeida",
        "ricardo.almeida@restinga.demo",
        _ROLE.COORDENADOR_AREA,
        TipoArea.ENSINO,
    ),
    UsuarioDev(
        "coordenador-area-pesquisa",
        6,
        "Fernanda Lima",
        "fernanda.lima@restinga.demo",
        _ROLE.COORDENADOR_AREA,
        TipoArea.PESQUISA,
    ),
    UsuarioDev(
        "coordenador-area",
        4,
        "Paulo Henrique Souza",
        "paulo.souza@restinga.demo",
        _ROLE.COORDENADOR_AREA,
        TipoArea.EXTENSAO,
    ),
    UsuarioDev(
        "coordenador-projeto",
        3,
        "Juliana Ferreira",
        "juliana.ferreira@restinga.demo",
        _ROLE.COORDENADOR_PROJETO,
    ),
    UsuarioDev(
        "coordenador-projeto-2",
        7,
        "Marcos Oliveira",
        "marcos.oliveira@restinga.demo",
        _ROLE.COORDENADOR_PROJETO,
    ),
    UsuarioDev("aluno", 2, "Ana Beatriz Rocha", "ana.rocha@aluno.restinga.demo", _ROLE.ALUNO),
    UsuarioDev(
        "aluno-bruno", 8, "Bruno Henrique Martins", "bruno.martins@aluno.restinga.demo", _ROLE.ALUNO
    ),
    UsuarioDev("aluno-carla", 9, "Carla Mendes", "carla.mendes@aluno.restinga.demo", _ROLE.ALUNO),
    # Figurantes: completam as classificações e as filas dos coordenadores.
    UsuarioDev("aluno-diego", 10, "Diego Santos", "diego.santos@aluno.restinga.demo", _ROLE.ALUNO),
    UsuarioDev(
        "aluno-eduarda", 11, "Eduarda Pires", "eduarda.pires@aluno.restinga.demo", _ROLE.ALUNO
    ),
    UsuarioDev("aluno-felipe", 12, "Felipe Nunes", "felipe.nunes@aluno.restinga.demo", _ROLE.ALUNO),
    UsuarioDev(
        "aluno-gabriela",
        13,
        "Gabriela Teixeira",
        "gabriela.teixeira@aluno.restinga.demo",
        _ROLE.ALUNO,
    ),
    UsuarioDev(
        "aluno-henrique", 14, "Henrique Lopes", "henrique.lopes@aluno.restinga.demo", _ROLE.ALUNO
    ),
    UsuarioDev(
        "aluno-isabela", 15, "Isabela Moura", "isabela.moura@aluno.restinga.demo", _ROLE.ALUNO
    ),
    UsuarioDev(
        "aluno-joao", 16, "João Pedro Ribeiro", "joao.ribeiro@aluno.restinga.demo", _ROLE.ALUNO
    ),
    UsuarioDev(
        "aluno-larissa", 17, "Larissa Cardoso", "larissa.cardoso@aluno.restinga.demo", _ROLE.ALUNO
    ),
    UsuarioDev(
        "aluno-mateus", 18, "Mateus Freitas", "mateus.freitas@aluno.restinga.demo", _ROLE.ALUNO
    ),
    UsuarioDev(
        "aluno-natalia", 19, "Natália Barros", "natalia.barros@aluno.restinga.demo", _ROLE.ALUNO
    ),
    UsuarioDev("aluno-otavio", 20, "Otávio Ramos", "otavio.ramos@aluno.restinga.demo", _ROLE.ALUNO),
    UsuarioDev(
        "aluno-patricia", 21, "Patrícia Gomes", "patricia.gomes@aluno.restinga.demo", _ROLE.ALUNO
    ),
]
USUARIOS_DEV_POR_SLUG = {usuario.slug: usuario for usuario in USUARIOS_DEV}


def _make_token(usuario_dev: UsuarioDev) -> str:
    payload = {
        "user_id": str(usuario_dev.id),
        "groups": usuario_dev.grupos_hub,
        "permissions": [],
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")


def criar_usuario_dev(usuario_dev: UsuarioDev) -> Usuario:
    """Cria ou atualiza o usuário de demonstração com o perfil do papel."""
    usuario, _ = Usuario.objects.update_or_create(
        id=usuario_dev.id,
        defaults={
            "username": str(usuario_dev.id),
            "nome": usuario_dev.nome,
            "email": usuario_dev.email,
            "role": usuario_dev.role,
        },
    )
    HubJWTAuthentication._sync_perfil(usuario, usuario_dev.role, usuario_dev.tipo_area)
    return usuario


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def dev_usuarios(request):
    """Usuários de demonstração para o menu "Trocar perfil"."""
    if not settings.DEBUG:
        raise Http404
    return Response(
        [
            {
                "slug": usuario.slug,
                "id": str(usuario.id),
                "nome": usuario.nome,
                "role": usuario.role,
                "tipo_area": usuario.tipo_area,
            }
            for usuario in USUARIOS_DEV
        ]
    )


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def dev_login(request, role):
    if not settings.DEBUG:
        raise Http404
    usuario_dev = USUARIOS_DEV_POR_SLUG.get(role)
    if usuario_dev is None:
        return Response({"message": f"Usuário de teste inválido: {role}"}, status=400)

    criar_usuario_dev(usuario_dev)

    response = Response({"ok": True, "role": role})
    response.set_cookie(
        settings.AUTH_COOKIE_NAME,
        _make_token(usuario_dev),
        httponly=True,
        samesite="Lax",
        path="/",
    )
    return response


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def dev_logout(request):
    if not settings.DEBUG:
        raise Http404
    response = Response({"ok": True})
    response.delete_cookie(settings.AUTH_COOKIE_NAME, path="/")
    return response
