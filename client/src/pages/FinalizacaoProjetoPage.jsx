import { useEffect, useState } from 'react'
import { bolsasFetch, bolsistasFetch } from '../api'
import {
  Alert,
  Avatar,
  Button,
  Card,
  Carregando,
  EmptyState,
  IconAlertTriangle,
  IconCheckCircle,
  IconFileText,
  IconFlag,
  PageHeader,
  Prazo,
  StatusPill,
  FiltroSelect,
  Tabs,
  useConfirm,
  useToast,
  useVisualizador,
  Termo,
} from '../components'
import { distintosDecrescentes, TODOS } from '../utils/filtros'
import { formatarData, formatarDataHora } from '../utils/dataHora'
import { mensagemDeErro } from '../utils/mensagemDeErro'
import AvaliarRelatorioDrawer from './AvaliarRelatorioDrawer'
import SolicitarRelatorioModal from './SolicitarRelatorioModal'

function iniciais(nome) {
  const partes = (nome || '?').trim().split(/\s+/)
  return (partes[0][0] + (partes.length > 1 ? partes.at(-1)[0] : '')).toUpperCase()
}

function AcaoDoBolsista({ vinculo, encerrada, onSolicitar, onAvaliar }) {
  const { relatorio } = vinculo
  if (encerrada) return <span className="text-xs text-gray-400">Sem ações disponíveis</span>
  if (!relatorio) {
    return vinculo.pode_solicitar_relatorio ? (
      <Button size="sm" onClick={onSolicitar}>
        Solicitar relatório
      </Button>
    ) : (
      <span className="text-xs text-red-600">{vinculo.motivo_bloqueio_solicitacao}</span>
    )
  }
  if (relatorio.situacao === 'AGUARDANDO_AVALIACAO') {
    return (
      <Button size="sm" variant="primary" onClick={onAvaliar}>
        Emitir parecer
      </Button>
    )
  }
  if (relatorio.situacao === 'SOLICITADO') {
    return <span className="text-xs text-gray-500">Aguardando envio do bolsista</span>
  }
  return <span className="text-xs text-gray-400">Sem ações disponíveis</span>
}

function CartaoBolsa({ bolsa, onFinalizar, onSolicitar, onAvaliar, onVer }) {
  const encerrada = bolsa.status === 'ENCERRADA'
  const vencida =
    !encerrada && bolsa.dias_ate_fim_vigencia !== null && bolsa.dias_ate_fim_vigencia < 0

  return (
    <Card padded={false}>
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-gray-100 px-5 py-4">
        <div>
          <div className="text-[15px] font-semibold text-gray-900">{bolsa.projeto_titulo}</div>
          <div className="text-xs text-gray-500">
            {bolsa.modalidade} · {bolsa.carga_horaria_semanal}h ·{' '}
            <span className="font-mono">{bolsa.edital_ano_codigo}</span>
          </div>
          <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-gray-500">
            {bolsa.data_inicio_vigencia
              ? `Vigência ${formatarData(bolsa.data_inicio_vigencia)} – ${formatarData(bolsa.data_fim_vigencia)}`
              : 'Vigência não definida'}
            {vencida ? (
              <StatusPill label="Vigência encerrada" tone="danger" size="sm" />
            ) : (
              !encerrada &&
              bolsa.dias_ate_fim_vigencia !== null && (
                <Prazo dias={bolsa.dias_ate_fim_vigencia} prefixo="Termina" />
              )
            )}
          </div>
        </div>
        {encerrada ? (
          <div className="text-right text-xs text-gray-500">
            <StatusPill status="ENCERRADA" label="Finalizada" />
            <div className="mt-1">
              por {bolsa.finalizada_por_nome || '—'}
              {bolsa.finalizada_em && ` em ${formatarData(bolsa.finalizada_em.slice(0, 10))}`}
            </div>
            <div>
              {bolsa.ciencia_finalizacao_em
                ? `Área ciente em ${formatarDataHora(bolsa.ciencia_finalizacao_em)}`
                : 'Aguardando ciência da área'}
            </div>
          </div>
        ) : (
          <Button variant="accent" disabled={!bolsa.pode_finalizar} onClick={onFinalizar}>
            <IconFlag size={14} /> Finalizar bolsa
          </Button>
        )}
      </div>

      {bolsa.bolsistas.length === 0 ? (
        <p className="px-5 py-4 text-sm text-gray-400">Nenhum bolsista ativo nesta bolsa.</p>
      ) : (
        <ul className="m-0 list-none divide-y divide-gray-100 p-0">
          {bolsa.bolsistas.map((vinculo) => {
            const { relatorio } = vinculo
            return (
              <li key={vinculo.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
                <Avatar initials={iniciais(vinculo.aluno_nome)} size={28} />
                <span className="min-w-[140px] flex-1 text-[13px] font-medium text-gray-900">
                  {vinculo.aluno_nome}
                </span>
                <span className="flex flex-wrap items-center gap-2">
                  {relatorio ? (
                    <StatusPill status={relatorio.situacao} size="sm" />
                  ) : (
                    <span className="text-xs text-gray-400">Relatório não solicitado</span>
                  )}
                  {relatorio?.fora_do_prazo && (
                    <StatusPill label="Fora do prazo" tone="warning" size="sm" />
                  )}
                  {relatorio?.modelo && (
                    <button
                      type="button"
                      onClick={() =>
                        onVer({
                          label: 'Modelo de relatório final',
                          fileName: relatorio.nome_original_modelo || 'modelo',
                          url: relatorio.modelo,
                          owner: vinculo.aluno_nome,
                        })
                      }
                      className="flex cursor-pointer items-center gap-1 border-0 bg-transparent p-0 text-xs text-gray-500 hover:text-gray-900"
                    >
                      <IconFileText size={13} />
                      modelo
                    </button>
                  )}
                  {relatorio?.arquivo && relatorio.situacao !== 'AGUARDANDO_AVALIACAO' && (
                    <button
                      type="button"
                      onClick={() =>
                        onVer({
                          label: 'Relatório final',
                          fileName: relatorio.nome_original || 'relatório',
                          url: relatorio.arquivo,
                          owner: vinculo.aluno_nome,
                        })
                      }
                      className="flex cursor-pointer items-center gap-1 border-0 bg-transparent p-0 text-xs text-gray-500 hover:text-gray-900"
                    >
                      <IconFileText size={13} />
                      relatório
                    </button>
                  )}
                </span>
                <span className="w-56 text-right">
                  <AcaoDoBolsista
                    vinculo={vinculo}
                    encerrada={encerrada}
                    onSolicitar={() => onSolicitar(vinculo)}
                    onAvaliar={() => onAvaliar(vinculo)}
                  />
                </span>
              </li>
            )
          })}
        </ul>
      )}

      {!encerrada && bolsa.motivos_bloqueio.length > 0 && (
        <div className="flex gap-2.5 border-t border-gray-100 bg-gray-50/60 px-5 py-3 text-xs text-gray-600">
          <IconAlertTriangle size={14} className="mt-px shrink-0 text-amber-500" />
          <div>
            <span className="font-medium text-gray-800">Para finalizar, resolva:</span>
            <ul className="mt-0.5 list-disc pl-4">
              {bolsa.motivos_bloqueio.map((motivo) => (
                <li key={motivo}>{motivo}</li>
              ))}
            </ul>
          </div>
        </div>
      )}
      {!encerrada && bolsa.motivos_bloqueio.length === 0 && (
        <div className="flex items-center gap-2 border-t border-gray-100 bg-emerald-50/50 px-5 py-3 text-xs text-emerald-800">
          <IconCheckCircle size={14} /> Sem pendências. A bolsa pode ser finalizada.
        </div>
      )}
    </Card>
  )
}

/**
 * Finalização do coordenador de projeto, como no protótipo: por bolsa, o relatório final
 * de cada bolsista, o parecer e a finalização; a coordenação de área toma ciência.
 */
export default function FinalizacaoProjetoPage() {
  const confirmar = useConfirm()
  const toast = useToast()
  const [bolsas, setBolsas] = useState(null)
  const [erro, setErro] = useState('')
  const [aba, setAba] = useState('andamento')
  const [editalEscolhido, setEditalEscolhido] = useState(null)
  const [avaliando, setAvaliando] = useState(null)
  const [solicitando, setSolicitando] = useState(null)
  const [versao, setVersao] = useState(0)
  const [visualizar, visualizador] = useVisualizador()

  useEffect(() => {
    let ativo = true
    async function carregar() {
      try {
        const response = await bolsistasFetch('/projeto/bolsas/')
        const dados = await response.json().catch(() => null)
        if (!response.ok || !Array.isArray(dados)) {
          throw new Error(mensagemDeErro(dados, 'Não foi possível carregar as bolsas.'))
        }
        if (ativo) {
          setBolsas(dados)
          setErro('')
        }
      } catch (e) {
        if (ativo) setErro(e.message)
      }
    }
    carregar()
    return () => {
      ativo = false
    }
  }, [versao])

  const recarregar = () => setVersao((n) => n + 1)

  function finalizar(bolsa) {
    confirmar({
      title: 'Finalizar bolsa',
      message:
        'Os bolsistas concluem a bolsa e a coordenação de área é notificada para tomar ciência. Esta ação não pode ser desfeita.',
      confirmLabel: 'Finalizar bolsa',
      tone: 'accent',
      onConfirm: async () => {
        const response = await bolsasFetch(`/${bolsa.id}/finalizar/`, { method: 'POST' })
        const dados = await response.json().catch(() => null)
        if (!response.ok) {
          throw new Error(mensagemDeErro(dados, 'Não foi possível finalizar a bolsa.'))
        }
        toast({ message: 'Bolsa finalizada.', tone: 'success' })
        recarregar()
      },
    })
  }

  // Padrão: o edital mais recente com bolsas.
  const editais = distintosDecrescentes((bolsas ?? []).map((bolsa) => bolsa.edital_ano_codigo))
  const edital = editalEscolhido ?? editais[0] ?? TODOS
  const doEdital = (bolsas ?? []).filter(
    (bolsa) => edital === TODOS || bolsa.edital_ano_codigo === edital
  )
  const andamento = doEdital.filter((bolsa) => bolsa.status !== 'ENCERRADA')
  const finalizadas = doEdital.filter((bolsa) => bolsa.status === 'ENCERRADA')
  const lista = aba === 'andamento' ? andamento : finalizadas

  return (
    <>
      <PageHeader
        title="Finalização"
        description={
          <>
            Solicite o <Termo id="relatorioFinal">relatório final</Termo>, emita o{' '}
            <Termo id="parecer">parecer</Termo> e faça a <Termo id="finalizacao">finalização</Termo>{' '}
            da bolsa. A coordenação de área é notificada para{' '}
            <Termo id="ciencia">tomar ciência</Termo>.
          </>
        }
      />
      {erro && <Alert tone="error">{erro}</Alert>}
      {editais.length > 1 && (
        <div className="mb-2 flex justify-end">
          <FiltroSelect
            label="Edital"
            value={edital}
            onChange={setEditalEscolhido}
            opcoes={editais.map((valor) => ({ valor, rotulo: valor }))}
            rotuloTodos="Todos os editais"
          />
        </div>
      )}
      <Tabs
        value={aba}
        onChange={setAba}
        tabs={[
          { id: 'andamento', label: 'Em andamento', count: andamento.length },
          { id: 'finalizadas', label: 'Finalizadas', count: finalizadas.length },
        ]}
      />
      {!bolsas && !erro ? (
        <Carregando texto="Carregando bolsas..." />
      ) : lista.length === 0 ? (
        <EmptyState
          icon={<IconFlag />}
          title={
            aba === 'andamento' ? 'Nenhuma bolsa em andamento' : 'Nenhuma bolsa finalizada ainda'
          }
          description={
            aba === 'andamento'
              ? 'As bolsas com bolsistas aparecem aqui para solicitar o relatório final e finalizar.'
              : 'As bolsas que você finalizar ficam registradas aqui.'
          }
        />
      ) : (
        <div className="flex flex-col gap-4">
          {lista.map((bolsa) => (
            <CartaoBolsa
              key={bolsa.id}
              bolsa={bolsa}
              onFinalizar={() => finalizar(bolsa)}
              onSolicitar={setSolicitando}
              onAvaliar={setAvaliando}
              onVer={visualizar}
            />
          ))}
        </div>
      )}

      {visualizador}
      {solicitando && (
        <SolicitarRelatorioModal
          vinculo={solicitando}
          onFechar={() => setSolicitando(null)}
          onSolicitado={() => {
            setSolicitando(null)
            recarregar()
          }}
        />
      )}
      {avaliando && (
        <AvaliarRelatorioDrawer
          vinculo={avaliando}
          onFechar={() => setAvaliando(null)}
          onAvaliado={() => {
            setAvaliando(null)
            recarregar()
          }}
        />
      )}
    </>
  )
}
