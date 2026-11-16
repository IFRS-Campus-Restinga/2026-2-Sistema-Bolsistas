"""US97 (#512 e #513): ações corretivas do administrador, sempre justificadas e registradas
na auditoria como Intervenção."""

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import TipoArea, Usuario
from bolsas.models import Bolsa, StatusBolsa, TipoBolsa
from bolsas.tests import cria_coordenador_area, cria_coordenador_projeto, cria_edital
from bolsistas.models import OrigemVinculo, StatusVinculo, VinculoBolsista
from editais.models import Edital
from inscricoes.models import Inscricao, Recurso, StatusInscricao, StatusRecurso
from notificacoes.models import Notificacao
from projetos.models import Projeto
from selecao.models import IndicacaoBolsista

from .models import AcaoAuditoria, EntidadeAuditoria, LogAuditoria


class IntervencoesDoAdministradorTests(APITestCase):
    def setUp(self):
        self.admin = Usuario.objects.create(
            username="admin", email="admin@test.com", nome="Admin", role=Usuario.Role.ADMINISTRADOR
        )
        self.coordenador = cria_coordenador_projeto("cp", "cp@test.com")
        projeto = Projeto.objects.create(
            titulo="Projeto X", coordenador_projeto=self.coordenador.perfil_coordenador_projeto
        )
        self.edital = cria_edital()
        self.bolsa = Bolsa.objects.create(
            projeto=projeto,
            edital=self.edital,
            tipo=TipoBolsa.PESQUISA,
            modalidade="BICT",
            carga_horaria_semanal=12,
            valor_mensal=700,
            status=StatusBolsa.EM_SELECAO,
        )
        self.aluno = Usuario.objects.create(
            username="aluno", email="aluno@test.com", nome="Aluna", role=Usuario.Role.ALUNO
        )
        self.inscricao = Inscricao.objects.create(
            aluno=self.aluno,
            bolsa=self.bolsa,
            status=StatusInscricao.INDEFERIDA,
            data_envio=timezone.now(),
            justificativa_indeferimento="Documento ilegível.",
        )
        self.client.force_authenticate(self.admin)

    def intervencao(self, entidade, entidade_id):
        return LogAuditoria.objects.filter(
            acao=AcaoAuditoria.INTERVENCAO, entidade=entidade, entidade_id=str(entidade_id)
        ).first()

    # Edital ----------------------------------------------------------------------------
    def test_admin_encerra_edital_com_justificativa(self):
        self.bolsa.status = StatusBolsa.CANCELADA
        self.bolsa.save(update_fields=["status"])
        url = reverse("editais:encerrar", args=[self.edital.pk])

        sem = self.client.post(url, {}, format="json")
        com = self.client.post(url, {"justificativa": "Edital duplicado."}, format="json")

        self.assertEqual(sem.status_code, 400)
        self.assertEqual(com.status_code, 200, com.data)
        self.edital.refresh_from_db()
        self.assertEqual(self.edital.status, Edital.Status.ENCERRADO)
        self.assertIn(
            "Edital duplicado.",
            self.intervencao(EntidadeAuditoria.EDITAL, self.edital.pk).descricao,
        )

    def test_arquiva_e_reabre_edital_encerrado(self):
        self.edital.status = Edital.Status.ENCERRADO
        self.edital.save(update_fields=["status"])

        arquivar = self.client.post(reverse("editais:arquivar", args=[self.edital.pk]))
        sem = self.client.post(reverse("editais:reabrir", args=[self.edital.pk]), {}, format="json")
        reabrir = self.client.post(
            reverse("editais:reabrir", args=[self.edital.pk]),
            {"justificativa": "Encerrado por engano."},
            format="json",
        )

        self.assertEqual(arquivar.status_code, 200, arquivar.data)
        self.assertEqual(sem.status_code, 400)
        self.assertEqual(reabrir.status_code, 200, reabrir.data)
        self.edital.refresh_from_db()
        self.assertEqual(self.edital.status, Edital.Status.EM_VIGOR)
        self.assertIsNotNone(self.intervencao(EntidadeAuditoria.EDITAL, self.edital.pk))

    def test_nao_arquiva_edital_em_vigor_e_area_nao_reabre(self):
        arquivar = self.client.post(reverse("editais:arquivar", args=[self.edital.pk]))
        self.client.force_authenticate(
            cria_coordenador_area("ca", "ca@test.com", TipoArea.PESQUISA)
        )
        reabrir = self.client.post(
            reverse("editais:reabrir", args=[self.edital.pk]), {"justificativa": "x"}, format="json"
        )

        self.assertEqual(arquivar.status_code, 400)
        self.assertEqual(reabrir.status_code, 403)

    # Bolsa -----------------------------------------------------------------------------
    def test_admin_cancela_bolsa_e_avisa_o_coordenador(self):
        url = reverse("bolsas:cancelar-admin", args=[self.bolsa.pk])

        sem = self.client.post(url, {}, format="json")
        com = self.client.post(url, {"justificativa": "Projeto encerrado."}, format="json")

        self.assertEqual(sem.status_code, 400)
        self.assertEqual(com.status_code, 200, com.data)
        self.bolsa.refresh_from_db()
        self.assertEqual(self.bolsa.status, StatusBolsa.CANCELADA)
        self.assertIsNotNone(self.intervencao(EntidadeAuditoria.BOLSA, self.bolsa.pk))
        self.assertTrue(
            Notificacao.objects.filter(
                destinatario=self.coordenador, titulo="Bolsa cancelada"
            ).exists()
        )

    def test_nao_cancela_bolsa_com_bolsista_ativo(self):
        bolsista = Usuario.objects.create(
            username="bolsista", email="b@test.com", nome="Bolsista", role=Usuario.Role.ALUNO
        )
        homologada = Inscricao.objects.create(
            aluno=bolsista,
            bolsa=self.bolsa,
            status=StatusInscricao.HOMOLOGADA,
            data_envio=timezone.now(),
        )
        indicacao = IndicacaoBolsista.objects.create(
            bolsa=self.bolsa, inscricao=homologada, responsavel=self.coordenador
        )
        VinculoBolsista.objects.create(
            bolsa=self.bolsa,
            aluno=bolsista,
            origem=OrigemVinculo.SELECAO,
            indicacao=indicacao,
            status=StatusVinculo.ATIVO,
        )

        resposta = self.client.post(
            reverse("bolsas:cancelar-admin", args=[self.bolsa.pk]),
            {"justificativa": "x"},
            format="json",
        )

        self.assertEqual(resposta.status_code, 400)
        self.assertIn("desligados", resposta.data["detail"])
        self.bolsa.refresh_from_db()
        self.assertEqual(self.bolsa.status, StatusBolsa.EM_SELECAO)

    # Inscrição -------------------------------------------------------------------------
    def test_admin_reverte_indeferimento_e_avisa_coordenador_e_aluno(self):
        url = reverse("inscricoes:reverter-decisao", args=[self.inscricao.pk])

        sem = self.client.post(url, {}, format="json")
        com = self.client.post(url, {"justificativa": "Documento estava legível."}, format="json")

        self.assertEqual(sem.status_code, 400)
        self.assertEqual(com.status_code, 200, com.data)
        self.inscricao.refresh_from_db()
        self.assertEqual(self.inscricao.status, StatusInscricao.PENDENTE)
        self.assertEqual(self.inscricao.justificativa_indeferimento, "")
        self.assertIsNotNone(self.intervencao(EntidadeAuditoria.INSCRICAO, self.inscricao.pk))
        avisados = set(Notificacao.objects.values_list("destinatario_id", flat=True))
        self.assertTrue({self.coordenador.id, self.aluno.id} <= avisados)

    def test_nao_reverte_com_recurso_pendente(self):
        Recurso.objects.create(
            inscricao=self.inscricao, justificativa="Reveja.", status=StatusRecurso.PENDENTE
        )

        resposta = self.client.post(
            reverse("inscricoes:reverter-decisao", args=[self.inscricao.pk]),
            {"justificativa": "x"},
            format="json",
        )

        self.assertEqual(resposta.status_code, 400)
        self.assertIn("recurso", resposta.data["detail"])

    def test_so_o_administrador_reverte(self):
        self.client.force_authenticate(self.coordenador)

        resposta = self.client.post(
            reverse("inscricoes:reverter-decisao", args=[self.inscricao.pk]),
            {"justificativa": "x"},
            format="json",
        )

        self.assertEqual(resposta.status_code, 403)

    # Painéis -------------------------------------------------------------------------
    def test_admin_lista_bolsas_e_inscricoes_com_motivo_de_bloqueio(self):
        bolsas = self.client.get(reverse("bolsas:lista-criacao"))
        inscricoes = self.client.get(reverse("inscricoes:admin-lista"))

        self.assertEqual([item["id"] for item in bolsas.data], [self.bolsa.pk])
        self.assertEqual(inscricoes.status_code, 200)
        self.assertEqual(inscricoes.data[0]["projeto_titulo"], "Projeto X")
        self.assertEqual(inscricoes.data[0]["motivo_bloqueio_reversao"], "")
