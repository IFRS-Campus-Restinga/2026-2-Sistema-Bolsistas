import { useEffect, useState } from 'react'
import { bolsistasFetch } from '../api'
import {
  Alert,
  Button,
  DataTable,
  PageHeader,
  StatusPill,
  Tabs,
  useComprovanteDesligamento,
  useToast,
  Termo,
} from '../components'
import { formatarData } from '../utils/dataHora'
import { mensagemDeErro } from '../utils/mensagemDeErro'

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

export default function MovimentacoesBolsistasPage() {
  const toast = useToast()
  const [verComprovante, comprovante] = useComprovanteDesligamento()
  const [aba, setAba] = useState('desligamentos')
  const [dados, setDados] = useState(null)
  const [erro, setErro] = useState('')
  const [versao, setVersao] = useState(0)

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
      <StatusPill key="situacao" status="PENDENTE" label="Em análise" />
    ) : (
      <StatusPill key="situacao" status="APROVADO" label="Efetivado" />
    ),
    <div key="ciencia" className="flex items-center justify-end gap-2">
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
    <Nome key="nome">{item.aluno_nome}</Nome>,
    item.projeto_titulo,
    'Coordenador',
    <Motivo key="motivo">{item.justificativa}</Motivo>,
    <StatusPill key="situacao" status="APROVADO" label="Efetivado" />,
    <div key="ciencia" className="text-right">
      <Ciencia item={item} onCiencia={() => tomarCiencia('cancelamentos', item.id)} />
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
          {
            id: 'cancelamentos',
            label: 'Cancelamentos de vaga',
            count: semCiencia(cancelamentos),
          },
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
      ) : (
        <DataTable
          columns={['Bolsista', 'Projeto', 'Origem', 'Motivo', 'Situação', '']}
          rows={aba === 'desligamentos' ? linhasDesligamentos : linhasCancelamentos}
          loading={!dados && !erro}
          emptyMessage={
            aba === 'desligamentos'
              ? 'Nenhum desligamento registrado.'
              : 'Nenhum cancelamento registrado.'
          }
        />
      )}
      {comprovante}
    </>
  )
}
