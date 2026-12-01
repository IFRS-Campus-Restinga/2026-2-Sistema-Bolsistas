"""
URL configuration for server project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from posixpath import normpath

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import Http404
from django.urls import include, path, re_path
from django.views.static import serve

from server.views.index_view import index_view

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/hub/", include("hub_integration.urls")),
    path("api/editais/", include("editais.urls")),
    path("api/admin/", include("accounts.urls")),
    path("api/projetos/", include("projetos.urls")),
    path("api/bolsas/", include("bolsas.urls")),
    path("api/inscricoes/", include("inscricoes.urls")),
    path("api/dados-bancarios/", include("dados_bancarios.urls")),
    path("api/monitoramento/", include("monitoramento.urls")),
    path("api/auditoria/", include("auditoria.urls")),
    path("api/vinculo-direto/", include("vinculo_direto.urls")),
    path("api/selecao/", include("selecao.urls")),
    path("api/bolsistas/", include("bolsistas.urls")),
    path("api/frequencias/", include("frequencias.urls")),
    path("api/notificacoes/", include("notificacoes.urls")),
]


def _midia_local(request, path, document_root):
    pasta = normpath("/" + path.replace("\\", "/")).split("/")[1]
    if pasta in {"convites", "dados_bancarios", "inscricoes", "termos_compromisso"}:
        raise Http404
    return serve(request, path, document_root=document_root)


# Em dev o Django serve os uploads públicos; precisa vir ANTES do catch-all do React,
# senão /media/... cai no index_view e o arquivo nunca é entregue.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, view=_midia_local, document_root=settings.MEDIA_ROOT)

## A rota que entrega o React deve permanecer por último.
urlpatterns += [re_path(r"^(?!api/).*$", index_view)]
