import tempfile

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, override_settings

from .views import media_view


class MediaViewTests(SimpleTestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        media = override_settings(MEDIA_ROOT=pasta.name)
        media.enable()
        self.addCleanup(media.disable)
        self.request = RequestFactory().get("/")

    def test_entrega_a_ementa_do_projeto(self):
        default_storage.save("projetos/1/ementa.pdf", ContentFile(b"%PDF-ementa"))

        resposta = media_view(self.request, "projetos/1/ementa.pdf")

        self.assertEqual(b"".join(resposta.streaming_content), b"%PDF-ementa")
        self.assertEqual(resposta["Content-Type"], "application/pdf")

    def test_nao_entrega_arquivos_fora_da_ementa(self):
        default_storage.save("dados_bancarios/1/comprovante.pdf", ContentFile(b"sigiloso"))

        for caminho in ["dados_bancarios/1/comprovante.pdf", "projetos/../dados_bancarios/1/x"]:
            with self.subTest(caminho=caminho), self.assertRaises(Http404):
                media_view(self.request, caminho)

    def test_ementa_inexistente_da_404(self):
        with self.assertRaises(Http404):
            media_view(self.request, "projetos/1/nao-existe.pdf")
