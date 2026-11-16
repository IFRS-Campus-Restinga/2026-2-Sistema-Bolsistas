import { useEffect, useState } from 'react'
import { auditoriaFetch, bolsasFetch } from '../api'
import {
  Alert,
  Button,
  Carregando,
  DataTable,
  Drawer,
  KeyValue,
  PageHeader,
  StatusPill,
  Tabs,
  Timeline,
  useConfirm,
  useToast,
} from '../components'
import { formatarData, formatarDataHora } from '../utils/dataHora'
import { formatarMoeda } from '../utils/formatarMoeda'
import { mensagemDeErro } from '../utils/mensagemDeErro'

// Cabeçalho que filtra as bolsas, como no protótipo (A5).
const GRUPOS = {
  ativas: { label: 'Ativas', status: ['ABERTA', 'EM_SELECAO', 'PREENCHIDA'] },
  solicitadas: { label: 'Solicitadas', status: ['SOLICITADA'] },
  finalizadas: { label: 'Finalizadas', status: ['REJEITADA', 'ENCERRADA', 'CANCELADA'] },
}
const FINALIZADAS = GRUPOS.finalizadas.status

const TOM_DO_LOG = { APROVACAO: 'success', REJEICAO: 'danger', INTERVENCAO: 'warning' }

function BolsaAdminDrawer({ bolsa, onFechar, onAtualizada }) {
  const confirmar = useConfirm()
  const toast = useToast()
  const [historico, setHistorico] = useState(null)

  useEffect(() => {
    let ativo = true
    auditoriaFetch(`/logs/?entidade=BOLSA&entidade_id=${bolsa.id}&por_pagina=100`)
      .then((res) => (res.ok ? res.json() : null))
      .then((dados) => {
        if (ativo) setHistorico(dados?.results ?? [])
      })
      .catch(() => ativo && setHistorico([]))
    return () => {
      ativo = false
    }
  }, [bolsa.id, bolsa.status])

  const comBolsista = bolsa.bolsistas.some((vinculo) =>
    ['ATIVO', 'AGUARDANDO_TERMO'].includes(vinculo.status)
  )
  const podeCancelar = !FINALIZADAS.includes(bolsa.status) && !comBolsista

  const revisavel = ['SOLICITADA', 'REJEITADA', 'ABERTA'].includes(bolsa.status)
  const cobranca = bolsa.status === 'SOLICITADA'

  function pedirRevisao() {
    confirmar({
      title: cobranca
        ? 'Cobrar análise da coordenação de área'
        : 'Pedir reanálise à coordenação de área',
      message: cobranca
        ? 'A coordenação de área recebe uma notificação e a solicitação fica em destaque para ela.'
        : "A decisão atual é desfeita: a bolsa volta para 'Solicitada' e a coordenação de área decide de novo, vendo a decisão anterior e a sua mensagem.",
      confirmLabel: cobranca ? 'Enviar cobrança' : 'Pedir reanálise',
      requireReason: true,
      reasonLabel: 'Mensagem à coordenação de área',
      onConfirm: async (mensagem) => {
        const response = await bolsasFetch(`/${bolsa.id}/revisao/`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ mensagem }),
        })
        const dados = await response.json().catch(() => null)
        if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível enviar.'))
        toast({
          message: cobranca ? 'Cobrança enviada à coordenação de área.' : 'Reanálise pedida.',
          tone: 'success',
        })
        onAtualizada(dados)
      },
    })
  }

  function cancelar() {
    confirmar({
      title: 'Cancelar bolsa',
      message:
        'Ação corretiva do administrador. O coordenador do projeto é notificado e a justificativa fica na auditoria.',
      confirmLabel: 'Cancelar bolsa',
      tone: 'danger',
      requireReason: true,
      onConfirm: async (justificativa) => {
        const response = await bolsasFetch(`/${bolsa.id}/cancelar-admin/`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ justificativa }),
        })
        const dados = await response.json().catch(() => null)
        if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível cancelar.'))
        toast({ message: 'Bolsa cancelada.', tone: 'success' })
        onAtualizada(dados)
      },
    })
  }

  return (
    <Drawer
      title={`${bolsa.modalidade} · ${bolsa.carga_horaria_semanal}h`}
      subtitle={bolsa.projeto_titulo}
      onClose={onFechar}
      footer={
        <>
          {!FINALIZADAS.includes(bolsa.status) && (
            <Button variant="danger" onClick={cancelar} disabled={!podeCancelar}>
              Cancelar bolsa
            </Button>
          )}
          {revisavel && (
            <Button
              variant="primary"
              onClick={pedirRevisao}
              disabled={Boolean(bolsa.motivo_bloqueio_revisao)}
            >
              {cobranca ? 'Cobrar análise' : 'Pedir reanálise'}
            </Button>
          )}
        </>
      }
    >
      <div className="space-y-6 p-5">
        <StatusPill status={bolsa.status} />
        {bolsa.revisao && (
          <Alert
            tone="warning"
            title={`${bolsa.revisao.tipo_display} por ${bolsa.revisao.por} em ${formatarDataHora(bolsa.revisao.em)}`}
          >
            {bolsa.revisao.mensagem}
          </Alert>
        )}
        {revisavel && bolsa.motivo_bloqueio_revisao && (
          <p className="text-xs text-gray-500">
            Revisão indisponível: {bolsa.motivo_bloqueio_revisao}
          </p>
        )}
        {['REJEITADA', 'CANCELADA'].includes(bolsa.status) && bolsa.justificativa_decisao && (
          <Alert
            tone="error"
            title={bolsa.status === 'REJEITADA' ? 'Motivo da rejeição' : 'Motivo do cancelamento'}
          >
            {bolsa.justificativa_decisao}
          </Alert>
        )}
        {!FINALIZADAS.includes(bolsa.status) && comBolsista && (
          <p className="text-xs text-gray-500">
            Cancelamento indisponível: a bolsa tem bolsistas vinculados, que precisam ser desligados
            antes.
          </p>
        )}
        <dl className="grid grid-cols-2 gap-4">
          <KeyValue label="Valor mensal">{formatarMoeda(bolsa.valor_mensal)}</KeyValue>
          <KeyValue label="Vagas">{bolsa.quantidade_vagas}</KeyValue>
          <KeyValue label="Vigência">
            {bolsa.inicio_vigencia
              ? `${formatarData(bolsa.inicio_vigencia)} – ${formatarData(bolsa.fim_vigencia)}`
              : 'Não definida'}
          </KeyValue>
          <KeyValue label="Área">{bolsa.tipo_display}</KeyValue>
          <KeyValue label="Coordenador">{bolsa.coordenador_projeto_nome}</KeyValue>
          <KeyValue label="Edital">
            <span className="font-mono">{bolsa.edital_ano_codigo}</span>
          </KeyValue>
        </dl>
        <section>
          <p className="mb-2 text-xs font-medium text-gray-500">Bolsistas</p>
          {bolsa.bolsistas.length === 0 ? (
            <p className="text-[13px] text-gray-400">Nenhum bolsista vinculado.</p>
          ) : (
            bolsa.bolsistas.map((vinculo) => (
              <div
                key={vinculo.id}
                className="flex items-center justify-between border-b border-gray-100 py-2 text-[13px] last:border-0"
              >
                <span>{vinculo.aluno_nome}</span>
                <StatusPill status={vinculo.status} size="sm" />
              </div>
            ))
          )}
        </section>
        <section>
          <p className="mb-2 text-xs font-medium text-gray-500">Histórico</p>
          {historico === null ? (
            <Carregando texto="Carregando histórico..." />
          ) : (
            <Timeline
              vazio="Sem registros."
              items={historico.map((log) => ({
                id: String(log.id),
                title: log.descricao,
                meta: `${log.usuario_nome || 'Sistema'} · ${formatarDataHora(log.data_hora)}`,
                tone: TOM_DO_LOG[log.acao] ?? 'neutral',
              }))}
            />
          )}
        </section>
      </div>
    </Drawer>
  )
}

/** Bolsas de todas as áreas na visão do administrador, com o painel e a ação corretiva. */
export default function AdminBolsasPage() {
  const [bolsas, setBolsas] = useState(null)
  const [erro, setErro] = useState('')
  const [grupo, setGrupo] = useState('ativas')
  const [aberta, setAberta] = useState(null)
  const [versao, setVersao] = useState(0)

  useEffect(() => {
    let ativo = true
    bolsasFetch('/')
      .then(async (response) => {
        const dados = await response.json().catch(() => null)
        if (!response.ok || !Array.isArray(dados)) {
          throw new Error(mensagemDeErro(dados, 'Não foi possível carregar as bolsas.'))
        }
        if (ativo) setBolsas(dados)
      })
      .catch((e) => ativo && setErro(e.message))
    return () => {
      ativo = false
    }
  }, [versao])

  const lista = (bolsas ?? []).filter((bolsa) => GRUPOS[grupo].status.includes(bolsa.status))
  const bolsa = (bolsas ?? []).find((item) => item.id === aberta)

  return (
    <>
      <PageHeader
        title="Bolsas"
        description="Todas as bolsas de todas as áreas. Clique em uma bolsa para ver o histórico."
      />
      {erro && <Alert tone="error">{erro}</Alert>}
      <Tabs
        value={grupo}
        onChange={setGrupo}
        tabs={Object.entries(GRUPOS).map(([id, item]) => ({
          id,
          label: item.label,
          count: (bolsas ?? []).filter((b) => item.status.includes(b.status)).length,
        }))}
      />
      <DataTable
        columns={['Bolsa', 'Projeto', 'Área', 'Edital', 'Valor', 'Situação']}
        loading={!bolsas && !erro}
        onRowClick={(indice) => setAberta(lista[indice].id)}
        emptyMessage="Nenhuma bolsa nesta situação."
        rows={lista.map((item) => [
          <span key="bolsa" className="font-medium text-gray-900">
            {item.modalidade} · {item.carga_horaria_semanal}h
          </span>,
          item.projeto_titulo,
          item.tipo_display,
          <span key="edital" className="font-mono text-xs">
            {item.edital_ano_codigo}
          </span>,
          <span key="valor" className="tabular-nums">
            {formatarMoeda(item.valor_mensal)}
          </span>,
          <span key="status" className="flex flex-wrap items-center gap-1.5">
            <StatusPill status={item.status} />
            {item.revisao && (
              <StatusPill
                size="sm"
                tone="warning"
                label={item.revisao.tipo === 'COBRANCA' ? 'Análise cobrada' : 'Em reanálise'}
              />
            )}
          </span>,
        ])}
      />
      {bolsa && (
        <BolsaAdminDrawer
          bolsa={bolsa}
          onFechar={() => setAberta(null)}
          onAtualizada={() => setVersao((n) => n + 1)}
        />
      )}
    </>
  )
}
