from django.db import IntegrityError, transaction
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Usuario
from accounts.permissions import IsAdministrador, IsAluno, IsCoordenadorProjeto
from auditoria.models import AcaoAuditoria, EntidadeAuditoria
from auditoria.services import justificativa_obrigatoria, registrar_intervencao, registrar_log
from bolsas.models import Bolsa, StatusBolsa
from bolsas.serializers import BolsaSerializer
from editais.models import Edital
from notificacoes.services import Destino, Notificacao, coordenador_do_projeto

from .comprovantes import (
    pdf_do_comprovante,
    pdf_do_comprovante_recurso,
    protocolo_da_inscricao,
    protocolo_do_recurso,
)
from .models import (
    AnexoRecurso,
    Documento,
    EtapaRecurso,
    Inscricao,
    Recurso,
    StatusInscricao,
    StatusRecurso,
    TipoDocumento,
    motivo_documentos_nao_aprovados,
)
from .serializers import (
    CandidatoDetalheSerializer,
    CandidatoSerializer,
    DecisaoDocumentoSerializer,
    DocumentoSerializer,
    EdicaoRecursoSerializer,
    EnvioRecursoSerializer,
    IndeferimentoSerializer,
    InscricaoAdministradorSerializer,
    InscricaoSerializer,
    JulgamentoRecursoSerializer,
    RecursoSerializer,
)

DOCUMENTOS_OBRIGATORIOS = {TipoDocumento.HISTORICO_ESCOLAR, TipoDocumento.COMPROVANTE_MATRICULA}
MAX_DOCUMENTOS_ADICIONAIS = 5


def _garantir_editavel(inscricao):
    if inscricao.status == StatusInscricao.CANCELADA:
        raise ValidationError({"detail": "Esta inscrição foi cancelada."})

    if inscricao.status not in (StatusInscricao.RASCUNHO, StatusInscricao.PENDENTE):
        raise ValidationError({"detail": "Uma inscrição já analisada não pode ser alterada."})

    if inscricao.bolsa.edital.inscricoes_encerradas():
        raise ValidationError({"detail": "O prazo de inscrição deste edital já foi encerrado."})


class InscricaoListCreateView(generics.ListCreateAPIView):
    serializer_class = InscricaoSerializer
    permission_classes = [IsAuthenticated, IsAluno]

    def get_queryset(self):
        return (
            Inscricao.objects.select_related(
                "aluno__perfil_aluno", "bolsa__projeto", "bolsa__edital"
            )
            .prefetch_related("documentos", "recursos")
            .filter(aluno=self.request.user)
        )

    def perform_create(self, serializer):
        serializer.save(aluno=self.request.user, status=StatusInscricao.RASCUNHO)


class InscricaoDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = InscricaoSerializer
    permission_classes = [IsAuthenticated, IsAluno]

    def get_queryset(self):
        return (
            Inscricao.objects.select_related(
                "aluno__perfil_aluno", "bolsa__projeto", "bolsa__edital"
            )
            .prefetch_related("documentos", "recursos")
            .filter(aluno=self.request.user)
        )

    @transaction.atomic
    def perform_update(self, serializer):
        inscricao = get_object_or_404(
            Inscricao.objects.select_for_update(),
            pk=serializer.instance.pk,
            aluno=self.request.user,
        )
        _garantir_editavel(inscricao)
        serializer.instance = inscricao
        serializer.save()

    def perform_destroy(self, instance):
        if instance.status != StatusInscricao.RASCUNHO:
            raise ValidationError(
                {"detail": "Só é possível excluir uma inscrição enquanto ela é um rascunho."}
            )
        instance.delete()


class EnviarInscricaoView(APIView):
    permission_classes = [IsAuthenticated, IsAluno]

    @transaction.atomic
    def post(self, request, pk):
        inscricao = get_object_or_404(
            Inscricao.objects.select_for_update(), pk=pk, aluno=request.user
        )

        if inscricao.status != StatusInscricao.RASCUNHO:
            raise ValidationError(
                {"detail": "Só é possível enviar uma inscrição que está em rascunho."}
            )

        _garantir_editavel(inscricao)

        if not inscricao.termos_aceitos:
            raise ValidationError(
                {"detail": "É preciso aceitar os termos do edital antes de enviar."}
            )

        tipos_enviados = set(inscricao.documentos.values_list("tipo", flat=True))
        faltando = DOCUMENTOS_OBRIGATORIOS - tipos_enviados
        if faltando:
            nomes = ", ".join(TipoDocumento(t).label for t in faltando)
            raise ValidationError({"detail": f"Documentos obrigatórios pendentes: {nomes}."})

        inscricao.status = StatusInscricao.PENDENTE
        inscricao.data_envio = timezone.now()
        inscricao.save(update_fields=["status", "data_envio"])

        bolsa = inscricao.bolsa
        Notificacao.para(coordenador_do_projeto(bolsa)).info().titulo("Nova inscrição").mensagem(
            f'{request.user.nome} se inscreveu na bolsa do projeto "{bolsa.projeto.titulo}".'
        ).destino(Destino.PROJETO_SELECAO).enviar()

        return Response(InscricaoSerializer(inscricao, context={"request": request}).data)


class CancelarInscricaoView(APIView):
    permission_classes = [IsAuthenticated, IsAluno]

    @transaction.atomic
    def post(self, request, pk):
        inscricao = get_object_or_404(
            Inscricao.objects.select_for_update(), pk=pk, aluno=request.user
        )

        if inscricao.status != StatusInscricao.PENDENTE:
            raise ValidationError({"detail": 'Só é possível cancelar uma inscrição "Pendente".'})

        if inscricao.bolsa.edital.inscricoes_encerradas():
            raise ValidationError({"detail": "O prazo de inscrição deste edital já foi encerrado."})

        inscricao.status = StatusInscricao.CANCELADA
        inscricao.data_cancelamento = timezone.now()
        inscricao.save(update_fields=["status", "data_cancelamento"])

        return Response(InscricaoSerializer(inscricao, context={"request": request}).data)


class DocumentoListCreateView(generics.ListCreateAPIView):
    serializer_class = DocumentoSerializer
    permission_classes = [IsAuthenticated, IsAluno]
    parser_classes = [MultiPartParser, FormParser]

    def _inscricao(self):
        return get_object_or_404(Inscricao, pk=self.kwargs["inscricao_pk"], aluno=self.request.user)

    def get_queryset(self):
        return Documento.objects.filter(inscricao=self._inscricao())

    @transaction.atomic
    def perform_create(self, serializer):
        inscricao = get_object_or_404(
            Inscricao.objects.select_for_update(),
            pk=self.kwargs["inscricao_pk"],
            aluno=self.request.user,
        )
        _garantir_editavel(inscricao)

        tipo = serializer.validated_data.get("tipo")
        if tipo == TipoDocumento.ADICIONAL:
            qtd_adicionais = inscricao.documentos.filter(tipo=TipoDocumento.ADICIONAL).count()
            if qtd_adicionais >= MAX_DOCUMENTOS_ADICIONAIS:
                raise ValidationError(
                    {
                        "detail": f"No máximo {MAX_DOCUMENTOS_ADICIONAIS} documentos "
                        "adicionais por inscrição."
                    }
                )
        elif inscricao.documentos.filter(tipo=tipo).exists():
            raise ValidationError(
                {"tipo": ["Já existe um documento desse tipo para esta inscrição."]}
            )

        arquivo = serializer.validated_data["arquivo"]
        serializer.save(inscricao=inscricao, nome_original=arquivo.name)


class DocumentoDeleteView(generics.DestroyAPIView):
    permission_classes = [IsAuthenticated, IsAluno]

    def get_queryset(self):
        return Documento.objects.filter(inscricao__aluno=self.request.user)

    @transaction.atomic
    def perform_destroy(self, instance):
        inscricao = get_object_or_404(
            Inscricao.objects.select_for_update(), pk=instance.inscricao_id, aluno=self.request.user
        )
        _garantir_editavel(inscricao)
        instance.delete()


class CandidatoListView(generics.ListAPIView):
    serializer_class = CandidatoSerializer
    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]

    def get_queryset(self):
        bolsa = get_object_or_404(
            Bolsa,
            pk=self.kwargs["bolsa_pk"],
            projeto__coordenador_projeto__usuario=self.request.user,
        )

        return (
            Inscricao.objects.filter(
                bolsa=bolsa,
                data_envio__isnull=False,
            )
            .exclude(
                status__in=[
                    StatusInscricao.RASCUNHO,
                    StatusInscricao.CANCELADA,
                ]
            )
            .select_related("aluno__perfil_aluno")
            .prefetch_related("documentos")
            .order_by("data_envio", "id")
        )


def _candidatos_do_coordenador(usuario):
    return Inscricao.objects.filter(
        bolsa__projeto__coordenador_projeto__usuario=usuario,
        data_envio__isnull=False,
    ).exclude(status__in=[StatusInscricao.RASCUNHO, StatusInscricao.CANCELADA])


class CandidatoDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]
    serializer_class = CandidatoDetalheSerializer

    def get_queryset(self):
        return (
            _candidatos_do_coordenador(self.request.user)
            .select_related("aluno__perfil_aluno")
            .prefetch_related("documentos")
        )


def _garantir_em_analise(inscricao):
    """Condições para o coordenador decidir sobre a inscrição ou sobre os documentos dela."""
    if inscricao.status != StatusInscricao.PENDENTE or not inscricao.data_envio:
        raise ValidationError(
            {"detail": "Somente inscrições enviadas e pendentes podem ser analisadas."}
        )
    if inscricao.bolsa.status not in (StatusBolsa.ABERTA, StatusBolsa.EM_SELECAO):
        raise ValidationError({"detail": "Esta bolsa não está disponível para homologação."})
    if inscricao.bolsa.edital.status != Edital.Status.EM_VIGOR:
        raise ValidationError(
            {"detail": "O edital precisa estar em vigor para analisar inscrições."}
        )

    if not inscricao.bolsa.edital.inscricoes_encerradas():
        raise ValidationError(
            {
                "detail": "A homologação e o indeferimento só são permitidos após o encerramento das inscrições."
            }
        )


class DecisaoInscricaoView(APIView):
    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]
    decisao = None

    @transaction.atomic
    def post(self, request, pk):
        inscricao = get_object_or_404(
            Inscricao.objects.select_for_update(),
            pk=pk,
            bolsa__projeto__coordenador_projeto__usuario=request.user,
        )
        _garantir_em_analise(inscricao)

        justificativa = ""
        if self.decisao == StatusInscricao.INDEFERIDA:
            serializer = IndeferimentoSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            justificativa = serializer.validated_data["justificativa"]
        else:
            enviados = set(inscricao.documentos.values_list("tipo", flat=True))
            if not DOCUMENTOS_OBRIGATORIOS.issubset(enviados):
                raise ValidationError(
                    {"detail": "Não é possível homologar: faltam documentos obrigatórios."}
                )
            bloqueio = motivo_documentos_nao_aprovados(inscricao.documentos.all())
            if bloqueio:
                raise ValidationError({"detail": f"Não é possível homologar. {bloqueio}"})

        inscricao.status = self.decisao
        inscricao.justificativa_indeferimento = justificativa
        inscricao.responsavel_decisao = request.user
        inscricao.data_decisao = timezone.now()
        inscricao.save(
            update_fields=[
                "status",
                "justificativa_indeferimento",
                "responsavel_decisao",
                "data_decisao",
            ]
        )
        mensagem = f'Sua inscrição no projeto "{inscricao.bolsa.projeto.titulo}" foi {inscricao.get_status_display().lower()}.'
        if justificativa:
            mensagem += f" Motivo: {justificativa}"
        homologada = self.decisao == StatusInscricao.HOMOLOGADA
        aviso = Notificacao.para(inscricao.aluno)
        aviso = aviso.sucesso() if homologada else aviso.erro()
        aviso.titulo("Inscrição homologada" if homologada else "Inscrição indeferida").mensagem(
            mensagem
        ).destino(Destino.ALUNO_INSCRICOES).enviar()
        return Response(CandidatoDetalheSerializer(inscricao, context={"request": request}).data)


class HomologarInscricaoView(DecisaoInscricaoView):
    decisao = StatusInscricao.HOMOLOGADA


class IndeferirInscricaoView(DecisaoInscricaoView):
    decisao = StatusInscricao.INDEFERIDA


class DecidirDocumentoView(APIView):
    """Aprova ou recusa um documento da inscrição; a decisão pode mudar enquanto a
    inscrição está em análise. Os documentos do convite seguem o mesmo fluxo em
    vinculo_direto.DecidirDocumentoConviteView."""

    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]

    @transaction.atomic
    def post(self, request, pk):
        documento = get_object_or_404(
            Documento,
            pk=pk,
            inscricao__bolsa__projeto__coordenador_projeto__usuario=request.user,
        )
        inscricao = Inscricao.objects.select_for_update().get(pk=documento.inscricao_id)
        _garantir_em_analise(inscricao)

        serializer = DecisaoDocumentoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        documento.decidir(**serializer.validated_data, usuario=request.user)
        return Response(CandidatoDetalheSerializer(inscricao, context={"request": request}).data)


class ComprovanteInscricaoView(APIView):
    """PDF do comprovante de inscrição (US91), só para o aluno dono e depois do envio."""

    permission_classes = [IsAuthenticated, IsAluno]

    def get(self, request, pk):
        inscricao = get_object_or_404(
            Inscricao.objects.select_related(
                "aluno__perfil_aluno", "bolsa__projeto", "bolsa__edital"
            ).prefetch_related("documentos"),
            pk=pk,
            aluno=request.user,
            data_envio__isnull=False,
        )
        resposta = HttpResponse(pdf_do_comprovante(inscricao), content_type="application/pdf")
        nome = f"comprovante-{protocolo_da_inscricao(inscricao)}.pdf"
        resposta["Content-Disposition"] = f'attachment; filename="{nome}"'
        return resposta


class ComprovanteRecursoView(APIView):
    """PDF do comprovante de recurso, só para o aluno que interpôs."""

    permission_classes = [IsAuthenticated, IsAluno]

    def get(self, request, pk):
        recurso = get_object_or_404(
            Recurso.objects.select_related(
                "inscricao__aluno__perfil_aluno", "inscricao__bolsa__projeto"
            ).prefetch_related("anexos"),
            pk=pk,
            inscricao__aluno=request.user,
        )
        resposta = HttpResponse(pdf_do_comprovante_recurso(recurso), content_type="application/pdf")
        nome = f"comprovante-{protocolo_do_recurso(recurso)}.pdf"
        resposta["Content-Disposition"] = f'attachment; filename="{nome}"'
        return resposta


class DocumentoArquivoView(APIView):
    permission_classes = [IsAuthenticated, IsAluno | IsCoordenadorProjeto | IsAdministrador]

    def get(self, request, pk):
        documentos = Documento.objects.all()
        if request.user.role == Usuario.Role.ALUNO:
            documentos = documentos.filter(inscricao__aluno=request.user)
        elif request.user.role == Usuario.Role.ADMINISTRADOR:
            documentos = documentos.filter(inscricao__data_envio__isnull=False)
        else:
            documentos = documentos.filter(inscricao__in=_candidatos_do_coordenador(request.user))
        documento = get_object_or_404(documentos, pk=pk)
        try:
            arquivo = documento.arquivo.open("rb")
        except (FileNotFoundError, OSError):
            raise Http404("Arquivo não encontrado.") from None
        return FileResponse(
            arquivo, as_attachment=True, filename=documento.nome_original or "documento"
        )


def inscricoes_acessiveis(usuario):
    if usuario.role == Usuario.Role.ALUNO:
        return Inscricao.objects.filter(aluno=usuario)
    return Inscricao.objects.filter(
        bolsa__projeto__coordenador_projeto__usuario=usuario, data_envio__isnull=False
    ).exclude(status__in=[StatusInscricao.RASCUNHO, StatusInscricao.CANCELADA])


def motivo_bloqueio_recurso(inscricao):
    if inscricao.status != StatusInscricao.INDEFERIDA or not inscricao.data_envio:
        return "Somente inscrições enviadas e indeferidas podem receber recurso de homologação."
    edital = inscricao.bolsa.edital
    if edital.status != Edital.Status.EM_VIGOR or inscricao.bolsa.status not in [
        StatusBolsa.ABERTA,
        StatusBolsa.EM_SELECAO,
    ]:
        return "O edital ou a bolsa não está disponível para receber recursos."
    if edital.recursos_homologacao_encerrados():
        return "O período de interpor recursos encerrou."
    if not edital.janela_recurso_homologacao_aberta():
        return "O período de recursos da homologação não está aberto."
    if inscricao.recursos.filter(
        etapa=EtapaRecurso.HOMOLOGACAO, status=StatusRecurso.PENDENTE
    ).exists():
        return "Aguarde o julgamento do recurso pendente antes de enviar outro."
    return ""


def resposta_recursos(inscricao, request):
    bloqueio = motivo_bloqueio_recurso(inscricao)
    edital = inscricao.bolsa.edital
    return {
        "inscricao": CandidatoDetalheSerializer(inscricao, context={"request": request}).data,
        "recursos": RecursoSerializer(
            inscricao.recursos.filter(etapa=EtapaRecurso.HOMOLOGACAO).prefetch_related("anexos"),
            many=True,
            context={"request": request},
        ).data,
        "inicio": edital.data_recurso_homologacao_inicio,
        "fim": edital.data_recurso_homologacao_fim,
        "pode_enviar": not bloqueio and request.user.role == Usuario.Role.ALUNO,
        "motivo_bloqueio": bloqueio,
    }


def salvar_anexos_recurso(recurso, anexos, arquivos_salvos):
    for arquivo in anexos:
        anexo = AnexoRecurso(recurso=recurso, nome_original=arquivo.name)
        anexo.arquivo.save(arquivo.name, arquivo, save=False)
        arquivos_salvos.append((anexo.arquivo.storage, anexo.arquivo.name))
        anexo.save()


class RecursosInscricaoView(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        return (
            [IsAuthenticated(), IsAluno()]
            if self.request.method == "POST"
            else [IsAuthenticated(), (IsAluno | IsCoordenadorProjeto)()]
        )

    def get(self, request, inscricao_pk):
        inscricao = get_object_or_404(
            inscricoes_acessiveis(request.user)
            .select_related("aluno", "bolsa__edital")
            .prefetch_related("documentos"),
            pk=inscricao_pk,
        )
        return Response(resposta_recursos(inscricao, request))

    def post(self, request, inscricao_pk):
        arquivos_salvos = []
        try:
            with transaction.atomic():
                inscricao = get_object_or_404(
                    Inscricao.objects.select_for_update(), pk=inscricao_pk, aluno=request.user
                )
                bloqueio = motivo_bloqueio_recurso(inscricao)
                if bloqueio:
                    raise ValidationError({"detail": bloqueio})
                serializer = EnvioRecursoSerializer(
                    data={
                        "justificativa": request.data.get("justificativa"),
                        "anexos": request.FILES.getlist("anexos"),
                    }
                )
                serializer.is_valid(raise_exception=True)
                recurso = Recurso.objects.create(
                    inscricao=inscricao,
                    justificativa=serializer.validated_data["justificativa"],
                    motivo_contestado=inscricao.justificativa_indeferimento,
                )
                salvar_anexos_recurso(recurso, serializer.validated_data["anexos"], arquivos_salvos)
                bolsa = inscricao.bolsa
                Notificacao.para(coordenador_do_projeto(bolsa)).aviso().titulo(
                    "Novo recurso de homologação"
                ).mensagem(
                    f"{request.user.nome} enviou um recurso contra o indeferimento da "
                    f'inscrição na bolsa do projeto "{bolsa.projeto.titulo}".'
                ).destino(Destino.PROJETO_SELECAO).enviar()
                resultado = resposta_recursos(inscricao, request)
            return Response(resultado, status=201)
        except Exception as exc:
            # Arquivos não participam do rollback da transação do banco.
            for storage, nome in arquivos_salvos:
                storage.delete(nome)
            if isinstance(exc, IntegrityError):
                raise ValidationError(
                    {"detail": "Já existe um recurso pendente para esta inscrição e etapa."}
                ) from exc
            raise


class EditarRecursoView(APIView):
    permission_classes = [IsAuthenticated, IsAluno]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def patch(self, request, pk):
        arquivos_salvos = []
        try:
            with transaction.atomic():
                referencia = get_object_or_404(Recurso, pk=pk, inscricao__aluno=request.user)
                inscricao = get_object_or_404(
                    Inscricao.objects.select_for_update(),
                    pk=referencia.inscricao_id,
                    aluno=request.user,
                )
                recurso = get_object_or_404(
                    Recurso.objects.select_for_update(), pk=pk, inscricao=inscricao
                )
                if not recurso.pode_editar():
                    raise ValidationError(
                        {
                            "detail": "O recurso só pode ser editado dentro do prazo e antes do julgamento."
                        }
                    )
                dados = request.data
                if hasattr(dados, "getlist"):
                    dados = {
                        "justificativa": dados.get("justificativa"),
                        "anexos": request.FILES.getlist("anexos"),
                        "remover_anexos": dados.getlist("remover_anexos"),
                    }
                serializer = EdicaoRecursoSerializer(recurso, data=dados)
                serializer.is_valid(raise_exception=True)
                dados = serializer.validated_data
                texto_alterado = dados["justificativa"] != recurso.justificativa
                removidos = list(
                    recurso.anexos.filter(pk__in=dados["remover_anexos"]).values_list(
                        "nome_original", flat=True
                    )
                )
                recurso.justificativa = dados["justificativa"]
                recurso.editado_em = timezone.now()
                recurso.save(update_fields=["justificativa", "editado_em"])
                recurso.anexos.filter(pk__in=dados["remover_anexos"]).delete()
                salvar_anexos_recurso(recurso, dados["anexos"], arquivos_salvos)

                mudancas = []
                if texto_alterado:
                    mudancas.append("argumentos alterados")
                if dados["anexos"]:
                    nomes = ", ".join(arquivo.name for arquivo in dados["anexos"])
                    mudancas.append(f"anexos incluídos: {nomes}")
                if removidos:
                    mudancas.append(f"anexos removidos: {', '.join(removidos)}")
                resumo = "; ".join(mudancas) or "sem alterações de conteúdo"
                protocolo = protocolo_do_recurso(recurso)
                registrar_log(
                    usuario=request.user,
                    acao=AcaoAuditoria.ATUALIZACAO,
                    entidade=EntidadeAuditoria.INSCRICAO,
                    entidade_id=inscricao.pk,
                    descricao=f"Recurso {protocolo} editado pelo aluno ({resumo}).",
                )
                bolsa = inscricao.bolsa
                Notificacao.para(coordenador_do_projeto(bolsa)).aviso().titulo(
                    "Recurso de homologação editado"
                ).mensagem(
                    f"{request.user.nome} editou o recurso {protocolo} da bolsa do projeto "
                    f'"{bolsa.projeto.titulo}" ({resumo}). Revise antes de julgar.'
                ).destino(Destino.PROJETO_SELECAO).enviar()
                resultado = RecursoSerializer(recurso, context={"request": request}).data
            return Response(resultado)
        except Exception:
            for storage, nome in arquivos_salvos:
                storage.delete(nome)
            raise


class JulgarRecursoView(APIView):
    permission_classes = [IsAuthenticated, IsCoordenadorProjeto]

    @transaction.atomic
    def post(self, request, pk):
        referencia = get_object_or_404(
            Recurso, pk=pk, inscricao__bolsa__projeto__coordenador_projeto__usuario=request.user
        )
        inscricao = get_object_or_404(
            Inscricao.objects.select_for_update(),
            pk=referencia.inscricao_id,
            bolsa__projeto__coordenador_projeto__usuario=request.user,
        )
        recurso = get_object_or_404(Recurso.objects.select_for_update(), pk=pk)
        if recurso.etapa != EtapaRecurso.HOMOLOGACAO or recurso.status != StatusRecurso.PENDENTE:
            raise ValidationError(
                {
                    "detail": "Somente recursos pendentes de homologação podem ser julgados nesta ação."
                }
            )
        if inscricao.status not in [StatusInscricao.INDEFERIDA, StatusInscricao.HOMOLOGADA]:
            raise ValidationError(
                {"detail": "Esta inscrição não está disponível para julgamento de recurso."}
            )
        if (
            inscricao.bolsa.edital.status != Edital.Status.EM_VIGOR
            or inscricao.bolsa.status not in [StatusBolsa.ABERTA, StatusBolsa.EM_SELECAO]
        ):
            raise ValidationError(
                {"detail": "O edital ou a bolsa não está disponível para julgamento."}
            )
        serializer = JulgamentoRecursoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        dados = serializer.validated_data
        agora = timezone.now()
        recurso.status = dados["decisao"]
        recurso.justificativa_julgamento = dados["justificativa"]
        recurso.responsavel_julgamento = request.user
        recurso.julgado_em = agora
        recurso.save(
            update_fields=[
                "status",
                "justificativa_julgamento",
                "responsavel_julgamento",
                "julgado_em",
            ]
        )
        if (
            recurso.status == StatusRecurso.DEFERIDO
            and inscricao.status != StatusInscricao.HOMOLOGADA
        ):
            inscricao.status = StatusInscricao.HOMOLOGADA
            inscricao.justificativa_indeferimento = ""
            inscricao.responsavel_decisao = request.user
            inscricao.data_decisao = agora
            inscricao.save(
                update_fields=[
                    "status",
                    "justificativa_indeferimento",
                    "responsavel_decisao",
                    "data_decisao",
                ]
            )
        mensagem = (
            f"Seu recurso de homologação, na bolsa do projeto "
            f'"{inscricao.bolsa.projeto.titulo}", foi {recurso.get_status_display().lower()}.'
        )
        if recurso.justificativa_julgamento:
            mensagem += f" Justificativa: {recurso.justificativa_julgamento}"
        deferido = recurso.status == StatusRecurso.DEFERIDO
        aviso = Notificacao.para(inscricao.aluno)
        aviso = aviso.sucesso() if deferido else aviso.erro()
        aviso.titulo("Recurso deferido" if deferido else "Recurso indeferido").mensagem(
            mensagem
        ).destino(Destino.ALUNO_RECURSOS).enviar()
        return Response(resposta_recursos(inscricao, request))


class AnexoRecursoArquivoView(APIView):
    permission_classes = [IsAuthenticated, IsAluno | IsCoordenadorProjeto]

    def get(self, request, pk):
        anexo = get_object_or_404(
            AnexoRecurso.objects.filter(recurso__inscricao__in=inscricoes_acessiveis(request.user)),
            pk=pk,
        )
        try:
            arquivo = anexo.arquivo.open("rb")
        except OSError:
            raise Http404("Arquivo não encontrado.") from None
        return FileResponse(arquivo, as_attachment=True, filename=anexo.nome_original)


class RecursosListView(APIView):
    permission_classes = [IsAuthenticated, IsAluno | IsCoordenadorProjeto]

    def get(self, request):
        recursos = Recurso.objects.filter(
            inscricao__in=inscricoes_acessiveis(request.user), etapa=EtapaRecurso.HOMOLOGACAO
        )
        # ?bolsa=<id> restringe à bolsa (etapa Recursos da Seleção de candidatos).
        bolsa = request.query_params.get("bolsa")
        if bolsa:
            if not bolsa.isdigit():
                raise ValidationError({"bolsa": "Informe o id numérico da bolsa."})
            recursos = recursos.filter(inscricao__bolsa_id=bolsa)
        recursos = recursos.select_related(
            "inscricao__aluno__perfil_aluno",
            "inscricao__bolsa__projeto",
            "inscricao__bolsa__edital",
        ).prefetch_related("anexos")
        return Response(RecursoSerializer(recursos, many=True, context={"request": request}).data)


class BolsaInscricaoDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAluno]

    def get(self, request, pk):
        inscricao = get_object_or_404(
            Inscricao.objects.select_related("bolsa__projeto", "bolsa__edital").prefetch_related(
                "bolsa__etapas"
            ),
            pk=pk,
            aluno=request.user,
        )
        return Response(BolsaSerializer(inscricao.bolsa, context={"request": request}).data)


def motivo_bloqueio_reversao(inscricao):
    """Por que a decisão de homologação não pode mais ser revertida (vazio quando pode)."""
    if inscricao.status not in (StatusInscricao.HOMOLOGADA, StatusInscricao.INDEFERIDA):
        return "Só a decisão de inscrições homologadas ou indeferidas pode ser revertida."
    if inscricao.bolsa.status not in (StatusBolsa.ABERTA, StatusBolsa.EM_SELECAO):
        return "A bolsa não está mais em seleção."
    if hasattr(inscricao.bolsa, "publicacao_resultado"):
        return "O resultado da seleção desta bolsa já foi publicado."
    if hasattr(inscricao, "indicacao_bolsista"):
        return "O candidato já foi indicado como bolsista."
    if inscricao.recursos.filter(status=StatusRecurso.PENDENTE).exists():
        return "Há um recurso pendente: ele precisa ser julgado pelo coordenador do projeto."
    return ""


class ReverterDecisaoInscricaoView(APIView):
    """Ação corretiva: a inscrição volta para pendente e o coordenador analisa de novo."""

    permission_classes = [IsAuthenticated, IsAdministrador]

    @transaction.atomic
    def post(self, request, pk):
        inscricao = get_object_or_404(
            Inscricao.objects.select_for_update().select_related(
                "aluno", "bolsa__projeto__coordenador_projeto__usuario"
            ),
            pk=pk,
        )
        motivo = motivo_bloqueio_reversao(inscricao)
        if motivo:
            raise ValidationError({"detail": motivo})
        justificativa = justificativa_obrigatoria(request)

        anterior = inscricao.get_status_display().lower()
        inscricao.status = StatusInscricao.PENDENTE
        inscricao.justificativa_indeferimento = ""
        inscricao.responsavel_decisao = None
        inscricao.data_decisao = None
        inscricao.save(
            update_fields=[
                "status",
                "justificativa_indeferimento",
                "responsavel_decisao",
                "data_decisao",
            ]
        )

        projeto = inscricao.bolsa.projeto
        registrar_intervencao(
            usuario=request.user,
            entidade=EntidadeAuditoria.INSCRICAO,
            entidade_id=inscricao.pk,
            descricao=(
                f"Decisão de homologação ({anterior}) da inscrição de {inscricao.aluno.nome} no "
                f'projeto "{projeto.titulo}" revertida pelo administrador.'
            ),
            justificativa=justificativa,
        )
        Notificacao.para(projeto.coordenador_projeto.usuario).aviso().titulo(
            "Homologação revertida"
        ).mensagem(
            f"O administrador reverteu a decisão sobre a inscrição de {inscricao.aluno.nome} "
            f'no projeto "{projeto.titulo}". Analise novamente. Justificativa: {justificativa}'
        ).destino(Destino.PROJETO_SELECAO).enviar()
        Notificacao.para(inscricao.aluno).info().titulo("Inscrição em nova análise").mensagem(
            f'Sua inscrição no projeto "{projeto.titulo}" voltou para análise do coordenador.'
        ).destino(Destino.ALUNO_INSCRICOES).enviar()
        return Response({"id": inscricao.pk, "status": inscricao.status})


class InscricoesAdministradorView(generics.ListAPIView):
    """Todas as inscrições enviadas, para o painel do administrador."""

    permission_classes = [IsAuthenticated, IsAdministrador]
    serializer_class = InscricaoAdministradorSerializer
    pagination_class = None

    def get_queryset(self):
        return (
            Inscricao.objects.filter(data_envio__isnull=False)
            .exclude(status=StatusInscricao.RASCUNHO)
            .select_related(
                "aluno__perfil_aluno",
                "bolsa__projeto__coordenador_projeto__usuario",
                "bolsa__edital",
                "bolsa__publicacao_resultado",
                "indicacao_bolsista",
            )
            .prefetch_related("documentos", "recursos")
            .order_by("-data_envio")
        )
