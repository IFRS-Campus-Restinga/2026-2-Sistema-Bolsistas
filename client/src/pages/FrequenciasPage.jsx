import { useEffect, useState } from 'react'
import { frequenciasFetch } from '../api'
import {
  Alert,
  Avatar,
  Button,
  Card,
  Carregando,
  EmptyState,
  IconCalendarCheck,
  IconDownload,
  PageHeader,
  Select,
  StatusPill,
  TextInput,
  useConfirm,
  useToast,
} from '../components'
import { formatarData } from '../utils/dataHora'
import { formatarMes, formatarMesCurto } from '../utils/mesReferencia'
import { mensagemDeErro } from '../utils/mensagemDeErro'
import MotivoModal from './MotivoModal'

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

const ROTULO_PAGAMENTO = {
  PENDENTE: 'Pagamento pendente',
  AUTORIZADO: 'Pagamento autorizado',
  NEGADO: 'Pagamento negado',
}

/**
 * Frequências do coordenador de projeto, como no protótipo: escolhe o mês e lança, para cada
 * bolsista, cumprida ou não cumprida com observação. O pagamento também é decidido aqui.
 */
export default function FrequenciasPage() {
  const confirmar = useConfirm()
  const toast = useToast()
  const [mesAtualDoServidor, setMesAtualDoServidor] = useState(null)
  const [mes, setMes] = useState(null)
  const [linhas, setLinhas] = useState(null)
  const [solicitacoes, setSolicitacoes] = useState([])
  const [erro, setErro] = useState('')
  const [negando, setNegando] = useState(null)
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

  const recarregar = () => setVersao((n) => n + 1)
  const meses = mesAtualDoServidor
    ? Array.from({ length: MESES_NO_SELETOR }, (_, i) => mesAnterior(mesAtualDoServidor, i))
    : []

  async function decidirPagamento(linha, autorizar, justificativa = '') {
    const response = await frequenciasFetch(`/${linha.frequencia.id}/pagamento/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ autorizar, justificativa }),
    })
    const dados = await response.json().catch(() => null)
    if (!response.ok) {
      throw new Error(mensagemDeErro(dados, 'Não foi possível registrar a decisão do pagamento.'))
    }
    recarregar()
  }

  function autorizar(linha) {
    confirmar({
      title: 'Autorizar pagamento',
      message: `O pagamento de ${linha.aluno_nome} referente a ${formatarMes(linha.mes_referencia)} será autorizado. A decisão não pode ser alterada depois.`,
      confirmLabel: 'Autorizar',
      tone: 'accent',
      onConfirm: async () => {
        await decidirPagamento(linha, true)
        toast({ message: 'Pagamento autorizado.', tone: 'success' })
      },
    })
  }

  async function marcarComoLida(solicitacao) {
    const response = await frequenciasFetch(`/solicitacoes/${solicitacao.id}/ciencia/`, {
      method: 'POST',
    })
    if (!response.ok) {
      toast({ message: 'Não foi possível registrar a ciência.', tone: 'error' })
      return
    }
    recarregar()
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
        title="Frequências"
        description="Lance a frequência de cada mês até o dia-limite do edital. Lançamentos depois do prazo ficam marcados como fora do prazo."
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

      {solicitacoes
        .filter((solicitacao) => !solicitacao.lida_em)
        .map((solicitacao) => (
          <Alert
            key={solicitacao.id}
            tone="warning"
            title="A coordenação de área solicitou um lançamento"
          >
            {solicitacao.aluno_nome}: frequência de {formatarMesCurto(solicitacao.mes_referencia)}.
            {solicitacao.mensagem && <span className="block">“{solicitacao.mensagem}”</span>}
            <span className="mt-2 flex gap-2">
              <Button size="sm" onClick={() => marcarComoLida(solicitacao)}>
                Marcar como lida
              </Button>
              <Button
                size="sm"
                variant="primary"
                onClick={() => setMes(solicitacao.mes_referencia)}
              >
                Ir para o mês
              </Button>
            </span>
          </Alert>
        ))}

      {!linhas && !erro ? (
        <Carregando texto="Carregando frequências..." />
      ) : linhas?.length === 0 ? (
        <EmptyState
          icon={<IconCalendarCheck />}
          title="Nenhum bolsista neste mês"
          description="Os bolsistas aparecem nos meses em que estiveram vinculados à bolsa."
        />
      ) : (
        <div className="flex flex-col gap-2">
          {(linhas ?? []).map((linha) => (
            <CartaoFrequencia
              key={`${linha.vinculo_id}-${linha.mes_referencia}`}
              linha={linha}
              onLancada={(frequencia) => {
                toast({
                  message: frequencia.fora_do_prazo
                    ? 'Frequência lançada fora do prazo do edital.'
                    : 'Frequência lançada.',
                  tone: 'success',
                })
                recarregar()
              }}
              onAutorizar={() => autorizar(linha)}
              onNegar={() => setNegando(linha)}
            />
          ))}
        </div>
      )}

      {negando && (
        <MotivoModal
          title="Negar pagamento"
          description={`O pagamento de ${negando.aluno_nome} referente a ${formatarMes(negando.mes_referencia)} será negado. A decisão não pode ser alterada depois.`}
          label="Justificativa"
          confirmLabel="Negar pagamento"
          onClose={() => setNegando(null)}
          onConfirm={async (justificativa) => {
            await decidirPagamento(negando, false, justificativa)
            setNegando(null)
            toast({ message: 'Pagamento negado.', tone: 'success' })
          }}
        />
      )}
    </>
  )
}

function CartaoFrequencia({ linha, onLancada, onAutorizar, onNegar }) {
  const { frequencia } = linha
  const [registrada, setRegistrada] = useState(frequencia ? frequencia.registrada : true)
  const [observacoes, setObservacoes] = useState(frequencia?.observacoes ?? '')
  const [lancando, setLancando] = useState(false)
  const [erro, setErro] = useState('')

  async function lancar() {
    setLancando(true)
    setErro('')
    try {
      const response = await frequenciasFetch('/lancamentos/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          vinculo: linha.vinculo_id,
          mes_referencia: linha.mes_referencia,
          registrada,
          observacoes,
        }),
      })
      const dados = await response.json().catch(() => null)
      if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível lançar.'))
      onLancada(dados)
    } catch (e) {
      setErro(e.message)
    } finally {
      setLancando(false)
    }
  }

  const decidido = frequencia && frequencia.status_pagamento !== 'PENDENTE'
  const segmento =
    'cursor-pointer rounded-md border-0 px-3 py-1.5 text-xs font-medium leading-[normal]'

  return (
    <Card className="p-4!">
      <div className="flex flex-wrap items-center gap-4">
        <Avatar initials={iniciais(linha.aluno_nome)} size={32} />
        <div className="min-w-[180px] flex-1">
          <div className="text-[13px] font-semibold text-gray-900">{linha.aluno_nome}</div>
          <div className="mt-0.5 flex flex-wrap items-center gap-1.5">
            <StatusPill size="sm" status={linha.status} />
            {frequencia && (
              <StatusPill
                size="sm"
                status={frequencia.status_pagamento}
                label={ROTULO_PAGAMENTO[frequencia.status_pagamento]}
              />
            )}
            {frequencia?.fora_do_prazo && (
              <StatusPill size="sm" label="Fora do prazo" tone="warning" />
            )}
            {linha.status_vinculo === 'DESLIGADO' && <StatusPill size="sm" status="DESLIGADO" />}
          </div>
          <div className={`mt-1 text-xs ${linha.pendente ? 'text-red-600' : 'text-gray-500'}`}>
            {linha.projeto_titulo} ·{' '}
            {linha.pendente
              ? `Prazo vencido em ${formatarData(linha.prazo)}`
              : linha.prazo
                ? `Prazo ${formatarData(linha.prazo)}`
                : 'Sem prazo'}
          </div>
        </div>
        <div className="inline-flex rounded-lg border border-gray-200 p-0.5">
          <button
            type="button"
            disabled={decidido}
            onClick={() => setRegistrada(true)}
            className={`${segmento} ${registrada ? 'bg-emerald-600 text-white' : 'bg-transparent text-gray-600 hover:bg-gray-50'}`}
          >
            Cumprida
          </button>
          <button
            type="button"
            disabled={decidido}
            onClick={() => setRegistrada(false)}
            className={`${segmento} ${!registrada ? 'bg-red-600 text-white' : 'bg-transparent text-gray-600 hover:bg-gray-50'}`}
          >
            Não cumprida
          </button>
        </div>
        <TextInput
          placeholder="Observações (opcional)"
          value={observacoes}
          disabled={decidido}
          onChange={(e) => setObservacoes(e.target.value)}
          className="w-64!"
        />
        <div className="flex flex-wrap gap-1.5">
          <Button
            variant={frequencia ? 'outline' : 'primary'}
            disabled={!linha.pode_lancar}
            title={linha.pode_lancar ? '' : linha.motivo_bloqueio}
            loading={lancando}
            onClick={lancar}
          >
            {frequencia ? 'Atualizar' : 'Lançar'}
          </Button>
          {frequencia?.status_pagamento === 'PENDENTE' && linha.pode_lancar && (
            <>
              {frequencia.registrada && (
                <Button variant="accent" onClick={onAutorizar}>
                  Autorizar
                </Button>
              )}
              <Button variant="ghost" onClick={onNegar}>
                Negar
              </Button>
            </>
          )}
        </div>
      </div>
      {frequencia?.justificativa_pagamento && (
        <p className="mt-2 text-xs text-gray-500">
          Pagamento negado: {frequencia.justificativa_pagamento}
        </p>
      )}
      {erro && <p className="mt-2 text-xs text-red-600">{erro}</p>}
    </Card>
  )
}
