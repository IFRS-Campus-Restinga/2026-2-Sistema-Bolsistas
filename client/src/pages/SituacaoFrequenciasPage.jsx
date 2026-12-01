import { useEffect, useState } from 'react'
import { frequenciasFetch } from '../api'
import {
  Alert,
  Button,
  Card,
  DataTable,
  FormField,
  IconDownload,
  PageHeader,
  Select,
  StatusPill,
  Tabs,
  useConfirm,
  useToast,
} from '../components'
import { formatarData } from '../utils/dataHora'
import { formatarMoeda } from '../utils/formatarMoeda'
import { formatarMesCurto } from '../utils/mesReferencia'
import { mensagemDeErro } from '../utils/mensagemDeErro'
import FormularioFrequenciaEditor from './FormularioFrequenciaEditor'
import { ComprovantesDoMesModal } from './FrequenciaMensal'

const MESES_NO_SELETOR = 6

const SITUACOES = [
  ['AGUARDANDO_AREA', 'Aguardando sua autorização', 'warning'],
  ['ATRASADA', 'Lançamento atrasado', 'danger'],
  ['SOLICITADA', 'Lançamento solicitado', 'info'],
  ['NO_PRAZO', 'Aguardando lançamento', 'neutral'],
  ['REGISTRADA', 'Cumprida', 'success'],
  ['NAO_REGISTRADA', 'Não cumprida', 'danger'],
]
const TOM = Object.fromEntries(SITUACOES.map(([id, , tom]) => [id, tom]))

function mesAnterior(mes, quantos) {
  const [ano, numero] = mes.split('-').map(Number)
  const total = ano * 12 + (numero - 1) - quantos
  return `${Math.floor(total / 12)}-${String((total % 12) + 1).padStart(2, '0')}`
}

/**
 * Frequências da coordenação de área, como no protótipo: por edital e mês, a situação de cada
 * bolsista. A área não decide o pagamento (é do coordenador do projeto no lançamento): ela
 * acompanha, cobra lançamentos atrasados, autoriza os fora do prazo, reabre um mês e exporta.
 */
export default function SituacaoFrequenciasPage() {
  const confirmar = useConfirm()
  const toast = useToast()
  const [dados, setDados] = useState(null)
  const [filtros, setFiltros] = useState({ edital: '', mes: '' })
  const [situacao, setSituacao] = useState('TODOS')
  const [erro, setErro] = useState('')
  const [versao, setVersao] = useState(0)
  const [comprovante, setComprovante] = useState(null)
  const [exportando, setExportando] = useState(false)
  const [aba, setAba] = useState('lancamentos')

  useEffect(() => {
    let ativo = true
    const consulta = new URLSearchParams(
      Object.entries(filtros).filter(([, valor]) => valor)
    ).toString()
    frequenciasFetch(`/area/${consulta ? `?${consulta}` : ''}`)
      .then(async (res) => {
        const corpo = await res.json().catch(() => null)
        if (!res.ok) throw new Error(mensagemDeErro(corpo, 'Não foi possível carregar.'))
        if (ativo) {
          setDados(corpo)
          setErro('')
        }
      })
      .catch((e) => ativo && setErro(e.message))
    return () => {
      ativo = false
    }
  }, [filtros, versao])

  const recarregar = () => setVersao((n) => n + 1)
  const linhas = dados?.bolsistas ?? []
  const visiveis = linhas.filter((linha) => situacao === 'TODOS' || linha.situacao === situacao)
  const edital = dados?.editais.find((item) => item.id === dados.edital)
  const meses = dados
    ? Array.from({ length: MESES_NO_SELETOR }, (_, i) => mesAnterior(dados.mes_atual, i + 1))
    : []

  function filtrar(campo, valor) {
    setFiltros((atuais) => ({
      edital: atuais.edital || String(dados?.edital ?? ''),
      mes: atuais.mes || dados?.mes,
      [campo]: valor,
    }))
    setSituacao('TODOS')
  }

  async function postar(caminho, corpo) {
    const res = await frequenciasFetch(caminho, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(corpo ?? {}),
    })
    if (!res.ok) {
      const resposta = await res.json().catch(() => null)
      throw new Error(mensagemDeErro(resposta, 'Não foi possível concluir.'))
    }
  }

  async function solicitar(linha) {
    try {
      await postar('/solicitacoes/', {
        vinculo: linha.vinculo_id,
        mes_referencia: linha.mes_referencia,
      })
      toast({ message: 'Lançamento solicitado ao coordenador do projeto.', tone: 'success' })
      recarregar()
    } catch (e) {
      toast({ message: e.message, tone: 'error' })
    }
  }

  function autorizar(linha) {
    confirmar({
      title: 'Autorizar lançamento fora do prazo',
      message: `O lançamento de ${linha.aluno_nome} passa a valer e o pagamento fica ${linha.frequencia.registrada ? 'autorizado' : 'não autorizado'}, conforme a avaliação do coordenador do projeto.`,
      confirmLabel: 'Autorizar lançamento',
      tone: 'accent',
      onConfirm: async () => {
        await postar(`/${linha.frequencia.id}/autorizar-lancamento/`)
        toast({ message: 'Lançamento autorizado.', tone: 'success' })
        recarregar()
      },
    })
  }

  function reabrir(linha) {
    confirmar({
      title: 'Reabrir o mês',
      message: `O comprovante ${linha.frequencia.protocolo} será anulado (fica no histórico) e o coordenador do projeto poderá lançar de novo, sem precisar de nova autorização.`,
      confirmLabel: 'Reabrir mês',
      tone: 'danger',
      requireReason: true,
      onConfirm: async (motivo) => {
        await postar(`/${linha.frequencia.id}/reabrir/`, { motivo })
        toast({ message: 'Mês reaberto.', tone: 'success' })
        recarregar()
      },
    })
  }

  async function exportar() {
    setExportando(true)
    try {
      const consulta = new URLSearchParams({
        edital: dados.edital,
        mes: dados.mes,
        ...(situacao !== 'TODOS' && { situacao }),
      })
      const res = await frequenciasFetch(`/area/exportar/?${consulta}`)
      if (!res.ok) throw new Error('Não foi possível exportar.')
      const url = URL.createObjectURL(await res.blob())
      const link = document.createElement('a')
      link.href = url
      link.download = `frequencias-${edital?.ano_codigo ?? 'edital'}-${dados.mes}.xlsx`
      link.click()
      // Libera o blob só depois que o navegador começou o download (Firefox e Safari).
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (e) {
      toast({ message: e.message, tone: 'error' })
    } finally {
      setExportando(false)
    }
  }

  const rows = visiveis.map((linha) => {
    const { frequencia } = linha
    const acoes = []
    if (linha.situacao === 'ATRASADA') {
      acoes.push(
        <Button key="solicitar" size="sm" variant="primary" onClick={() => solicitar(linha)}>
          Solicitar lançamento
        </Button>
      )
    }
    if (linha.situacao === 'AGUARDANDO_AREA') {
      acoes.push(
        <Button key="autorizar" size="sm" variant="primary" onClick={() => autorizar(linha)}>
          Autorizar lançamento
        </Button>
      )
    }
    if (frequencia) {
      acoes.push(
        <Button key="comprovante" size="sm" onClick={() => setComprovante(linha)}>
          Comprovante
        </Button>,
        <Button key="reabrir" size="sm" variant="ghost" onClick={() => reabrir(linha)}>
          Reabrir
        </Button>
      )
    }
    return [
      <span key="bolsista">
        <span className="block font-medium text-gray-900">{linha.aluno_nome}</span>
        <span className="text-xs text-gray-500">{linha.aluno_matricula}</span>
      </span>,
      <span key="bolsa">
        <span className="block text-gray-700">{linha.projeto_titulo}</span>
        <span className="text-xs text-gray-500">
          {linha.bolsa.modalidade} · {linha.bolsa.carga_horaria_semanal}h ·{' '}
          {formatarMoeda(linha.bolsa.valor_mensal)}
        </span>
      </span>,
      <StatusPill key="situacao" label={linha.situacao_display} tone={TOM[linha.situacao]} />,
      frequencia ? (
        <StatusPill
          key="pagamento"
          size="sm"
          status={frequencia.status_pagamento}
          label={
            frequencia.status_pagamento === 'AUTORIZADO'
              ? 'Autorizado'
              : frequencia.status_pagamento === 'NEGADO'
                ? 'Não autorizado'
                : 'Pendente'
          }
        />
      ) : (
        <span key="pagamento" className="text-gray-300">
          —
        </span>
      ),
      <span key="prazo" className="text-xs">
        <span className="block text-gray-700 tabular-nums">
          {linha.prazo ? formatarData(linha.prazo) : '—'}
        </span>
        {frequencia?.fora_do_prazo && (
          <span className="text-amber-600">
            lançada em {formatarData(frequencia.lancada_em.slice(0, 10))}
          </span>
        )}
      </span>,
      <div key="acoes" className="flex flex-wrap justify-end gap-1.5">
        {acoes.length > 0 ? (
          acoes
        ) : (
          <span className="text-xs text-gray-400">
            {linha.solicitada_em
              ? `Solicitado em ${formatarData(linha.solicitada_em.slice(0, 10))}`
              : 'Sem ações disponíveis'}
          </span>
        )}
      </div>,
    ]
  })

  return (
    <>
      <PageHeader
        title="Frequências"
        description="Situação mensal dos bolsistas da área por edital. Os pagamentos são decididos pelos coordenadores de projeto no lançamento, com o formulário que você define."
      />
      <Tabs
        value={aba}
        onChange={setAba}
        tabs={[
          { id: 'lancamentos', label: 'Lançamentos' },
          { id: 'formulario', label: 'Formulário de frequência' },
        ]}
      />
      {aba === 'formulario' ? (
        <FormularioFrequenciaEditor />
      ) : (
        <>
          {erro && <Alert tone="error">{erro}</Alert>}
          <Card className="mb-4">
            <div className="flex flex-wrap items-end gap-3">
              <div className="w-80 max-w-full">
                <FormField label="Edital" className="mb-0">
                  <Select
                    value={dados?.edital ?? ''}
                    onChange={(e) => filtrar('edital', e.target.value)}
                  >
                    {(dados?.editais ?? []).map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.ano_codigo} · {item.nome}
                      </option>
                    ))}
                  </Select>
                </FormField>
              </div>
              <div className="w-44">
                <FormField label="Mês de referência" className="mb-0">
                  <Select value={dados?.mes ?? ''} onChange={(e) => filtrar('mes', e.target.value)}>
                    {meses.map((opcao) => (
                      <option key={opcao} value={opcao}>
                        {formatarMesCurto(opcao)}
                      </option>
                    ))}
                  </Select>
                </FormField>
              </div>
              <div className="ml-auto pb-2 text-right text-xs text-gray-500">
                {edital?.dia_limite_frequencia
                  ? `Dia-limite: dia ${edital.dia_limite_frequencia} do mês seguinte`
                  : 'Edital sem dia-limite definido'}
              </div>
            </div>
          </Card>
          <div className="mb-3 flex flex-wrap gap-1.5">
            {[['TODOS', 'Todos'], ...SITUACOES].map(([id, rotulo]) => {
              const quantidade =
                id === 'TODOS' ? linhas.length : linhas.filter((l) => l.situacao === id).length
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => setSituacao(id)}
                  className={`cursor-pointer rounded-full border-0 px-3 py-1 text-xs font-medium transition-colors ${situacao === id ? 'bg-gray-900 text-white' : 'bg-white text-gray-600 ring-1 ring-gray-200 hover:ring-gray-300'}`}
                >
                  {rotulo} · {quantidade}
                </button>
              )
            })}
          </div>
          <div className="mb-2 flex items-center justify-between">
            <span role="status" className="text-[13px] text-gray-500">
              {visiveis.length === 1 ? '1 bolsista' : `${visiveis.length} bolsistas`}
            </span>
            <Button
              size="sm"
              disabled={visiveis.length === 0}
              loading={exportando}
              onClick={exportar}
            >
              <IconDownload size={14} /> Exportar Excel
            </Button>
          </div>
          <DataTable
            columns={['Bolsista', 'Projeto · bolsa', 'Situação', 'Pagamento', 'Prazo', '']}
            rows={rows}
            loading={!dados && !erro}
            emptyMessage="Nenhum bolsista nesta situação."
          />
        </>
      )}
      {comprovante && (
        <ComprovantesDoMesModal
          vinculoId={comprovante.vinculo_id}
          mes={comprovante.mes_referencia}
          onFechar={() => setComprovante(null)}
        />
      )}
    </>
  )
}
