import { useEffect, useState } from 'react'
import { bolsasFetch, bolsistasFetch } from '../api'
import {
  Alert,
  Button,
  DataTable,
  Hint,
  PageHeader,
  Prazo,
  StatusPill,
  Tabs,
  useToast,
  Termo,
} from '../components'
import { formatarData } from '../utils/dataHora'
import { mensagemDeErro } from '../utils/mensagemDeErro'

const EM_ANDAMENTO = ['ABERTA', 'EM_SELECAO', 'PREENCHIDA']

function Bolsa({ bolsa, comEdital }) {
  return (
    <span>
      <span className="block font-medium text-gray-900">
        {bolsa.modalidade} · {bolsa.carga_horaria_semanal}h
      </span>
      <span className="text-xs text-gray-500">
        {bolsa.projeto_titulo}
        {comEdital && (
          <>
            {' '}
            · <span className="font-mono">{bolsa.edital_ano_codigo}</span>
          </>
        )}
      </span>
    </span>
  )
}

// Relatórios entregues depois do prazo do edital ficam visíveis para a ciência da área.
function ForaDoPrazo({ bolsa }) {
  const nomes = bolsa.relatorios_fora_do_prazo
  if (nomes.length === 0) return null
  return (
    <StatusPill
      size="sm"
      status="PENDENTE"
      label={`Relatório fora do prazo: ${nomes.join(', ')}`}
    />
  )
}

function Vigencia({ bolsa }) {
  if (!bolsa.data_fim_vigencia) return <span className="text-gray-400">Não definida</span>
  const dias = bolsa.dias_ate_fim_vigencia
  return (
    <span>
      <span className="block tabular-nums">até {formatarData(bolsa.data_fim_vigencia)}</span>
      {dias < 0 ? (
        <span className="text-xs text-red-600">Vigência encerrada</span>
      ) : (
        <Prazo dias={dias} prefixo="Termina" />
      )}
    </span>
  )
}

function Situacao({ bolsa }) {
  if (bolsa.pode_finalizar) {
    return <StatusPill label="Pronta para finalizar" tone="success" />
  }
  const total = bolsa.motivos_bloqueio.length
  return (
    <span title={bolsa.motivos_bloqueio.join('\n')}>
      <StatusPill
        label={`${total} ${total === 1 ? 'pendência' : 'pendências'}`}
        tone={bolsa.dias_ate_fim_vigencia < 0 ? 'danger' : 'warning'}
      />
    </span>
  )
}

function Ciencia({ bolsa, onCiencia }) {
  const [enviando, setEnviando] = useState(false)
  // Encerrada sem finalização do projeto: foi encerrada pela própria área.
  if (!bolsa.finalizada_em) {
    return <span className="text-xs text-gray-400">Encerrada pela coordenação de área</span>
  }
  if (bolsa.ciencia_finalizacao_em) {
    return (
      <span className="text-xs text-gray-400">
        Ciente em {formatarData(bolsa.ciencia_finalizacao_em)}
      </span>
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

export default function FinalizacaoBolsasPage() {
  const toast = useToast()
  const [aba, setAba] = useState('finalizadas')
  const [bolsas, setBolsas] = useState(null)
  const [erro, setErro] = useState('')
  const [versao, setVersao] = useState(0)

  useEffect(() => {
    let ativo = true
    bolsistasFetch('/bolsas/')
      .then(async (response) => {
        const dados = await response.json().catch(() => null)
        if (!response.ok || !Array.isArray(dados)) {
          throw new Error(mensagemDeErro(dados, 'Não foi possível carregar as bolsas.'))
        }
        if (ativo) {
          setBolsas(dados)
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

  async function tomarCiencia(bolsa) {
    const response = await bolsasFetch(`/${bolsa.id}/ciencia-finalizacao/`, { method: 'POST' })
    const dados = await response.json().catch(() => null)
    if (!response.ok) {
      toast({
        message: mensagemDeErro(dados, 'Não foi possível registrar a ciência.'),
        tone: 'error',
      })
      return
    }
    toast({ message: 'Ciência registrada.', tone: 'success' })
    setVersao((atual) => atual + 1)
  }

  const lista = bolsas ?? []
  const finalizadas = lista
    .filter((bolsa) => bolsa.status === 'ENCERRADA')
    .sort((a, b) => (b.finalizada_em ?? '').localeCompare(a.finalizada_em ?? ''))
  const andamento = lista
    .filter((bolsa) => EM_ANDAMENTO.includes(bolsa.status))
    .sort((a, b) => (a.data_fim_vigencia ?? '9').localeCompare(b.data_fim_vigencia ?? '9'))
  const semCiencia = finalizadas.filter(
    (bolsa) => bolsa.finalizada_em && !bolsa.ciencia_finalizacao_em
  ).length

  const linhasFinalizadas = finalizadas.map((bolsa) => [
    <Bolsa key="bolsa" bolsa={bolsa} comEdital />,
    <span key="bolsistas" className="flex flex-col items-start gap-1">
      {bolsa.bolsistas_nomes.join(', ') || '—'}
      <ForaDoPrazo bolsa={bolsa} />
    </span>,
    bolsa.finalizada_por_nome || bolsa.coordenador_projeto_nome,
    bolsa.finalizada_em ? formatarData(bolsa.finalizada_em) : '—',
    <div key="ciencia" className="text-right">
      <Ciencia bolsa={bolsa} onCiencia={() => tomarCiencia(bolsa)} />
    </div>,
  ])

  const linhasAndamento = andamento.map((bolsa) => [
    <Bolsa key="bolsa" bolsa={bolsa} />,
    bolsa.coordenador_projeto_nome,
    <Vigencia key="vigencia" bolsa={bolsa} />,
    <span key="relatorios" className="flex flex-col items-start gap-1">
      <span className="tabular-nums">
        {bolsa.relatorios_aprovados}/{bolsa.total_bolsistas} aprovados
      </span>
      <ForaDoPrazo bolsa={bolsa} />
    </span>,
    <Situacao key="situacao" bolsa={bolsa} />,
  ])

  return (
    <>
      <PageHeader
        title="Finalização de bolsas"
        description={
          <>
            Os coordenadores de projeto fazem a <Termo id="finalizacao">finalização</Termo>. Aqui
            você <Termo id="ciencia">toma ciência</Termo> e acompanha o andamento.
          </>
        }
      />
      {erro && <Alert tone="error">{erro}</Alert>}

      <Tabs
        value={aba}
        onChange={setAba}
        tabs={[
          { id: 'finalizadas', label: 'Finalizadas', count: semCiencia },
          { id: 'andamento', label: 'Em andamento', count: andamento.length },
        ]}
      />

      {aba === 'finalizadas' ? (
        <DataTable
          columns={['Bolsa', 'Bolsistas', 'Finalizada por', 'Em', '']}
          rows={linhasFinalizadas}
          loading={!bolsas && !erro}
          emptyMessage="Nenhuma bolsa da área foi finalizada ainda."
        />
      ) : (
        <>
          <Hint>
            Somente leitura: a finalização é feita pelo coordenador do projeto quando não há
            pendências.
          </Hint>
          <DataTable
            columns={['Bolsa', 'Coordenador', 'Vigência', 'Relatórios finais', 'Situação']}
            rows={linhasAndamento}
            loading={!bolsas && !erro}
            emptyMessage="Nenhuma bolsa em andamento na área."
          />
        </>
      )}
    </>
  )
}
