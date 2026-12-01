"""Banco de apresentação: usuários de demonstração e editais em todas as fases.

Uso (o banco e os arquivos ficam separados do banco de desenvolvimento):

    DB_NAME=db.apresentacao.sqlite3 MEDIA_DIR=media_apresentacao \\
        python manage.py popular_apresentacao --recriar

As datas são relativas ao dia em que o comando roda (inscrições abertas "hoje", recurso em
andamento etc.); gere de novo perto da apresentação.
"""

import shutil
from datetime import datetime, time, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from accounts.models import Aluno
from auditoria.models import AcaoAuditoria, EntidadeAuditoria
from auditoria.services import registrar_log
from bolsas.models import (
    Bolsa,
    EditalValorBolsa,
    EtapaAvaliacao,
    RevisaoBolsa,
    StatusBolsa,
    TipoBolsaModalidade,
    TipoRevisaoBolsa,
)
from bolsistas.comprovantes import protocolo_do_desligamento
from bolsistas.models import (
    CancelamentoVaga,
    DestinoVaga,
    DocumentoCancelamento,
    MotivoDesligamento,
    OrigemDesligamento,
    OrigemVinculo,
    ProcessoDesligamento,
    RelatorioFinal,
    SituacaoRelatorio,
    SolicitacaoDesligamento,
    StatusCancelamento,
    StatusSolicitacaoDesligamento,
    StatusVinculo,
    TermoCompromisso,
    TipoTermo,
    VinculoBolsista,
)
from bolsistas.termos import gerar_docx_termo
from dados_bancarios.models import DadosBancarios
from editais.models import AlteracaoCronograma, Edital
from frequencias.formulario import PERGUNTAS_PADRAO
from frequencias.models import Frequencia, SolicitacaoFrequencia, StatusPagamento
from hub_integration.dev_auth import USUARIOS_DEV_POR_SLUG, criar_usuario_dev
from inscricoes.models import (
    AnexoRecurso,
    DecisaoDocumento,
    Documento,
    EtapaRecurso,
    Inscricao,
    Recurso,
    StatusInscricao,
    StatusRecurso,
    TipoDocumento,
)
from notificacoes.services import Destino, Notificacao
from projetos.models import Projeto
from selecao.models import (
    DesistenciaVaga,
    IndicacaoBolsista,
    NotaEtapa,
    PublicacaoResultado,
    ResultadoInscricao,
)
from selecao.services import classificar
from vinculo_direto.models import ConviteVinculoDireto, StatusConvite

CURSOS = [
    "Técnico em Informática integrado ao Ensino Médio",
    "Tecnologia em Análise e Desenvolvimento de Sistemas",
    "Técnico em Guia de Turismo",
    "Tecnologia em Gestão Desportiva e de Lazer",
    "Técnico em Eletrônica",
]

# slug -> (idade, curso, responsável legal quando menor)
ALUNOS = {
    "aluno": (19, 1, ""),
    "aluno-bruno": (16, 0, "Cláudia Martins"),
    "aluno-carla": (20, 1, ""),
    "aluno-diego": (21, 3, ""),
    "aluno-eduarda": (18, 2, ""),
    "aluno-felipe": (22, 1, ""),
    "aluno-gabriela": (19, 4, ""),
    "aluno-henrique": (20, 1, ""),
    "aluno-isabela": (17, 0, "Roberto Moura"),
    "aluno-joao": (23, 3, ""),
    "aluno-larissa": (19, 1, ""),
    "aluno-mateus": (20, 4, ""),
    "aluno-natalia": (16, 0, "Sandra Barros"),
    "aluno-otavio": (24, 1, ""),
    "aluno-patricia": (21, 2, ""),
}

EMENTA_ROBOTICA = """
<h2>Objetivo</h2>
<p>Levar oficinas de <strong>robótica educacional</strong> a escolas públicas do bairro
Restinga, aproximando estudantes do ensino fundamental de programação e eletrônica.</p>
<h2>Atividades do bolsista</h2>
<ul>
<li>Montar e testar os kits usados nas oficinas;</li>
<li>Apoiar a condução das oficinas semanais nas escolas parceiras;</li>
<li>Registrar a participação e produzir o relatório de cada encontro.</li>
</ul>
<blockquote>Projeto com interface entre ensino, pesquisa e extensão.</blockquote>
"""


def pdf_de_exemplo(titulo, linhas=()):
    """PDF de uma página para os arquivos de demonstração (documentos, relatórios, termos)."""
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setTitle(titulo)
    _, altura = A4
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(25 * mm, altura - 30 * mm, titulo)
    pdf.setFont("Helvetica", 11)
    y = altura - 42 * mm
    for linha in (*linhas, "Documento de demonstração gerado para a apresentação."):
        pdf.drawString(25 * mm, y, linha)
        y -= 7 * mm
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def cpf_valido(numero):
    """CPF fictício com dígitos verificadores corretos, a partir de um número sequencial."""
    digitos = [int(d) for d in f"{numero * 7919 + 123456:09d}"[-9:]]
    for tamanho in (9, 10):
        soma = sum(d * peso for d, peso in zip(digitos, range(tamanho + 1, 1, -1), strict=True))
        resto = soma * 10 % 11
        digitos.append(0 if resto == 10 else resto)
    return "".join(map(str, digitos))


def datar(obj, **campos):
    """Grava datas retroativas, inclusive de campos auto_now_add."""
    type(obj).objects.filter(pk=obj.pk).update(**campos)
    for campo, valor in campos.items():
        setattr(obj, campo, valor)
    return obj


class Command(BaseCommand):
    help = "Popula o banco de apresentação com usuários de demonstração e cenários do sistema."

    def add_arguments(self, parser):
        parser.add_argument(
            "--recriar",
            action="store_true",
            help="Apaga o banco e a pasta de arquivos de apresentação antes de popular.",
        )

    def handle(self, *args, **options):
        banco = Path(settings.DATABASES["default"]["NAME"])
        media = Path(settings.MEDIA_ROOT)
        if "apresentacao" not in banco.name or "apresentacao" not in media.name:
            raise CommandError(
                "Rode com DB_NAME=db.apresentacao.sqlite3 e MEDIA_DIR=media_apresentacao para "
                "não alterar o banco de desenvolvimento."
            )
        if options["recriar"]:
            connection.close()
            for arquivo in banco.parent.glob(f"{banco.name}*"):
                arquivo.unlink()
            shutil.rmtree(media, ignore_errors=True)
        call_command("migrate", verbosity=0)
        if Edital.objects.exists():
            raise CommandError("O banco de apresentação já tem dados. Use --recriar.")

        self.hoje = timezone.localdate()
        self.agora = timezone.now()
        with transaction.atomic():
            self.usuarios()
            self.projetos()
            self.editais()
            self.modelos_termo_desligamento()
            self.edital_inscricoes_abertas()
            self.edital_homologacao()
            self.edital_selecao_e_vinculo_direto()
            self.edital_em_vigencia()
            self.edital_encerrado()
            self.notificacoes_extras()
        self.stdout.write(self.style.SUCCESS(f"Banco de apresentação pronto: {banco.name}"))

    # Datas -----------------------------------------------------------------------------

    def dia(self, dias):
        return self.hoje + timedelta(days=dias)

    def momento(self, dias, hora=10):
        data = self.dia(dias)
        return timezone.make_aware(datetime.combine(data, time(hora)))

    def mes(self, meses_atras):
        mes = self.hoje.replace(day=1)
        for _ in range(meses_atras):
            mes = (mes - timedelta(days=1)).replace(day=1)
        return mes

    # Usuários --------------------------------------------------------------------------

    def usuarios(self):
        self.u = {slug: criar_usuario_dev(dev) for slug, dev in USUARIOS_DEV_POR_SLUG.items()}
        for indice, (slug, (idade, curso, responsavel)) in enumerate(ALUNOS.items(), start=1):
            nascimento = self.hoje.replace(year=self.hoje.year - idade) - timedelta(
                days=40 + indice
            )
            Aluno.objects.filter(usuario=self.u[slug]).update(
                matricula=f"{self.hoje.year - 1}{indice:05d}",
                curso=CURSOS[curso],
                periodo=indice % 7 + 2,
                cpf=cpf_valido(indice),
                data_nascimento=nascimento,
                nome_responsavel_legal=responsavel,
            )
        # Sem os dados do termo: o aluno ainda precisa preencher.
        Aluno.objects.filter(usuario=self.u["aluno-eduarda"]).update(data_nascimento=None)
        Aluno.objects.filter(usuario=self.u["aluno-carla"]).update(data_nascimento=None)

        for slug, banco in [
            ("aluno", "Banco do Brasil"),
            ("aluno-mateus", "Caixa Econômica Federal"),
            ("aluno-natalia", "Banrisul"),
            ("aluno-otavio", "Nubank"),
            ("aluno-patricia", "Sicredi"),
            ("aluno-larissa", "Banco Inter"),
        ]:
            dados = DadosBancarios(
                aluno=self.u[slug].perfil_aluno,
                banco=banco,
                agencia="0412",
                conta=f"{sum(map(ord, slug)) * 37 % 90000 + 10000}-{len(slug) % 10}",
            )
            dados.comprovante.save(
                "comprovante_bancario.pdf",
                ContentFile(pdf_de_exemplo("Comprovante bancário", [self.u[slug].nome, banco])),
                save=False,
            )
            dados.save()
            # Quem já cadastrou a conta autorizou o uso dos dados.
            Aluno.objects.filter(usuario=self.u[slug]).update(
                autorizacao_dados_em=self.momento(-30)
            )

        self.admin = self.u["admin"]
        self.area = {
            "ENSINO": self.u["coordenador-area-ensino"],
            "PESQUISA": self.u["coordenador-area-pesquisa"],
            "EXTENSAO": self.u["coordenador-area"],
        }
        self.juliana = self.u["coordenador-projeto"]
        self.marcos = self.u["coordenador-projeto-2"]

    # Projetos --------------------------------------------------------------------------

    def projetos(self):
        def projeto(coordenador, titulo, descricao, ementa=""):
            return Projeto.objects.create(
                titulo=titulo,
                descricao=descricao,
                coordenador_projeto=coordenador.perfil_coordenador_projeto,
                ementa_html=ementa,
            )

        self.p_robotica = projeto(
            self.juliana,
            "Robótica educacional nas escolas públicas",
            "Oficinas de robótica com estudantes do ensino fundamental da Restinga.",
            EMENTA_ROBOTICA,
        )
        self.p_agua = projeto(
            self.juliana,
            "Monitoramento da qualidade da água do Arroio do Salso",
            "Coleta e análise de amostras com sensores de baixo custo.",
        )
        projeto(
            self.juliana,
            "Laboratório de programação para o ensino médio",
            "Projeto recém-cadastrado, ainda sem bolsa solicitada.",
        )
        self.p_hortas = projeto(
            self.marcos,
            "Hortas urbanas e economia solidária",
            "Hortas comunitárias com feiras de economia solidária no bairro.",
        )
        self.p_acessibilidade = projeto(
            self.marcos,
            "Aplicativo de acessibilidade para pessoas com deficiência visual",
            "Aplicativo com leitura de rótulos e navegação por voz.",
        )

    # Editais ---------------------------------------------------------------------------

    def edital(self, codigo, nome, status, abertura, recurso_fim, vigencia):
        """Cronograma a partir de três âncoras (em dias relativos a hoje)."""
        inicio_vigencia, fim_vigencia = vigencia
        edital = Edital.objects.create(
            nome=nome,
            # O ano do código é o da abertura das inscrições (o filtro por ano usa o código).
            ano_codigo=f"{self.dia(abertura).year}-{codigo}",
            link_documento_oficial="https://ifrs.edu.br/restinga/editais",
            status=status,
            data_abertura_inscricoes=self.dia(abertura),
            data_fechamento_inscricoes=self.dia(abertura + 15),
            data_homologacao=self.dia(recurso_fim - 5),
            data_recurso_homologacao_inicio=self.dia(recurso_fim - 4),
            data_recurso_homologacao_fim=self.dia(recurso_fim),
            data_resultado=self.dia(recurso_fim + 6),
            data_entrega_relatorios=self.dia(fim_vigencia - 10),
            data_inicio_vigencia=self.dia(inicio_vigencia),
            data_fim_vigencia=self.dia(fim_vigencia),
            dia_limite_frequencia=10,
        )
        for tipo in TipoBolsaModalidade.objects.all():
            EditalValorBolsa.objects.create(
                edital=edital, tipo_bolsa_modalidade=tipo, valor_mensal=tipo.valor_maximo
            )
        return edital

    def editais(self):
        status = Edital.Status
        self.e_abertas = self.edital(
            "101", "Bolsas de Extensão e Pesquisa", status.EM_VIGOR, -5, 22, (40, 340)
        )
        self.e_homologacao = self.edital(
            "102", "Bolsas de Ensino e Extensão", status.EM_VIGOR, -32, 2, (25, 320)
        )
        self.e_selecao = self.edital(
            "103",
            "Programa Institucional de Iniciação Científica",
            status.EM_VIGOR,
            -70,
            -35,
            (-15, 350),
        )
        self.e_vigencia = self.edital(
            "098", "Bolsas Indissociáveis", status.EM_VIGOR, -200, -170, (-150, 30)
        )
        self.e_encerrado = self.edital(
            "087", "Bolsas de Pesquisa (anterior)", status.ENCERRADO, -560, -530, (-500, -150)
        )
        self.edital("104", "Bolsas de Inovação Tecnológica", status.RASCUNHO, 30, 60, (90, 400))

        # Cronograma alterado: a homologação e o recurso foram adiados.
        for campo, dias in [("data_homologacao", 3), ("data_recurso_homologacao_fim", 3)]:
            anterior = getattr(self.e_homologacao, campo)
            novo = anterior + timedelta(days=dias)
            setattr(self.e_homologacao, campo, novo)
            alteracao = AlteracaoCronograma.objects.create(
                edital=self.e_homologacao,
                campo=campo,
                data_anterior=anterior,
                data_nova=novo,
                responsavel=self.admin,
            )
            datar(alteracao, alterado_em=self.momento(-8))
        self.e_homologacao.save()

    # Bolsas e inscrições ---------------------------------------------------------------

    def bolsa(self, projeto, edital, tipo, modalidade, horas, status, vagas=1, **extra):
        valor = TipoBolsaModalidade.objects.get(
            modalidade=modalidade, carga_horaria_semanal=horas
        ).valor_maximo
        aprovada = status not in (StatusBolsa.SOLICITADA, StatusBolsa.REJEITADA)
        area = self.area["EXTENSAO" if tipo == "INDISSOCIAVEL" else tipo]
        bolsa = Bolsa.objects.create(
            projeto=projeto,
            edital=edital,
            tipo=tipo,
            modalidade=modalidade,
            carga_horaria_semanal=horas,
            valor_mensal=valor,
            quantidade_vagas=vagas,
            prerequisitos="Estar regularmente matriculado e ter disponibilidade de "
            f"{horas} horas semanais.",
            metodologia_avaliacao="Análise do histórico escolar e entrevista.",
            nota_minima=Decimal("6"),
            status=status,
            coordenador_area=area.perfil_coordenador_area if aprovada else None,
            data_decisao=self.momento(-1) if status != StatusBolsa.SOLICITADA else None,
            **extra,
        )
        datar(
            bolsa,
            data_solicitacao=timezone.make_aware(
                datetime.combine(edital.data_abertura_inscricoes - timedelta(days=10), time(9))
            ),
        )
        if aprovada:
            EtapaAvaliacao.objects.create(bolsa=bolsa, nome="Análise do histórico", peso=40)
            EtapaAvaliacao.objects.create(
                bolsa=bolsa,
                nome="Entrevista",
                peso=60,
                data_hora=self.momento((edital.data_homologacao - self.hoje).days + 2, 14),
                local="Sala 204, Bloco B",
            )
        return bolsa

    def documentos(self, dono, recusar=None, decidido_por=None):
        """Histórico e comprovante de matrícula; `recusar` recusa o histórico com o motivo."""
        campo = "inscricao" if isinstance(dono, Inscricao) else "convite"
        aluno = dono.aluno
        for tipo in (TipoDocumento.HISTORICO_ESCOLAR, TipoDocumento.COMPROVANTE_MATRICULA):
            documento = Documento(**{campo: dono}, tipo=tipo, nome_original=f"{tipo.lower()}.pdf")
            documento.arquivo.save(
                f"{tipo.lower()}.pdf",
                ContentFile(pdf_de_exemplo(tipo.label, [aluno.nome])),
                save=False,
            )
            if decidido_por:
                recusado = recusar and tipo == TipoDocumento.HISTORICO_ESCOLAR
                documento.decisao = (
                    DecisaoDocumento.REJEITADO if recusado else DecisaoDocumento.APROVADO
                )
                documento.motivo_recusa = recusar if recusado else ""
                documento.decidido_por = decidido_por
                documento.decidido_em = self.agora
            documento.save()

    def inscricao(self, bolsa, slug, status, dias_envio=-3, recusar=None, **extra):
        aluno = self.u[slug]
        inscricao = Inscricao.objects.create(
            aluno=aluno,
            bolsa=bolsa,
            status=status,
            termos_aceitos=status != StatusInscricao.RASCUNHO,
            link_lattes="http://lattes.cnpq.br/0000000000000000",
            data_envio=None if status == StatusInscricao.RASCUNHO else self.momento(dias_envio),
            **extra,
        )
        datar(inscricao, data_criacao=self.momento(dias_envio - 1))
        decidida = status in (StatusInscricao.HOMOLOGADA, StatusInscricao.INDEFERIDA)
        if status != StatusInscricao.RASCUNHO:
            self.documentos(
                inscricao,
                recusar=recusar,
                decidido_por=bolsa.projeto.coordenador_projeto.usuario if decidida else None,
            )
        if decidida:
            datar(
                inscricao,
                data_decisao=self.momento(dias_envio + 4),
                responsavel_decisao=bolsa.projeto.coordenador_projeto.usuario,
                justificativa_indeferimento=recusar or "",
            )
        return inscricao

    def notas(self, inscricao, historico, entrevista):
        coordenador = inscricao.bolsa.projeto.coordenador_projeto.usuario
        for etapa, nota in zip(
            inscricao.bolsa.etapas.order_by("id"), (historico, entrevista), strict=True
        ):
            NotaEtapa.objects.create(
                inscricao=inscricao, etapa=etapa, nota=Decimal(nota), lancada_por=coordenador
            )

    def publicar(self, bolsa, dias):
        coordenador = bolsa.projeto.coordenador_projeto.usuario
        classificacao = classificar(bolsa)
        publicacao = PublicacaoResultado.objects.create(bolsa=bolsa, responsavel=coordenador)
        datar(publicacao, publicado_em=self.momento(dias))
        for candidato in classificacao.candidatos:
            ResultadoInscricao.objects.create(
                publicacao=publicacao,
                inscricao=candidato.inscricao,
                posicao=candidato.posicao,
                nota_final=candidato.nota_final,
                situacao=candidato.situacao,
            )
            Notificacao.para(candidato.inscricao.aluno).info().titulo(
                "Resultado publicado"
            ).mensagem(f'Saiu o resultado da bolsa do projeto "{bolsa.projeto.titulo}".').destino(
                Destino.ALUNO_INSCRICOES
            ).enviar()
        registrar_log(
            usuario=coordenador,
            acao=AcaoAuditoria.PUBLICACAO,
            entidade=EntidadeAuditoria.SELECAO,
            entidade_id=bolsa.pk,
            descricao=f'Resultado da bolsa do projeto "{bolsa.projeto.titulo}" publicado.',
        )

    # Vínculos --------------------------------------------------------------------------

    def vinculo(self, bolsa, slug, origem_obj, status=StatusVinculo.ATIVO, dias=-140):
        if isinstance(origem_obj, IndicacaoBolsista):
            origem = {"origem": OrigemVinculo.SELECAO, "indicacao": origem_obj}
        else:
            origem = {"origem": OrigemVinculo.VINCULO_DIRETO, "convite": origem_obj}
        vinculo = VinculoBolsista.objects.create(
            bolsa=bolsa,
            aluno=self.u[slug],
            status=status,
            data_inicio=self.dia(dias) if status == StatusVinculo.ATIVO else None,
            **origem,
        )
        return datar(vinculo, criado_em=self.momento(dias))

    def indicar(self, inscricao, dias, status=StatusVinculo.ATIVO):
        """Indica a inscrição; sem resultado publicado na bolsa, lança as notas dos inscritos e
        publica antes, como no fluxo real."""
        bolsa = inscricao.bolsa
        if not PublicacaoResultado.objects.filter(bolsa=bolsa).exists():
            homologadas = bolsa.inscricoes.filter(status=StatusInscricao.HOMOLOGADA)
            for posicao, candidata in enumerate(homologadas.order_by("id")):
                if not candidata.notas_etapas.exists():
                    self.notas(candidata, 9 - posicao * 0.5, 8.5 - posicao * 0.5)
            self.publicar(bolsa, dias - 5)
        coordenador = inscricao.bolsa.projeto.coordenador_projeto.usuario
        indicacao = IndicacaoBolsista.objects.create(
            bolsa=inscricao.bolsa, inscricao=inscricao, responsavel=coordenador
        )
        datar(indicacao, indicado_em=self.momento(dias))
        slug = next(s for s, u in self.u.items() if u.pk == inscricao.aluno_id)
        return self.vinculo(inscricao.bolsa, slug, indicacao, status=status, dias=dias)

    def termo(self, vinculo, etapa):
        """etapa: "gerado", "aluno" (aguardando revisão) ou "final"."""
        perfil = Aluno.objects.get(usuario=vinculo.aluno)
        tipo, conteudo = gerar_docx_termo(vinculo, perfil)
        termo = TermoCompromisso(
            vinculo=vinculo,
            tipo=tipo,
            data_nascimento=perfil.data_nascimento,
            nome_responsavel_legal=perfil.nome_responsavel_legal,
            gerado_por=vinculo.aluno,
        )
        termo.arquivo_gerado.save(
            f"termo_vinculo_{vinculo.pk}.docx", ContentFile(conteudo), save=False
        )
        if etapa in ("aluno", "final"):
            termo.arquivo_assinado_aluno.save(
                "termo_assinado.docx", ContentFile(conteudo), save=False
            )
            termo.nome_original_assinado_aluno = "termo_assinado.docx"
            termo.enviado_aluno_em = vinculo.criado_em + timedelta(days=2)
        if etapa == "final":
            assinantes = [
                vinculo.aluno.nome,
                vinculo.bolsa.projeto.coordenador_projeto.usuario.nome,
            ]
            if tipo == TipoTermo.MENOR:
                assinantes.insert(1, f"{perfil.nome_responsavel_legal} (responsável legal)")
            termo.arquivo_assinado.save(
                "termo_compromisso_final.pdf",
                ContentFile(pdf_de_exemplo("Termo de compromisso assinado", assinantes)),
                save=False,
            )
            termo.nome_original_assinado = "termo_compromisso_final.pdf"
            termo.enviado_por = vinculo.bolsa.projeto.coordenador_projeto.usuario
            termo.enviado_em = vinculo.criado_em + timedelta(days=4)
        termo.save()
        return termo

    def frequencias(
        self, vinculo, meses, nao_registrada=None, aguardando_area=None, reaberto=None, ultimo=1
    ):
        """Avaliação mensal por checklist, do mais antigo até `ultimo` meses atrás.

        `nao_registrada`: mês com critério não atendido (pagamento não autorizado).
        `aguardando_area`: mês lançado fora do prazo, aguardando a coordenação de área.
        `reaberto`: mês com um lançamento anulado pela área antes do vigente.
        """
        coordenador = vinculo.bolsa.projeto.coordenador_projeto.usuario
        area = vinculo.bolsa.coordenador_area.usuario
        for atras in range(meses, ultimo - 1, -1):
            if atras == reaberto:
                anulado = self.lancamento(vinculo, coordenador, atras, registrada=False)
                anulado.anulada_em = self.momento(-30 * atras + 12)
                anulado.anulada_por = area
                anulado.motivo_anulacao = "Critério de carga horária marcado por engano."
                anulado.save()
            self.lancamento(
                vinculo,
                coordenador,
                atras,
                registrada=atras != nao_registrada,
                aguardando_area=atras == aguardando_area,
                a_pedido=atras == reaberto,
            )

    def lancamento(
        self, vinculo, coordenador, atras, registrada=True, aguardando_area=False, a_pedido=False
    ):
        lancada_em = self.momento(-30 * atras + (25 if aguardando_area else 8))
        frequencia = Frequencia(
            vinculo=vinculo,
            mes_referencia=self.mes(atras),
            registrada=registrada,
            # Respostas ao formulário padrão da área: carga horária "Não" quando não cumprida.
            respostas=[
                {
                    "pergunta_id": pergunta["id"],
                    "texto": pergunta["texto"],
                    "tipo": pergunta["tipo"],
                    "decide_pagamento": pergunta["decide_pagamento"],
                    "resposta": "NAO" if pergunta["id"] == "horas" and not registrada else "SIM",
                }
                for pergunta in PERGUNTAS_PADRAO
            ],
            observacoes=(
                "Participou das oficinas e entregou o relatório mensal."
                if registrada
                else "Não cumpriu a carga horária em duas semanas do mês, sem justificativa."
            ),
            lancada_por=coordenador,
            fora_do_prazo=aguardando_area or a_pedido,
            solicitada_pela_area=a_pedido,
        )
        if not aguardando_area:
            frequencia.status_pagamento = (
                StatusPagamento.AUTORIZADO if registrada else StatusPagamento.NEGADO
            )
            frequencia.justificativa_pagamento = "" if registrada else frequencia.observacoes
            frequencia.pagamento_decidido_por = coordenador
            frequencia.pagamento_decidido_em = lancada_em
        frequencia.save()
        return datar(frequencia, lancada_em=lancada_em)

    def relatorio(self, vinculo, situacao, justificativa=""):
        coordenador = vinculo.bolsa.projeto.coordenador_projeto.usuario
        relatorio = RelatorioFinal(
            vinculo=vinculo,
            solicitado_por=coordenador,
            situacao=situacao,
            justificativa=justificativa,
        )
        if situacao != SituacaoRelatorio.SOLICITADO:
            relatorio.arquivo.save(
                "relatorio_final.pdf",
                ContentFile(pdf_de_exemplo("Relatório final", [vinculo.aluno.nome])),
                save=False,
            )
            relatorio.nome_original = "relatorio_final.pdf"
            relatorio.enviado_em = self.momento(-3)
        if situacao in (SituacaoRelatorio.APROVADO, SituacaoRelatorio.REPROVADO):
            relatorio.avaliado_por = coordenador
            relatorio.avaliado_em = self.momento(-1)
        relatorio.save()
        return datar(relatorio, solicitado_em=self.momento(-12))

    # Cenários --------------------------------------------------------------------------

    def edital_inscricoes_abertas(self):
        """Inscrições abertas: bolsas abertas, rascunho, inscrições enviadas e solicitações."""
        edital = self.e_abertas
        b1 = self.bolsa(self.p_robotica, edital, "EXTENSAO", "BICT", 12, StatusBolsa.ABERTA, 2)
        b2 = self.bolsa(self.p_acessibilidade, edital, "PESQUISA", "BIDTI", 16, StatusBolsa.ABERTA)
        self.inscricao(b1, "aluno-carla", StatusInscricao.RASCUNHO, -1)
        self.inscricao(b1, "aluno-diego", StatusInscricao.PENDENTE, -2)
        self.inscricao(b1, "aluno-joao", StatusInscricao.PENDENTE, -1)
        self.inscricao(b2, "aluno-carla", StatusInscricao.PENDENTE, -3)
        self.inscricao(b2, "aluno-henrique", StatusInscricao.PENDENTE, -2)

        # Solicitações para a coordenação de área: uma parada há dias, uma recente.
        parada = self.bolsa(self.p_agua, edital, "PESQUISA", "BICT", 8, StatusBolsa.SOLICITADA)
        datar(parada, data_solicitacao=self.momento(-12))
        # US102: o administrador cobrou a análise da solicitação parada.
        cobranca = RevisaoBolsa.objects.create(
            bolsa=parada,
            tipo=TipoRevisaoBolsa.COBRANCA,
            mensagem="Esta solicitação está parada há mais de uma semana. Pode analisar?",
            solicitada_por=self.admin,
        )
        datar(cobranca, solicitada_em=self.momento(-2))
        registrar_log(
            usuario=self.admin,
            acao=AcaoAuditoria.INTERVENCAO,
            entidade=EntidadeAuditoria.BOLSA,
            entidade_id=parada.pk,
            descricao=f'Cobrou a análise da bolsa do projeto "{parada.projeto.titulo}". '
            f"Mensagem: {cobranca.mensagem}",
        )
        recente = self.bolsa(
            self.p_hortas, edital, "INDISSOCIAVEL", "BAT", 16, StatusBolsa.SOLICITADA
        )
        datar(recente, data_solicitacao=self.momento(-1))
        rejeitada = self.bolsa(
            self.p_acessibilidade,
            edital,
            "ENSINO",
            "BICT",
            8,
            StatusBolsa.REJEITADA,
            justificativa_decisao="A carga horária não é compatível com as atividades descritas.",
        )
        Notificacao.para(self.marcos).erro().titulo("Bolsa rejeitada").mensagem(
            f'A bolsa do projeto "{rejeitada.projeto.titulo}" foi rejeitada. Motivo: '
            f"{rejeitada.justificativa_decisao}"
        ).destino(Destino.PROJETO_PROJETOS).enviar()
        for bolsa in (parada, recente):
            area = self.area["EXTENSAO" if bolsa.tipo == "INDISSOCIAVEL" else bolsa.tipo]
            Notificacao.para(area).aviso().titulo("Nova solicitação de bolsa").mensagem(
                f'O projeto "{bolsa.projeto.titulo}" solicitou uma bolsa.'
            ).destino(Destino.AREA_SOLICITACOES).enviar()

    def edital_homologacao(self):
        """Homologação e recursos: indeferidas, recursos pendente, deferido e indeferido."""
        edital = self.e_homologacao
        bolsa = self.bolsa(self.p_robotica, edital, "EXTENSAO", "BICT", 16, StatusBolsa.ABERTA, 2)
        motivo = "O histórico escolar enviado está ilegível."
        self.inscricao(bolsa, "aluno-henrique", StatusInscricao.HOMOLOGADA, -20)
        self.inscricao(bolsa, "aluno-isabela", StatusInscricao.PENDENTE, -18)
        carla = self.inscricao(bolsa, "aluno-carla", StatusInscricao.INDEFERIDA, -19, motivo)
        felipe = self.inscricao(bolsa, "aluno-felipe", StatusInscricao.INDEFERIDA, -17, motivo)
        # Indeferida ainda sem recurso, com o prazo aberto: "Você pode interpor recurso".
        self.inscricao(bolsa, "aluno-diego", StatusInscricao.INDEFERIDA, -16, motivo)
        gabriela = self.inscricao(
            bolsa, "aluno-gabriela", StatusInscricao.HOMOLOGADA, -16, recusar=None
        )

        def recurso(inscricao, status, julgamento="", dias=-1):
            recurso = Recurso.objects.create(
                inscricao=inscricao,
                etapa=EtapaRecurso.HOMOLOGACAO,
                justificativa="Envio o histórico escolar novamente, agora legível.",
                motivo_contestado=motivo,
                status=status,
                julgado_em=None if status == StatusRecurso.PENDENTE else self.momento(0, 9),
                justificativa_julgamento=julgamento,
                responsavel_julgamento=(None if status == StatusRecurso.PENDENTE else self.juliana),
            )
            anexo = AnexoRecurso(recurso=recurso, nome_original="historico_escolar.pdf")
            anexo.arquivo.save(
                "historico_escolar.pdf",
                ContentFile(pdf_de_exemplo("Histórico escolar", [inscricao.aluno.nome])),
                save=False,
            )
            anexo.save()
            return datar(recurso, criado_em=self.momento(dias))

        recurso(carla, StatusRecurso.PENDENTE)
        recurso(felipe, StatusRecurso.INDEFERIDO, "O novo arquivo continua ilegível.")
        recurso(gabriela, StatusRecurso.DEFERIDO, "Documento legível; inscrição homologada.")
        Notificacao.para(self.u["aluno-felipe"]).erro().titulo("Recurso indeferido").mensagem(
            "Seu recurso foi indeferido. Motivo: O novo arquivo continua ilegível."
        ).destino(Destino.ALUNO_RECURSOS).enviar()
        Notificacao.para(self.u["aluno-gabriela"]).sucesso().titulo("Recurso deferido").mensagem(
            "Seu recurso foi deferido e a inscrição foi homologada."
        ).destino(Destino.ALUNO_RECURSOS).enviar()
        Notificacao.para(self.juliana).aviso().titulo("Novo recurso").mensagem(
            f"{carla.aluno.nome} interpôs recurso contra o indeferimento da inscrição."
        ).destino(Destino.PROJETO_SELECAO).enviar()

    def edital_selecao_e_vinculo_direto(self):
        """Resultado publicado com indicação e desistência; vínculo direto em todos os estados."""
        edital = self.e_selecao
        b7 = self.bolsa(self.p_agua, edital, "PESQUISA", "BICT", 12, StatusBolsa.EM_SELECAO, 2)
        candidatos = {
            "aluno-larissa": (9.5, 9),
            "aluno-diego": (8, 9),
            "aluno-eduarda": (7.5, 7),
            "aluno-felipe": (5, 4.5),
        }
        inscricoes = {}
        for indice, (slug, notas) in enumerate(candidatos.items()):
            inscricoes[slug] = self.inscricao(b7, slug, StatusInscricao.HOMOLOGADA, -60 + indice)
            self.notas(inscricoes[slug], *notas)
        self.publicar(b7, -25)

        larissa = self.indicar(inscricoes["aluno-larissa"], -20, StatusVinculo.AGUARDANDO_TERMO)
        self.termo(larissa, "aluno")
        Notificacao.para(self.juliana).aviso().titulo("Termo aguardando revisão").mensagem(
            "Larissa Cardoso enviou sua parte assinada do Termo de Compromisso."
        ).destino(Destino.PROJETO_BOLSISTAS).enviar()
        DesistenciaVaga.objects.create(
            bolsa=b7,
            inscricao=inscricoes["aluno-diego"],
            motivo="Conseguiu estágio remunerado e não poderá assumir a bolsa.",
            responsavel=self.juliana,
        )
        eduarda = self.indicar(inscricoes["aluno-eduarda"], -6, StatusVinculo.AGUARDANDO_TERMO)
        datar(eduarda, lembrete_termo_em=self.momento(-2))
        Notificacao.para(eduarda.aluno).sucesso().titulo("Indicação como bolsista").mensagem(
            f'Você foi indicada como bolsista do projeto "{b7.projeto.titulo}". Preencha e '
            "assine o termo de compromisso em Minha bolsa para efetivar o vínculo."
        ).destino(Destino.ALUNO_MINHA_BOLSA).enviar()
        b7.status = StatusBolsa.PREENCHIDA
        b7.save(update_fields=["status"])

        # Vínculo direto: recursos encerrados e vagas sobrando.
        b8 = self.bolsa(
            self.p_hortas, edital, "INDISSOCIAVEL", "BICT", 8, StatusBolsa.EM_SELECAO, 6
        )
        joao = self.inscricao(
            b8, "aluno-joao", StatusInscricao.INDEFERIDA, -58, "Comprovante de matrícula vencido."
        )
        recurso = Recurso.objects.create(
            inscricao=joao,
            etapa=EtapaRecurso.HOMOLOGACAO,
            justificativa="Envio o comprovante de matrícula atualizado.",
            motivo_contestado="Comprovante de matrícula vencido.",
        )
        datar(recurso, criado_em=self.momento(-37))
        henrique = self.inscricao(b8, "aluno-henrique", StatusInscricao.HOMOLOGADA, -57)
        self.notas(henrique, 8, 7.5)

        def convite(slug, status, dias, **extra):
            convite = ConviteVinculoDireto.objects.create(
                bolsa=b8,
                aluno=self.u[slug],
                coordenador_solicitante=self.marcos,
                status=status,
                **extra,
            )
            return datar(convite, data_envio_convite=self.momento(dias))

        bruno = convite(
            "aluno-bruno",
            StatusConvite.APROVADO,
            -10,
            termos_aceitos=True,
            data_resposta_aluno=self.momento(-9),
            data_envio_documentos=self.momento(-9),
            data_decisao=self.momento(-7),
            responsavel_decisao=self.marcos,
        )
        self.documentos(bruno, decidido_por=self.marcos)
        self.vinculo(b8, "aluno-bruno", bruno, StatusVinculo.AGUARDANDO_TERMO, dias=-7)
        Notificacao.para(bruno.aluno).sucesso().titulo("Convite aprovado").mensagem(
            f'Sua documentação foi aprovada no projeto "{b8.projeto.titulo}". Preencha e '
            "assine o termo de compromisso em Minha bolsa para efetivar o vínculo."
        ).destino(Destino.ALUNO_MINHA_BOLSA).enviar()

        isabela = convite(
            "aluno-isabela",
            StatusConvite.ENVIADO,
            -6,
            termos_aceitos=True,
            data_resposta_aluno=self.momento(-5),
            data_envio_documentos=self.momento(-2),
        )
        self.documentos(isabela)
        Notificacao.para(self.marcos).aviso().titulo("Documentação enviada").mensagem(
            "Isabela Moura enviou a documentação do convite de vínculo direto."
        ).destino(Destino.PROJETO_CONVITES).enviar()

        convite(
            "aluno-patricia",
            StatusConvite.REJEITADO,
            -30,
            termos_aceitos=True,
            data_resposta_aluno=self.momento(-29),
            data_envio_documentos=self.momento(-28),
            data_decisao=self.momento(-26),
            responsavel_decisao=self.marcos,
            justificativa_rejeicao="A aluna já é bolsista em outro projeto.",
        )
        convite(
            "aluno-carla",
            StatusConvite.PENDENTE,
            -1,
        )
        Notificacao.para(self.u["aluno-carla"]).info().titulo("Novo convite").mensagem(
            f'Você foi convidada para a bolsa do projeto "{b8.projeto.titulo}".'
        ).destino(Destino.ALUNO_CONVITES).enviar()
        convite(
            "aluno-gabriela",
            StatusConvite.RECUSADO,
            -15,
            data_resposta_aluno=self.momento(-14),
        )
        convite(
            "aluno-diego",
            StatusConvite.EM_PREENCHIMENTO,
            -4,
            termos_aceitos=True,
            data_resposta_aluno=self.momento(-3),
        )
        # Reenvio pedido: o coordenador devolveu a documentação com o histórico recusado.
        henrique = convite(
            "aluno-henrique",
            StatusConvite.EM_PREENCHIMENTO,
            -6,
            termos_aceitos=True,
            data_resposta_aluno=self.momento(-5),
            data_envio_documentos=self.momento(-5),
            justificativa_rejeicao=(
                "O histórico escolar está ilegível. Envie uma versão digitalizada com boa "
                "resolução."
            ),
        )
        self.documentos(henrique, recusar="Arquivo ilegível.", decidido_por=self.marcos)
        Notificacao.para(henrique.aluno).aviso().titulo("Documentação devolvida").mensagem(
            f'O coordenador pediu o reenvio de documentos do convite no projeto "{b8.projeto.titulo}".'
        ).destino(Destino.ALUNO_CONVITES).enviar()

    def edital_em_vigencia(self):
        """Bolsistas ativos com frequências, relatórios, desligamentos e vaga cancelada."""
        edital = self.e_vigencia
        b10 = self.bolsa(self.p_robotica, edital, "EXTENSAO", "BICT", 16, StatusBolsa.PREENCHIDA, 2)
        inscricao_ana = self.inscricao(b10, "aluno", StatusInscricao.HOMOLOGADA, -190)
        inscricao_mateus = self.inscricao(b10, "aluno-mateus", StatusInscricao.HOMOLOGADA, -189)
        ana = self.indicar(inscricao_ana, -150)
        mateus = self.indicar(inscricao_mateus, -150)
        for vinculo in (ana, mateus):
            self.termo(vinculo, "final")
        self.frequencias(ana, 5, aguardando_area=1, reaberto=3)
        self.frequencias(mateus, 5, ultimo=2)
        self.relatorio(ana, SituacaoRelatorio.SOLICITADO)
        SolicitacaoFrequencia.objects.create(
            vinculo=mateus,
            mes_referencia=self.mes(1),
            solicitante=self.area["EXTENSAO"],
            mensagem="Falta lançar a frequência do mês passado.",
        )
        pedido = SolicitacaoDesligamento.objects.create(
            vinculo=mateus,
            solicitante=mateus.aluno,
            origem=OrigemDesligamento.ALUNO,
            categoria=MotivoDesligamento.CONCLUSAO_CURSO,
            motivo="Vou mudar de turno e não terei mais horário disponível.",
            declaracao_aceita_em=self.momento(-5),
        )
        # Parado há mais de 3 dias: aparece também em Pendências da área.
        datar(pedido, solicitada_em=self.momento(-5))
        protocolo = protocolo_do_desligamento(pedido)
        registrar_log(
            usuario=mateus.aluno,
            acao=AcaoAuditoria.CRIACAO,
            entidade=EntidadeAuditoria.DESLIGAMENTO,
            entidade_id=pedido.pk,
            descricao=f"Pedido de desligamento {protocolo} de Mateus Freitas.",
        )
        Notificacao.para(self.juliana).aviso().titulo("Pedido de desligamento").mensagem(
            f"Mateus Freitas pediu desligamento da bolsa (protocolo {protocolo}). Confirme o "
            "desligamento em Meus bolsistas."
        ).destino(Destino.PROJETO_BOLSISTAS).enviar()

        b11 = self.bolsa(self.p_agua, edital, "PESQUISA", "BICT", 12, StatusBolsa.PREENCHIDA, 2)
        inscricao_natalia = self.inscricao(b11, "aluno-natalia", StatusInscricao.HOMOLOGADA, -188)
        inscricao_felipe = self.inscricao(b11, "aluno-felipe", StatusInscricao.HOMOLOGADA, -187)
        natalia = self.indicar(inscricao_natalia, -150)
        self.termo(natalia, "final")
        self.frequencias(natalia, 5, nao_registrada=4)
        self.relatorio(natalia, SituacaoRelatorio.AGUARDANDO_AVALIACAO)
        felipe = self.indicar(inscricao_felipe, -150)
        self.termo(felipe, "final")
        self.frequencias(felipe, 5, ultimo=2)
        # Encerramento em andamento (#575): termo enviado pelo bolsista, relatório final
        # solicitado e o documento de cancelamento aguardando a área.
        processo = self.desligar(felipe, -60, "Abandonou as atividades do projeto.")
        self.relatorio(felipe, SituacaoRelatorio.SOLICITADO)
        self.termo_desligamento(processo, final=False)
        self.cancelamento(
            processo,
            "O projeto foi reduzido e não precisará mais da segunda vaga.",
            dias=-2,
        )

        # Vigência própria (exceção) já vencida: o coordenador precisa finalizar.
        b12 = self.bolsa(
            self.p_hortas,
            edital,
            "INDISSOCIAVEL",
            "BAT",
            16,
            StatusBolsa.PREENCHIDA,
            data_fim_vigencia=self.dia(-10),
        )
        otavio = self.indicar(
            self.inscricao(b12, "aluno-otavio", StatusInscricao.HOMOLOGADA, -186), -150
        )
        self.termo(otavio, "final")
        self.frequencias(otavio, 5)
        self.relatorio(otavio, SituacaoRelatorio.APROVADO)

        b13 = self.bolsa(
            self.p_acessibilidade, edital, "PESQUISA", "BIDTI", 8, StatusBolsa.PREENCHIDA
        )
        patricia = self.indicar(
            self.inscricao(b13, "aluno-patricia", StatusInscricao.HOMOLOGADA, -185), -150
        )
        self.termo(patricia, "final")
        self.frequencias(patricia, 5)
        self.relatorio(
            patricia,
            SituacaoRelatorio.REPROVADO,
            "Faltou descrever os resultados dos testes com usuários.",
        )

        # Bolsa cancelada: a única vaga foi cancelada depois do desligamento.
        b15 = self.bolsa(
            self.p_acessibilidade, edital, "PESQUISA", "BICT", 8, StatusBolsa.CANCELADA
        )
        joao = self.indicar(
            self.inscricao(b15, "aluno-joao", StatusInscricao.HOMOLOGADA, -184), -150
        )
        self.termo(joao, "final")
        self.frequencias(joao, 5, ultimo=3)
        processo = self.desligar(joao, -90, "Concluiu o curso e deixou a instituição.")
        self.relatorio(joao, SituacaoRelatorio.APROVADO)
        self.termo_desligamento(processo, final=True)
        justificativa = "Não há mais estudantes com o perfil necessário."
        self.cancelamento(processo, justificativa, dias=-80, aprovado_por=self.area["PESQUISA"])
        CancelamentoVaga.objects.create(
            vinculo=joao,
            solicitado_por=self.marcos,
            justificativa=justificativa,
            ciencia_area_em=self.momento(-79),
        )

    def desligar(self, vinculo, dias, motivo):
        coordenador = vinculo.bolsa.projeto.coordenador_projeto.usuario
        vinculo.status = StatusVinculo.DESLIGADO
        vinculo.save(update_fields=["status"])
        datar(vinculo, desligado_em=self.momento(dias))
        pedido = SolicitacaoDesligamento.objects.create(
            vinculo=vinculo,
            solicitante=coordenador,
            origem=OrigemDesligamento.COORDENADOR_PROJETO,
            motivo=motivo,
            status=StatusSolicitacaoDesligamento.APROVADA,
            decidido_por=coordenador,
            decidida_em=self.momento(dias),
            notificada_area_em=self.momento(dias),
        )
        # O registro é do mesmo dia do desligamento (o protocolo usa essa data).
        datar(pedido, solicitada_em=self.momento(dias))
        processo = ProcessoDesligamento.objects.create(solicitacao=pedido)
        return datar(processo, criado_em=self.momento(dias))

    def termo_desligamento(self, processo, final):
        """Termo de desligamento enviado pelo bolsista e, se `final`, o termo final."""
        vinculo = processo.solicitacao.vinculo
        processo.termo_aluno.save(
            "termo_desligamento_assinado.pdf",
            ContentFile(pdf_de_exemplo("Termo de desligamento assinado", [vinculo.aluno.nome])),
            save=False,
        )
        processo.nome_original_termo_aluno = "termo_desligamento_assinado.pdf"
        processo.termo_enviado_em = self.momento(-3)
        if final:
            coordenador = vinculo.bolsa.projeto.coordenador_projeto.usuario
            processo.termo_final.save(
                "termo_desligamento_final.pdf",
                ContentFile(
                    pdf_de_exemplo("Termo de desligamento", [vinculo.aluno.nome, coordenador.nome])
                ),
                save=False,
            )
            processo.nome_original_termo_final = "termo_desligamento_final.pdf"
            processo.termo_finalizado_em = self.momento(-2)
            processo.termo_finalizado_por = coordenador
        processo.save()

    def cancelamento(self, processo, justificativa, dias, aprovado_por=None):
        """Destino da vaga: não seguir com a bolsa, com o documento de cancelamento."""
        coordenador = processo.solicitacao.vinculo.bolsa.projeto.coordenador_projeto.usuario
        processo.destino = DestinoVaga.CANCELAR
        processo.destino_definido_em = self.momento(dias)
        processo.destino_definido_por = coordenador
        processo.save()
        documento = DocumentoCancelamento.objects.create(
            processo=processo,
            justificativa=justificativa,
            solicitado_por=coordenador,
            status=StatusCancelamento.APROVADO if aprovado_por else StatusCancelamento.PENDENTE,
            decidido_por=aprovado_por,
            decidido_em=self.momento(dias + 1) if aprovado_por else None,
        )
        return datar(documento, solicitado_em=self.momento(dias))

    def modelos_termo_desligamento(self):
        """Modelo do termo de desligamento de cada edital (#575)."""
        for edital in Edital.objects.all():
            edital.modelo_termo_desligamento.save(
                "modelo_termo_desligamento.pdf",
                ContentFile(
                    pdf_de_exemplo(
                        "Termo de desligamento",
                        [f"Edital {edital.ano_codigo}", "Assinaturas: bolsista e coordenador"],
                    )
                ),
                save=False,
            )
            edital.nome_original_modelo_termo_desligamento = "modelo_termo_desligamento.pdf"
            edital.save()

    def edital_encerrado(self):
        """Bolsa encerrada e finalizada, com ciência da área: histórico da Ana."""
        bolsa = self.bolsa(
            self.p_agua,
            self.e_encerrado,
            "PESQUISA",
            "BICT",
            12,
            StatusBolsa.ENCERRADA,
            finalizada_em=self.momento(-140),
            finalizada_por=self.juliana,
            ciencia_finalizacao_em=self.momento(-138),
            ciencia_finalizacao_por=self.area["PESQUISA"],
        )
        vinculo = self.indicar(
            self.inscricao(bolsa, "aluno", StatusInscricao.HOMOLOGADA, -545), -500
        )
        self.termo(vinculo, "final")
        relatorio = self.relatorio(vinculo, SituacaoRelatorio.APROVADO)
        datar(relatorio, solicitado_em=self.momento(-170))

    def notificacoes_extras(self):
        """Avisos lidos e não lidos para cada perfil, e a auditoria das ações principais."""
        Notificacao.para(self.admin).info().titulo("Edital publicado").mensagem(
            f"O edital {self.e_abertas.ano_codigo} foi publicado."
        ).destino(Destino.ADMIN_AUDITORIA).enviar()
        Notificacao.para(self.u["aluno"]).sucesso().titulo("Pagamento autorizado").mensagem(
            "O pagamento do mês passado foi autorizado."
        ).destino(Destino.ALUNO_FREQUENCIA).enviar()
        Notificacao.para(self.area["EXTENSAO"]).aviso().titulo("Frequência pendente").mensagem(
            "Há frequências do mês passado aguardando a sua decisão de pagamento."
        ).destino(Destino.AREA_FREQUENCIAS).enviar()

        # Metade das notificações mais antigas fica como lida.
        from notificacoes.models import Notificacao as Modelo

        for indice, notificacao in enumerate(Modelo.objects.order_by("id")):
            datar(notificacao, criada_em=self.agora - timedelta(hours=6 * (indice % 9)))
            if indice % 2:
                datar(notificacao, lida_em=self.agora)

        for edital in (self.e_abertas, self.e_homologacao, self.e_selecao, self.e_vigencia):
            registrar_log(
                usuario=self.admin,
                acao=AcaoAuditoria.PUBLICACAO,
                entidade=EntidadeAuditoria.EDITAL,
                entidade_id=edital.pk,
                descricao=f"Edital {edital.ano_codigo} publicado.",
            )
        # Decisões da área sobre as bolsas (Histórico de decisões em Solicitações).
        for bolsa in Bolsa.objects.exclude(status=StatusBolsa.SOLICITADA).order_by("id"):
            area = self.area["EXTENSAO" if bolsa.tipo == "INDISSOCIAVEL" else bolsa.tipo]
            rejeitada = bolsa.status == StatusBolsa.REJEITADA
            descricao = f'Bolsa do projeto "{bolsa.projeto.titulo}" ' + (
                f"rejeitada. Justificativa: {bolsa.justificativa_decisao}"
                if rejeitada
                else "aprovada."
            )
            registrar_log(
                usuario=area,
                acao=AcaoAuditoria.REJEICAO if rejeitada else AcaoAuditoria.APROVACAO,
                entidade=EntidadeAuditoria.BOLSA,
                entidade_id=bolsa.pk,
                descricao=descricao,
            )

        # Espalha a auditoria pelos últimos dias, do mais antigo ao mais recente.
        from auditoria.models import LogAuditoria

        logs = list(LogAuditoria.objects.order_by("id"))
        for indice, log in enumerate(logs):
            datar(log, data_hora=self.agora - timedelta(hours=7 * (len(logs) - indice)))
