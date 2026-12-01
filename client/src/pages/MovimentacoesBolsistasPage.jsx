import { useEffect, useState } from 'react'
import { bolsistasFetch } from '../api'
import {
  Alert,
  Button,
  Comprovante,
  DataTable,
  FormActions,
  FormField,
  IconDownload,
  Modal,
  PageHeader,
  StatusPill,
  Tabs,
  Termo,
  TextArea,
  useComprovanteDesligamento,
  useConfirm,
  useToast,
} from '../components'
import { formatarData } from '../utils/dataHora'
import { baixarArquivo } from '../utils/documentos'
import { mensagemDeErro } from '../utils/mensagemDeErro'
import { EtapasDesligamento, SituacaoEncerramento } from './EtapasDesligamento'

const LISTAS = {
  desligamentos: {
    rota: '/area/desligamentos/',
    erro: 'Não foi possível carregar os desligamentos.',
  },
  cancelamentos: {
    rota: '/area/cancelamentos/',
    erro: 'Não foi possível carregar os cancelamentos.',
  },
  vinculos: {
    rota: '/area/vinculos-diretos/',
    erro: 'Não foi possível carregar os vínculos diretos.',
  },
}

async function carregarLista({ rota, erro }) {
  const response = await bolsistasFetch(rota)
  const dados = await response.json().catch(() => null)
  if (!response.ok || !Array.isArray(dados)) throw new Error(mensagemDeErro(dados, erro))
  return dados
}

/** Ciência como no protótipo: botão pequeno, ou "Ciente em" depois de registrada. */
function Ciencia({ item, aguardando, onCiencia }) {
  const [enviando, setEnviando] = useState(false)
  if (aguardando) return <span className="text-xs text-gray-400">Aguardando coordenador</span>
  if (item.ciencia_area_em) {
    return (
      <span className="text-xs text-gray-400">Ciente em {formatarData(item.ciencia_area_em)}</span>
    )
  }
  return (
    <Button
      size="sm"
      loading={enviando}
      onClick={async () => {
        setEnviando(true)
        try {
          await onCiencia()
        } finally {
          setEnviando(false)
        }
      }}
    >
      Tomar ciência
    </Button>
  )
}

function Nome({ children }) {
  return <span className="font-medium text-gray-900">{children}</span>
}

function Motivo({ children }) {
  return <span className="line-clamp-2 max-w-xs text-gray-600">{children}</span>
}

const SITUACAO_CANCELAMENTO = {
  PENDENTE: ['PENDENTE', 'Aguardando sua avaliação'],
  APROVADO: ['APROVADO', 'Aprovado'],
  RECUSADO: ['REJEITADA', 'Recusado'],
}

/**
 * A área avalia o documento de cancelamento: aprovar (a vaga deixa de existir) ou recusar
 * (a vaga é reaberta).
 */
function AvaliarCancelamentoModal({ cancelamento, onFechar, onAvaliado }) {
  const confirmar = useConfirm()
  const toast = useToast()
  const [parecer, setParecer] = useState('')
  const [erro, setErro] = useState('')
  const [enviando, setEnviando] = useState(false)
  const pendente = cancelamento.status === 'PENDENTE'

  async function avaliar(aprovar) {
    const response = await bolsistasFetch(`/area/cancelamentos/${cancelamento.id}/avaliar/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ aprovar, parecer }),
    })
    const dados = await response.json().catch(() => null)
    if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível avaliar.'))
    toast({
      message: aprovar ? 'Cancelamento aprovado.' : 'Cancelamento recusado; a vaga foi reaberta.',
      tone: 'success',
    })
    onAvaliado()
  }

  async function recusar() {
    setEnviando(true)
    setErro('')
    try {
      await avaliar(false)
    } catch (e) {
      setErro(e.message)
    } finally {
      setEnviando(false)
    }
  }

  return (
    <Modal title="Documento de cancelamento" width={640} onClose={onFechar}>
      {erro && <Alert tone="error">{erro}</Alert>}
      <Comprovante dados={cancelamento.documento} />
      <div className="mt-3 flex justify-end">
        <Button
          size="sm"
          variant="ghost"
          onClick={() =>
            baixarArquivo(cancelamento.pdf_url, `${cancelamento.protocolo}.pdf`).catch((e) =>
              setErro(e.message)
            )
          }
        >
          <IconDownload size={14} /> Baixar PDF
        </Button>
      </div>
      {pendente && (
        <div className="mt-4">
          <p className="mb-3 text-xs text-gray-500">
            Se aprovado, a vaga deixa de existir (ou a bolsa é cancelada, quando era a única vaga).
            Se recusado, a vaga volta a ficar aberta para nova seleção.
          </p>
          <FormField
            label="Parecer da coordenação de área"
            hint="Obrigatório para recusar. O coordenador do projeto verá este texto."
          >
            <TextArea rows={3} value={parecer} onChange={(e) => setParecer(e.target.value)} />
          </FormField>
          <FormActions>
            <Button disabled={!parecer.trim()} loading={enviando} onClick={recusar}>
              Recusar e reabrir a vaga
            </Button>
            <Button
              variant="danger"
              onClick={() =>
                confirmar({
                  title: 'Aprovar o cancelamento?',
                  message:
                    'A vaga deixa de existir (ou a bolsa é cancelada, se era a única vaga). Esta ação não pode ser desfeita.',
                  confirmLabel: 'Aprovar cancelamento',
                  tone: 'danger',
                  onConfirm: () => avaliar(true),
                })
              }
            >
              Aprovar cancelamento
            </Button>
          </FormActions>
        </div>
      )}
    </Modal>
  )
}

export default function MovimentacoesBolsistasPage() {
  const toast = useToast()
  const [verComprovante, comprovante] = useComprovanteDesligamento()
  const [aba, setAba] = useState('desligamentos')
  const [dados, setDados] = useState(null)
  const [erro, setErro] = useState('')
  const [versao, setVersao] = useState(0)
  const [etapas, setEtapas] = useState(null)
  const [avaliando, setAvaliando] = useState(null)

  useEffect(() => {
    let ativo = true
    Promise.all(Object.values(LISTAS).map(carregarLista))
      .then(([desligamentos, cancelamentos, vinculos]) => {
        if (ativo) {
          setDados({ desligamentos, cancelamentos, vinculos })
          setErro('')
        }
      })
      .catch((e) => {
        if (ativo) setErro(e.message)
      })
    return () => {
      ativo = false
    }
  }, [versao])

  async function tomarCiencia(tipo, id) {
    const rota = tipo === 'vinculos' ? 'vinculos-diretos' : tipo
    const response = await bolsistasFetch(`/area/${rota}/${id}/ciencia/`, { method: 'POST' })
    const corpo = await response.json().catch(() => null)
    if (!response.ok) {
      toast({
        message: mensagemDeErro(corpo, 'Não foi possível registrar a ciência.'),
        tone: 'error',
      })
      return
    }
    toast({ message: 'Ciência registrada.', tone: 'success' })
    setVersao((atual) => atual + 1)
  }

  const desligamentos = dados?.desligamentos ?? []
  const cancelamentos = dados?.cancelamentos ?? []
  const vinculos = dados?.vinculos ?? []
  // O número da aba é o que ainda pede ciência (o pedido em análise ainda não pede).
  const semCiencia = (lista) =>
    lista.filter((item) => !item.ciencia_area_em && item.status !== 'PENDENTE').length
  const aAvaliar = cancelamentos.filter((item) => item.status === 'PENDENTE').length

  const linhasDesligamentos = desligamentos.map((item) => [
    <span key="nome" className="block">
      <Nome>{item.aluno_nome}</Nome>
      <span className="block font-mono text-xs text-gray-400">{item.protocolo}</span>
    </span>,
    item.projeto_titulo,
    item.origem === 'ALUNO' ? 'Pedido do aluno' : 'Coordenador',
    <Motivo key="motivo">
      {item.categoria_display && (
        <span className="font-medium text-gray-900">{item.categoria_display}. </span>
      )}
      {item.motivo}
    </Motivo>,
    item.status === 'PENDENTE' ? (
      <StatusPill key="situacao" status="PENDENTE" label="Aguardando coordenador" />
    ) : (
      <SituacaoEncerramento
        key="situacao"
        processo={item.processo}
        onClick={item.processo ? () => setEtapas(item) : undefined}
      />
    ),
    <div key="ciencia" className="flex items-center justify-end gap-2">
      {item.processo && (
        <Button size="sm" variant="ghost" onClick={() => setEtapas(item)}>
          Etapas
        </Button>
      )}
      <Button size="sm" variant="ghost" onClick={() => verComprovante(item)}>
        Comprovante
      </Button>
      <Ciencia
        item={item}
        aguardando={item.status === 'PENDENTE'}
        onCiencia={() => tomarCiencia('desligamentos', item.id)}
      />
    </div>,
  ])

  const linhasCancelamentos = cancelamentos.map((item) => [
    <span key="protocolo" className="font-mono text-xs whitespace-nowrap text-gray-700">
      {item.protocolo}
    </span>,
    <span key="bolsa" className="block">
      <span className="block text-gray-700">{item.bolsa_rotulo}</span>
      <span className="text-xs text-gray-500">{item.projeto_titulo}</span>
    </span>,
    <span key="por" className="block">
      <span className="block text-gray-700">{item.solicitado_por_nome}</span>
      <span className="text-xs text-gray-500">{formatarData(item.solicitado_em)}</span>
    </span>,
    <Motivo key="motivo">{item.justificativa}</Motivo>,
    <StatusPill
      key="situacao"
      status={SITUACAO_CANCELAMENTO[item.status][0]}
      label={SITUACAO_CANCELAMENTO[item.status][1]}
    />,
    <div key="acao" className="text-right">
      {item.status === 'PENDENTE' ? (
        <Button size="sm" variant="primary" onClick={() => setAvaliando(item)}>
          Avaliar
        </Button>
      ) : (
        <Button size="sm" variant="ghost" onClick={() => setAvaliando(item)}>
          Ver documento
        </Button>
      )}
    </div>,
  ])

  const linhasVinculos = vinculos.map((item) => [
    <Nome key="nome">{item.aluno_nome}</Nome>,
    `${item.modalidade} · ${item.carga_horaria_semanal}h`,
    item.projeto_titulo,
    item.data_decisao ? formatarData(item.data_decisao) : '—',
    <div key="ciencia" className="text-right">
      <Ciencia item={item} onCiencia={() => tomarCiencia('vinculos', item.id)} />
    </div>,
  ])

  return (
    <>
      <PageHeader
        title="Movimentações"
        description={
          <>
            Entradas e saídas de bolsistas na área. Você só precisa{' '}
            <Termo id="ciencia">tomar ciência</Termo>; inclui{' '}
            <Termo id="vinculoDireto">vínculos diretos</Termo>.
          </>
        }
      />
      {erro && <Alert tone="error">{erro}</Alert>}

      <Tabs
        value={aba}
        onChange={setAba}
        tabs={[
          { id: 'desligamentos', label: 'Desligamentos', count: semCiencia(desligamentos) },
          { id: 'cancelamentos', label: 'Cancelamentos de bolsa', count: aAvaliar },
          { id: 'vinculos', label: 'Vínculos diretos', count: semCiencia(vinculos) },
        ]}
      />

      {aba === 'vinculos' ? (
        <DataTable
          columns={['Bolsista', 'Bolsa', 'Projeto', 'Aprovado em', '']}
          rows={linhasVinculos}
          loading={!dados && !erro}
          emptyMessage="Nenhum vínculo direto aprovado."
        />
      ) : aba === 'cancelamentos' ? (
        <DataTable
          columns={[
            'Protocolo',
            'Bolsa · projeto',
            'Solicitado por',
            'Justificativa',
            'Situação',
            '',
          ]}
          rows={linhasCancelamentos}
          loading={!dados && !erro}
          emptyMessage="Nenhum documento de cancelamento recebido."
        />
      ) : (
        <DataTable
          columns={['Bolsista', 'Projeto', 'Origem', 'Motivo', 'Situação', '']}
          rows={linhasDesligamentos}
          loading={!dados && !erro}
          emptyMessage="Nenhum desligamento registrado."
        />
      )}
      {comprovante}
      {etapas && (
        <Modal
          title="Etapas do desligamento"
          description={`${etapas.aluno_nome} · ${etapas.protocolo}`}
          width={720}
          onClose={() => setEtapas(null)}
        >
          <EtapasDesligamento processo={etapas.processo} />
        </Modal>
      )}
      {avaliando && (
        <AvaliarCancelamentoModal
          cancelamento={avaliando}
          onFechar={() => setAvaliando(null)}
          onAvaliado={() => {
            setAvaliando(null)
            setVersao((atual) => atual + 1)
          }}
        />
      )}
    </>
  )
}
