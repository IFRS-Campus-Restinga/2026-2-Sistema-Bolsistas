import { useEffect, useState } from 'react'
import { frequenciasFetch } from '../api'
import {
  Alert,
  Avatar,
  Button,
  Card,
  Carregando,
  EmptyState,
  IconAlertTriangle,
  IconCalendarCheck,
  IconCheckCircle,
  IconClock,
  IconDownload,
  IconFileText,
  PageHeader,
  Select,
  StatCard,
  StatusPill,
  useToast,
  Termo,
} from '../components'
import { formatarData, formatarDataHora } from '../utils/dataHora'
import { formatarMoeda } from '../utils/formatarMoeda'
import { formatarMesCurto } from '../utils/mesReferencia'
import { mensagemDeErro } from '../utils/mensagemDeErro'
import { ComprovantesDoMesModal, LancamentoFrequenciaModal } from './FrequenciaMensal'

const MESES_NO_SELETOR = 6

// "2026-10" menos n meses, sem relógio: a base é o mês atual informado pelo servidor.
function mesAnterior(mes, quantos) {
  const [ano, numero] = mes.split('-').map(Number)
  const total = ano * 12 + (numero - 1) - quantos
  return `${Math.floor(total / 12)}-${String((total % 12) + 1).padStart(2, '0')}`
}

function iniciais(nome) {
  const partes = (nome || '?').trim().split(/\s+/)
  return (partes[0][0] + (partes.length > 1 ? partes.at(-1)[0] : '')).toUpperCase()
}

/**
 * Frequências e pagamentos do coordenador de projeto, como no protótipo: a avaliação do mês
 * (checklist) define a frequência e o pagamento, e cada lançamento emite um comprovante.
 */
export default function FrequenciasPage() {
  const toast = useToast()
  const [mesAtualDoServidor, setMesAtualDoServidor] = useState(null)
  const [mes, setMes] = useState(null)
  const [linhas, setLinhas] = useState(null)
  const [solicitacoes, setSolicitacoes] = useState([])
  const [erro, setErro] = useState('')
  const [lancando, setLancando] = useState(null)
  const [comprovante, setComprovante] = useState(null)
  const [exportando, setExportando] = useState(false)
  const [versao, setVersao] = useState(0)

  useEffect(() => {
    let ativo = true
    async function carregar() {
      try {
        const [rMes, rSolicitacoes] = await Promise.all([
          frequenciasFetch(mes ? `/?mes=${mes}` : '/'),
          frequenciasFetch('/solicitacoes/recebidas/'),
        ])
        const [dMes, dSolicitacoes] = await Promise.all(
          [rMes, rSolicitacoes].map((r) => r.json().catch(() => null))
        )
        if (!rMes.ok || !Array.isArray(dMes?.bolsistas)) {
          throw new Error(mensagemDeErro(dMes, 'Não foi possível carregar as frequências.'))
        }
        if (!ativo) return
        if (!mes) {
          // Primeira carga: o servidor diz o mês atual; o padrão é o mês anterior.
          setMesAtualDoServidor(dMes.mes)
          setMes(mesAnterior(dMes.mes, 1))
          return
        }
        setLinhas(dMes.bolsistas)
        setSolicitacoes(Array.isArray(dSolicitacoes) ? dSolicitacoes : [])
        setErro('')
      } catch (e) {
        if (ativo) setErro(e.message)
      }
    }
    carregar()
    return () => {
      ativo = false
    }
  }, [mes, versao])

  const meses = mesAtualDoServidor
    ? Array.from({ length: MESES_NO_SELETOR }, (_, i) => mesAnterior(mesAtualDoServidor, i))
    : []
  const lista = linhas ?? []
  const contar = (filtro) => lista.filter(filtro).length
  const indicadores = {
    lancar: contar((linha) => !linha.frequencia),
    aguardando: contar((linha) => linha.frequencia?.aguarda_area),
    autorizados: contar((linha) => linha.frequencia?.status_pagamento === 'AUTORIZADO'),
    negados: contar((linha) => linha.frequencia?.status_pagamento === 'NEGADO'),
  }

  async function exportar() {
    setExportando(true)
    try {
      const response = await frequenciasFetch('/exportar/')
      if (!response.ok) throw new Error('Não foi possível exportar o acompanhamento.')
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement('a')
      link.href = url
      link.download = `acompanhamento-${mesAtualDoServidor}.xlsx`
      link.click()
      // Libera o blob só depois que o navegador começou o download (Firefox e Safari).
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (e) {
      toast({ message: e.message, tone: 'error' })
    } finally {
      setExportando(false)
    }
  }

  return (
    <>
      <PageHeader
        title="Frequências e pagamentos"
        description={
          <>
            A avaliação do mês define a frequência e o pagamento. Lance até o{' '}
            <Termo id="diaLimite">dia-limite</Termo> do edital; cada lançamento emite um
            comprovante.
          </>
        }
        action={
          <>
            <Button variant="ghost" size="sm" onClick={exportar} loading={exportando}>
              <IconDownload size={14} /> Exportar
            </Button>
            <Select value={mes ?? ''} onChange={(e) => setMes(e.target.value)} className="w-40!">
              {meses.map((opcao) => (
                <option key={opcao} value={opcao}>
                  {formatarMesCurto(opcao)}
                </option>
              ))}
            </Select>
          </>
        }
      />
      {erro && <Alert tone="error">{erro}</Alert>}

      {solicitacoes.map((solicitacao) => (
        <Alert
          key={solicitacao.id}
          tone="warning"
          title="A coordenação de área solicitou um lançamento"
        >
          {solicitacao.aluno_nome}: frequência de {formatarMesCurto(solicitacao.mes_referencia)}
          {solicitacao.mensagem && ` · ${solicitacao.mensagem}`}
          {solicitacao.mes_referencia !== mes && (
            <Button size="sm" className="mt-2" onClick={() => setMes(solicitacao.mes_referencia)}>
              Abrir {formatarMesCurto(solicitacao.mes_referencia)}
            </Button>
          )}
        </Alert>
      ))}

      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard
          label="A lançar"
          value={indicadores.lancar}
          icon={<IconCalendarCheck />}
          color="orange"
        />
        <StatCard
          label="Aguardando a área"
          value={indicadores.aguardando}
          icon={<IconClock />}
          color="blue"
        />
        <StatCard
          label="Pagamentos autorizados"
          value={indicadores.autorizados}
          icon={<IconCheckCircle />}
          color="green"
        />
        <StatCard
          label="Não autorizados"
          value={indicadores.negados}
          icon={<IconAlertTriangle />}
          color="red"
        />
      </div>

      {!linhas && !erro ? (
        <Carregando texto="Carregando frequências..." />
      ) : lista.length === 0 ? (
        <EmptyState
          icon={<IconCalendarCheck />}
          title="Nenhum bolsista ativo neste mês"
          description="Os bolsistas aparecem a partir do mês de início do vínculo. Escolha outro mês acima."
        />
      ) : (
        <div className="flex flex-col gap-2">
          {lista.map((linha) => (
            <CartaoDoMes
              key={`${linha.vinculo_id}-${linha.mes_referencia}`}
              linha={linha}
              onLancar={() => setLancando(linha)}
              onComprovante={() => setComprovante(linha)}
            />
          ))}
        </div>
      )}

      <p className="mt-4 flex items-center gap-1.5 text-xs text-gray-500">
        <IconClock size={13} /> Lançamentos depois do dia-limite ficam fora do prazo e aguardam a
        coordenação de área. Depois de confirmado, o lançamento só pode ser refeito se a área
        reabrir o mês.
      </p>

      {lancando && (
        <LancamentoFrequenciaModal
          linha={lancando}
          onFechar={() => setLancando(null)}
          onLancada={() => {
            setComprovante(lancando)
            setLancando(null)
            setVersao((n) => n + 1)
          }}
        />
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

function CartaoDoMes({ linha, onLancar, onComprovante }) {
  const { frequencia } = linha
  return (
    <Card className="p-4!">
      <div className="flex flex-wrap items-center gap-4">
        <Avatar initials={iniciais(linha.aluno_nome)} size={34} />
        <div className="min-w-[180px] flex-1">
          <div className="text-[13px] font-semibold text-gray-900">{linha.aluno_nome}</div>
          <div className="text-xs text-gray-500">
            {linha.bolsa.modalidade} · {linha.bolsa.carga_horaria_semanal}h ·{' '}
            {formatarMoeda(linha.bolsa.valor_mensal)}/mês
          </div>
        </div>
        {frequencia ? (
          <>
            <div className="flex flex-col items-start gap-1">
              <StatusPill size="sm" status={frequencia.status} />
              {frequencia.aguarda_area ? (
                <StatusPill size="sm" label="Aguardando autorização da área" tone="warning" />
              ) : (
                <StatusPill
                  size="sm"
                  status={frequencia.status_pagamento}
                  label={
                    frequencia.status_pagamento === 'AUTORIZADO'
                      ? 'Pagamento autorizado'
                      : 'Pagamento não autorizado'
                  }
                />
              )}
            </div>
            <div className="text-right text-xs text-gray-500">
              <div className="font-mono text-gray-700">{frequencia.protocolo}</div>
              <div>
                {formatarDataHora(frequencia.lancada_em)}
                {frequencia.fora_do_prazo && (
                  <span className="text-amber-600"> · fora do prazo</span>
                )}
              </div>
            </div>
            <Button onClick={onComprovante}>
              <IconFileText size={14} /> Comprovante
            </Button>
          </>
        ) : (
          <>
            <div className="text-right text-xs">
              <StatusPill size="sm" status="NAO_INFORMADO" />
              {linha.prazo && (
                <div className={`mt-1 ${linha.fora_do_prazo ? 'text-red-600' : 'text-gray-500'}`}>
                  {linha.fora_do_prazo
                    ? `Prazo encerrado em ${formatarData(linha.prazo)}`
                    : `Prazo: ${formatarData(linha.prazo)}`}
                </div>
              )}
            </div>
            <Button
              variant="primary"
              disabled={!linha.pode_lancar}
              title={linha.pode_lancar ? '' : linha.motivo_bloqueio}
              onClick={onLancar}
            >
              Lançar frequência
            </Button>
          </>
        )}
      </div>
    </Card>
  )
}
