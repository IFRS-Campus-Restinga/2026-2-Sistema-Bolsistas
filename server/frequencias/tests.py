from datetime import date, datetime, timedelta
from io import BytesIO

from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APITestCase

from accounts.models import CoordenadorArea, CoordenadorProjeto, TipoArea, Usuario
from auditoria.models import EntidadeAuditoria, LogAuditoria
from bolsas.models import Bolsa, StatusBolsa
from bolsistas.models import OrigemVinculo, StatusVinculo, VinculoBolsista
from editais.models import Edital
from inscricoes.models import Inscricao, StatusInscricao
from projetos.models import Projeto
from selecao.models import IndicacaoBolsista

from .models import Frequencia, SolicitacaoFrequencia, StatusFrequencia, StatusPagamento
from .regras import meses_do_vinculo, prazo_do_mes, primeiro_dia, proximo_mes


def meses_atras(quantidade):
    mes = primeiro_dia(timezone.localdate())
    for _ in range(quantidade):
        mes = primeiro_dia(mes - timedelta(days=1))
    return mes


class CenarioFrequencia(APITestCase):
    def setUp(self):
        self.coordenador = Usuario.objects.create_user(
            username="coordenador",
            email="coordenador@example.com",
            nome="Coordenador",
            role=Usuario.Role.COORDENADOR_PROJETO,
        )
        self.projeto = Projeto.objects.create(
            titulo="Projeto",
            coordenador_projeto=CoordenadorProjeto.objects.create(usuario=self.coordenador),
        )
        self.edital = Edital.objects.create(
            nome="Edital",
            ano_codigo="2026-001",
            link_documento_oficial="https://example.com/edital",
            status=Edital.Status.EM_VIGOR,
            dia_limite_frequencia=1,
        )
        self.bolsa = Bolsa.objects.create(
            projeto=self.projeto,
            edital=self.edital,
            tipo="ENSINO",
            modalidade="BICT",
            carga_horaria_semanal=12,
            valor_mensal=700,
            quantidade_vagas=3,
            status=StatusBolsa.PREENCHIDA,
        )
        self.area = Usuario.objects.create_user(
            username="area",
            email="area@example.com",
            nome="Área",
            role=Usuario.Role.COORDENADOR_AREA,
        )
        CoordenadorArea.objects.create(usuario=self.area, tipo_area=TipoArea.ENSINO)
        self.vinculo = self.criar_vinculo("ana")

    def criar_vinculo(self, nome, meses_de_bolsa=3):
        aluno = Usuario.objects.create_user(
            username=nome, email=f"{nome}@example.com", nome=nome, role=Usuario.Role.ALUNO
        )
        inscricao = Inscricao.objects.create(
            aluno=aluno, bolsa=self.bolsa, status=StatusInscricao.HOMOLOGADA
        )
        vinculo = VinculoBolsista.objects.create(
            bolsa=self.bolsa,
            aluno=aluno,
            origem=OrigemVinculo.SELECAO,
            indicacao=IndicacaoBolsista.objects.create(
                bolsa=self.bolsa, inscricao=inscricao, responsavel=self.coordenador
            ),
        )
        inicio = timezone.make_aware(
            datetime.combine(meses_atras(meses_de_bolsa), datetime.min.time())
        )
        VinculoBolsista.objects.filter(pk=vinculo.pk).update(criado_em=inicio)
        vinculo.refresh_from_db()
        return vinculo

    def lancar(self, mes, registrada=True, observacoes="", vinculo=None, aceita=True):
        """Avaliação do mês; registrada=False marca carga horária e desempenho como não."""
        self.client.force_authenticate(self.coordenador)
        return self.client.post(
            reverse("frequencias:lancar"),
            {
                "vinculo": (vinculo or self.vinculo).id,
                "mes_referencia": f"{mes:%Y-%m}",
                "criterio_atividades": True,
                "criterio_horas": registrada,
                "criterio_desempenho": registrada,
                "observacoes": observacoes,
                "declaracao_aceita": aceita,
            },
            format="json",
        )


class RegrasDePrazoTests(CenarioFrequencia):
    def test_prazo_e_o_dia_limite_do_mes_seguinte(self):
        self.edital.dia_limite_frequencia = 10
        self.assertEqual(prazo_do_mes(self.edital, date(2026, 10, 1)), date(2026, 11, 10))
        self.assertEqual(prazo_do_mes(self.edital, date(2026, 12, 1)), date(2027, 1, 10))

    def test_dia_limite_acima_do_fim_do_mes_vale_o_ultimo_dia(self):
        self.edital.dia_limite_frequencia = 31
        self.assertEqual(prazo_do_mes(self.edital, date(2026, 1, 1)), date(2026, 2, 28))

    def test_edital_sem_dia_limite_nao_tem_prazo(self):
        self.edital.dia_limite_frequencia = None
        self.assertIsNone(prazo_do_mes(self.edital, date(2026, 10, 1)))

    def test_periodo_vai_do_ingresso_ate_o_desligamento(self):
        self.vinculo.status = StatusVinculo.DESLIGADO
        self.vinculo.desligado_em = timezone.now() - timedelta(days=40)
        meses = meses_do_vinculo(self.vinculo)
        self.assertEqual(meses[0], meses_atras(3))
        self.assertEqual(meses[-1], primeiro_dia(timezone.localdate(self.vinculo.desligado_em)))

    def test_vinculo_aguardando_termo_nao_tem_meses_de_frequencia(self):
        self.vinculo.status = StatusVinculo.AGUARDANDO_TERMO
        self.assertEqual(meses_do_vinculo(self.vinculo), [])

    def test_periodo_comeca_no_inicio_do_vinculo_quando_ha(self):
        self.vinculo.data_inicio = meses_atras(1) + timedelta(days=3)
        self.assertEqual(meses_do_vinculo(self.vinculo)[0], meses_atras(1))

    def test_periodo_respeita_o_fim_da_vigencia(self):
        self.vinculo.bolsa.data_fim_vigencia = meses_atras(2) + timedelta(days=5)
        self.assertEqual(meses_do_vinculo(self.vinculo)[-1], meses_atras(2))


class LancamentoFrequenciaTests(CenarioFrequencia):
    def test_lancamento_no_prazo_decide_o_pagamento_e_emite_comprovante(self):
        resposta = self.lancar(meses_atras(0))

        self.assertEqual(resposta.status_code, 201, resposta.data)
        frequencia = Frequencia.objects.get()
        self.assertTrue(frequencia.registrada)
        self.assertFalse(frequencia.fora_do_prazo)
        self.assertEqual(frequencia.status_pagamento, StatusPagamento.AUTORIZADO)
        self.assertEqual(frequencia.pagamento_decidido_por, self.coordenador)
        protocolo = f"FRQ-{meses_atras(0):%Y%m}-{frequencia.pk:03d}"
        self.assertEqual(resposta.data["protocolo"], protocolo)
        comprovante = resposta.data["comprovante"]
        self.assertEqual(comprovante["titulo"], "Comprovante de autorização de pagamento")
        self.assertTrue(all(item["ok"] for item in comprovante["checklist"]))
        self.assertIn("autorizo, sob minha responsabilidade", comprovante["declaracao"]["texto"])
        self.assertTrue(LogAuditoria.objects.filter(entidade=EntidadeAuditoria.FREQUENCIA).exists())

    def test_criterio_nao_atendido_nao_autoriza_o_pagamento(self):
        resposta = self.lancar(meses_atras(0), registrada=False, observacoes="Faltou.")

        self.assertEqual(resposta.status_code, 201, resposta.data)
        frequencia = Frequencia.objects.get()
        self.assertFalse(frequencia.registrada)
        self.assertEqual(frequencia.status_pagamento, StatusPagamento.NEGADO)
        self.assertEqual(frequencia.justificativa_pagamento, "Faltou.")
        declaracao = resposta.data["comprovante"]["declaracao"]["texto"]
        self.assertIn("não receberá o pagamento", declaracao)

    def test_criterio_nao_atendido_exige_justificativa(self):
        resposta = self.lancar(meses_atras(0), registrada=False)

        self.assertEqual(resposta.status_code, 400)
        self.assertIn("observacoes", resposta.data)

    def test_exige_aceitar_a_declaracao(self):
        resposta = self.lancar(meses_atras(0), aceita=False)

        self.assertEqual(resposta.status_code, 400)
        self.assertIn("declaracao_aceita", resposta.data)
        self.assertFalse(Frequencia.objects.exists())

    def test_lancamento_fora_do_prazo_aguarda_a_area(self):
        resposta = self.lancar(meses_atras(2))

        self.assertEqual(resposta.status_code, 201, resposta.data)
        self.assertTrue(resposta.data["fora_do_prazo"])
        self.assertTrue(resposta.data["aguarda_area"])
        self.assertEqual(Frequencia.objects.get().status_pagamento, StatusPagamento.PENDENTE)

    def test_mes_lancado_fica_travado(self):
        self.lancar(meses_atras(0))
        resposta = self.lancar(meses_atras(0), registrada=False, observacoes="Faltou.")

        self.assertEqual(resposta.status_code, 400)
        self.assertIn("coordenação de área", resposta.data["detail"])

    def test_nao_lanca_mes_fora_do_periodo(self):
        resposta = self.lancar(proximo_mes(meses_atras(0)))

        self.assertEqual(resposta.status_code, 400)
        self.assertFalse(Frequencia.objects.exists())

    def test_nao_lanca_para_bolsista_de_outro_coordenador(self):
        original = self.coordenador
        self.coordenador = Usuario.objects.create_user(
            username="outro", email="outro@example.com", role=Usuario.Role.COORDENADOR_PROJETO
        )
        resposta = self.lancar(meses_atras(0))
        self.coordenador = original
        self.assertEqual(resposta.status_code, 404)

    def test_bolsa_encerrada_nao_aceita_lancamento(self):
        Bolsa.objects.filter(pk=self.bolsa.pk).update(status=StatusBolsa.ENCERRADA)
        self.assertEqual(self.lancar(meses_atras(0)).status_code, 400)

    def test_lista_do_mes_mostra_status_e_pendencia(self):
        self.client.force_authenticate(self.coordenador)
        resposta = self.client.get(
            reverse("frequencias:do-mes"), {"mes": f"{meses_atras(2):%Y-%m}"}
        )

        self.assertEqual(resposta.status_code, 200)
        linha = resposta.data["bolsistas"][0]
        self.assertEqual(linha["status"], StatusFrequencia.NAO_INFORMADO)
        self.assertTrue(linha["pendente"])
        self.assertTrue(linha["pode_lancar"])


class DecisaoDaAreaTests(CenarioFrequencia):
    def autorizar(self, frequencia_id):
        self.client.force_authenticate(self.area)
        return self.client.post(
            reverse("frequencias:autorizar-lancamento", kwargs={"pk": frequencia_id})
        )

    def reabrir(self, frequencia_id, motivo="Critérios avaliados errado."):
        self.client.force_authenticate(self.area)
        return self.client.post(
            reverse("frequencias:reabrir", kwargs={"pk": frequencia_id}),
            {"motivo": motivo},
            format="json",
        )

    def comprovantes(self, usuario, mes):
        self.client.force_authenticate(usuario)
        return self.client.get(
            reverse("frequencias:comprovantes"),
            {"vinculo": self.vinculo.id, "mes": f"{mes:%Y-%m}"},
        ).data

    def test_area_autoriza_lancamento_fora_do_prazo(self):
        lancamento = self.lancar(meses_atras(2), registrada=False, observacoes="Faltou.")

        resposta = self.autorizar(lancamento.data["id"])

        self.assertEqual(resposta.status_code, 200, resposta.data)
        frequencia = Frequencia.objects.get()
        self.assertEqual(frequencia.status_pagamento, StatusPagamento.NEGADO)
        self.assertEqual(frequencia.autorizacao_area_por, self.area)
        self.assertEqual(frequencia.pagamento_decidido_por, self.coordenador)
        prazo = resposta.data["comprovante"]["linhas"][-1]["valor"]
        self.assertIn("autorizada por Área", prazo)
        self.assertEqual(self.autorizar(lancamento.data["id"]).status_code, 400)

    def test_lancamento_pedido_pela_area_vale_sem_autorizacao(self):
        self.client.force_authenticate(self.area)
        self.client.post(
            reverse("frequencias:solicitar"),
            {"vinculo": self.vinculo.id, "mes_referencia": f"{meses_atras(2):%Y-%m}"},
            format="json",
        )

        resposta = self.lancar(meses_atras(2))

        self.assertFalse(resposta.data["aguarda_area"])
        self.assertTrue(resposta.data["solicitada_pela_area"])
        self.assertEqual(resposta.data["status_pagamento"], StatusPagamento.AUTORIZADO)
        self.assertIsNotNone(SolicitacaoFrequencia.objects.get().atendida_em)

    def test_reabrir_anula_o_comprovante_e_libera_novo_lancamento(self):
        frequencia_id = self.lancar(meses_atras(2)).data["id"]

        self.assertEqual(self.reabrir(frequencia_id).status_code, 204)

        self.assertIsNotNone(Frequencia.com_anuladas.get(pk=frequencia_id).anulada_em)
        self.assertFalse(Frequencia.objects.exists())
        novo = self.lancar(meses_atras(2), registrada=False, observacoes="Faltou.")
        self.assertEqual(novo.status_code, 201, novo.data)
        self.assertFalse(novo.data["aguarda_area"])

        dados = self.comprovantes(self.vinculo.aluno, meses_atras(2))
        self.assertEqual(dados["vigente"]["protocolo"], novo.data["protocolo"])
        [anulado] = dados["anulados"]
        self.assertEqual(anulado["anulado"]["motivo"], "Critérios avaliados errado.")

    def test_aluno_so_ve_o_comprovante_depois_da_decisao(self):
        self.lancar(meses_atras(2))

        self.assertIsNone(self.comprovantes(self.vinculo.aluno, meses_atras(2))["vigente"])
        self.assertIsNotNone(self.comprovantes(self.area, meses_atras(2))["vigente"])

    def test_area_de_outro_tipo_nao_decide(self):
        frequencia_id = self.lancar(meses_atras(2)).data["id"]
        pesquisa = Usuario.objects.create_user(
            username="pesquisa", email="pesquisa@example.com", role=Usuario.Role.COORDENADOR_AREA
        )
        CoordenadorArea.objects.create(usuario=pesquisa, tipo_area=TipoArea.PESQUISA)
        self.area = pesquisa
        self.assertEqual(self.autorizar(frequencia_id).status_code, 404)


class SolicitacaoFrequenciaTests(CenarioFrequencia):
    def solicitar(self, mes, usuario=None):
        self.client.force_authenticate(usuario or self.area)
        return self.client.post(
            reverse("frequencias:solicitar"),
            {"vinculo": self.vinculo.id, "mes_referencia": f"{mes:%Y-%m}", "mensagem": "Lançar."},
            format="json",
        )

    def test_area_solicita_frequencia_em_atraso_e_coordenador_e_notificado(self):
        resposta = self.solicitar(meses_atras(2))
        self.assertEqual(resposta.status_code, 201, resposta.data)

        self.client.force_authenticate(self.coordenador)
        recebidas = self.client.get(reverse("frequencias:solicitacoes-recebidas"))
        self.assertEqual(len(recebidas.data), 1)
        self.assertIsNone(recebidas.data[0]["lida_em"])

        ciencia = self.client.post(
            reverse("frequencias:ciencia-solicitacao", kwargs={"pk": resposta.data["id"]})
        )
        self.assertIsNotNone(ciencia.data["lida_em"])

    def test_nao_solicita_mes_ainda_no_prazo(self):
        self.assertEqual(self.solicitar(meses_atras(0)).status_code, 400)

    def test_nao_duplica_solicitacao_aberta(self):
        self.solicitar(meses_atras(2))
        self.assertEqual(self.solicitar(meses_atras(2)).status_code, 400)

    def test_area_de_outro_tipo_nao_solicita(self):
        pesquisa = Usuario.objects.create_user(
            username="pesquisa", email="pesquisa@example.com", role=Usuario.Role.COORDENADOR_AREA
        )
        CoordenadorArea.objects.create(usuario=pesquisa, tipo_area=TipoArea.PESQUISA)
        self.assertEqual(self.solicitar(meses_atras(2), pesquisa).status_code, 404)


class VisaoDaAreaTests(CenarioFrequencia):
    def lista(self, mes):
        self.client.force_authenticate(self.area)
        resposta = self.client.get(
            reverse("frequencias:area"), {"edital": self.edital.id, "mes": f"{mes:%Y-%m}"}
        )
        self.assertEqual(resposta.status_code, 200, resposta.data)
        return resposta.data

    def test_lista_por_edital_e_mes_com_a_situacao(self):
        self.lancar(meses_atras(3))

        dados = self.lista(meses_atras(3))
        self.assertEqual([edital["id"] for edital in dados["editais"]], [self.edital.id])
        self.assertEqual(dados["bolsistas"][0]["situacao"], "AGUARDANDO_AREA")
        self.assertEqual(self.lista(meses_atras(1))["bolsistas"][0]["situacao"], "ATRASADA")
        self.assertEqual(self.lista(meses_atras(0))["bolsistas"][0]["situacao"], "NO_PRAZO")

    def test_exporta_o_extrato_em_excel(self):
        self.lancar(meses_atras(0))
        self.client.force_authenticate(self.area)

        resposta = self.client.get(
            reverse("frequencias:exportar-area"),
            {"edital": self.edital.id, "mes": f"{meses_atras(0):%Y-%m}"},
        )

        self.assertEqual(resposta.status_code, 200)
        aba = load_workbook(BytesIO(resposta.content)).active
        self.assertEqual(aba.max_row, 2)
        self.assertEqual(aba.cell(row=2, column=9).value, "Cumprida")
        self.assertEqual(aba.cell(row=2, column=10).value, "Autorizado")

    def test_pendencias_por_tipo_com_projeto_e_coordenador(self):
        self.edital.data_entrega_relatorios = timezone.localdate() - timedelta(days=1)
        self.edital.save()

        self.client.force_authenticate(self.area)
        resposta = self.client.get(reverse("frequencias:pendencias-area"))

        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(
            set(resposta.data), {"frequencias", "termos", "relatorios", "desligamentos"}
        )
        frequencias = resposta.data["frequencias"]
        self.assertEqual(frequencias[0]["coordenador_projeto_nome"], "Coordenador")
        meses_pendentes = {item["mes_referencia"] for item in frequencias}
        self.assertIn(f"{meses_atras(2):%Y-%m}", meses_pendentes)
        self.assertNotIn(f"{meses_atras(0):%Y-%m}", meses_pendentes)
        self.assertEqual(resposta.data["relatorios"][0]["situacao"], "NAO_SOLICITADO")
        self.assertIn("projeto_titulo", resposta.data["relatorios"][0])


class ExportacaoEHistoricoTests(CenarioFrequencia):
    def test_exporta_planilha_com_uma_linha_por_mes(self):
        self.lancar(meses_atras(1))

        resposta = self.client.get(reverse("frequencias:exportar"))

        self.assertEqual(resposta.status_code, 200)
        self.assertIn(".xlsx", resposta["Content-Disposition"])
        aba = load_workbook(BytesIO(resposta.content)).active
        self.assertEqual(aba.max_row, 1 + len(meses_do_vinculo(self.vinculo)))

    def test_aluno_ve_o_proprio_historico(self):
        self.lancar(meses_atras(1), registrada=False, observacoes="Faltou duas semanas.")
        outro = self.criar_vinculo("bia")

        self.client.force_authenticate(self.vinculo.aluno)
        resposta = self.client.get(reverse("frequencias:minhas"))

        self.assertEqual(resposta.status_code, 200)
        self.assertEqual([item["vinculo_id"] for item in resposta.data], [self.vinculo.id])
        self.assertNotEqual(outro.id, self.vinculo.id)
        mes = next(
            item
            for item in resposta.data[0]["meses"]
            if item["mes_referencia"] == f"{meses_atras(1):%Y-%m}"
        )
        self.assertEqual(mes["status"], StatusFrequencia.NAO_REGISTRADA)
        self.assertEqual(mes["observacoes"], "Faltou duas semanas.")

    def test_somente_aluno_acessa_historico(self):
        self.client.force_authenticate(self.coordenador)
        self.assertEqual(self.client.get(reverse("frequencias:minhas")).status_code, 403)
