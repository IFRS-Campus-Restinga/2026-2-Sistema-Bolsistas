from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Aluno, CoordenadorProjeto, Usuario
from auditoria.models import LogAuditoria
from bolsas.models import Bolsa
from editais.models import Edital
from inscricoes.models import Inscricao, StatusInscricao
from notificacoes.models import Notificacao
from projetos.models import Projeto

from .models import DadosBancarios


class MeusDadosBancariosTests(APITestCase):
    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.media_override = override_settings(MEDIA_ROOT=self.temp_dir.name)
        self.media_override.enable()
        self.addCleanup(self.media_override.disable)

        self.usuario = Usuario.objects.create_user(
            username="aluno",
            email="aluno@example.com",
            nome="Aluno Teste",
            role=Usuario.Role.ALUNO,
        )
        self.aluno = Aluno.objects.create(usuario=self.usuario)
        self.url = reverse("dados_bancarios:meus")
        self.client.force_authenticate(self.usuario)

    def dados_validos(self, incluir_comprovante=True, **alteracoes):
        dados = {
            "matricula": "2026000001",
            "curso": "Engenharia de Software",
            "cpf": "52998224725",
            "banco": "Banco do Brasil",
            "agencia": "1234-5",
            "conta": "67890-1",
            "autoriza_uso_dados": "true",
        }
        if incluir_comprovante:
            dados["comprovante"] = SimpleUploadedFile(
                "comprovante.pdf",
                b"conteudo do comprovante",
                content_type="application/pdf",
            )
        dados.update(alteracoes)
        return dados

    def test_consulta_sem_cadastro_retorna_campos_vazios(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["id"])
        self.assertEqual(response.data["banco"], "")
        self.assertFalse(response.data["cadastro_completo"])
        self.assertEqual(response.data["matricula"], "")
        self.assertEqual(response.data["curso"], "")
        self.assertEqual(response.data["cpf"], "")

    def test_aluno_cadastra_dados_bancarios(self):
        response = self.client.put(
            self.url,
            self.dados_validos(),
            format="multipart",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(DadosBancarios.objects.count(), 1)

        dados = DadosBancarios.objects.get()
        self.assertEqual(dados.aluno, self.aluno)
        self.assertEqual(dados.banco, "Banco do Brasil")
        self.assertTrue(response.data["cadastro_completo"])

        self.aluno.refresh_from_db()
        self.assertEqual(self.aluno.matricula, "2026000001")
        self.assertEqual(self.aluno.curso, "Engenharia de Software")
        self.assertEqual(self.aluno.cpf, "52998224725")

        self.assertEqual(response.data["matricula"], "2026000001")
        self.assertEqual(response.data["curso"], "Engenharia de Software")
        self.assertEqual(response.data["cpf"], "52998224725")

    def test_periodo_do_curso_e_opcional_e_validado(self):
        """#548: o período aparece junto do curso; é opcional e vai de 1 a 20."""
        sem_periodo = self.client.put(self.url, self.dados_validos(), format="multipart")
        invalido = self.client.put(self.url, self.dados_validos(periodo="0"), format="multipart")
        com_periodo = self.client.put(self.url, self.dados_validos(periodo="4"), format="multipart")

        self.assertEqual(sem_periodo.status_code, 201)
        self.assertEqual(invalido.status_code, 400)
        self.assertEqual(com_periodo.status_code, 200, com_periodo.data)
        self.assertEqual(com_periodo.data["periodo"], 4)
        self.aluno.refresh_from_db()
        self.assertEqual(self.aluno.periodo, 4)

    def test_edicao_atualiza_o_mesmo_cadastro(self):
        self.client.put(
            self.url,
            self.dados_validos(),
            format="multipart",
        )

        response = self.client.put(
            self.url,
            self.dados_validos(incluir_comprovante=False, banco="Caixa Econômica"),
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(DadosBancarios.objects.count(), 1)
        self.assertEqual(
            DadosBancarios.objects.get().banco,
            "Caixa Econômica",
        )

    def test_alteracao_notifica_administradores_e_cadastro_nao(self):
        admin = Usuario.objects.create_user(
            username="admin", email="admin@example.com", role=Usuario.Role.ADMINISTRADOR
        )
        self.client.put(self.url, self.dados_validos(), format="multipart")
        self.assertFalse(Notificacao.objects.filter(destinatario=admin).exists())

        self.client.put(
            self.url,
            self.dados_validos(incluir_comprovante=False, banco="Caixa Econômica"),
            format="multipart",
        )

        notificacao = Notificacao.objects.get(destinatario=admin)
        self.assertEqual(notificacao.titulo, "Dados bancários alterados")
        self.assertIn("Aluno Teste", notificacao.mensagem)

    def test_campos_do_cadastro_sao_obrigatorios(self):
        for campo in [
            "matricula",
            "curso",
            "cpf",
            "banco",
            "agencia",
            "conta",
        ]:
            with self.subTest(campo=campo):
                dados = self.dados_validos()
                dados[campo] = ""

                response = self.client.put(
                    self.url,
                    dados,
                    format="json",
                )

                self.assertEqual(response.status_code, 400)
                self.assertIn(campo, response.data)

        self.assertFalse(DadosBancarios.objects.exists())

    def test_comprovante_e_obrigatorio_no_primeiro_cadastro(self):
        response = self.client.put(
            self.url,
            self.dados_validos(incluir_comprovante=False),
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("comprovante", response.data)

    def test_cpf_com_pontuacao_e_salvo_apenas_com_numeros(self):
        response = self.client.put(
            self.url,
            self.dados_validos(cpf="529.982.247-25"),
            format="multipart",
        )

        self.assertEqual(response.status_code, 201)
        self.aluno.refresh_from_db()
        self.assertEqual(self.aluno.cpf, "52998224725")

    def test_rejeita_cpf_com_quantidade_incorreta(self):
        response = self.client.put(
            self.url,
            self.dados_validos(cpf="123.456.789-0"),
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["cpf"][0], "O CPF deve conter 11 números.")

    def test_rejeita_cpf_com_caracteres_invalidos(self):
        response = self.client.put(
            self.url,
            self.dados_validos(cpf="529.982.247-A5"),
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["cpf"][0],
            "O CPF deve conter apenas números, pontos e hífen.",
        )

    def test_rejeita_cpf_ja_cadastrado(self):
        outro_usuario = Usuario.objects.create_user(
            username="outro_aluno",
            email="outro_aluno@example.com",
            nome="Outro Aluno",
            role=Usuario.Role.ALUNO,
        )
        Aluno.objects.create(usuario=outro_usuario, cpf="52998224725")

        response = self.client.put(
            self.url,
            self.dados_validos(),
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["cpf"][0], "Este CPF já está cadastrado.")

    def test_rejeita_agencia_e_conta_com_texto(self):
        for campo in ["agencia", "conta"]:
            with self.subTest(campo=campo):
                response = self.client.put(
                    self.url,
                    self.dados_validos(**{campo: "batata"}),
                    format="multipart",
                )

                self.assertEqual(response.status_code, 400)
                self.assertIn(campo, response.data)

    def test_comprovante_valido_pode_ser_baixado(self):
        comprovante = SimpleUploadedFile(
            "comprovante.pdf",
            b"conteudo do comprovante",
            content_type="application/pdf",
        )

        response = self.client.put(
            self.url,
            self.dados_validos(comprovante=comprovante),
            format="multipart",
        )

        self.assertEqual(response.status_code, 201)
        self.assertNotIn("comprovante", response.data)
        self.assertIsNotNone(response.data["comprovante_url"])

        dados = DadosBancarios.objects.get()
        download = self.client.get(
            reverse(
                "dados_bancarios:comprovante",
                kwargs={"pk": dados.pk},
            )
        )

        self.assertEqual(download.status_code, 200)
        self.assertEqual(
            b"".join(download.streaming_content),
            b"conteudo do comprovante",
        )

    def test_rejeita_formato_de_comprovante_nao_permitido(self):
        comprovante = SimpleUploadedFile(
            "programa.exe",
            b"arquivo invalido",
            content_type="application/octet-stream",
        )

        response = self.client.put(
            self.url,
            self.dados_validos(comprovante=comprovante),
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("comprovante", response.data)
        self.assertFalse(DadosBancarios.objects.exists())

    def test_novo_comprovante_remove_o_arquivo_anterior(self):
        primeiro = SimpleUploadedFile(
            "primeiro.pdf",
            b"primeiro",
            content_type="application/pdf",
        )
        self.client.put(
            self.url,
            self.dados_validos(comprovante=primeiro),
            format="multipart",
        )

        dados = DadosBancarios.objects.get()
        caminho_anterior = Path(dados.comprovante.path)
        self.assertTrue(caminho_anterior.exists())

        segundo = SimpleUploadedFile(
            "segundo.pdf",
            b"segundo",
            content_type="application/pdf",
        )
        response = self.client.put(
            self.url,
            self.dados_validos(comprovante=segundo),
            format="multipart",
        )

        dados.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(caminho_anterior.exists())
        self.assertEqual(Path(dados.comprovante.path).read_bytes(), b"segundo")


class ConsultaDadosBancariosTests(APITestCase):
    def setUp(self):
        self.aluno_usuario = Usuario.objects.create_user(
            username="aluno_consulta",
            email="aluno_consulta@example.com",
            nome="Aluno Protegido",
            role=Usuario.Role.ALUNO,
        )
        self.aluno = Aluno.objects.create(usuario=self.aluno_usuario)
        self.dados = DadosBancarios.objects.create(
            aluno=self.aluno,
            banco="Banco Teste",
            agencia="1234-5",
            conta="67890-1",
        )

        self.coordenador = Usuario.objects.create_user(
            username="coordenador",
            email="coordenador@example.com",
            role=Usuario.Role.COORDENADOR_PROJETO,
        )
        perfil_coordenador = CoordenadorProjeto.objects.create(
            usuario=self.coordenador,
        )

        projeto = Projeto.objects.create(
            titulo="Projeto do coordenador",
            coordenador_projeto=perfil_coordenador,
        )
        edital = Edital.objects.create(
            nome="Edital de teste",
            ano_codigo="2026-051",
            link_documento_oficial="https://example.com/edital",
        )
        bolsa = Bolsa.objects.create(
            projeto=projeto,
            edital=edital,
            tipo="ENSINO",
            modalidade="BICT",
            carga_horaria_semanal=12,
            valor_mensal=700,
        )
        Inscricao.objects.create(
            aluno=self.aluno_usuario,
            bolsa=bolsa,
            status=StatusInscricao.PENDENTE,
            data_envio=timezone.now(),
        )

        self.url = reverse(
            "dados_bancarios:aluno",
            kwargs={"aluno_id": self.aluno_usuario.id},
        )

    def test_coordenador_vinculado_acessa_dados_do_aluno(self):
        self.client.force_authenticate(self.coordenador)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["aluno_nome"], "Aluno Protegido")
        self.assertEqual(response.data["banco"], "Banco Teste")

    def test_outro_coordenador_nao_acessa_dados_do_aluno(self):
        outro = Usuario.objects.create_user(
            username="outro_coordenador",
            email="outro_coordenador@example.com",
            role=Usuario.Role.COORDENADOR_PROJETO,
        )
        CoordenadorProjeto.objects.create(usuario=outro)
        self.client.force_authenticate(outro)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)

    def test_administrador_acessa_dados_do_aluno(self):
        administrador = Usuario.objects.create_user(
            username="administrador",
            email="administrador@example.com",
            role=Usuario.Role.ADMINISTRADOR,
        )
        self.client.force_authenticate(administrador)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["conta"], "67890-1")

    def test_aluno_nao_acessa_endpoint_administrativo(self):
        self.client.force_authenticate(self.aluno_usuario)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_visitante_nao_acessa_dados_bancarios(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 401)

    def test_coordenador_nao_altera_dados_pelo_endpoint_do_aluno(self):
        self.client.force_authenticate(self.coordenador)

        response = self.client.put(
            reverse("dados_bancarios:meus"),
            {
                "banco": "Banco alterado",
                "agencia": "0000",
                "conta": "0000",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.dados.refresh_from_db()
        self.assertEqual(self.dados.banco, "Banco Teste")


class IdentificacaoTests(APITestCase):
    """Meu cadastro: identificação separada da conta bancária."""

    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        media = override_settings(MEDIA_ROOT=pasta.name)
        media.enable()
        self.addCleanup(media.disable)
        self.usuario = Usuario.objects.create_user(
            username="ident", email="ident@example.com", nome="Ident", role=Usuario.Role.ALUNO
        )
        self.aluno = Aluno.objects.create(usuario=self.usuario)
        self.url = reverse("dados_bancarios:identificacao")
        self.client.force_authenticate(self.usuario)

    def test_aluno_preenche_a_identificacao(self):
        vazio = self.client.get(self.url).data

        resposta = self.client.patch(
            self.url,
            {
                "matricula": "2026000009",
                "cpf": "529.982.247-25",
                "curso": "Informática",
                "periodo": 3,
                "data_nascimento": "2000-05-10",
                "autoriza_uso_dados": True,
            },
            format="json",
        )

        self.assertFalse(vazio["identificacao_completa"])
        self.assertEqual(resposta.status_code, 200, resposta.data)
        self.assertTrue(resposta.data["identificacao_completa"])
        self.assertTrue(resposta.data["completos"])
        self.aluno.refresh_from_db()
        self.assertEqual(self.aluno.cpf, "52998224725")
        self.assertEqual(self.aluno.periodo, 3)

    def test_valida_cpf_e_responsavel_do_menor(self):
        cpf = self.client.patch(self.url, {"cpf": "123"}, format="json")
        menor = self.client.patch(
            self.url, {"data_nascimento": "2015-01-01", "nome_responsavel_legal": ""}, format="json"
        )

        self.assertEqual(cpf.status_code, 400)
        self.assertIn("cpf", cpf.data)
        self.assertEqual(menor.status_code, 400)

    def test_dados_bancarios_sem_identificacao_ficam_incompletos(self):
        resposta = self.client.put(
            reverse("dados_bancarios:meus"),
            {
                "banco": "Banco do Brasil",
                "agencia": "1234",
                "conta": "5678-9",
                "autoriza_uso_dados": "true",
                "comprovante": SimpleUploadedFile(
                    "c.pdf", b"conteudo", content_type="application/pdf"
                ),
            },
            format="multipart",
        )

        self.assertEqual(resposta.status_code, 201, resposta.data)
        self.assertFalse(resposta.data["cadastro_completo"])

    def test_primeiro_salvamento_exige_a_autorizacao_de_uso_dos_dados(self):
        sem_aceite = self.client.patch(self.url, {"curso": "Informática"}, format="json")
        com_aceite = self.client.patch(
            self.url, {"curso": "Informática", "autoriza_uso_dados": True}, format="json"
        )
        depois = self.client.patch(self.url, {"curso": "Química"}, format="json")

        self.assertEqual(sem_aceite.status_code, 400)
        self.assertIn("autoriza_uso_dados", sem_aceite.data)
        self.assertEqual(com_aceite.status_code, 200, com_aceite.data)
        self.assertIsNotNone(com_aceite.data["autorizacao_dados_em"])
        self.assertIn("Lei 13.709/2018", com_aceite.data["texto_autorizacao_dados"])
        # Depois do aceite, os próximos salvamentos não pedem de novo.
        self.assertEqual(depois.status_code, 200, depois.data)
        self.assertTrue(
            LogAuditoria.objects.filter(descricao__startswith="Aluno autorizou").exists()
        )
