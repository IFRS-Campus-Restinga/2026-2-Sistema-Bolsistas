import posixpath

from django.core.files.storage import default_storage
from django.http import FileResponse, Http404

# Só a ementa dos projetos é aberta por link direto (/media/...); os demais arquivos
# (documentos, comprovantes, relatórios) saem pelas views de download, que checam permissão.
PREFIXOS_PUBLICOS = ("projetos/",)


def media_view(request, caminho):
    if not caminho.startswith(PREFIXOS_PUBLICOS) or ".." in caminho.split("/"):
        raise Http404("Arquivo não encontrado.")
    try:
        arquivo = default_storage.open(caminho, "rb")
    except (FileNotFoundError, OSError):
        raise Http404("Arquivo não encontrado.") from None
    return FileResponse(arquivo, filename=posixpath.basename(caminho))
