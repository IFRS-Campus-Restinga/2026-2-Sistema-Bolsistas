import { useState } from 'react'
import { bolsistasFetch } from '../api'
import {
  Alert,
  Banner,
  Button,
  Card,
  ComprovanteModal,
  FileField,
  FormField,
  IconCheckCircle,
  IconClock,
  IconDownload,
  IconFileText,
  IconUpload,
  Modal,
  SectionTitle,
  StatusPill,
  Termo,
  TextArea,
  useConfirm,
  useToast,
  useVisualizador,
} from '../components'
import { formatarData, formatarDataHora } from '../utils/dataHora'
import { baixarArquivo } from '../utils/documentos'
import { mensagemDeErro } from '../utils/mensagemDeErro'

const SITUACAO = {
  ALUNO: { texto: 'Aguardando o bolsista', classe: 'text-amber-700' },
  COORDENADOR: { texto: 'Aguardando o coordenador do projeto', classe: 'text-blue-700' },
  AREA: { texto: 'Aguardando a coordenação de área', classe: 'text-violet-700' },
  OK: { texto: 'Concluída', classe: 'text-brand' },
  LIBERADO: { texto: 'Dispensada pela coordenação de área', classe: 'text-gray-500' },
}

const feita = (situacao) => situacao === 'OK' || situacao === 'LIBERADO'

function resultadoDaVaga(processo) {
  if (processo.destino === 'MANTER') return 'Vaga mantida e reaberta'
  const status = processo.cancelamento?.status
  if (status === 'APROVADO') return 'Cancelamento aprovado pela área'
  if (status === 'RECUSADO') return 'Cancelamento recusado, vaga reaberta'
  return ''
}

/** As três etapas de encerramento de um desligamento (#575), com quem precisa agir. */
export function EtapasDesligamento({ processo }) {
  const { etapas } = processo
  const linhas = [
    ['Termo de desligamento', etapas.termo, 'Assinado pelo bolsista e pelo coordenador'],
    ['Relatório final', etapas.relatorio, 'Enviado pelo bolsista, com parecer do coordenador'],
    [
      'Destino da vaga',
      etapas.vaga,
      resultadoDaVaga(processo) || 'Manter a vaga ou pedir o cancelamento à área',
    ],
  ]
  return (
    <ol className="m-0 grid list-none gap-2 p-0 sm:grid-cols-3">
      {linhas.map(([titulo, situacao, ajuda], indice) => (
        <li
          key={titulo}
          className={`rounded-lg border px-3 py-2.5 ${feita(situacao) ? 'border-emerald-100 bg-emerald-50/40' : 'border-gray-200'}`}
        >
          <div className="flex items-center gap-2">
            <span
              className={`flex size-5 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold ${feita(situacao) ? 'bg-brand text-white' : 'bg-gray-100 text-gray-500'}`}
            >
              {feita(situacao) ? <IconCheckCircle size={12} /> : indice + 1}
            </span>
            <span className="text-[13px] font-medium text-gray-900">{titulo}</span>
          </div>
          <p className={`mt-1 text-xs font-medium ${SITUACAO[situacao].classe}`}>
            {SITUACAO[situacao].texto}
          </p>
          <p className="text-[11px] text-gray-500">{ajuda}</p>
        </li>
      ))}
    </ol>
  )
}

/** Situação do encerramento para a linha de uma tabela. */
export function SituacaoEncerramento({ processo, onClick }) {
  if (!processo) return <StatusPill status="APROVADO" label="Concluído" />
  const pill = processo.etapas.concluido ? (
    <StatusPill status="APROVADO" label="Concluído" />
  ) : (
    <StatusPill label="Em encerramento" tone="info" />
  )
  return onClick ? (
    <button type="button" onClick={onClick} className="cursor-pointer border-0 bg-transparent p-0">
      {pill}
    </button>
  ) : (
    pill
  )
}

async function postar(caminho, corpo, mensagem) {
  const json = !(corpo instanceof FormData)
  const response = await bolsistasFetch(caminho, {
    method: 'POST',
    headers: json ? { 'Content-Type': 'application/json' } : undefined,
    body: json ? JSON.stringify(corpo) : corpo,
  })
  const dados = await response.json().catch(() => null)
  if (!response.ok) throw new Error(mensagemDeErro(dados, mensagem))
  return dados
}

function comArquivo(arquivo) {
  const corpo = new FormData()
  corpo.append('arquivo', arquivo)
  return corpo
}

function Caixa({ titulo, children }) {
  return (
    <section className="rounded-lg border border-gray-200 p-4">
      <h3 className="mb-2 text-[13px] font-semibold text-gray-900">{titulo}</h3>
      {children}
    </section>
  )
}

function Aviso({ tom, icone, children }) {
  const tons = {
    ok: 'bg-emerald-50/70 text-emerald-800',
    espera: 'bg-blue-50/70 text-blue-800',
  }
  return (
    <div className={`flex items-center gap-2.5 rounded-lg px-3 py-2.5 text-[13px] ${tons[tom]}`}>
      {icone} {children}
    </div>
  )
}

/** Documento de cancelamento (protocolo CAN), na tela e em PDF. */
export function DocumentoCancelamentoModal({ cancelamento, onFechar }) {
  return (
    <ComprovanteModal
      dados={cancelamento.documento}
      onBaixar={() => baixarArquivo(cancelamento.pdf_url, `${cancelamento.protocolo}.pdf`)}
      onFechar={onFechar}
    />
  )
}

/**
 * O coordenador do projeto conduz o encerramento: revisa o termo do bolsista e envia o
 * final, dá o parecer do relatório e decide o destino da vaga.
 */
export function EncerramentoCoordenadorModal({ vinculo, onFechar, onAtualizado }) {
  const processo = vinculo.desligamento
  const toast = useToast()
  const confirmar = useConfirm()
  const [visualizar, visualizador] = useVisualizador()
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState('')
  const [recusando, setRecusando] = useState(false)
  const [motivo, setMotivo] = useState('')
  const [termoFinal, setTermoFinal] = useState(null)
  const [parecer, setParecer] = useState('')
  const [destino, setDestino] = useState(null)
  const [justificativa, setJustificativa] = useState('')
  const [verDocumento, setVerDocumento] = useState(false)
  const base = `/desligamentos/${processo.solicitacao_id}`
  const relatorio = vinculo.relatorio

  async function executar(chave, acao, mensagem) {
    setOcupado(chave)
    setErro('')
    try {
      await acao()
      toast({ message: mensagem, tone: 'success' })
      setRecusando(false)
      setMotivo('')
      setTermoFinal(null)
      setParecer('')
      onAtualizado()
    } catch (e) {
      setErro(e.message)
    } finally {
      setOcupado('')
    }
  }

  const darParecer = (situacao) =>
    executar(
      situacao,
      () =>
        postar(
          `/vinculos/${vinculo.id}/parecer/`,
          { situacao, justificativa: parecer },
          'Não foi possível registrar o parecer.'
        ),
      situacao === 'APROVADO' ? 'Relatório final aprovado.' : 'Relatório final reprovado.'
    )

  function definirDestino() {
    const enviar = () =>
      postar(
        `${base}/destino/`,
        { destino, justificativa },
        'Não foi possível definir o destino da vaga.'
      )
    if (destino === 'MANTER') {
      executar('destino', enviar, 'Vaga mantida e reaberta.')
      return
    }
    confirmar({
      title: 'Gerar documento de cancelamento?',
      message:
        'A coordenação de área recebe o documento para avaliar. Enquanto isso, a vaga fica fechada.',
      confirmLabel: 'Gerar documento',
      tone: 'danger',
      onConfirm: async () => {
        await enviar()
        toast({ message: 'Documento de cancelamento enviado à área.', tone: 'success' })
        onAtualizado()
      },
    })
  }

  const opcao = (valor, titulo, descricao) => (
    <button
      type="button"
      onClick={() => setDestino(valor)}
      className={`w-full cursor-pointer rounded-lg border bg-white p-3 text-left ${destino === valor ? 'border-gray-900 ring-2 ring-gray-900/10' : 'border-gray-200 hover:bg-gray-50'}`}
    >
      <span className="block text-[13px] font-medium text-gray-900">{titulo}</span>
      <span className="text-xs text-gray-500">{descricao}</span>
    </button>
  )

  return (
    <Modal
      title="Encerramento do desligamento"
      description={`${vinculo.aluno_nome} · ${processo.protocolo} · desligado(a) em ${formatarData(processo.efetivado_em)}`}
      width={720}
      onClose={onFechar}
    >
      {erro && <Alert tone="error">{erro}</Alert>}
      <EtapasDesligamento processo={processo} />

      <div className="mt-4 space-y-3">
        <Caixa titulo={<Termo id="termoDesligamento">Termo de desligamento</Termo>}>
          {processo.termo.final ? (
            <>
              <Aviso tom="ok" icone={<IconCheckCircle size={16} />}>
                Termo final enviado em {formatarDataHora(processo.termo.final.enviado_em)}
              </Aviso>
              <Button
                size="sm"
                className="mt-3"
                onClick={() =>
                  visualizar({
                    label: 'Termo de desligamento',
                    fileName: processo.termo.final.nome,
                    url: processo.termo.final.url,
                    owner: vinculo.aluno_nome,
                  })
                }
              >
                <IconFileText size={14} /> Ver termo final
              </Button>
            </>
          ) : processo.termo.aluno ? (
            <>
              <button
                type="button"
                onClick={() =>
                  visualizar({
                    label: 'Termo de desligamento assinado pelo bolsista',
                    fileName: processo.termo.aluno.nome,
                    url: processo.termo.aluno.url,
                    owner: vinculo.aluno_nome,
                  })
                }
                className="mb-3 flex w-full cursor-pointer items-center gap-3 rounded-lg border border-gray-200 bg-white p-3 text-left hover:bg-gray-50"
              >
                <IconFileText size={18} className="text-gray-400" />
                <span className="flex-1">
                  <span className="block text-[13px] font-medium text-gray-900">
                    {processo.termo.aluno.nome}
                  </span>
                  <span className="text-xs text-gray-500">
                    Enviado pelo bolsista em {formatarDataHora(processo.termo.aluno.enviado_em)}
                  </span>
                </span>
              </button>
              {recusando ? (
                <>
                  <FormField label="Motivo da recusa">
                    <TextArea
                      rows={3}
                      value={motivo}
                      placeholder="Explique o que o bolsista precisa corrigir no termo."
                      onChange={(e) => setMotivo(e.target.value)}
                    />
                  </FormField>
                  <div className="flex justify-end gap-2">
                    <Button onClick={() => setRecusando(false)}>Voltar</Button>
                    <Button
                      variant="danger"
                      disabled={!motivo.trim()}
                      loading={ocupado === 'recusar'}
                      onClick={() =>
                        executar(
                          'recusar',
                          () =>
                            postar(
                              `${base}/termo/recusar/`,
                              { motivo },
                              'Não foi possível recusar o termo.'
                            ),
                          'Termo recusado. O bolsista foi avisado.'
                        )
                      }
                    >
                      Recusar termo
                    </Button>
                  </div>
                </>
              ) : (
                <>
                  <FormField
                    label="Termo final assinado pelo coordenador"
                    hint="Somente PDF, com até 10 MB. Conclui a etapa do termo."
                  >
                    <FileField
                      value={termoFinal?.name ?? ''}
                      accept=".pdf"
                      onChange={setTermoFinal}
                    />
                  </FormField>
                  <div className="flex justify-end gap-2">
                    <Button variant="outline" onClick={() => setRecusando(true)}>
                      Recusar termo
                    </Button>
                    <Button
                      variant="accent"
                      disabled={!termoFinal}
                      loading={ocupado === 'final'}
                      onClick={() =>
                        executar(
                          'final',
                          () =>
                            postar(
                              `${base}/termo/final/`,
                              comArquivo(termoFinal),
                              'Não foi possível enviar o termo final.'
                            ),
                          'Termo de desligamento finalizado.'
                        )
                      }
                    >
                      <IconUpload size={14} /> Enviar termo final
                    </Button>
                  </div>
                </>
              )}
            </>
          ) : (
            <>
              <Aviso tom="espera" icone={<IconClock size={16} />}>
                Aguardando o bolsista assinar e enviar o termo.
              </Aviso>
              {processo.termo.motivo_recusa && (
                <p className="mt-2 text-xs text-gray-500">
                  Última recusa: {processo.termo.motivo_recusa}
                </p>
              )}
              {!processo.termo.modelo && (
                <p className="mt-2 text-xs text-amber-700">
                  A coordenação de área ainda não enviou o modelo do termo; o bolsista pode enviar
                  um termo próprio assinado.
                </p>
              )}
            </>
          )}
        </Caixa>

        <Caixa titulo={<Termo id="relatorioFinal">Relatório final</Termo>}>
          {!relatorio || relatorio.situacao === 'SOLICITADO' ? (
            <Aviso tom="espera" icone={<IconClock size={16} />}>
              Solicitado no desligamento. Aguardando o bolsista enviar.
            </Aviso>
          ) : relatorio.situacao === 'APROVADO' ? (
            <Aviso tom="ok" icone={<IconCheckCircle size={16} />}>
              Relatório aprovado.
            </Aviso>
          ) : relatorio.situacao === 'REPROVADO' ? (
            <Aviso tom="espera" icone={<IconClock size={16} />}>
              Reprovado; aguardando o bolsista enviar de novo.
            </Aviso>
          ) : (
            <>
              <Button
                size="sm"
                className="mb-3"
                onClick={() =>
                  visualizar({
                    label: 'Relatório final',
                    fileName: relatorio.nome_original || 'relatorio_final.pdf',
                    url: relatorio.arquivo,
                    owner: vinculo.aluno_nome,
                  })
                }
              >
                <IconFileText size={14} /> Ver relatório enviado
              </Button>
              <FormField
                label="Parecer"
                hint="Obrigatório para reprovar. O bolsista verá este texto."
              >
                <TextArea rows={3} value={parecer} onChange={(e) => setParecer(e.target.value)} />
              </FormField>
              <div className="flex justify-end gap-2">
                <Button
                  variant="danger"
                  disabled={!parecer.trim()}
                  loading={ocupado === 'REPROVADO'}
                  onClick={() => darParecer('REPROVADO')}
                >
                  Reprovar
                </Button>
                <Button
                  variant="accent"
                  loading={ocupado === 'APROVADO'}
                  onClick={() => darParecer('APROVADO')}
                >
                  Aprovar
                </Button>
              </div>
            </>
          )}
        </Caixa>

        <Caixa titulo="Destino da vaga">
          {processo.destino === 'PENDENTE' ? (
            <>
              <div className="mb-3 space-y-2">
                {opcao(
                  'MANTER',
                  'Manter a vaga',
                  'A vaga é reaberta: você pode indicar um suplente da seleção ou convidar um bolsista.'
                )}
                {opcao(
                  'CANCELAR',
                  'Não seguir com a bolsa',
                  'Gera um documento de cancelamento para a coordenação de área avaliar e tomar ciência.'
                )}
              </div>
              {destino === 'CANCELAR' && (
                <FormField
                  label="Justificativa do cancelamento"
                  hint="Obrigatória. Vai no documento de cancelamento."
                >
                  <TextArea
                    rows={3}
                    value={justificativa}
                    onChange={(e) => setJustificativa(e.target.value)}
                  />
                </FormField>
              )}
              <div className="flex justify-end">
                <Button
                  variant={destino === 'CANCELAR' ? 'danger' : 'primary'}
                  disabled={!destino || (destino === 'CANCELAR' && !justificativa.trim())}
                  loading={ocupado === 'destino'}
                  onClick={definirDestino}
                >
                  {destino === 'CANCELAR' ? 'Gerar documento de cancelamento' : 'Confirmar'}
                </Button>
              </div>
            </>
          ) : processo.destino === 'MANTER' ? (
            <Aviso tom="ok" icone={<IconCheckCircle size={16} />}>
              Vaga mantida e reaberta em {formatarData(processo.destino_definido_em)}.
            </Aviso>
          ) : (
            <>
              <Aviso
                tom={processo.cancelamento.status === 'PENDENTE' ? 'espera' : 'ok'}
                icone={
                  processo.cancelamento.status === 'PENDENTE' ? (
                    <IconClock size={16} />
                  ) : (
                    <IconCheckCircle size={16} />
                  )
                }
              >
                {processo.cancelamento.protocolo} · {processo.cancelamento.status_display}
              </Aviso>
              {processo.cancelamento.parecer && (
                <p className="mt-2 text-xs text-gray-600">
                  Parecer da área: {processo.cancelamento.parecer}
                </p>
              )}
              <Button size="sm" className="mt-3" onClick={() => setVerDocumento(true)}>
                <IconFileText size={14} /> Ver documento de cancelamento
              </Button>
            </>
          )}
        </Caixa>
      </div>
      {visualizador}
      {verDocumento && (
        <DocumentoCancelamentoModal
          cancelamento={processo.cancelamento}
          onFechar={() => setVerDocumento(false)}
        />
      )}
    </Modal>
  )
}

/**
 * Encerramento visto pelo bolsista desligado: assinar e enviar o termo de desligamento e
 * enviar o relatório final (o cartão do relatório vem da página, em `relatorio`).
 */
export function EncerramentoAluno({ vinculo, relatorio, onAtualizado }) {
  const processo = vinculo.desligamento
  const toast = useToast()
  const [visualizar, visualizador] = useVisualizador()
  const [arquivo, setArquivo] = useState(null)
  const [enviando, setEnviando] = useState(false)
  const [erro, setErro] = useState('')
  const { etapas, termo } = processo
  const pendentes = [
    etapas.termo === 'ALUNO' && 'assinar e enviar o termo de desligamento',
    etapas.relatorio === 'ALUNO' && 'enviar o relatório final',
  ].filter(Boolean)

  async function enviar() {
    setEnviando(true)
    setErro('')
    try {
      await postar(
        `/desligamentos/${processo.solicitacao_id}/termo/`,
        comArquivo(arquivo),
        'Não foi possível enviar o termo.'
      )
      setArquivo(null)
      toast({ message: 'Termo de desligamento enviado ao coordenador.', tone: 'success' })
      onAtualizado()
    } catch (e) {
      setErro(e.message)
    } finally {
      setEnviando(false)
    }
  }

  return (
    <div className="mb-6">
      {pendentes.length > 0 && (
        <Banner
          tone="warning"
          title="Desligamento efetivado: conclua o encerramento"
          description={`Seu vínculo e o pagamento terminaram em ${formatarData(processo.efetivado_em)}. Falta ${pendentes.join(' e ')}.`}
        />
      )}
      <Card>
        <SectionTitle
          title="Encerramento do desligamento"
          description={`${vinculo.projeto_titulo} · ${vinculo.bolsa_modalidade} ${vinculo.carga_horaria_semanal}h · ${processo.protocolo}`}
        />
        <EtapasDesligamento processo={processo} />
        <div className="mt-4 grid gap-4 lg:grid-cols-2">
          <Caixa titulo={<Termo id="termoDesligamento">Termo de desligamento</Termo>}>
            {erro && <Alert tone="error">{erro}</Alert>}
            {termo.final ? (
              <>
                <Aviso tom="ok" icone={<IconCheckCircle size={16} />}>
                  Termo finalizado pelo coordenador
                </Aviso>
                <Button
                  size="sm"
                  className="mt-3"
                  onClick={() =>
                    visualizar({
                      label: 'Termo de desligamento',
                      fileName: termo.final.nome,
                      url: termo.final.url,
                    })
                  }
                >
                  <IconFileText size={14} /> Ver termo final
                </Button>
              </>
            ) : (
              <>
                {termo.aluno ? (
                  <Aviso tom="espera" icone={<IconClock size={16} />}>
                    Aguardando a revisão do coordenador
                  </Aviso>
                ) : termo.motivo_recusa ? (
                  <Alert tone="error" title="O coordenador recusou o termo enviado">
                    {termo.motivo_recusa}
                  </Alert>
                ) : (
                  <p className="text-[13px] text-gray-500">
                    Baixe o modelo, assine e envie. Depois o coordenador assina e envia o termo
                    final.
                  </p>
                )}
                {termo.modelo ? (
                  <Button
                    size="sm"
                    className="mt-3"
                    onClick={() =>
                      baixarArquivo(termo.modelo.url, termo.modelo.nome).catch((e) =>
                        setErro(e.message)
                      )
                    }
                  >
                    <IconDownload size={14} /> Baixar modelo do termo
                  </Button>
                ) : (
                  <p className="mt-2 text-xs text-amber-700">
                    A coordenação de área ainda não enviou o modelo. Peça o termo ao coordenador do
                    projeto.
                  </p>
                )}
                <div className="mt-3 space-y-2">
                  <p className="text-xs text-gray-500">
                    Envie o termo assinado em PDF, DOC, DOCX ou ODT, com até 10 MB.
                  </p>
                  <FileField
                    value={arquivo?.name ?? ''}
                    accept=".pdf,.doc,.docx,.odt"
                    onChange={setArquivo}
                  />
                  <Button
                    size="sm"
                    variant="primary"
                    disabled={!arquivo}
                    loading={enviando}
                    onClick={enviar}
                  >
                    <IconUpload size={14} />{' '}
                    {termo.aluno ? 'Substituir termo assinado' : 'Enviar assinado'}
                  </Button>
                </div>
              </>
            )}
          </Caixa>
          {relatorio}
        </div>
      </Card>
      {visualizador}
    </div>
  )
}
