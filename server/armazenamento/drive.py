"""Storage do Django que guarda os uploads no Google Drive da conta do sistema.

O banco continua guardando o mesmo caminho de sempre (ex.: "inscricoes/12/RG/rg.pdf"): no
Drive o arquivo fica na mesma árvore de pastas, dentro da pasta raiz, e é localizado por uma
etiqueta (appProperties) com o hash desse caminho. Assim models, views e serializers não
mudam, e os arquivos antigos de MEDIA_ROOT sobem com o mesmo nome (`migrar_arquivos_drive`).

O acesso usa OAuth da própria conta (refresh token) com o escopo drive.file: o sistema só
enxerga o que ele mesmo criou. Os arquivos nunca ganham link público; o download passa
sempre pelas views do backend.
"""

import hashlib
import mimetypes
import posixpath
import tempfile
import threading
from urllib.parse import urljoin

from django.conf import settings
from django.core.files import File
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible
from django.utils.encoding import filepath_to_uri
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseDownload, MediaIoBaseUpload

ESCOPOS = ["https://www.googleapis.com/auth/drive.file"]
TIPO_PASTA = "application/vnd.google-apps.folder"
# Downloads até esse tamanho ficam em memória; acima disso vão para um arquivo temporário.
LIMITE_MEMORIA = 5 * 1024 * 1024


def _normalizar(caminho):
    # No Windows o Django monta nomes alternativos com "\"; o FileSystemStorage também
    # grava com "/", então o mesmo arquivo tem a mesma chave nos dois storages.
    return str(caminho).replace("\\", "/")


def _chave(caminho):
    return hashlib.sha256(_normalizar(caminho).encode()).hexdigest()


def _aspas(texto):
    return texto.replace("\\", "\\\\").replace("'", "\\'")


@deconstructible
class GoogleDriveStorage(Storage):
    _local = threading.local()  # o cliente HTTP do Google não é thread-safe
    _pastas = {}  # caminho da pasta -> id no Drive
    _trava_pastas = threading.Lock()

    def _drive(self):
        servico = getattr(self._local, "servico", None)
        if servico is None:
            credenciais = Credentials(
                token=None,
                refresh_token=settings.GOOGLE_REFRESH_TOKEN,
                client_id=settings.GOOGLE_CLIENT_ID,
                client_secret=settings.GOOGLE_CLIENT_SECRET,
                token_uri="https://oauth2.googleapis.com/token",
                scopes=ESCOPOS,
            )
            servico = build("drive", "v3", credentials=credenciais, cache_discovery=False)
            self._local.servico = servico
        return servico

    def _id_arquivo(self, name):
        consulta = (
            f"appProperties has {{ key='caminho' and value='{_chave(name)}' }} and trashed = false"
        )
        resposta = (
            self._drive()
            .files()
            .list(q=consulta, spaces="drive", fields="files(id)", pageSize=1)
            .execute()
        )
        arquivos = resposta.get("files", [])
        return arquivos[0]["id"] if arquivos else None

    def _id_pasta(self, caminho):
        """Id da pasta (criando a árvore se preciso); "" é a pasta raiz configurada."""
        if not caminho:
            return settings.GOOGLE_DRIVE_PASTA_RAIZ
        with self._trava_pastas:
            if caminho in self._pastas:
                return self._pastas[caminho]
        pai, nome = posixpath.split(caminho)
        id_pai = self._id_pasta(pai)
        with self._trava_pastas:
            if caminho in self._pastas:
                return self._pastas[caminho]
            arquivos = self._drive().files()
            consulta = (
                f"name = '{_aspas(nome)}' and '{id_pai}' in parents "
                f"and mimeType = '{TIPO_PASTA}' and trashed = false"
            )
            encontradas = arquivos.list(q=consulta, fields="files(id)", pageSize=1).execute()
            if encontradas.get("files"):
                id_pasta = encontradas["files"][0]["id"]
            else:
                corpo = {"name": nome, "mimeType": TIPO_PASTA, "parents": [id_pai]}
                id_pasta = arquivos.create(body=corpo, fields="id").execute()["id"]
            self._pastas[caminho] = id_pasta
            return id_pasta

    def _save(self, name, content):
        name = _normalizar(name)
        pasta, nome_arquivo = posixpath.split(name)
        tipo = mimetypes.guess_type(nome_arquivo)[0] or "application/octet-stream"
        if hasattr(content, "seek"):
            content.seek(0)
        corpo = {
            "name": nome_arquivo,
            "parents": [self._id_pasta(pasta)],
            "appProperties": {"caminho": _chave(name)},
            "description": name,
        }
        midia = MediaIoBaseUpload(content, mimetype=tipo, resumable=True)
        self._drive().files().create(body=corpo, media_body=midia, fields="id").execute()
        return name

    def _open(self, name, mode="rb"):
        if "w" in mode or "a" in mode or "+" in mode:
            raise ValueError("GoogleDriveStorage só abre arquivos para leitura.")
        id_arquivo = self._id_arquivo(name)
        if not id_arquivo:
            raise FileNotFoundError(name)
        destino = tempfile.SpooledTemporaryFile(max_size=LIMITE_MEMORIA)
        try:
            pedido = self._drive().files().get_media(fileId=id_arquivo)
            download = MediaIoBaseDownload(destino, pedido)
            concluido = False
            while not concluido:
                _, concluido = download.next_chunk()
        except HttpError as erro:
            destino.close()
            if erro.resp.status == 404:
                raise FileNotFoundError(name) from erro
            raise
        destino.seek(0)
        return File(destino, name=name)

    def delete(self, name):
        id_arquivo = self._id_arquivo(name)
        if id_arquivo:
            self._drive().files().delete(fileId=id_arquivo).execute()

    def exists(self, name):
        return self._id_arquivo(name) is not None

    def size(self, name):
        id_arquivo = self._id_arquivo(name)
        if not id_arquivo:
            raise FileNotFoundError(name)
        dados = self._drive().files().get(fileId=id_arquivo, fields="size").execute()
        return int(dados.get("size", 0))

    def url(self, name):
        # Mesmo formato do FileSystemStorage; quem entrega é armazenamento.views.media_view.
        return urljoin(settings.MEDIA_URL, filepath_to_uri(_normalizar(name)))
