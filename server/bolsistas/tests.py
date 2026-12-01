import os
from datetime import date, timedelta
from importlib import import_module
from tempfile import TemporaryDirectory
from unittest import mock

from django.apps import apps
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Aluno, CoordenadorArea, CoordenadorProjeto, TipoArea, Usuario
from auditoria.models import AcaoAuditoria, EntidadeAuditoria, LogAuditoria
from bolsas.models import Bolsa, StatusBolsa
from bolsistas.services import alunos_com_vinculo_ativo, tem_vinculo_ativo
from dados_bancarios.models import DadosBancarios
from editais.models import Edital
from frequencias.tests import CenarioFrequencia
from inscricoes.models import (
    Documento,
    Inscricao,
    Recurso,
    StatusInscricao,
    StatusRecurso,
    TipoDocumento,
)
from notificacoes.models import Notificacao
from notificacoes.services import Destino
from projetos.models import Projeto
from selecao.models import IndicacaoBolsista, PublicacaoResultado
from vinculo_direto.models import ConviteVinculoDireto, StatusConvite

from .models import (
    CancelamentoVaga,
    DestinoVaga,
    DocumentoCancelamento,
    OrigemDesligamento,
    OrigemVinculo,
    ProcessoDesligamento,
    RelatorioFinal,
    SituacaoRelatorio,
    SolicitacaoDesligamento,
    StatusSolicitacaoDesligamento,
    StatusVinculo,
    TermoCompromisso,
    TipoTermo,
    VinculoBolsista,
)
from .regras import motivos_bloqueio_finalizacao, pendencias_do_coordenador

migracao_vinculos = import_module("bolsistas.migrations.0002_vinculos_existentes")


class CenarioBolsista(APITestCase):
    def setUp(self):
        pasta_media = TemporaryDirectory()
        self.addCleanup(pasta_media.cleanup)
        media = override_settings(MEDIA_ROOT=pasta_media.name)
        media.enable()
        self.addCleanup(media.disable)

        self.coordenador = Usuario.objects.create_user(
            username="coordenador",
            email="coordenador@example.com",
            nome="Coordenador",
            role=Usuario.Role.COORDENADOR_PROJETO,
        )
        projeto = Projeto.objects.create(
            titulo="Projeto",
            coordenador_projeto=CoordenadorProjeto.objects.create(usuario=self.coordenador),
        )
        self.edital = Edital.objects.create(
            nome="Edital",
            ano_codigo="2026-001",
            link_documento_oficial="https://example.com/edital",
            status=Edital.Status.EM_VIGOR,
        )
        self.bolsa = Bolsa.objects.create(
            projeto=projeto,
            edital=self.edital,
            tipo="ENSINO",
            modalidade="BICT",
            carga_horaria_semanal=12,
            valor_mensal=700,
            quantidade_vagas=3,
            status=StatusBolsa.PREENCHIDA,
        )

    def aluno(self, nome):
        return Usuario.objects.create_user(
            username=nome, email=f"{nome}@example.com", nome=nome, role=Usuario.Role.ALUNO
        )

    def indicacao(self, aluno):
        inscricao = Inscricao.objects.create(
            aluno=aluno, bolsa=self.bolsa, status=StatusInscricao.HOMOLOGADA
        )
        return IndicacaoBolsista.objects.create(
            bolsa=self.bolsa, inscricao=inscricao, responsavel=self.coordenador
        )

    def vinculo(self, nome="ana"):
        aluno = self.aluno(nome)
        return VinculoBolsista.objects.create(
            bolsa=self.bolsa,
            aluno=aluno,
            origem=OrigemVinculo.SELECAO,
            indicacao=self.indicacao(aluno),
        )

    def coordenador_de_area(self, nome, tipo_area):
        usuario = Usuario.objects.create_user(
            username=nome,
            email=f"{nome}@example.com",
            nome=nome,
            role=Usuario.Role.COORDENADOR_AREA,
        )
        CoordenadorArea.objects.create(usuario=usuario, tipo_area=tipo_area)
        return usuario

    def relatorio(self, vinculo, situacao=SituacaoRelatorio.AGUARDANDO_AVALIACAO):
        """Relatório coerente com a situação: solicitado não tem arquivo; avaliado tem avaliador."""
        enviado = situacao != SituacaoRelatorio.SOLICITADO
        avaliado = situacao in (SituacaoRelatorio.APROVADO, SituacaoRelatorio.REPROVADO)
        return RelatorioFinal.objects.create(
            vinculo=vinculo,
            solicitado_por=self.coordenador,
            situacao=situacao,
            arquivo=pdf() if enviado else "",
            enviado_em=timezone.now() if enviado else None,
            justificativa="Ajustar." if situacao == SituacaoRelatorio.REPROVADO else "",
            avaliado_por=self.coordenador if avaliado else None,
            avaliado_em=timezone.now() if avaliado else None,
        )

    def convite(self, aluno, status):
        return ConviteVinculoDireto.objects.create(
            bolsa=self.bolsa, aluno=aluno, coordenador_solicitante=self.coordenador, status=status
        )


class RegrasDoVinculoTests(CenarioBolsista):
    def test_origem_precisa_corresponder_ao_registro_de_origem(self):
        convite = self.convite(self.aluno("ana"), StatusConvite.APROVADO)

        with self.assertRaises(IntegrityError):
            VinculoBolsista.objects.create(
                bolsa=self.bolsa, aluno=convite.aluno, origem=OrigemVinculo.SELECAO, convite=convite
            )

    def test_aluno_tem_um_vinculo_por_bolsa(self):
        aluno = self.aluno("ana")
        VinculoBolsista.objects.create(
            bolsa=self.bolsa,
            aluno=aluno,
            origem=OrigemVinculo.SELECAO,
            indicacao=self.indicacao(aluno),
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            VinculoBolsista.objects.create(
                bolsa=self.bolsa,
                aluno=aluno,
                origem=OrigemVinculo.VINCULO_DIRETO,
                convite=self.convite(aluno, StatusConvite.APROVADO),
            )


class MigracaoVinculosExistentesTests(CenarioBolsista):
    def test_cria_vinculos_de_indicacoes_e_convites_aprovados(self):
        indicado = self.aluno("ana")
        convidado = self.aluno("bia")
        indicacao = self.indicacao(indicado)
        convite = self.convite(convidado, StatusConvite.APROVADO)
        self.convite(self.aluno("cris"), StatusConvite.ENVIADO)

        migracao_vinculos.criar_vinculos_existentes(apps, None)
        migracao_vinculos.criar_vinculos_existentes(apps, None)

        self.assertEqual(VinculoBolsista.objects.count(), 2)
        self.assertEqual(VinculoBolsista.objects.get(indicacao=indicacao).aluno, indicado)
        vinculo_convite = VinculoBolsista.objects.get(convite=convite)
        self.assertEqual(vinculo_convite.aluno, convidado)
        self.assertEqual(vinculo_convite.origem, OrigemVinculo.VINCULO_DIRETO)


def pdf(nome="relatorio.pdf"):
    return SimpleUploadedFile(nome, b"%PDF-1.4 teste", content_type="application/pdf")


def docx(nome="termo.docx"):
    return SimpleUploadedFile(
        nome,
        b"PK teste docx",
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


class RelatorioFinalTests(CenarioBolsista):
    def setUp(self):
        super().setUp()
        self.vinculo_ana = self.vinculo("ana")

    def criar(self, **campos):
        return RelatorioFinal.objects.create(
            vinculo=self.vinculo_ana, solicitado_por=self.coordenador, **campos
        )

    def test_excluir_relatorio_remove_tambem_o_modelo(self):
        relatorio = self.relatorio(self.vinculo("caio"))
        relatorio.modelo = SimpleUploadedFile("modelo.docx", b"modelo")
        relatorio.save(update_fields=["modelo"])
        caminho_modelo = relatorio.modelo.path
        self.assertTrue(os.path.exists(caminho_modelo))

        relatorio.delete()

        self.assertFalse(os.path.exists(caminho_modelo))

    def test_modelo_aceita_pdf_e_documentos_de_texto(self):
        relatorio = self.relatorio(self.vinculo("davi"))
        for nome in ["modelo.pdf", "modelo.doc", "modelo.docx", "modelo.odt"]:
            relatorio.modelo = SimpleUploadedFile(nome, b"modelo")
            relatorio.full_clean()

        relatorio.modelo = SimpleUploadedFile("modelo.exe", b"modelo")
        with self.assertRaises(ValidationError):
            relatorio.full_clean()

    def test_relatorio_nasce_solicitado_sem_arquivo_e_aceita_envio(self):
        relatorio = self.criar()

        self.assertEqual(relatorio.situacao, SituacaoRelatorio.SOLICITADO)
        self.assertFalse(relatorio.arquivo)
        self.assertTrue(relatorio.aceita_envio)

    def test_relatorio_aprovado_nao_aceita_envio(self):
        relatorio = self.relatorio(self.vinculo_ana, SituacaoRelatorio.APROVADO)

        self.assertFalse(relatorio.aceita_envio)

    def test_solicitado_nao_tem_arquivo(self):
        with self.assertRaises(IntegrityError):
            self.criar(arquivo=pdf(), enviado_em=timezone.now())

    def test_enviado_exige_arquivo_e_data(self):
        with self.assertRaises(IntegrityError):
            self.criar(situacao=SituacaoRelatorio.AGUARDANDO_AVALIACAO)

    def test_aguardando_avaliacao_nao_tem_avaliador(self):
        with self.assertRaises(IntegrityError):
            self.criar(
                situacao=SituacaoRelatorio.AGUARDANDO_AVALIACAO,
                arquivo=pdf(),
                enviado_em=timezone.now(),
                avaliado_por=self.coordenador,
                avaliado_em=timezone.now(),
            )

    def test_parecer_exige_avaliador_e_data(self):
        with self.assertRaises(IntegrityError):
            self.criar(
                situacao=SituacaoRelatorio.APROVADO, arquivo=pdf(), enviado_em=timezone.now()
            )

    def test_reprovado_exige_justificativa(self):
        with self.assertRaises(IntegrityError):
            self.criar(
                situacao=SituacaoRelatorio.REPROVADO,
                arquivo=pdf(),
                enviado_em=timezone.now(),
                avaliado_por=self.coordenador,
                avaliado_em=timezone.now(),
            )

    def test_apagar_relatorio_remove_arquivo_do_disco(self):
        relatorio = self.relatorio(self.vinculo_ana)
        caminho = relatorio.arquivo.path
        self.assertTrue(os.path.exists(caminho))

        relatorio.delete()

        self.assertFalse(os.path.exists(caminho))


class EnvioRelatorioTests(CenarioBolsista):
    def setUp(self):
        super().setUp()
        self.definir_prazo(dias=10)
        self.vinculo_ana = self.vinculo("ana")
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.SOLICITADO)
        self.client.force_authenticate(self.vinculo_ana.aluno)

    def definir_prazo(self, dias):
        prazo = None if dias is None else timezone.localdate() + timedelta(days=dias)
        self.edital.data_entrega_relatorios = prazo
        self.edital.save(update_fields=["data_entrega_relatorios"])

    def url(self, vinculo=None):
        vinculo = vinculo or self.vinculo_ana
        return reverse("bolsistas:relatorio-final", kwargs={"pk": vinculo.pk})

    def enviar(self, arquivo=None, vinculo=None):
        return self.client.post(
            self.url(vinculo), {"arquivo": arquivo or pdf()}, format="multipart"
        )

    def avaliar(self, situacao, justificativa=""):
        RelatorioFinal.objects.filter(vinculo=self.vinculo_ana).update(
            situacao=situacao,
            justificativa=justificativa,
            avaliado_por=self.coordenador,
            avaliado_em=timezone.now(),
        )

    def test_envia_relatorio_dentro_do_prazo(self):
        response = self.enviar(pdf("meu-relatorio.pdf"))

        self.assertEqual(response.status_code, 200, response.data)
        relatorio = RelatorioFinal.objects.get(vinculo=self.vinculo_ana)
        self.assertEqual(relatorio.situacao, SituacaoRelatorio.AGUARDANDO_AVALIACAO)
        self.assertEqual(relatorio.nome_original, "meu-relatorio.pdf")
        self.assertTrue(os.path.exists(relatorio.arquivo.path))
        self.assertEqual(response.data["situacao"], SituacaoRelatorio.AGUARDANDO_AVALIACAO)

    def test_ultimo_dia_do_prazo_ainda_aceita(self):
        self.definir_prazo(dias=0)

        self.assertEqual(self.enviar().status_code, 200)

    def test_envio_dentro_do_prazo_nao_fica_marcado(self):
        self.assertEqual(self.enviar().status_code, 200)

        self.assertFalse(RelatorioFinal.objects.get().fora_do_prazo)

    def test_envio_apos_o_prazo_e_aceito_e_marcado_fora_do_prazo(self):
        self.definir_prazo(dias=-1)

        response = self.enviar()

        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data["fora_do_prazo"])
        relatorio = RelatorioFinal.objects.get()
        self.assertEqual(relatorio.situacao, SituacaoRelatorio.AGUARDANDO_AVALIACAO)
        self.assertTrue(relatorio.fora_do_prazo)

    def test_bloqueia_edital_sem_prazo(self):
        self.definir_prazo(dias=None)

        response = self.enviar()

        self.assertEqual(response.status_code, 400)
        self.assertIn("não define o prazo", response.data["detail"])

    def test_bloqueia_sem_solicitacao_do_coordenador(self):
        RelatorioFinal.objects.all().delete()

        response = self.enviar()

        self.assertEqual(response.status_code, 400)
        self.assertIn("ainda não solicitou", response.data["detail"])

    def test_aceita_somente_pdf(self):
        imagem = SimpleUploadedFile("relatorio.png", b"imagem", content_type="image/png")

        self.assertEqual(self.enviar(imagem).status_code, 400)

    def test_limita_tamanho_do_arquivo(self):
        grande = SimpleUploadedFile(
            "relatorio.pdf", b"0" * (10 * 1024 * 1024 + 1), content_type="application/pdf"
        )

        self.assertEqual(self.enviar(grande).status_code, 400)

    def test_aluno_nao_envia_relatorio_de_outro_vinculo(self):
        outro = self.vinculo("bia")

        self.assertEqual(self.enviar(vinculo=outro).status_code, 404)

    def test_coordenador_nao_envia_relatorio(self):
        self.client.force_authenticate(self.coordenador)

        self.assertEqual(self.enviar().status_code, 403)

    def test_reenvio_antes_da_avaliacao_substitui_o_arquivo(self):
        self.enviar(pdf("versao-1.pdf"))
        caminho_anterior = RelatorioFinal.objects.get().arquivo.path

        with self.captureOnCommitCallbacks(execute=True):
            response = self.enviar(pdf("versao-2.pdf"))

        self.assertEqual(response.status_code, 200)
        relatorio = RelatorioFinal.objects.get()
        self.assertEqual(relatorio.nome_original, "versao-2.pdf")
        self.assertFalse(os.path.exists(caminho_anterior))
        self.assertTrue(os.path.exists(relatorio.arquivo.path))

    def test_reenvio_que_falha_mantem_o_arquivo_anterior(self):
        self.enviar(pdf("versao-1.pdf"))
        relatorio = RelatorioFinal.objects.get()

        with (
            mock.patch("bolsistas.views.Notificacao.enviar", side_effect=RuntimeError),
            self.captureOnCommitCallbacks(execute=True),
            self.assertRaises(RuntimeError),
        ):
            self.enviar(pdf("versao-2.pdf"))

        relatorio.refresh_from_db()
        self.assertEqual(relatorio.nome_original, "versao-1.pdf")
        self.assertTrue(os.path.exists(relatorio.arquivo.path))

    def test_reenvio_apos_reprovacao_volta_para_avaliacao(self):
        self.enviar()
        self.avaliar(SituacaoRelatorio.REPROVADO, "Faltou descrever as atividades.")

        response = self.enviar(pdf("corrigido.pdf"))

        self.assertEqual(response.status_code, 200)
        relatorio = RelatorioFinal.objects.get()
        self.assertEqual(relatorio.situacao, SituacaoRelatorio.AGUARDANDO_AVALIACAO)
        self.assertEqual(relatorio.justificativa, "")
        self.assertIsNone(relatorio.avaliado_por)
        self.assertIsNone(relatorio.avaliado_em)

    def test_relatorio_aprovado_nao_pode_ser_reenviado(self):
        self.enviar()
        self.avaliar(SituacaoRelatorio.APROVADO)

        response = self.enviar()

        self.assertEqual(response.status_code, 400)
        self.assertIn("já foi aprovado", response.data["detail"])

    def test_aluno_baixa_o_proprio_relatorio(self):
        self.enviar(pdf("meu-relatorio.pdf"))
        url = reverse("bolsistas:relatorio-final-arquivo", kwargs={"pk": self.vinculo_ana.pk})

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertIn("meu-relatorio.pdf", response["Content-Disposition"])
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4 teste")

    def test_aluno_nao_baixa_relatorio_de_outro(self):
        self.enviar()
        self.client.force_authenticate(self.vinculo("bia").aluno)
        url = reverse("bolsistas:relatorio-final-arquivo", kwargs={"pk": self.vinculo_ana.pk})

        self.assertEqual(self.client.get(url).status_code, 404)


class MeusVinculosTests(CenarioBolsista):
    url = reverse("bolsistas:meus-vinculos")

    def setUp(self):
        super().setUp()
        self.prazo = timezone.localdate() + timedelta(days=5)
        self.edital.data_entrega_relatorios = self.prazo
        self.edital.save(update_fields=["data_entrega_relatorios"])
        self.vinculo_ana = self.vinculo("ana")
        self.vinculo("bia")
        self.client.force_authenticate(self.vinculo_ana.aluno)

    def test_traz_a_sigla_da_modalidade_e_a_data_do_servidor(self):
        item = self.client.get(self.url).data[0]

        self.assertEqual(item["bolsa_modalidade"], "BICT")
        self.assertEqual(item["hoje"], timezone.localdate())

    def test_aluno_ve_o_modelo_anexado_pelo_coordenador(self):
        relatorio = self.relatorio(self.vinculo_ana, SituacaoRelatorio.SOLICITADO)
        relatorio.modelo = SimpleUploadedFile("modelo.docx", b"modelo")
        relatorio.nome_original_modelo = "modelo.docx"
        relatorio.save(update_fields=["modelo", "nome_original_modelo"])

        item = self.client.get(self.url).data[0]

        url_modelo = reverse("bolsistas:relatorio-final-modelo", kwargs={"pk": self.vinculo_ana.pk})
        self.assertTrue(item["relatorio"]["modelo"].endswith(url_modelo))
        self.assertEqual(item["relatorio"]["nome_original_modelo"], "modelo.docx")

    def test_lista_somente_os_vinculos_do_aluno(self):
        with self.assertNumQueries(1):
            response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.data], [self.vinculo_ana.pk])
        item = response.data[0]
        self.assertEqual(item["projeto_titulo"], "Projeto")
        self.assertEqual(item["coordenador_nome"], "Coordenador")
        self.assertEqual(item["origem"], OrigemVinculo.SELECAO)
        self.assertEqual(item["prazo_relatorio"], self.prazo.isoformat())

    def test_sem_solicitacao_nao_pode_enviar(self):
        item = self.client.get(self.url).data[0]

        self.assertIsNone(item["relatorio"])
        self.assertFalse(item["pode_enviar_relatorio"])
        self.assertIn("ainda não solicitou", item["motivo_bloqueio"])

    def test_relatorio_solicitado_pode_enviar(self):
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.SOLICITADO)

        item = self.client.get(self.url).data[0]

        self.assertEqual(item["relatorio"]["situacao"], SituacaoRelatorio.SOLICITADO)
        self.assertIsNone(item["relatorio"]["arquivo"])
        self.assertTrue(item["pode_enviar_relatorio"])
        self.assertEqual(item["motivo_bloqueio"], "")

    def test_relatorio_aprovado_bloqueia_envio_com_motivo(self):
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.APROVADO)

        item = self.client.get(self.url).data[0]

        self.assertEqual(item["relatorio"]["situacao"], SituacaoRelatorio.APROVADO)
        self.assertFalse(item["pode_enviar_relatorio"])
        self.assertIn("já foi aprovado", item["motivo_bloqueio"])

    def test_prazo_vencido_ainda_permite_envio_e_avisa(self):
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.SOLICITADO)
        self.edital.data_entrega_relatorios = timezone.localdate() - timedelta(days=1)
        self.edital.save(update_fields=["data_entrega_relatorios"])

        item = self.client.get(self.url).data[0]

        self.assertTrue(item["pode_enviar_relatorio"])
        self.assertTrue(item["prazo_relatorio_encerrado"])

    def test_somente_aluno_acessa(self):
        self.client.force_authenticate(self.coordenador)

        self.assertEqual(self.client.get(self.url).status_code, 403)


class ParecerRelatorioTests(CenarioBolsista):
    def setUp(self):
        super().setUp()
        self.vinculo_ana = self.vinculo("ana")
        self.relatorio_ana = self.relatorio(self.vinculo_ana)
        self.client.force_authenticate(self.coordenador)

    def avaliar(self, situacao, justificativa="", vinculo=None):
        vinculo = vinculo or self.vinculo_ana
        return self.client.post(
            reverse("bolsistas:parecer", kwargs={"pk": vinculo.pk}),
            {"situacao": situacao, "justificativa": justificativa},
            format="json",
        )

    def outro_coordenador(self):
        usuario = Usuario.objects.create_user(
            username="outro",
            email="outro@example.com",
            nome="Outro",
            role=Usuario.Role.COORDENADOR_PROJETO,
        )
        CoordenadorProjeto.objects.create(usuario=usuario)
        return usuario

    def test_aprova_relatorio(self):
        response = self.avaliar(SituacaoRelatorio.APROVADO)

        self.assertEqual(response.status_code, 200, response.data)
        self.relatorio_ana.refresh_from_db()
        self.assertEqual(self.relatorio_ana.situacao, SituacaoRelatorio.APROVADO)
        self.assertEqual(self.relatorio_ana.avaliado_por, self.coordenador)
        self.assertIsNotNone(self.relatorio_ana.avaliado_em)

    def test_ultimo_relatorio_aprovado_avisa_o_coordenador_que_pode_finalizar(self):
        PublicacaoResultado.objects.create(bolsa=self.bolsa, responsavel=self.coordenador)

        self.avaliar(SituacaoRelatorio.APROVADO)

        aviso = Notificacao.objects.get(destinatario=self.coordenador)
        self.assertEqual(aviso.titulo, "Bolsa pronta para finalizar")
        self.assertEqual(aviso.destino, Destino.PROJETO_FINALIZACAO)

    def test_reprova_com_justificativa(self):
        response = self.avaliar(SituacaoRelatorio.REPROVADO, "  Faltou o cronograma.  ")

        self.assertEqual(response.status_code, 200)
        self.relatorio_ana.refresh_from_db()
        self.assertEqual(self.relatorio_ana.situacao, SituacaoRelatorio.REPROVADO)
        self.assertEqual(self.relatorio_ana.justificativa, "Faltou o cronograma.")

    def test_aprovacao_registra_log(self):
        self.avaliar(SituacaoRelatorio.APROVADO)

        log = LogAuditoria.objects.get()
        self.assertEqual(log.acao, AcaoAuditoria.APROVACAO)
        self.assertEqual(log.entidade, EntidadeAuditoria.RELATORIO_FINAL)
        self.assertEqual(log.entidade_id, str(self.relatorio_ana.pk))
        self.assertEqual(log.usuario, self.coordenador)
        self.assertIn("ana", log.descricao)

    def test_reprovacao_registra_log_com_justificativa(self):
        self.avaliar(SituacaoRelatorio.REPROVADO, "Faltou o cronograma.")

        log = LogAuditoria.objects.get()
        self.assertEqual(log.acao, AcaoAuditoria.REJEICAO)
        self.assertIn("Faltou o cronograma.", log.descricao)

    def test_parecer_recusado_nao_registra_log(self):
        self.avaliar(SituacaoRelatorio.REPROVADO, "")

        self.assertFalse(LogAuditoria.objects.exists())

    def test_reprovar_exige_justificativa(self):
        response = self.avaliar(SituacaoRelatorio.REPROVADO, "   ")

        self.assertEqual(response.status_code, 400)
        self.assertIn("justificativa", response.data)

    def test_nao_aceita_situacao_aguardando(self):
        self.assertEqual(self.avaliar(SituacaoRelatorio.AGUARDANDO_AVALIACAO).status_code, 400)

    def test_nao_avalia_relatorio_ja_avaliado(self):
        self.avaliar(SituacaoRelatorio.APROVADO)

        response = self.avaliar(SituacaoRelatorio.REPROVADO, "Mudei de ideia.")

        self.assertEqual(response.status_code, 400)
        self.assertIn("não está aguardando", response.data["detail"])

    def test_relatorio_solicitado_ainda_sem_arquivo(self):
        bia = self.vinculo("bia")
        self.relatorio(bia, SituacaoRelatorio.SOLICITADO)

        response = self.avaliar(SituacaoRelatorio.APROVADO, vinculo=bia)

        self.assertEqual(response.status_code, 400)
        self.assertIn("não está aguardando", response.data["detail"])

    def test_sem_relatorio_enviado(self):
        sem_relatorio = self.vinculo("bia")

        self.assertEqual(
            self.avaliar(SituacaoRelatorio.APROVADO, vinculo=sem_relatorio).status_code, 404
        )

    def test_coordenador_de_outro_projeto_nao_avalia(self):
        self.client.force_authenticate(self.outro_coordenador())

        self.assertEqual(self.avaliar(SituacaoRelatorio.APROVADO).status_code, 404)

    def test_aluno_nao_avalia(self):
        self.client.force_authenticate(self.vinculo_ana.aluno)

        self.assertEqual(self.avaliar(SituacaoRelatorio.APROVADO).status_code, 403)

    def test_coordenador_do_projeto_baixa_o_relatorio(self):
        url = reverse("bolsistas:relatorio-final-arquivo", kwargs={"pk": self.vinculo_ana.pk})

        response = self.client.get(url)
        response.close()
        self.assertEqual(response.status_code, 200)

        self.client.force_authenticate(self.outro_coordenador())
        self.assertEqual(self.client.get(url).status_code, 404)


class BolsistasDoCoordenadorTests(CenarioBolsista):
    url = reverse("bolsistas:vinculos")

    def setUp(self):
        super().setUp()
        self.vinculo_bia = self.vinculo("bia")
        self.vinculo_ana = self.vinculo("ana")
        self.relatorio(self.vinculo_ana)
        self.edital.data_entrega_relatorios = timezone.localdate() + timedelta(days=5)
        self.edital.save(update_fields=["data_entrega_relatorios"])
        self.client.force_authenticate(self.coordenador)

    def test_lista_bolsistas_dos_projetos_do_coordenador(self):
        # Uma consulta dos vínculos e uma das frequências recentes.
        with self.assertNumQueries(2):
            response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["aluno_nome"] for item in response.data], ["ana", "bia"])
        ana, bia = response.data
        self.assertEqual(ana["relatorio"]["situacao"], SituacaoRelatorio.AGUARDANDO_AVALIACAO)
        self.assertIsNone(bia["relatorio"])
        self.assertEqual(ana["projeto_titulo"], "Projeto")
        self.assertFalse(ana["pode_solicitar_relatorio"])
        self.assertTrue(bia["pode_solicitar_relatorio"])

    def test_traz_as_quatro_frequencias_mais_recentes(self):
        from frequencias.models import Frequencia

        hoje = timezone.localdate().replace(day=1)
        meses = []
        for _ in range(5):
            hoje = (hoje - timedelta(days=1)).replace(day=1)
            meses.append(hoje)
        for indice, mes in enumerate(meses):
            Frequencia.objects.create(
                vinculo=self.vinculo_ana,
                mes_referencia=mes,
                registrada=indice != 0,
                lancada_por=self.coordenador,
            )

        ana = next(item for item in self.client.get(self.url).data if item["aluno_nome"] == "ana")

        recentes = ana["frequencias_recentes"]
        self.assertEqual([item["mes"] for item in recentes], sorted(meses)[-4:])
        self.assertFalse(recentes[-1]["registrada"])

    def test_coordenador_de_outro_projeto_nao_ve_os_bolsistas(self):
        outro = Usuario.objects.create_user(
            username="outro",
            email="outro@example.com",
            nome="Outro",
            role=Usuario.Role.COORDENADOR_PROJETO,
        )
        CoordenadorProjeto.objects.create(usuario=outro)
        self.client.force_authenticate(outro)

        self.assertEqual(self.client.get(self.url).data, [])

    def test_aluno_nao_acessa(self):
        self.client.force_authenticate(self.vinculo_ana.aluno)

        self.assertEqual(self.client.get(self.url).status_code, 403)


class FinalizarBolsaTests(CenarioBolsista):
    def setUp(self):
        super().setUp()
        self.coordenador_area = self.coordenador_de_area("area", TipoArea.ENSINO)
        self.vinculo_ana = self.vinculo("ana")
        self.vinculo_bia = self.vinculo("bia")
        # Bolsistas indicados pressupõem o resultado da seleção publicado.
        PublicacaoResultado.objects.create(bolsa=self.bolsa, responsavel=self.coordenador)
        self.client.force_authenticate(self.coordenador)

    def finalizar(self):
        return self.client.post(reverse("bolsas:finalizar", kwargs={"pk": self.bolsa.pk}))

    def test_finaliza_com_todos_os_relatorios_aprovados(self):
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.APROVADO)
        self.relatorio(self.vinculo_bia, SituacaoRelatorio.APROVADO)

        response = self.finalizar()

        self.assertEqual(response.status_code, 200, response.data)
        self.bolsa.refresh_from_db()
        self.assertEqual(self.bolsa.status, StatusBolsa.ENCERRADA)
        log = LogAuditoria.objects.get()
        self.assertEqual(log.acao, AcaoAuditoria.ENCERRAMENTO)
        self.assertEqual(log.entidade, EntidadeAuditoria.BOLSA)
        self.assertEqual(log.usuario, self.coordenador)
        self.assertEqual(self.bolsa.finalizada_por, self.coordenador)
        self.assertIsNotNone(self.bolsa.finalizada_em)
        self.assertIsNone(self.bolsa.ciencia_finalizacao_em)

    def test_finalizacao_notifica_bolsistas_e_pede_ciencia_da_area(self):
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.APROVADO)
        self.relatorio(self.vinculo_bia, SituacaoRelatorio.APROVADO)

        self.finalizar()

        area = Notificacao.objects.get(destinatario=self.coordenador_area)
        self.assertEqual(area.titulo, "Bolsa finalizada")
        self.assertEqual(area.destino, Destino.AREA_FINALIZACAO)
        self.assertEqual(
            Notificacao.objects.filter(
                destinatario__in=[self.vinculo_ana.aluno, self.vinculo_bia.aluno],
                destino=Destino.ALUNO_MINHA_BOLSA,
            ).count(),
            2,
        )
        # Quem finalizou não é avisado da própria ação.
        self.assertFalse(Notificacao.objects.filter(destinatario=self.coordenador).exists())

    def test_lista_os_relatorios_pendentes(self):
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.AGUARDANDO_AVALIACAO)

        response = self.finalizar()

        self.assertEqual(response.status_code, 400)
        self.assertIn("ana (aguardando avaliação)", response.data["detail"])
        self.assertIn("bia (não solicitado)", response.data["detail"])
        self.bolsa.refresh_from_db()
        self.assertEqual(self.bolsa.status, StatusBolsa.PREENCHIDA)
        self.assertFalse(LogAuditoria.objects.exists())

    def test_relatorio_solicitado_e_nao_enviado_impede_finalizar(self):
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.APROVADO)
        self.relatorio(self.vinculo_bia, SituacaoRelatorio.SOLICITADO)

        response = self.finalizar()

        self.assertEqual(response.status_code, 400)
        self.assertIn("bia (não enviado)", response.data["detail"])

    def test_relatorio_reprovado_impede_finalizar(self):
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.APROVADO)
        self.relatorio(self.vinculo_bia, SituacaoRelatorio.REPROVADO)

        response = self.finalizar()

        self.assertEqual(response.status_code, 400)
        self.assertIn("bia (reprovado)", response.data["detail"])

    def aprovar_todos(self):
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.APROVADO)
        self.relatorio(self.vinculo_bia, SituacaoRelatorio.APROVADO)

    def inscricao_de(self, nome, status):
        return Inscricao.objects.create(aluno=self.aluno(nome), bolsa=self.bolsa, status=status)

    def assert_bloqueado_por(self, trecho):
        response = self.finalizar()
        self.assertEqual(response.status_code, 400)
        self.assertIn("Processo em aberto", response.data["detail"])
        self.assertIn(trecho, response.data["detail"])
        self.bolsa.refresh_from_db()
        self.assertEqual(self.bolsa.status, StatusBolsa.PREENCHIDA)

    def test_inscricao_aguardando_homologacao_impede_finalizar(self):
        self.aprovar_todos()
        self.inscricao_de("caio", StatusInscricao.PENDENTE)

        self.assert_bloqueado_por("1 inscrição aguardando homologação")

    def test_recurso_sem_julgamento_impede_finalizar(self):
        self.aprovar_todos()
        Recurso.objects.create(
            inscricao=self.inscricao_de("caio", StatusInscricao.INDEFERIDA),
            justificativa="Enviei o documento.",
            status=StatusRecurso.PENDENTE,
        )

        self.assert_bloqueado_por("1 recurso sem julgamento")

    def test_convite_em_andamento_impede_finalizar(self):
        self.aprovar_todos()
        self.convite(self.aluno("caio"), StatusConvite.ENVIADO)
        self.convite(self.aluno("davi"), StatusConvite.PENDENTE)

        self.assert_bloqueado_por("2 convites de vínculo direto em andamento")

    def test_selecao_sem_resultado_publicado_impede_finalizar(self):
        self.aprovar_todos()
        PublicacaoResultado.objects.all().delete()

        self.assert_bloqueado_por("seleção sem resultado publicado")

    def test_rascunho_e_processos_concluidos_nao_impedem_finalizar(self):
        self.aprovar_todos()
        self.inscricao_de("caio", StatusInscricao.RASCUNHO)
        self.convite(self.aluno("davi"), StatusConvite.RECUSADO)

        self.assertEqual(self.finalizar().status_code, 200)

    def test_bolsa_sem_bolsistas_nao_finaliza(self):
        VinculoBolsista.objects.all().delete()

        response = self.finalizar()

        self.assertEqual(response.status_code, 400)
        self.assertIn("não tem bolsistas", response.data["detail"])

    def test_bolsa_ja_encerrada_nao_finaliza_de_novo(self):
        self.bolsa.status = StatusBolsa.ENCERRADA
        self.bolsa.save(update_fields=["status"])

        self.assertEqual(self.finalizar().status_code, 400)

    def test_coordenador_de_outro_projeto_nao_finaliza(self):
        outro = Usuario.objects.create_user(
            username="outro",
            email="outro@example.com",
            nome="Outro",
            role=Usuario.Role.COORDENADOR_PROJETO,
        )
        CoordenadorProjeto.objects.create(usuario=outro)
        self.aprovar_todos()
        self.client.force_authenticate(outro)

        self.assertEqual(self.finalizar().status_code, 404)
        self.bolsa.refresh_from_db()
        self.assertEqual(self.bolsa.status, StatusBolsa.PREENCHIDA)

    def test_coordenador_de_area_nao_finaliza(self):
        self.aprovar_todos()
        self.client.force_authenticate(self.coordenador_area)

        self.assertEqual(self.finalizar().status_code, 403)


class BolsasDoCoordenadorProjetoTests(CenarioBolsista):
    def setUp(self):
        super().setUp()
        self.vinculo_ana = self.vinculo("ana")
        self.vinculo_bia = self.vinculo("bia")
        PublicacaoResultado.objects.create(bolsa=self.bolsa, responsavel=self.coordenador)
        self.client.force_authenticate(self.coordenador)

    def listar(self):
        response = self.client.get(reverse("bolsistas:bolsas-do-coordenador-projeto"))
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def test_informa_os_dias_ate_o_fim_da_vigencia(self):
        self.bolsa.data_fim_vigencia = timezone.localdate() + timedelta(days=12)
        self.bolsa.save(update_fields=["data_fim_vigencia"])

        [bolsa] = self.listar()

        self.assertEqual(bolsa["dias_ate_fim_vigencia"], 12)
        self.assertEqual(bolsa["modalidade"], "BICT")

    def test_lista_bolsistas_e_motivos_de_bloqueio(self):
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.APROVADO)
        Inscricao.objects.create(
            aluno=self.aluno("caio"), bolsa=self.bolsa, status=StatusInscricao.PENDENTE
        )

        [bolsa] = self.listar()

        self.assertEqual([b["aluno_nome"] for b in bolsa["bolsistas"]], ["ana", "bia"])
        self.assertEqual(bolsa["bolsistas"][0]["relatorio"]["situacao"], "APROVADO")
        self.assertFalse(bolsa["pode_finalizar"])
        self.assertEqual(
            bolsa["motivos_bloqueio"],
            [
                "Processo em aberto: 1 inscrição aguardando homologação.",
                "Relatório final de bia (não solicitado).",
            ],
        )

    def test_bolsa_sem_pendencias_pode_ser_finalizada(self):
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.APROVADO)
        self.relatorio(self.vinculo_bia, SituacaoRelatorio.APROVADO)

        [bolsa] = self.listar()

        self.assertTrue(bolsa["pode_finalizar"])
        self.assertEqual(bolsa["motivos_bloqueio"], [])

    def test_bolsa_em_andamento_sem_bolsista_ativo_nao_aparece(self):
        VinculoBolsista.objects.update(status=StatusVinculo.DESLIGADO)

        self.assertEqual(self.listar(), [])

    def test_bolsista_desligado_nao_aparece(self):
        self.vinculo_bia.status = StatusVinculo.DESLIGADO
        self.vinculo_bia.save(update_fields=["status"])

        [bolsa] = self.listar()

        self.assertEqual([b["aluno_nome"] for b in bolsa["bolsistas"]], ["ana"])

    def test_bolsa_finalizada_mostra_quem_finalizou_e_ciencia(self):
        self.bolsa.status = StatusBolsa.ENCERRADA
        self.bolsa.finalizada_em = timezone.now()
        self.bolsa.finalizada_por = self.coordenador
        self.bolsa.save(update_fields=["status", "finalizada_em", "finalizada_por"])

        [bolsa] = self.listar()

        self.assertEqual(bolsa["finalizada_por_nome"], "Coordenador")
        self.assertIsNone(bolsa["ciencia_finalizacao_em"])
        self.assertFalse(bolsa["pode_finalizar"])
        self.assertEqual(bolsa["motivos_bloqueio"], [])

    def test_prazo_do_relatorio_encerrado_deixa_a_bolsa_vencida(self):
        self.edital.data_entrega_relatorios = timezone.localdate() - timedelta(days=1)
        self.edital.save(update_fields=["data_entrega_relatorios"])

        [bolsa] = self.listar()

        self.assertTrue(bolsa["prazo_relatorio_encerrado"])

    def test_nao_lista_bolsas_de_outro_coordenador(self):
        outro = Usuario.objects.create_user(
            username="outro",
            email="outro@example.com",
            nome="Outro",
            role=Usuario.Role.COORDENADOR_PROJETO,
        )
        CoordenadorProjeto.objects.create(usuario=outro)
        self.client.force_authenticate(outro)

        self.assertEqual(self.listar(), [])

    def test_coordenador_de_area_nao_acessa(self):
        self.client.force_authenticate(self.coordenador_de_area("area", TipoArea.ENSINO))

        response = self.client.get(reverse("bolsistas:bolsas-do-coordenador-projeto"))

        self.assertEqual(response.status_code, 403)


class CienciaFinalizacaoTests(CenarioBolsista):
    def setUp(self):
        super().setUp()
        self.coordenador_area = self.coordenador_de_area("area", TipoArea.ENSINO)
        self.bolsa.status = StatusBolsa.ENCERRADA
        self.bolsa.finalizada_em = timezone.now()
        self.bolsa.finalizada_por = self.coordenador
        self.bolsa.save(update_fields=["status", "finalizada_em", "finalizada_por"])
        self.vinculo("ana")
        self.client.force_authenticate(self.coordenador_area)

    def ciencia(self):
        return self.client.post(reverse("bolsas:ciencia-finalizacao", kwargs={"pk": self.bolsa.pk}))

    def test_area_toma_ciencia_da_bolsa_finalizada(self):
        response = self.ciencia()

        self.assertEqual(response.status_code, 200, response.data)
        self.bolsa.refresh_from_db()
        self.assertIsNotNone(self.bolsa.ciencia_finalizacao_em)
        self.assertEqual(self.bolsa.ciencia_finalizacao_por, self.coordenador_area)

    def test_ciencia_repetida_mantem_a_primeira(self):
        self.ciencia()
        self.bolsa.refresh_from_db()
        primeira = self.bolsa.ciencia_finalizacao_em

        self.client.force_authenticate(self.coordenador_de_area("outro", TipoArea.ENSINO))
        self.assertEqual(self.ciencia().status_code, 200)

        self.bolsa.refresh_from_db()
        self.assertEqual(self.bolsa.ciencia_finalizacao_em, primeira)
        self.assertEqual(self.bolsa.ciencia_finalizacao_por, self.coordenador_area)

    def test_bolsa_nao_finalizada_nao_recebe_ciencia(self):
        self.bolsa.status = StatusBolsa.PREENCHIDA
        self.bolsa.finalizada_em = None
        self.bolsa.save(update_fields=["status", "finalizada_em"])

        self.assertEqual(self.ciencia().status_code, 404)

    def test_coordenador_de_outra_area_nao_toma_ciencia(self):
        self.client.force_authenticate(self.coordenador_de_area("outra", TipoArea.PESQUISA))

        self.assertEqual(self.ciencia().status_code, 403)

    def test_coordenador_de_projeto_nao_toma_ciencia(self):
        self.client.force_authenticate(self.coordenador)

        self.assertEqual(self.ciencia().status_code, 403)

    def test_lista_da_area_mostra_finalizacao_e_ciencia(self):
        response = self.client.get(reverse("bolsistas:bolsas-para-finalizar"))

        bolsa = response.data[0]
        self.assertEqual(bolsa["finalizada_por_nome"], "Coordenador")
        self.assertIsNotNone(bolsa["finalizada_em"])
        self.assertIsNone(bolsa["ciencia_finalizacao_em"])


class BolsaEncerradaTests(CenarioBolsista):
    def setUp(self):
        super().setUp()
        self.edital.data_entrega_relatorios = timezone.localdate() + timedelta(days=10)
        self.edital.save(update_fields=["data_entrega_relatorios"])
        self.vinculo_ana = self.vinculo("ana")
        self.bolsa.status = StatusBolsa.ENCERRADA
        self.bolsa.save(update_fields=["status"])

    def test_bolsa_encerrada_nao_aceita_envio_de_relatorio(self):
        self.client.force_authenticate(self.vinculo_ana.aluno)

        response = self.client.post(
            reverse("bolsistas:relatorio-final", kwargs={"pk": self.vinculo_ana.pk}),
            {"arquivo": pdf()},
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("encerrada", response.data["detail"])

    def test_bolsa_encerrada_nao_aceita_parecer(self):
        self.relatorio(self.vinculo_ana)
        self.client.force_authenticate(self.coordenador)

        response = self.client.post(
            reverse("bolsistas:parecer", kwargs={"pk": self.vinculo_ana.pk}),
            {"situacao": SituacaoRelatorio.APROVADO},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("encerrada", response.data["detail"])

    def test_aluno_ve_o_motivo_na_listagem(self):
        self.client.force_authenticate(self.vinculo_ana.aluno)

        item = self.client.get(reverse("bolsistas:meus-vinculos")).data[0]

        self.assertFalse(item["pode_enviar_relatorio"])
        self.assertIn("encerrada", item["motivo_bloqueio"])


class BolsasParaFinalizarTests(CenarioBolsista):
    url = reverse("bolsistas:bolsas-para-finalizar")

    def setUp(self):
        super().setUp()
        self.coordenador_area = self.coordenador_de_area("area", TipoArea.ENSINO)
        self.vinculo_ana = self.vinculo("ana")
        self.vinculo_bia = self.vinculo("bia")
        PublicacaoResultado.objects.create(bolsa=self.bolsa, responsavel=self.coordenador)
        self.client.force_authenticate(self.coordenador_area)

    def test_mostra_andamento_dos_relatorios_e_o_motivo(self):
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.APROVADO)

        item = self.client.get(self.url).data[0]

        self.assertEqual(item["total_bolsistas"], 2)
        self.assertEqual(item["relatorios_aprovados"], 1)
        self.assertFalse(item["pode_finalizar"])
        self.assertEqual(item["motivos_bloqueio"], ["Relatório final de bia (não solicitado)."])
        self.assertEqual(item["bolsistas_nomes"], ["ana", "bia"])

    def test_libera_quando_tudo_aprovado(self):
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.APROVADO)
        self.relatorio(self.vinculo_bia, SituacaoRelatorio.APROVADO)

        item = self.client.get(self.url).data[0]

        self.assertEqual(item["relatorios_aprovados"], 2)
        self.assertTrue(item["pode_finalizar"])
        self.assertEqual(item["motivos_bloqueio"], [])

    def test_area_ve_relatorios_entregues_fora_do_prazo(self):
        no_prazo = self.relatorio(self.vinculo_ana, SituacaoRelatorio.APROVADO)
        atrasado = self.relatorio(self.vinculo_bia, SituacaoRelatorio.APROVADO)
        atrasado.fora_do_prazo = True
        atrasado.save(update_fields=["fora_do_prazo"])
        self.assertFalse(no_prazo.fora_do_prazo)

        item = self.client.get(self.url).data[0]

        self.assertEqual(item["relatorios_fora_do_prazo"], ["bia"])

    def test_bolsa_encerrada_aparece_sem_acao(self):
        self.bolsa.status = StatusBolsa.ENCERRADA
        self.bolsa.save(update_fields=["status"])

        item = self.client.get(self.url).data[0]

        self.assertEqual(item["status"], StatusBolsa.ENCERRADA)
        self.assertFalse(item["pode_finalizar"])
        self.assertEqual(item["motivos_bloqueio"], [])

    def test_bolsa_sem_bolsistas_nao_aparece(self):
        VinculoBolsista.objects.all().delete()

        self.assertEqual(self.client.get(self.url).data, [])

    def test_bolsa_em_andamento_sem_bolsista_ativo_nao_aparece(self):
        VinculoBolsista.objects.update(status=StatusVinculo.DESLIGADO)

        self.assertEqual(self.client.get(self.url).data, [])

    def test_prazo_do_relatorio_encerrado_aparece_para_a_area(self):
        self.edital.data_entrega_relatorios = timezone.localdate() - timedelta(days=1)
        self.edital.save(update_fields=["data_entrega_relatorios"])

        item = self.client.get(self.url).data[0]

        self.assertTrue(item["prazo_relatorio_encerrado"])

    def test_coordenador_de_outra_area_nao_ve(self):
        self.client.force_authenticate(self.coordenador_de_area("outra", TipoArea.PESQUISA))

        self.assertEqual(self.client.get(self.url).data, [])

    def test_coordenador_de_projeto_nao_acessa(self):
        self.client.force_authenticate(self.coordenador)

        self.assertEqual(self.client.get(self.url).status_code, 403)


class SolicitarRelatorioTests(CenarioBolsista):
    def setUp(self):
        super().setUp()
        self.edital.data_entrega_relatorios = timezone.localdate() + timedelta(days=10)
        self.edital.save(update_fields=["data_entrega_relatorios"])
        self.vinculo_ana = self.vinculo("ana")
        self.client.force_authenticate(self.coordenador)

    def solicitar(self, vinculo=None):
        vinculo = vinculo or self.vinculo_ana
        return self.client.post(reverse("bolsistas:solicitar-relatorio", kwargs={"pk": vinculo.pk}))

    def test_solicita_relatorio_ao_bolsista(self):
        response = self.solicitar()

        self.assertEqual(response.status_code, 201, response.data)
        relatorio = RelatorioFinal.objects.get(vinculo=self.vinculo_ana)
        self.assertEqual(relatorio.situacao, SituacaoRelatorio.SOLICITADO)
        self.assertEqual(relatorio.solicitado_por, self.coordenador)
        self.assertEqual(response.data["relatorio"]["situacao"], SituacaoRelatorio.SOLICITADO)
        self.assertFalse(response.data["pode_solicitar_relatorio"])

    def solicitar_com_modelo(self, arquivo):
        return self.client.post(
            reverse("bolsistas:solicitar-relatorio", kwargs={"pk": self.vinculo_ana.pk}),
            {"modelo": arquivo},
            format="multipart",
        )

    def url_modelo(self):
        return reverse("bolsistas:relatorio-final-modelo", kwargs={"pk": self.vinculo_ana.pk})

    def test_solicita_com_modelo_anexado(self):
        response = self.solicitar_com_modelo(SimpleUploadedFile("modelo-relatorio.docx", b"modelo"))

        self.assertEqual(response.status_code, 201, response.data)
        relatorio = RelatorioFinal.objects.get(vinculo=self.vinculo_ana)
        self.assertEqual(relatorio.nome_original_modelo, "modelo-relatorio.docx")
        self.assertTrue(
            relatorio.modelo.name.startswith(f"relatorios_finais/{self.vinculo_ana.pk}/modelo/")
        )
        self.assertTrue(response.data["relatorio"]["modelo"].endswith(self.url_modelo()))
        self.assertEqual(
            response.data["relatorio"]["nome_original_modelo"], "modelo-relatorio.docx"
        )

    def test_solicita_sem_modelo(self):
        self.assertEqual(self.solicitar().status_code, 201)

        relatorio = RelatorioFinal.objects.get(vinculo=self.vinculo_ana)
        self.assertFalse(relatorio.modelo)
        self.assertIsNone(
            self.client.get(reverse("bolsistas:vinculos")).data[0]["relatorio"]["modelo"]
        )

    def test_modelo_com_formato_invalido_nao_cria_a_solicitacao(self):
        response = self.solicitar_com_modelo(SimpleUploadedFile("modelo.exe", b"modelo"))

        self.assertEqual(response.status_code, 400)
        self.assertIn("modelo", response.data)
        self.assertFalse(RelatorioFinal.objects.exists())

    def test_aluno_e_coordenador_baixam_o_modelo(self):
        self.solicitar_com_modelo(SimpleUploadedFile("modelo.odt", b"conteudo do modelo"))

        response = self.client.get(self.url_modelo())
        response.close()
        self.assertEqual(response.status_code, 200)

        self.client.force_authenticate(self.vinculo_ana.aluno)
        response = self.client.get(self.url_modelo())
        self.assertEqual(response.status_code, 200)
        self.assertIn("modelo.odt", response["Content-Disposition"])
        self.assertEqual(b"".join(response.streaming_content), b"conteudo do modelo")

    def test_outro_aluno_nao_baixa_o_modelo(self):
        self.solicitar_com_modelo(SimpleUploadedFile("modelo.pdf", b"modelo"))
        self.client.force_authenticate(self.vinculo("bia").aluno)

        self.assertEqual(self.client.get(self.url_modelo()).status_code, 404)

    def test_relatorio_sem_modelo_responde_404_no_download(self):
        self.solicitar()

        self.assertEqual(self.client.get(self.url_modelo()).status_code, 404)

    def test_solicitacao_libera_o_envio_para_o_aluno(self):
        self.solicitar()
        self.client.force_authenticate(self.vinculo_ana.aluno)

        response = self.client.post(
            reverse("bolsistas:relatorio-final", kwargs={"pk": self.vinculo_ana.pk}),
            {"arquivo": pdf()},
            format="multipart",
        )

        self.assertEqual(response.status_code, 200, response.data)

    def test_nao_solicita_duas_vezes(self):
        self.solicitar()

        response = self.solicitar()

        self.assertEqual(response.status_code, 400)
        self.assertIn("já foi solicitado", response.data["detail"])

    def test_solicita_apos_o_prazo_do_edital(self):
        self.edital.data_entrega_relatorios = timezone.localdate() - timedelta(days=1)
        self.edital.save(update_fields=["data_entrega_relatorios"])

        response = self.solicitar()

        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.data["prazo_relatorio_encerrado"])
        self.assertEqual(RelatorioFinal.objects.get().situacao, SituacaoRelatorio.SOLICITADO)

    def test_nao_solicita_em_bolsa_encerrada(self):
        self.bolsa.status = StatusBolsa.ENCERRADA
        self.bolsa.save(update_fields=["status"])

        response = self.solicitar()

        self.assertEqual(response.status_code, 400)
        self.assertIn("encerrada", response.data["detail"])

    def test_coordenador_de_outro_projeto_nao_solicita(self):
        outro = Usuario.objects.create_user(
            username="outro",
            email="outro@example.com",
            nome="Outro",
            role=Usuario.Role.COORDENADOR_PROJETO,
        )
        CoordenadorProjeto.objects.create(usuario=outro)
        self.client.force_authenticate(outro)

        self.assertEqual(self.solicitar().status_code, 404)

    def test_aluno_nao_solicita(self):
        self.client.force_authenticate(self.vinculo_ana.aluno)

        self.assertEqual(self.solicitar().status_code, 403)


class DesligamentoECancelamentoTests(CenarioBolsista):
    def setUp(self):
        super().setUp()
        self.area = self.coordenador_de_area("area", TipoArea.ENSINO)
        self.bolsa.coordenador_area = self.area.perfil_coordenador_area
        self.bolsa.save(update_fields=["coordenador_area"])
        self.vinculo_ana = self.vinculo("ana")

    def pedir_como_aluno(
        self, motivo="Não consigo continuar no projeto.", categoria="TRABALHO", declaracao=True
    ):
        self.client.force_authenticate(self.vinculo_ana.aluno)
        return self.client.post(
            reverse(
                "bolsistas:solicitar-meu-desligamento",
                kwargs={"pk": self.vinculo_ana.pk},
            ),
            {"motivo": motivo, "categoria": categoria, "declaracao_aceita": declaracao},
            format="json",
        )

    def confirmar_como_coordenador(self, pedido_id, observacao=""):
        self.client.force_authenticate(self.coordenador)
        return self.client.post(
            reverse("bolsistas:confirmar-desligamento", kwargs={"pk": pedido_id}),
            {"observacao": observacao},
            format="json",
        )

    def desligar_como_coordenador(self, vinculo=None):
        vinculo = vinculo or self.vinculo_ana
        self.client.force_authenticate(self.coordenador)
        return self.client.post(
            reverse("bolsistas:desligar-vinculo", kwargs={"pk": vinculo.pk}),
            {"motivo": "Desempenho insuficiente."},
            format="json",
        )

    def test_aluno_cria_pedido_com_protocolo_declaracao_registro_e_avisos(self):
        response = self.pedir_como_aluno()

        self.assertEqual(response.status_code, 201, response.data)
        pedido = SolicitacaoDesligamento.objects.get()
        self.assertEqual(pedido.status, StatusSolicitacaoDesligamento.PENDENTE)
        self.assertEqual(pedido.categoria, "TRABALHO")
        self.assertIsNotNone(pedido.declaracao_aceita_em)
        self.assertRegex(response.data["protocolo"], r"^DES-\d{8}-\d{3}$")
        self.assertEqual(response.data["comprovante"]["protocolo"], response.data["protocolo"])
        self.assertIn("declaracao", response.data["comprovante"])
        self.vinculo_ana.refresh_from_db()
        self.assertEqual(self.vinculo_ana.status, StatusVinculo.ATIVO)
        self.assertTrue(
            LogAuditoria.objects.filter(
                entidade=EntidadeAuditoria.DESLIGAMENTO,
                acao=AcaoAuditoria.CRIACAO,
                entidade_id=str(pedido.pk),
            ).exists()
        )
        avisados = set(
            Notificacao.objects.filter(titulo="Pedido de desligamento").values_list(
                "destinatario_id", flat=True
            )
        )
        self.assertEqual(avisados, {self.coordenador.id, self.area.id})

    def test_pedido_exige_motivo_categoria_e_declaracao_e_nao_duplica(self):
        self.assertEqual(self.pedir_como_aluno(" ").status_code, 400)
        self.assertEqual(self.pedir_como_aluno(categoria="").status_code, 400)
        self.assertEqual(self.pedir_como_aluno(declaracao=False).status_code, 400)
        self.assertEqual(self.pedir_como_aluno().status_code, 201)

        response = self.pedir_como_aluno("Outro motivo")

        self.assertEqual(response.status_code, 400)
        self.assertIn("em análise", response.data["detail"])

    def test_coordenador_confirma_pedido_e_desliga_vinculo(self):
        pedido_id = self.pedir_como_aluno().data["id"]

        response = self.confirmar_como_coordenador(pedido_id, "Obrigado pela dedicação.")

        self.assertEqual(response.status_code, 200, response.data)
        self.vinculo_ana.refresh_from_db()
        self.bolsa.refresh_from_db()
        pedido = SolicitacaoDesligamento.objects.get(pk=pedido_id)
        self.assertEqual(self.vinculo_ana.status, StatusVinculo.DESLIGADO)
        self.assertIsNotNone(self.vinculo_ana.desligado_em)
        self.assertEqual(pedido.status, StatusSolicitacaoDesligamento.APROVADA)
        self.assertEqual(pedido.justificativa_decisao, "Obrigado pela dedicação.")
        self.assertIsNotNone(pedido.notificada_area_em)
        self.assertEqual(self.bolsa.status, StatusBolsa.EM_SELECAO)
        self.assertTrue(
            LogAuditoria.objects.filter(
                entidade=EntidadeAuditoria.DESLIGAMENTO, acao=AcaoAuditoria.APROVACAO
            ).exists()
        )
        self.assertIn("efetivado", response.data["comprovante"]["situacao"]["rotulo"])

    def test_coordenador_nao_tem_rota_para_recusar(self):
        """Se o bolsista quer sair, o coordenador só confirma: não existe recusa."""
        pedido_id = self.pedir_como_aluno().data["id"]
        self.client.force_authenticate(self.coordenador)

        response = self.client.post(
            f"/api/bolsistas/desligamentos/{pedido_id}/decisao/",
            {"aprovar": False, "justificativa": "Fique mais um mês."},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

    def test_aluno_cancela_pedido_em_analise(self):
        pedido_id = self.pedir_como_aluno().data["id"]
        url = reverse("bolsistas:cancelar-meu-desligamento", kwargs={"pk": pedido_id})

        response = self.client.post(url)
        de_novo = self.client.post(url)
        confirmar = self.confirmar_como_coordenador(pedido_id)

        self.assertEqual(response.status_code, 200, response.data)
        pedido = SolicitacaoDesligamento.objects.get(pk=pedido_id)
        self.assertEqual(pedido.status, StatusSolicitacaoDesligamento.CANCELADA)
        self.assertIsNotNone(pedido.cancelada_em)
        self.assertEqual(de_novo.status_code, 400)
        self.assertEqual(confirmar.status_code, 400)
        self.vinculo_ana.refresh_from_db()
        self.assertEqual(self.vinculo_ana.status, StatusVinculo.ATIVO)
        self.assertTrue(
            LogAuditoria.objects.filter(
                entidade=EntidadeAuditoria.DESLIGAMENTO, acao=AcaoAuditoria.CANCELAMENTO
            ).exists()
        )
        # Depois de cancelar, pode pedir de novo.
        self.assertEqual(self.pedir_como_aluno().status_code, 201)

    def test_outro_aluno_nao_cancela_o_pedido(self):
        pedido_id = self.pedir_como_aluno().data["id"]
        self.client.force_authenticate(self.aluno("intrusa"))

        response = self.client.post(
            reverse("bolsistas:cancelar-meu-desligamento", kwargs={"pk": pedido_id})
        )

        self.assertEqual(response.status_code, 404)

    def test_pedido_parado_ha_mais_de_tres_dias_vira_pendencia_da_area(self):
        pedido_id = self.pedir_como_aluno().data["id"]
        self.client.force_authenticate(self.area)
        recente = self.client.get(reverse("frequencias:pendencias-area")).data
        SolicitacaoDesligamento.objects.filter(pk=pedido_id).update(
            solicitada_em=timezone.now() - timedelta(days=5)
        )

        parado = self.client.get(reverse("frequencias:pendencias-area")).data

        self.assertEqual(recente["desligamentos"], [])
        desligamentos = parado["desligamentos"]
        self.assertEqual([item["id"] for item in desligamentos], [pedido_id])
        self.assertEqual(desligamentos[0]["dias"], 5)

    def test_termo_pendente_aparece_nas_pendencias_da_area(self):
        """#559: vínculo aguardando o termo aparece em Pendências, com a situação do envio."""
        self.vinculo_ana.status = StatusVinculo.AGUARDANDO_TERMO
        self.vinculo_ana.save(update_fields=["status"])
        self.client.force_authenticate(self.area)

        termos = self.client.get(reverse("frequencias:pendencias-area")).data["termos"]

        self.assertEqual([item["vinculo_id"] for item in termos], [self.vinculo_ana.id])
        self.assertEqual(termos[0]["situacao"], "NAO_ENVIADO")

    def test_comprovante_pdf_para_aluno_coordenador_e_area(self):
        pedido_id = self.pedir_como_aluno().data["id"]
        url = reverse("bolsistas:comprovante-desligamento", kwargs={"pk": pedido_id})

        for usuario in (self.vinculo_ana.aluno, self.coordenador, self.area):
            self.client.force_authenticate(usuario)
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "application/pdf")
            self.assertTrue(response.content.startswith(b"%PDF"))

        self.client.force_authenticate(self.coordenador_de_area("outra", TipoArea.PESQUISA))
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_coordenador_desliga_imediatamente_e_area_toma_ciencia(self):
        response = self.desligar_como_coordenador()

        self.assertEqual(response.status_code, 201, response.data)
        pedido = SolicitacaoDesligamento.objects.get()
        self.assertEqual(pedido.status, StatusSolicitacaoDesligamento.APROVADA)
        self.client.force_authenticate(self.area)
        lista = self.client.get(reverse("bolsistas:desligamentos-area"))
        ciencia = self.client.post(
            reverse("bolsistas:ciencia-desligamento", kwargs={"pk": pedido.pk})
        )

        self.assertEqual(lista.status_code, 200)
        self.assertEqual(len(lista.data), 1)
        self.assertEqual(ciencia.status_code, 200)
        pedido.refresh_from_db()
        self.assertIsNotNone(pedido.ciencia_area_em)

    def test_area_ve_pedido_em_analise_mas_so_toma_ciencia_do_efetivado(self):
        """#558: o pedido em análise aparece em Movimentações, sem ciência."""
        pedido_id = self.pedir_como_aluno().data["id"]
        self.client.force_authenticate(self.area)

        lista = self.client.get(reverse("bolsistas:desligamentos-area"))
        ciencia = self.client.post(
            reverse("bolsistas:ciencia-desligamento", kwargs={"pk": pedido_id})
        )

        self.assertEqual([item["status"] for item in lista.data], ["PENDENTE"])
        self.assertEqual(ciencia.status_code, 404)

    def test_area_toma_ciencia_do_vinculo_direto_aprovado(self):
        """#558: vínculos diretos aprovados na aba de Movimentações, com ciência e contador."""
        aprovado = ConviteVinculoDireto.objects.create(
            bolsa=self.bolsa,
            aluno=self.aluno("dora"),
            coordenador_solicitante=self.coordenador,
            status=StatusConvite.APROVADO,
            data_decisao=timezone.now(),
        )
        ConviteVinculoDireto.objects.create(
            bolsa=self.bolsa,
            aluno=self.aluno("eva"),
            coordenador_solicitante=self.coordenador,
            status=StatusConvite.ENVIADO,
        )
        self.client.force_authenticate(self.area)
        contador_antes = self.client.get(reverse("monitoramento:contadores-menu")).data

        lista = self.client.get(reverse("bolsistas:vinculos-diretos-area"))
        ciencia = self.client.post(
            reverse("bolsistas:ciencia-vinculo-direto", kwargs={"pk": aprovado.pk})
        )
        contador_depois = self.client.get(reverse("monitoramento:contadores-menu")).data

        self.assertEqual([item["aluno_nome"] for item in lista.data], ["dora"])
        self.assertEqual(ciencia.status_code, 200)
        aprovado.refresh_from_db()
        self.assertIsNotNone(aprovado.ciencia_area_em)
        self.assertEqual(contador_antes["movimentacoes"] - contador_depois["movimentacoes"], 1)

    def test_outra_area_nao_ve_nem_toma_ciencia_do_vinculo_direto(self):
        aprovado = ConviteVinculoDireto.objects.create(
            bolsa=self.bolsa,
            aluno=self.aluno("dora"),
            coordenador_solicitante=self.coordenador,
            status=StatusConvite.APROVADO,
        )
        self.client.force_authenticate(self.coordenador_de_area("outra", TipoArea.PESQUISA))

        lista = self.client.get(reverse("bolsistas:vinculos-diretos-area"))
        ciencia = self.client.post(
            reverse("bolsistas:ciencia-vinculo-direto", kwargs={"pk": aprovado.pk})
        )

        self.assertEqual(lista.data, [])
        self.assertEqual(ciencia.status_code, 404)

    # Desligamento em etapas (#575): termo, relatório final e destino da vaga.

    def processo_da_ana(self):
        self.desligar_como_coordenador()
        return SolicitacaoDesligamento.objects.get(vinculo=self.vinculo_ana).processo

    def destino(self, processo, destino, justificativa=""):
        self.client.force_authenticate(self.coordenador)
        return self.client.post(
            reverse("bolsistas:destino-vaga", kwargs={"pk": processo.solicitacao_id}),
            {"destino": destino, "justificativa": justificativa},
            format="json",
        )

    def avaliar(self, documento, aprovar, parecer=""):
        self.client.force_authenticate(self.area)
        return self.client.post(
            reverse("bolsistas:avaliar-cancelamento", kwargs={"pk": documento.pk}),
            {"aprovar": aprovar, "parecer": parecer},
            format="json",
        )

    def test_desligamento_abre_etapas_solicita_relatorio_e_reserva_a_vaga(self):
        self.bolsa.quantidade_vagas = 1
        self.bolsa.save(update_fields=["quantidade_vagas"])

        processo = self.processo_da_ana()

        self.vinculo_ana.refresh_from_db()
        self.bolsa.refresh_from_db()
        self.assertEqual(self.vinculo_ana.status, StatusVinculo.DESLIGADO)
        self.assertEqual(processo.destino, DestinoVaga.PENDENTE)
        self.assertEqual(
            RelatorioFinal.objects.get(vinculo=self.vinculo_ana).situacao,
            SituacaoRelatorio.SOLICITADO,
        )
        # A vaga fica reservada enquanto o destino não é definido.
        self.assertEqual(self.bolsa.status, StatusBolsa.PREENCHIDA)
        self.client.force_authenticate(self.vinculo_ana.aluno)
        etapas = self.client.get(reverse("bolsistas:meus-vinculos")).data[0]["desligamento"]
        self.assertEqual(
            etapas["etapas"],
            {"termo": "ALUNO", "relatorio": "ALUNO", "vaga": "COORDENADOR", "concluido": False},
        )

    def test_termo_de_desligamento_segue_o_fluxo_do_termo_de_compromisso(self):
        processo = self.processo_da_ana()
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        media = override_settings(MEDIA_ROOT=pasta.name)
        media.enable()
        self.addCleanup(media.disable)
        pk = processo.solicitacao_id

        def enviar_como_aluno():
            self.client.force_authenticate(self.vinculo_ana.aluno)
            return self.client.post(
                reverse("bolsistas:termo-desligamento", kwargs={"pk": pk}),
                {"arquivo": SimpleUploadedFile("termo.pdf", b"%PDF-1.4", "application/pdf")},
                format="multipart",
            )

        self.assertEqual(enviar_como_aluno().status_code, 200)
        self.client.force_authenticate(self.coordenador)
        recusa = self.client.post(
            reverse("bolsistas:termo-desligamento-recusar", kwargs={"pk": pk}),
            {"motivo": "Falta a assinatura."},
            format="json",
        )
        self.assertEqual(recusa.data["termo"]["motivo_recusa"], "Falta a assinatura.")
        self.assertIsNone(recusa.data["termo"]["aluno"])
        self.assertEqual(enviar_como_aluno().status_code, 200)
        self.client.force_authenticate(self.coordenador)
        final = self.client.post(
            reverse("bolsistas:termo-desligamento-final", kwargs={"pk": pk}),
            {"arquivo": SimpleUploadedFile("final.pdf", b"%PDF-1.4", "application/pdf")},
            format="multipart",
        )

        self.assertEqual(final.status_code, 200, final.data)
        self.assertEqual(final.data["etapas"]["termo"], "OK")
        self.client.force_authenticate(self.vinculo_ana.aluno)
        arquivo = self.client.get(
            reverse("bolsistas:termo-desligamento-arquivo", kwargs={"pk": pk, "qual": "final"})
        )
        self.assertEqual(arquivo.status_code, 200)
        b"".join(arquivo.streaming_content)
        arquivo.close()

    def test_manter_a_vaga_reabre_a_bolsa(self):
        processo = self.processo_da_ana()

        response = self.destino(processo, "MANTER")

        self.assertEqual(response.status_code, 200, response.data)
        self.bolsa.refresh_from_db()
        self.assertEqual(self.bolsa.status, StatusBolsa.EM_SELECAO)
        self.assertEqual(response.data["etapas"]["vaga"], "OK")
        self.assertEqual(self.destino(processo, "CANCELAR", "De novo.").status_code, 400)

    def test_cancelamento_aprovado_reduz_a_vaga_e_cancela_a_bolsa_se_era_a_ultima(self):
        self.vinculo("bia")
        processo = self.processo_da_ana()

        self.assertEqual(self.destino(processo, "CANCELAR").status_code, 400)
        response = self.destino(processo, "CANCELAR", "Não haverá substituição.")

        self.assertEqual(response.status_code, 200, response.data)
        self.assertRegex(response.data["cancelamento"]["protocolo"], r"^CAN-\d{4}-\d{3}$")
        self.assertEqual(response.data["etapas"]["vaga"], "AREA")
        documento = DocumentoCancelamento.objects.get()
        self.assertEqual(self.avaliar(documento, aprovar=True).status_code, 200)
        self.bolsa.refresh_from_db()
        # 3 vagas, uma cancelada e uma ocupada pela Bia: continua com uma vaga aberta.
        self.assertEqual(self.bolsa.status, StatusBolsa.EM_SELECAO)
        self.assertTrue(CancelamentoVaga.objects.filter(vinculo=self.vinculo_ana).exists())

        self.bolsa.quantidade_vagas = 1
        self.bolsa.save(update_fields=["quantidade_vagas"])
        from bolsistas.services import atualizar_status_preenchimento

        atualizar_status_preenchimento(self.bolsa)
        self.bolsa.refresh_from_db()
        self.assertEqual(self.bolsa.status, StatusBolsa.CANCELADA)

    def test_cancelamento_recusado_reabre_a_vaga_e_exige_parecer(self):
        processo = self.processo_da_ana()
        self.destino(processo, "CANCELAR", "Projeto vai encerrar.")
        documento = DocumentoCancelamento.objects.get()

        self.assertEqual(self.avaliar(documento, aprovar=False).status_code, 400)
        response = self.avaliar(documento, aprovar=False, parecer="O projeto continua.")

        self.assertEqual(response.status_code, 200, response.data)
        self.bolsa.refresh_from_db()
        self.assertEqual(self.bolsa.status, StatusBolsa.EM_SELECAO)
        self.assertFalse(CancelamentoVaga.objects.exists())
        self.client.force_authenticate(self.area)
        lista = self.client.get(reverse("bolsistas:cancelamentos-area"))
        self.assertEqual(lista.data[0]["status"], "RECUSADO")
        self.assertEqual(self.avaliar(documento, aprovar=True).status_code, 400)

    def test_aluno_desligado_envia_o_relatorio_final(self):
        self.processo_da_ana()
        self.client.force_authenticate(self.vinculo_ana.aluno)

        vinculo = self.client.get(reverse("bolsistas:meus-vinculos")).data[0]

        self.assertTrue(vinculo["pode_enviar_relatorio"], vinculo["motivo_bloqueio"])


class DocumentosVinculoDaAreaTests(CenarioBolsista):
    def test_coordenador_consulta_documentos_e_dados_bancarios_do_vinculo(self):
        vinculo = self.vinculo()
        perfil = Aluno.objects.create(usuario=vinculo.aluno)
        DadosBancarios.objects.create(
            aluno=perfil,
            banco="Banco teste",
            agencia="1234",
            conta="5678",
            comprovante=SimpleUploadedFile("banco.pdf", b"banco"),
        )
        TermoCompromisso.objects.create(
            vinculo=vinculo,
            tipo=TipoTermo.MAIOR,
            data_nascimento=date(2000, 1, 1),
            gerado_por=self.coordenador,
            arquivo_gerado=SimpleUploadedFile("termo.docx", b"termo"),
            arquivo_assinado=SimpleUploadedFile("assinado.pdf", b"assinado"),
        )
        for tipo in (TipoDocumento.IDENTIDADE, TipoDocumento.COMPROVANTE_MATRICULA):
            Documento.objects.create(
                inscricao=vinculo.indicacao.inscricao,
                tipo=tipo,
                nome_original="documento.pdf",
                arquivo=SimpleUploadedFile("documento.pdf", tipo.encode()),
            )
        area = self.coordenador_de_area("ensino", TipoArea.ENSINO)
        detalhe = reverse("bolsistas:documentos-vinculo-area", kwargs={"pk": vinculo.pk})
        self.client.force_authenticate(area)
        lista = self.client.get(reverse("bolsistas:vinculos-area"))
        self.assertEqual([item["id"] for item in lista.data], [vinculo.pk])
        self.assertEqual(lista.data[0]["projeto_id"], self.bolsa.projeto_id)
        self.assertEqual(lista.data[0]["edital_id"], self.edital.pk)
        self.assertNotIn("dados_bancarios", lista.data[0])
        resposta = self.client.get(detalhe)
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.data["dados_bancarios"]["conta"], "5678")
        documentos = {doc["id"]: doc["arquivo"] for doc in resposta.data["documentos"]}
        self.assertEqual(
            set(documentos),
            {"termo-gerado", "termo-final", "comprovante-bancario", "identidade", "atestado"},
        )
        arquivo = self.client.get(documentos["identidade"])
        self.assertEqual(arquivo.status_code, 200)
        self.assertEqual(b"".join(arquivo.streaming_content), b"IDENTIDADE")

        outra_area = self.coordenador_de_area("pesquisa", TipoArea.PESQUISA)
        self.client.force_authenticate(outra_area)
        self.assertEqual(self.client.get(reverse("bolsistas:vinculos-area")).data, [])
        self.assertEqual(self.client.get(detalhe).status_code, 404)
        self.assertEqual(self.client.get(documentos["identidade"]).status_code, 404)
        self.client.force_authenticate(vinculo.aluno)
        self.assertEqual(self.client.get(detalhe).status_code, 403)

    def test_documentos_incluem_relatorio_final_e_termos_de_desligamento(self):
        vinculo = self.vinculo()
        RelatorioFinal.objects.create(
            vinculo=vinculo,
            solicitado_por=self.coordenador,
            situacao=SituacaoRelatorio.AGUARDANDO_AVALIACAO,
            arquivo=SimpleUploadedFile("relatorio.pdf", b"relatorio"),
            nome_original="relatorio.pdf",
            enviado_em=timezone.now(),
        )
        solicitacao = SolicitacaoDesligamento.objects.create(
            vinculo=vinculo,
            solicitante=self.coordenador,
            origem=OrigemDesligamento.COORDENADOR_PROJETO,
            motivo="Teste.",
            status=StatusSolicitacaoDesligamento.APROVADA,
        )
        ProcessoDesligamento.objects.create(
            solicitacao=solicitacao,
            termo_aluno=SimpleUploadedFile("termo-aluno.pdf", b"aluno"),
            nome_original_termo_aluno="termo-aluno.pdf",
            termo_final=SimpleUploadedFile("termo-final.pdf", b"final"),
            nome_original_termo_final="termo-final.pdf",
        )
        VinculoBolsista.objects.filter(pk=vinculo.pk).update(status=StatusVinculo.DESLIGADO)
        self.client.force_authenticate(self.coordenador_de_area("ensino", TipoArea.ENSINO))

        resposta = self.client.get(
            reverse("bolsistas:documentos-vinculo-area", kwargs={"pk": vinculo.pk})
        )

        nomes = {doc["id"]: doc["nome_original"] for doc in resposta.data["documentos"]}
        self.assertEqual(nomes["relatorio-final"], "relatorio.pdf")
        self.assertEqual(nomes["termo-desligamento-aluno"], "termo-aluno.pdf")
        self.assertEqual(nomes["termo-desligamento-final"], "termo-final.pdf")
        self.assertIn("autorizacao_dados_em", resposta.data)

    def test_coordenador_consulta_atestado_do_convite_indissociavel(self):
        self.bolsa.tipo = "INDISSOCIAVEL"
        self.bolsa.save(update_fields=["tipo"])
        aluno = self.aluno("estudante")
        convite = ConviteVinculoDireto.objects.create(
            aluno=aluno,
            bolsa=self.bolsa,
            coordenador_solicitante=self.coordenador,
            status=StatusConvite.APROVADO,
        )
        vinculo = VinculoBolsista.objects.create(
            bolsa=self.bolsa,
            aluno=aluno,
            origem=OrigemVinculo.VINCULO_DIRETO,
            convite=convite,
        )
        Documento.objects.create(
            convite=convite,
            tipo=TipoDocumento.COMPROVANTE_MATRICULA,
            arquivo=SimpleUploadedFile("matricula.pdf", b"matricula"),
        )
        self.client.force_authenticate(self.coordenador_de_area("pesquisa", TipoArea.PESQUISA))
        resposta = self.client.get(
            reverse("bolsistas:documentos-vinculo-area", kwargs={"pk": vinculo.pk})
        )
        self.assertEqual(resposta.status_code, 200)
        self.assertIsNone(resposta.data["dados_bancarios"])
        self.assertEqual([doc["id"] for doc in resposta.data["documentos"]], ["atestado"])
        arquivo = self.client.get(resposta.data["documentos"][0]["arquivo"])
        self.assertEqual(b"".join(arquivo.streaming_content), b"matricula")


class TermoCompromissoTests(CenarioBolsista):
    """Vínculo provisório: o aluno informa os dados, baixa e assina o termo; o coordenador
    revisa e envia o termo final, que efetiva o vínculo."""

    def setUp(self):
        super().setUp()
        self.hoje = timezone.localdate()
        self.edital.data_inicio_vigencia = date(2026, 3, 1)
        self.edital.data_fim_vigencia = date(2026, 12, 31)
        self.edital.save(update_fields=["data_inicio_vigencia", "data_fim_vigencia"])
        self.vinculo_ana = self.vinculo("ana")
        self.vinculo_ana.status = StatusVinculo.AGUARDANDO_TERMO
        self.vinculo_ana.save(update_fields=["status"])
        self.aluna = self.vinculo_ana.aluno
        self.perfil = Aluno.objects.create(
            usuario=self.aluna,
            matricula="2026001",
            curso="Tecnologia em Análise e Desenvolvimento de Sistemas",
            cpf="52998224725",
            data_nascimento=self.hoje.replace(year=self.hoje.year - 20),
        )

    def url(self, nome):
        return reverse(f"bolsistas:{nome}", kwargs={"pk": self.vinculo_ana.pk})

    def baixar_termo(self):
        """Baixa e fecha o arquivo (no Windows, o arquivo aberto não pode ser substituído)."""
        self.client.force_authenticate(self.aluna)
        response = self.client.get(self.url("termo-download"))
        conteudo = b"".join(response.streaming_content) if response.status_code == 200 else b""
        response.close()
        return response, conteudo

    def enviar_assinatura_aluno(self, arquivo=None):
        self.client.force_authenticate(self.aluna)
        return self.client.post(
            self.url("termo-assinado"),
            {"arquivo": arquivo or docx("termo-assinado-aluno.docx")},
            format="multipart",
        )

    def enviar_termo_final(self, arquivo=None):
        self.client.force_authenticate(self.coordenador)
        return self.client.post(
            self.url("termo-assinado"),
            {"arquivo": arquivo or pdf("termo-final.pdf")},
            format="multipart",
        )

    def termo(self):
        return TermoCompromisso.objects.get(vinculo=self.vinculo_ana)

    def test_aluno_informa_dados_para_o_termo(self):
        self.client.force_authenticate(self.aluna)
        response = self.client.patch(
            reverse("bolsistas:meus-dados-termo"),
            {"data_nascimento": "2010-05-10", "nome_responsavel_legal": " Responsável "},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data["completos"])
        self.assertTrue(response.data["menor_de_idade"])
        self.perfil.refresh_from_db()
        self.assertEqual(self.perfil.nome_responsavel_legal, "Responsável")

    def test_menor_sem_responsavel_legal_nao_salva(self):
        self.client.force_authenticate(self.aluna)
        response = self.client.patch(
            reverse("bolsistas:meus-dados-termo"),
            {"data_nascimento": "2012-01-01", "nome_responsavel_legal": ""},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("nome_responsavel_legal", response.data)

    def test_aluno_baixa_termo_gerado_com_a_vigencia_do_edital(self):
        response, conteudo = self.baixar_termo()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(conteudo[:2], b"PK")
        termo = self.termo()
        self.assertEqual(termo.tipo, TipoTermo.MAIOR)
        self.assertEqual(termo.gerado_por, self.aluna)
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        documento = Document(termo.arquivo_gerado.path)
        texto = "\n".join(paragrafo.text for paragrafo in documento.paragraphs)
        dados_bolsa = next(
            paragrafo for paragrafo in documento.paragraphs if paragrafo.text.startswith("Projeto:")
        )
        texto_cabecalho = "\n".join(
            paragrafo.text for secao in documento.sections for paragrafo in secao.header.paragraphs
        )
        self.assertNotIn("CPF", texto)
        self.assertIn("01/03/2026 a 31/12/2026", texto)
        self.assertEqual(dados_bolsa.alignment, WD_ALIGN_PARAGRAPH.LEFT)
        self.assertIn("Ministério da Educação", texto_cabecalho)
        self.assertIn("Campus Restinga", texto_cabecalho)

    def test_sem_dados_adicionais_o_aluno_nao_baixa_nem_envia_o_termo(self):
        self.perfil.data_nascimento = None
        self.perfil.save(update_fields=["data_nascimento"])

        self.assertEqual(self.baixar_termo()[0].status_code, 400)
        self.assertEqual(self.enviar_assinatura_aluno().status_code, 400)
        self.assertFalse(TermoCompromisso.objects.exists())

    def test_termo_acompanha_os_dados_ate_a_assinatura(self):
        self.baixar_termo()
        self.perfil.data_nascimento = self.hoje.replace(year=self.hoje.year - 15)
        self.perfil.nome_responsavel_legal = "Responsável"
        self.perfil.save()

        self.baixar_termo()

        termo = self.termo()
        self.assertEqual(termo.tipo, TipoTermo.MENOR)
        self.assertEqual(termo.nome_responsavel_legal, "Responsável")

    def test_coordenador_nao_gera_o_termo(self):
        self.client.force_authenticate(self.coordenador)
        response = self.client.get(self.url("termo-download"))
        self.assertEqual(response.status_code, 404)
        self.assertFalse(TermoCompromisso.objects.exists())

    def test_upload_do_aluno_notifica_mas_nao_ativa_o_vinculo(self):
        response = self.enviar_assinatura_aluno()

        self.assertEqual(response.status_code, 200, response.data)
        self.vinculo_ana.refresh_from_db()
        self.assertEqual(self.vinculo_ana.status, StatusVinculo.AGUARDANDO_TERMO)
        self.assertIsNone(self.vinculo_ana.data_inicio)
        termo = self.termo()
        self.assertTrue(termo.aluno_assinou)
        self.assertFalse(termo.assinado)
        self.assertTrue(response.data["arquivo_assinado_aluno_url"])
        aviso = Notificacao.objects.get(destinatario=self.coordenador)
        self.assertEqual(aviso.tom, "AVISO")
        self.assertEqual(aviso.destino, Destino.PROJETO_BOLSISTAS)
        self.assertIn("Termo de Compromisso", aviso.mensagem)

    def test_coordenador_recusa_a_assinatura_e_o_aluno_envia_outra(self):
        self.enviar_assinatura_aluno()
        termo = self.termo()
        anterior = termo.arquivo_assinado_aluno.name
        storage = termo.arquivo_assinado_aluno.storage
        self.client.force_authenticate(self.coordenador)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.url("termo-recusar"), {"motivo": "Faltou a assinatura."}, format="json"
            )

        self.assertEqual(response.status_code, 200, response.data)
        termo.refresh_from_db()
        self.assertFalse(termo.aluno_assinou)
        self.assertEqual(termo.motivo_recusa_aluno, "Faltou a assinatura.")
        self.assertFalse(storage.exists(anterior))
        aviso = Notificacao.objects.get(destinatario=self.aluna)
        self.assertEqual(aviso.tom, "ERRO")
        self.assertIn("Faltou a assinatura.", aviso.mensagem)

        self.assertEqual(self.enviar_assinatura_aluno().status_code, 200)
        termo.refresh_from_db()
        self.assertTrue(termo.aluno_assinou)
        self.assertEqual(termo.motivo_recusa_aluno, "")

    def test_coordenador_nao_finaliza_antes_da_assinatura_do_aluno(self):
        response = self.enviar_termo_final()

        self.assertEqual(response.status_code, 400)
        self.vinculo_ana.refresh_from_db()
        self.assertEqual(self.vinculo_ana.status, StatusVinculo.AGUARDANDO_TERMO)

    def test_upload_final_do_coordenador_ativa_o_vinculo(self):
        self.enviar_assinatura_aluno()

        response = self.enviar_termo_final()

        self.assertEqual(response.status_code, 200, response.data)
        termo = self.termo()
        self.assertEqual(termo.enviado_por, self.coordenador)
        self.assertTrue(termo.assinado)
        self.vinculo_ana.refresh_from_db()
        self.assertEqual(self.vinculo_ana.status, StatusVinculo.ATIVO)
        self.assertIsNotNone(self.vinculo_ana.data_inicio)
        aviso = Notificacao.objects.filter(destinatario=self.aluna).latest("id")
        self.assertEqual(aviso.tom, "SUCESSO")
        self.assertEqual(aviso.destino, Destino.ALUNO_MINHA_BOLSA)
        self.assertIn("vínculo está ativo", aviso.mensagem)
        self.assertEqual(self.enviar_assinatura_aluno().status_code, 400)

    def test_termo_aceito_de_vinculo_direto_avisa_a_area(self):
        area = self.coordenador_de_area("area", TipoArea.ENSINO)
        self.bolsa.coordenador_area = area.perfil_coordenador_area
        self.bolsa.save(update_fields=["coordenador_area"])
        self.vinculo_ana.origem = OrigemVinculo.VINCULO_DIRETO
        self.vinculo_ana.indicacao = None
        self.vinculo_ana.convite = self.convite(self.aluna, StatusConvite.APROVADO)
        self.vinculo_ana.save(update_fields=["origem", "indicacao", "convite"])
        self.enviar_assinatura_aluno()
        self.assertFalse(Notificacao.objects.filter(destinatario=area).exists())

        self.enviar_termo_final()

        aviso = Notificacao.objects.get(destinatario=area)
        self.assertEqual(aviso.titulo, "Vínculo direto efetivado")
        self.assertEqual(aviso.destino, Destino.AREA_FREQUENCIAS)
        self.assertIn("ana", aviso.mensagem)

    def test_termo_aceito_de_selecao_nao_avisa_a_area(self):
        area = self.coordenador_de_area("area", TipoArea.ENSINO)
        self.bolsa.coordenador_area = area.perfil_coordenador_area
        self.bolsa.save(update_fields=["coordenador_area"])
        self.enviar_assinatura_aluno()
        self.enviar_termo_final()
        self.assertFalse(Notificacao.objects.filter(destinatario=area).exists())

    def test_upload_do_aluno_rejeita_arquivo_que_nao_e_docx(self):
        response = self.enviar_assinatura_aluno(pdf("termo.pdf"))
        self.assertEqual(response.status_code, 400)

    def test_upload_final_do_coordenador_rejeita_arquivo_que_nao_e_pdf(self):
        self.enviar_assinatura_aluno()
        response = self.enviar_termo_final(docx("termo-final.docx"))
        self.assertEqual(response.status_code, 400)
        self.vinculo_ana.refresh_from_db()
        self.assertEqual(self.vinculo_ana.status, StatusVinculo.AGUARDANDO_TERMO)

    def test_lembrete_notifica_o_aluno_uma_vez_por_dia(self):
        self.client.force_authenticate(self.coordenador)

        response = self.client.post(self.url("termo-lembrete"))

        self.assertEqual(response.status_code, 204)
        aviso = Notificacao.objects.get(destinatario=self.aluna)
        self.assertEqual(aviso.destino, Destino.ALUNO_MINHA_BOLSA)
        self.assertIn("termo de compromisso", aviso.mensagem)
        segundo = self.client.post(self.url("termo-lembrete"))
        self.assertEqual(segundo.status_code, 400)
        self.assertEqual(segundo.data["detail"], "Um lembrete já foi enviado hoje.")

    def test_sem_lembrete_depois_que_o_aluno_assinou(self):
        self.enviar_assinatura_aluno()
        self.client.force_authenticate(self.coordenador)
        response = self.client.get(reverse("bolsistas:vinculos"))
        [vinculo] = response.data
        self.assertFalse(vinculo["pode_lembrar_termo"])
        self.assertEqual(self.client.post(self.url("termo-lembrete")).status_code, 400)

    def test_vinculo_aguardando_termo_impede_outra_bolsa(self):
        self.assertTrue(tem_vinculo_ativo(self.aluna))

    def test_coordenador_pode_desligar_vinculo_aguardando_termo(self):
        self.client.force_authenticate(self.coordenador)
        response = self.client.post(
            reverse("bolsistas:desligar-vinculo", kwargs={"pk": self.vinculo_ana.pk}),
            {"motivo": "O aluno não assinou o termo."},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.vinculo_ana.refresh_from_db()
        self.assertEqual(self.vinculo_ana.status, StatusVinculo.DESLIGADO)

    def test_painel_do_aluno_mostra_as_pendencias_do_termo(self):
        from monitoramento.paineis import painel_do_aluno

        painel = painel_do_aluno(self.aluna)
        self.assertTrue(painel["termo_pendente"])
        self.assertTrue(painel["dados_termo_completos"])
        self.assertEqual(painel["minha_bolsa"]["status"], StatusVinculo.AGUARDANDO_TERMO)

        self.enviar_assinatura_aluno()
        self.assertFalse(painel_do_aluno(self.aluna)["termo_pendente"])

    def test_termo_pendente_bloqueia_a_finalizacao(self):
        self.assertIn(
            "Termo de compromisso de ana não finalizado.",
            motivos_bloqueio_finalizacao(self.bolsa),
        )


class PendenciasDoCoordenadorTests(CenarioBolsista):
    def setUp(self):
        super().setUp()
        self.hoje = timezone.localdate()
        self.edital.data_entrega_relatorios = self.hoje + timedelta(days=10)
        self.edital.save(update_fields=["data_entrega_relatorios"])
        self.bolsa.data_fim_vigencia = self.hoje + timedelta(days=30)
        self.bolsa.save(update_fields=["data_fim_vigencia"])
        self.vinculo_ana = self.vinculo("ana")

    def pendencias(self):
        return pendencias_do_coordenador(self.coordenador)

    def test_sem_pendencias(self):
        self.assertEqual(self.pendencias(), [])

    def test_bolsa_com_vigencia_encerrada_e_nao_finalizada(self):
        self.bolsa.data_fim_vigencia = self.hoje - timedelta(days=1)
        self.bolsa.save(update_fields=["data_fim_vigencia"])

        [pendencia] = self.pendencias()

        self.assertIn('BICT 12h do projeto "Projeto"', pendencia)
        self.assertIn("venceu em", pendencia)

    def test_bolsa_com_prazo_do_relatorio_encerrado_fica_vencida(self):
        self.edital.data_entrega_relatorios = self.hoje - timedelta(days=1)
        self.edital.save(update_fields=["data_entrega_relatorios"])

        [pendencia] = self.pendencias()

        self.assertIn("prazo dos relatórios finais", pendencia)

    def test_prazo_do_relatorio_encerrado_sem_bolsista_ativo_nao_e_pendencia(self):
        self.edital.data_entrega_relatorios = self.hoje - timedelta(days=1)
        self.edital.save(update_fields=["data_entrega_relatorios"])
        self.vinculo_ana.status = StatusVinculo.DESLIGADO
        self.vinculo_ana.save(update_fields=["status"])

        self.assertEqual(self.pendencias(), [])

    def test_bolsa_finalizada_nao_e_pendencia(self):
        self.bolsa.data_fim_vigencia = self.hoje - timedelta(days=1)
        self.bolsa.status = StatusBolsa.ENCERRADA
        self.bolsa.save(update_fields=["data_fim_vigencia", "status"])

        self.assertEqual(self.pendencias(), [])

    def test_relatorio_aguardando_parecer(self):
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.AGUARDANDO_AVALIACAO)

        [pendencia] = self.pendencias()

        self.assertIn("relatório final de ana", pendencia)
        self.assertIn("aguarda seu parecer", pendencia)

    def test_relatorio_ja_avaliado_ou_so_solicitado_nao_e_pendencia(self):
        self.relatorio(self.vinculo_ana, SituacaoRelatorio.APROVADO)
        self.relatorio(self.vinculo("bia"), SituacaoRelatorio.SOLICITADO)
        self.relatorio(self.vinculo("caio"), SituacaoRelatorio.REPROVADO)

        self.assertEqual(self.pendencias(), [])

    def test_vale_para_todos_os_projetos_do_coordenador(self):
        outro_projeto = Projeto.objects.create(
            titulo="Outro projeto",
            coordenador_projeto=self.bolsa.projeto.coordenador_projeto,
        )
        Bolsa.objects.create(
            projeto=outro_projeto,
            edital=self.edital,
            tipo="ENSINO",
            modalidade="BICT",
            carga_horaria_semanal=8,
            valor_mensal=500,
            status=StatusBolsa.ABERTA,
            data_fim_vigencia=self.hoje - timedelta(days=3),
        )

        [pendencia] = self.pendencias()

        self.assertIn('"Outro projeto"', pendencia)

    def test_pendencias_de_outro_coordenador_nao_contam(self):
        self.bolsa.data_fim_vigencia = self.hoje - timedelta(days=1)
        self.bolsa.save(update_fields=["data_fim_vigencia"])
        outro = Usuario.objects.create_user(
            username="outro",
            email="outro@example.com",
            nome="Outro",
            role=Usuario.Role.COORDENADOR_PROJETO,
        )

        self.assertEqual(pendencias_do_coordenador(outro), [])


class VigenciaEfetivaTests(CenarioBolsista):
    def test_bolsa_sem_datas_proprias_usa_a_vigencia_do_edital(self):
        self.edital.data_inicio_vigencia = timezone.localdate()
        self.edital.data_fim_vigencia = timezone.localdate() + timedelta(days=300)
        self.edital.save(update_fields=["data_inicio_vigencia", "data_fim_vigencia"])

        self.assertEqual(self.bolsa.inicio_vigencia, self.edital.data_inicio_vigencia)
        self.assertEqual(self.bolsa.fim_vigencia, self.edital.data_fim_vigencia)

    def test_datas_da_bolsa_sao_excecao_ao_edital(self):
        self.edital.data_fim_vigencia = timezone.localdate() + timedelta(days=300)
        self.edital.save(update_fields=["data_fim_vigencia"])
        self.bolsa.data_fim_vigencia = timezone.localdate() + timedelta(days=100)
        self.bolsa.save(update_fields=["data_fim_vigencia"])

        self.assertEqual(self.bolsa.fim_vigencia, self.bolsa.data_fim_vigencia)

    def test_vigencia_do_edital_vencida_vira_pendencia_do_coordenador(self):
        self.vinculo("ana")
        self.edital.data_fim_vigencia = timezone.localdate() - timedelta(days=1)
        self.edital.save(update_fields=["data_fim_vigencia"])

        [pendencia] = pendencias_do_coordenador(self.coordenador)

        self.assertIn("venceu em", pendencia)

    def test_aluno_ve_a_vigencia_do_edital(self):
        vinculo = self.vinculo("ana")
        self.edital.data_inicio_vigencia = timezone.localdate()
        self.edital.data_fim_vigencia = timezone.localdate() + timedelta(days=300)
        self.edital.save(update_fields=["data_inicio_vigencia", "data_fim_vigencia"])
        self.client.force_authenticate(vinculo.aluno)

        item = self.client.get(reverse("bolsistas:meus-vinculos")).data[0]

        self.assertEqual(item["data_fim_vigencia"], self.edital.data_fim_vigencia.isoformat())


class VinculoDeBolsaFinalizadaTests(CenarioFrequencia):
    """Finalizar a bolsa mantém o vínculo ATIVO (histórico e relatórios), mas ele não conta
    mais como bolsa em andamento: o aluno pode receber outra bolsa."""

    def test_bolsa_encerrada_libera_o_aluno(self):
        aluno = self.vinculo.aluno
        self.assertTrue(tem_vinculo_ativo(aluno))

        self.bolsa.status = StatusBolsa.ENCERRADA
        self.bolsa.save(update_fields=["status"])

        self.assertFalse(tem_vinculo_ativo(aluno))
        self.assertEqual(alunos_com_vinculo_ativo([aluno.id]), set())
        self.vinculo.refresh_from_db()
        self.assertEqual(self.vinculo.status, StatusVinculo.ATIVO)
