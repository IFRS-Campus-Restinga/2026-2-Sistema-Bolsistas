from unittest.mock import patch

from django.conf import settings
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Usuario


@patch("accounts.authentication.fetch_hub_user_data", return_value=None)
class TrocaPerfilDevTests(APITestCase):
    def _entrar(self, papel):
        return self.client.post(reverse("dev-login", kwargs={"role": papel}))

    def _whoami(self):
        return self.client.get(reverse("hub-whoami"))

    @override_settings(DEBUG=True)
    def test_whoami_informa_modo_dev_ligado(self, _hub):
        self._entrar("aluno")
        self.assertIs(self._whoami().data["modo_dev"], True)

    @override_settings(DEBUG=True)
    def test_whoami_informa_a_data_do_servidor(self, _hub):
        self._entrar("aluno")
        self.assertEqual(self._whoami().data["hoje"], timezone.localdate())

    @override_settings(DEBUG=True)
    def test_whoami_informa_modo_dev_desligado(self, _hub):
        self._entrar("aluno")
        with self.settings(DEBUG=False):
            self.assertIs(self._whoami().data["modo_dev"], False)

    @override_settings(DEBUG=False)
    def test_rotas_de_dev_nao_existem_fora_do_debug(self, _hub):
        self.assertEqual(self._entrar("aluno").status_code, 404)
        self.assertNotIn(settings.AUTH_COOKIE_NAME, self.client.cookies)

    @override_settings(DEBUG=True)
    def test_papel_invalido_e_recusado(self, _hub):
        self.assertEqual(self._entrar("diretor").status_code, 400)

    @override_settings(DEBUG=True)
    def test_troca_de_perfil_substitui_a_sessao(self, _hub):
        papeis = {
            "aluno": Usuario.Role.ALUNO,
            "coordenador-projeto": Usuario.Role.COORDENADOR_PROJETO,
            "coordenador-area": Usuario.Role.COORDENADOR_AREA,
            "admin": Usuario.Role.ADMINISTRADOR,
        }
        for papel, role in papeis.items():
            with self.subTest(papel=papel):
                self.assertEqual(self._entrar(papel).status_code, 200)
                resposta = self._whoami()
                self.assertEqual(resposta.status_code, 200)
                self.assertEqual(resposta.data["role"], role)


@patch("accounts.authentication.fetch_hub_user_data", return_value=None)
class UsuariosDeDemonstracaoTests(APITestCase):
    @override_settings(DEBUG=True)
    def test_lista_os_usuarios_de_demonstracao(self, _hub):
        response = self.client.get(reverse("dev-usuarios"))
        self.assertEqual(response.status_code, 200)
        slugs = {usuario["slug"] for usuario in response.data}
        self.assertTrue({"admin", "aluno", "coordenador-area-ensino", "aluno-bruno"} <= slugs)

    @override_settings(DEBUG=False)
    def test_lista_nao_existe_fora_do_debug(self, _hub):
        self.assertEqual(self.client.get(reverse("dev-usuarios")).status_code, 404)

    @override_settings(DEBUG=True)
    def test_entra_como_coordenador_da_area_escolhida(self, _hub):
        self.client.post(reverse("dev-login", kwargs={"role": "coordenador-area-pesquisa"}))
        dados = self.client.get(reverse("hub-whoami")).data
        usuario = Usuario.objects.get(pk=dados["id"])
        self.assertEqual(usuario.nome, "Fernanda Lima")
        self.assertEqual(usuario.perfil_coordenador_area.tipo_area, "PESQUISA")


class UsuarioDevSemHubTests(APITestCase):
    @override_settings(DEBUG=True)
    def test_usuario_de_demonstracao_nao_consulta_o_hub(self):
        self.client.post(reverse("dev-login", kwargs={"role": "aluno"}))
        with patch("accounts.authentication.fetch_hub_user_data") as hub:
            self.assertEqual(self.client.get(reverse("hub-whoami")).status_code, 200)
        hub.assert_not_called()
