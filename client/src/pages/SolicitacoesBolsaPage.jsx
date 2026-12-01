import { useEffect, useMemo, useState } from 'react'
import { bolsasFetch } from '../api'
import {
  Alert,
  Button,
  Card,
  EmptyState,
  FormActions,
  FormField,
  IconCheckCircle,
  IconHistory,
  KeyValue,
  Modal,
  PageHeader,
  Paginacao,
  Select,
  Tabs,
  TextArea,
  Timeline,
  useConfirm,
  useToast,
} from '../components'
import { formatarData, formatarDataHora } from '../utils/dataHora'
import { formatarMoeda } from '../utils/formatarMoeda'

const POR_PAGINA = 10

async function lerJson(res, mensagem) {
  if (res.ok) return res.json()
  const corpo = await res.json().catch(() => null)
  throw new Error(corpo?.justificativa?.[0] || corpo?.detail || mensagem)
}

function nomeDaBolsa(bolsa) {
  return `${bolsa.projeto_titulo} · ${bolsa.modalidade} ${bolsa.carga_horaria_semanal}h`
}

/** Revisão pedida pelo administrador (US102): mensagem e, na reanálise, a decisão anterior. */
function AvisoDeRevisao({ revisao }) {
  const anterior = revisao.decisao_anterior
  return (
    <Alert
      tone="warning"
      title={`${revisao.tipo === 'COBRANCA' ? 'Análise cobrada' : 'Reanálise pedida'} pelo administrador · ${revisao.por}, ${formatarDataHora(revisao.em)}`}
    >
      <span className="block">“{revisao.mensagem}”</span>
      {anterior && (
        <span className="mt-1.5 block text-xs">
          Decisão anterior:{' '}
          <strong>{anterior.status === 'REJEITADA' ? 'rejeitada' : 'aprovada'}</strong>
          {anterior.por && ` por ${anterior.por}`}
          {anterior.em && ` em ${formatarData(anterior.em)}`}
          {anterior.justificativa && `. ${anterior.justificativa}`}
        </span>
      )}
    </Alert>
  )
}

function CartaoSolicitacao({ bolsa, onAprovar, onRejeitar }) {
  return (
    <Card className={bolsa.revisao ? 'border-amber-300!' : ''}>
      {bolsa.revisao && <AvisoDeRevisao revisao={bolsa.revisao} />}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h3 className="text-[15px] font-semibold text-gray-900">{bolsa.projeto_titulo}</h3>
          <div className="mt-0.5 text-xs text-gray-500">
            {bolsa.modalidade} · {bolsa.carga_horaria_semanal}h · {bolsa.tipo_display} ·{' '}
            {bolsa.coordenador_projeto_nome}
          </div>
          <div className="mt-0.5 text-xs text-gray-400">
            Solicitada {formatarDataHora(bolsa.data_solicitacao)} · edital{' '}
            <span className="font-mono">{bolsa.edital_ano_codigo}</span>
          </div>
        </div>
        <div className="flex gap-2">
          <Button onClick={onRejeitar}>Rejeitar</Button>
          <Button variant="accent" onClick={onAprovar}>
            Aprovar
          </Button>
        </div>
      </div>
      <dl className="mt-4 grid grid-cols-2 gap-4 border-t border-gray-100 pt-4 sm:grid-cols-4">
        <KeyValue label="Valor mensal">{formatarMoeda(bolsa.valor_mensal)}</KeyValue>
        <KeyValue label="Vagas">{bolsa.quantidade_vagas}</KeyValue>
        <KeyValue label="Vigência">
          {bolsa.inicio_vigencia
            ? `${formatarData(bolsa.inicio_vigencia)} – ${formatarData(bolsa.fim_vigencia)}`
            : 'Não definida'}
        </KeyValue>
        <KeyValue label="Nota mínima">
          {bolsa.nota_minima != null ? Number(bolsa.nota_minima).toFixed(1) : '—'}
        </KeyValue>
      </dl>
      <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div>
          <div className="text-xs text-gray-500">Pré-requisitos</div>
          <p className="mt-0.5 text-[13px] whitespace-pre-line text-gray-700">
            {bolsa.prerequisitos || 'Não informado.'}
          </p>
        </div>
        <div>
          <div className="text-xs text-gray-500">Metodologia de avaliação</div>
          <p className="mt-0.5 text-[13px] whitespace-pre-line text-gray-700">
            {bolsa.metodologia_avaliacao || 'Não informada.'}
          </p>
        </div>
      </div>
    </Card>
  )
}

function HistoricoDecisoes({ historico }) {
  const [bolsaId, setBolsaId] = useState('')
  const [pagina, setPagina] = useState(1)

  // Opções do filtro: só as bolsas que têm decisão, em ordem alfabética.
  const opcoes = useMemo(() => {
    const unicas = new Map(historico.map((item) => [item.bolsa.id, item.bolsa]))
    return [...unicas.values()].sort((a, b) => nomeDaBolsa(a).localeCompare(nomeDaBolsa(b)))
  }, [historico])

  const filtrado = bolsaId
    ? historico.filter((item) => String(item.bolsa.id) === bolsaId)
    : historico
  const visiveis = filtrado.slice((pagina - 1) * POR_PAGINA, pagina * POR_PAGINA)

  if (historico.length === 0) {
    return (
      <EmptyState
        icon={<IconHistory />}
        title="Nenhuma decisão registrada"
        description="As aprovações e rejeições das bolsas da área aparecem aqui."
      />
    )
  }

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Select
          aria-label="Filtrar por bolsa"
          className="w-full sm:w-96"
          value={bolsaId}
          onChange={(e) => {
            setBolsaId(e.target.value)
            setPagina(1)
          }}
        >
          <option value="">Todas as bolsas</option>
          {opcoes.map((bolsa) => (
            <option key={bolsa.id} value={bolsa.id}>
              {nomeDaBolsa(bolsa)} · {bolsa.edital_ano_codigo}
            </option>
          ))}
        </Select>
        <span className="text-xs text-gray-500">
          {filtrado.length} {filtrado.length === 1 ? 'decisão' : 'decisões'}
        </span>
      </div>
      <Card>
        <Timeline
          items={visiveis.map((item) => ({
            id: String(item.id),
            tone: item.acao === 'REJEICAO' ? 'danger' : 'success',
            title: (
              <>
                <strong>{item.acao === 'REJEICAO' ? 'Rejeição' : 'Aprovação'}</strong> ·{' '}
                <span className="text-gray-600">{nomeDaBolsa(item.bolsa)}</span>
              </>
            ),
            meta: `${item.usuario_nome || 'Usuário removido'} · ${formatarDataHora(item.data_hora)} · solicitada por ${item.bolsa.coordenador_projeto_nome}`,
            body: item.justificativa || undefined,
          }))}
        />
      </Card>
      <Paginacao
        pagina={pagina}
        porPagina={POR_PAGINA}
        totalItens={filtrado.length}
        onMudar={setPagina}
      />
    </>
  )
}

export default function SolicitacoesBolsaPage() {
  const confirmar = useConfirm()
  const toast = useToast()

  const [aba, setAba] = useState('pendentes')
  const [dados, setDados] = useState(null)
  const [erro, setErro] = useState('')
  const [versao, setVersao] = useState(0)

  const [rejeitando, setRejeitando] = useState(null)
  const [justificativa, setJustificativa] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [erroRejeitar, setErroRejeitar] = useState('')

  useEffect(() => {
    let ativo = true
    Promise.all([
      bolsasFetch('/').then((res) => lerJson(res, 'Não foi possível carregar as bolsas.')),
      bolsasFetch('/historico-decisoes/').then((res) =>
        lerJson(res, 'Não foi possível carregar o histórico de decisões.')
      ),
    ])
      .then(([bolsas, historico]) => {
        if (ativo) setDados({ bolsas, historico })
      })
      .catch((e) => {
        if (ativo) setErro(e.message)
      })
    return () => {
      ativo = false
    }
  }, [versao])

  // Revisões pedidas pelo administrador aparecem primeiro.
  const pendentes = (dados?.bolsas ?? [])
    .filter((bolsa) => bolsa.status === 'SOLICITADA')
    .sort((a, b) => Number(Boolean(b.revisao)) - Number(Boolean(a.revisao)))
  const historico = dados?.historico ?? []

  function aprovar(bolsa) {
    confirmar({
      title: 'Aprovar bolsa',
      message: `A bolsa do projeto "${bolsa.projeto_titulo}" ficará aberta para inscrições.`,
      confirmLabel: 'Aprovar',
      tone: 'accent',
      onConfirm: async () => {
        await lerJson(
          await bolsasFetch(`/${bolsa.id}/aprovar/`, { method: 'POST' }),
          'Erro ao aprovar a bolsa.'
        )
        toast({ message: 'Bolsa aprovada.', tone: 'success' })
        setVersao((v) => v + 1)
      },
    })
  }

  function abrirRejeicao(bolsa) {
    setRejeitando(bolsa)
    setJustificativa('')
    setErroRejeitar('')
  }

  async function rejeitar() {
    setEnviando(true)
    setErroRejeitar('')
    try {
      await lerJson(
        await bolsasFetch(`/${rejeitando.id}/rejeitar/`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ justificativa }),
        }),
        'Erro ao rejeitar a bolsa.'
      )
      setRejeitando(null)
      toast({ message: 'Bolsa rejeitada.', tone: 'success' })
      setVersao((v) => v + 1)
    } catch (e) {
      setErroRejeitar(e.message)
    } finally {
      setEnviando(false)
    }
  }

  return (
    <>
      <PageHeader
        title="Solicitações de bolsa"
        description="Analise os pedidos dos coordenadores de projeto e consulte as decisões já tomadas."
      />

      {erro && <Alert tone="error">{erro}</Alert>}

      <Tabs
        value={aba}
        onChange={setAba}
        tabs={[
          { id: 'pendentes', label: 'Aguardando análise', count: pendentes.length },
          { id: 'historico', label: 'Histórico de decisões', count: historico.length },
        ]}
      />

      {!dados && !erro ? (
        <p className="text-sm text-gray-400">Carregando…</p>
      ) : aba === 'pendentes' ? (
        pendentes.length === 0 ? (
          <EmptyState
            icon={<IconCheckCircle />}
            title="Nenhuma solicitação aguardando"
            description="Quando um coordenador de projeto solicitar uma bolsa, ela aparece aqui."
          />
        ) : (
          <div className="space-y-3">
            {pendentes.map((bolsa) => (
              <CartaoSolicitacao
                key={bolsa.id}
                bolsa={bolsa}
                onAprovar={() => aprovar(bolsa)}
                onRejeitar={() => abrirRejeicao(bolsa)}
              />
            ))}
          </div>
        )
      ) : (
        <HistoricoDecisoes historico={historico} />
      )}

      {rejeitando && (
        <Modal
          title="Rejeitar solicitação"
          description="O coordenador do projeto verá a justificativa."
          onClose={() => setRejeitando(null)}
        >
          {erroRejeitar && <Alert tone="error">{erroRejeitar}</Alert>}
          <FormField label="Justificativa">
            <TextArea
              rows={4}
              value={justificativa}
              onChange={(e) => setJustificativa(e.target.value)}
            />
          </FormField>
          <FormActions>
            <Button onClick={() => setRejeitando(null)} disabled={enviando}>
              Cancelar
            </Button>
            <Button
              variant="danger"
              onClick={rejeitar}
              disabled={!justificativa.trim()}
              loading={enviando}
            >
              Rejeitar
            </Button>
          </FormActions>
        </Modal>
      )}
    </>
  )
}
