import { useEffect, useState } from 'react'
import { frequenciasFetch } from '../api'
import {
  Alert,
  Button,
  Card,
  Carregando,
  EmptyState,
  IconCalendarCheck,
  IconCheckCircle,
  IconClock,
  IconFileText,
  PageHeader,
  Select,
  StatCard,
  StatusPill,
} from '../components'
import { formatarMoeda } from '../utils/formatarMoeda'
import { formatarMesCurto } from '../utils/mesReferencia'
import { mensagemDeErro } from '../utils/mensagemDeErro'
import { ComprovantesDoMesModal } from './FrequenciaMensal'

function CartaoDoMes({ mes, valorMensal, onComprovante }) {
  const lancada = Boolean(mes.status_pagamento)
  const emAnalise = mes.aguarda_area
  return (
    <Card className="flex flex-col">
      <div className="flex items-center justify-between">
        <span className="text-[15px] font-semibold text-gray-900">
          {formatarMesCurto(mes.mes_referencia)}
        </span>
        {!lancada ? (
          <StatusPill status="NAO_INFORMADO" size="sm" />
        ) : emAnalise ? (
          <StatusPill label="Em análise" tone="warning" size="sm" />
        ) : (
          <StatusPill status={mes.status} size="sm" />
        )}
      </div>
      <div className="my-4 flex min-h-[56px] flex-1 items-center justify-center rounded-lg bg-gray-50 px-4 py-3 text-center">
        <p
          className={`text-[13px] ${mes.observacoes && lancada && !emAnalise ? 'text-gray-700' : 'text-gray-400'}`}
        >
          {!lancada
            ? 'Ainda não lançada.'
            : emAnalise
              ? 'Lançada fora do prazo; aguardando a coordenação de área.'
              : mes.observacoes || 'Sem observações do coordenador.'}
        </p>
      </div>
      <div className="flex items-center justify-between text-xs text-gray-500">
        <span>Pagamento</span>
        {!lancada ? (
          <span>—</span>
        ) : emAnalise ? (
          <StatusPill label="Pendente" tone="warning" size="sm" />
        ) : (
          <StatusPill
            status={mes.status_pagamento}
            label={
              mes.status_pagamento === 'AUTORIZADO'
                ? `Autorizado · ${formatarMoeda(valorMensal)}`
                : 'Não autorizado'
            }
            size="sm"
          />
        )}
      </div>
      {lancada && !emAnalise && (
        <Button size="sm" variant="ghost" className="mt-2 justify-center" onClick={onComprovante}>
          <IconFileText size={14} /> Ver comprovante
        </Button>
      )}
    </Card>
  )
}

/**
 * Minha frequência do aluno, como no protótipo: um card por mês com a avaliação do
 * coordenador, o pagamento e o comprovante.
 */
export default function MinhaFrequenciaPage() {
  const [historico, setHistorico] = useState(null)
  const [erro, setErro] = useState('')
  const [vinculoId, setVinculoId] = useState(null)
  const [comprovante, setComprovante] = useState(null)
  // Intervalo escolhido (meses AAAA-MM); vale para a bolsa em que foi escolhido.
  const [intervalo, setIntervalo] = useState(null)

  useEffect(() => {
    let ativo = true
    frequenciasFetch('/minhas/')
      .then(async (res) => {
        const dados = await res.json().catch(() => null)
        if (!res.ok || !Array.isArray(dados)) {
          throw new Error(mensagemDeErro(dados, 'Não foi possível carregar sua frequência.'))
        }
        if (ativo) setHistorico(dados)
      })
      .catch((e) => ativo && setErro(e.message))
    return () => {
      ativo = false
    }
  }, [])

  if (erro) {
    return (
      <>
        <PageHeader title="Minha frequência" />
        <Alert tone="error">{erro}</Alert>
      </>
    )
  }
  if (!historico) return <Carregando texto="Carregando sua frequência..." />

  // A bolsa em andamento primeiro; as anteriores ficam no seletor.
  const bolsas = [...historico].sort(
    (a, b) => Number(b.status_vinculo === 'ATIVO') - Number(a.status_vinculo === 'ATIVO')
  )
  const bolsa = bolsas.find((item) => item.vinculo_id === vinculoId) ?? bolsas[0]
  if (!bolsa || bolsa.meses.length === 0) {
    return (
      <>
        <PageHeader title="Minha frequência" />
        <EmptyState
          icon={<IconCalendarCheck />}
          title="Sem bolsa ativa"
          description="Sua frequência mensal aparece aqui quando você tiver uma bolsa."
        />
      </>
    )
  }

  // Padrão: os últimos 6 meses, terminando no mês corrente (os meses vêm do mais recente).
  const doIntervalo = intervalo?.vinculoId === bolsa.vinculo_id ? intervalo : null
  const ate = doIntervalo?.ate ?? bolsa.meses[0].mes_referencia
  const de = doIntervalo?.de ?? bolsa.meses[Math.min(5, bolsa.meses.length - 1)].mes_referencia
  const meses = bolsa.meses.filter((mes) => mes.mes_referencia >= de && mes.mes_referencia <= ate)
  function escolher(campo, valor) {
    let novo = { de, ate, [campo]: valor }
    if (novo.de > novo.ate) novo = { de: novo.ate, ate: novo.de }
    setIntervalo({ vinculoId: bolsa.vinculo_id, ...novo })
  }

  const decididos = meses.filter((mes) => mes.status_pagamento && !mes.aguarda_area)
  const autorizados = decididos.filter((mes) => mes.status_pagamento === 'AUTORIZADO').length
  const negados = decididos.length - autorizados

  return (
    <>
      <PageHeader
        title="Minha frequência"
        description={
          bolsa.dia_limite_frequencia
            ? `Seu coordenador avalia cada mês até o dia ${bolsa.dia_limite_frequencia} do mês seguinte. A avaliação define o pagamento e gera um comprovante.`
            : 'Seu coordenador avalia cada mês. A avaliação define o pagamento e gera um comprovante.'
        }
        action={
          bolsas.length > 1 && (
            <Select
              value={bolsa.vinculo_id}
              onChange={(e) => setVinculoId(Number(e.target.value))}
              className="w-72!"
            >
              {bolsas.map((item) => (
                <option key={item.vinculo_id} value={item.vinculo_id}>
                  {item.projeto_titulo} · {item.edital_ano_codigo}
                </option>
              ))}
            </Select>
          )
        }
      />
      <div className="mb-6 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <StatCard
          label="Pagamentos autorizados"
          value={autorizados}
          icon={<IconCheckCircle />}
          color="green"
        />
        <StatCard
          label="Não autorizados"
          value={negados}
          icon={<IconCalendarCheck />}
          color="red"
        />
        <StatCard
          label="Em andamento"
          value={meses.length - decididos.length}
          icon={<IconClock />}
          color="orange"
          detail="Aguardando lançamento ou autorização"
        />
      </div>
      <div className="mb-4 flex flex-wrap items-center justify-end gap-2 text-[13px] text-gray-500">
        De
        <Select
          aria-label="Mês inicial"
          className="h-8! w-auto! py-0! text-[13px]"
          value={de}
          onChange={(e) => escolher('de', e.target.value)}
        >
          {bolsa.meses.map((mes) => (
            <option key={mes.mes_referencia} value={mes.mes_referencia}>
              {formatarMesCurto(mes.mes_referencia)}
            </option>
          ))}
        </Select>
        até
        <Select
          aria-label="Mês final"
          className="h-8! w-auto! py-0! text-[13px]"
          value={ate}
          onChange={(e) => escolher('ate', e.target.value)}
        >
          {bolsa.meses.map((mes) => (
            <option key={mes.mes_referencia} value={mes.mes_referencia}>
              {formatarMesCurto(mes.mes_referencia)}
            </option>
          ))}
        </Select>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {meses.map((mes) => (
          <CartaoDoMes
            key={mes.mes_referencia}
            mes={mes}
            valorMensal={bolsa.valor_mensal}
            onComprovante={() => setComprovante(mes.mes_referencia)}
          />
        ))}
      </div>
      {comprovante && (
        <ComprovantesDoMesModal
          vinculoId={bolsa.vinculo_id}
          mes={comprovante}
          onFechar={() => setComprovante(null)}
        />
      )}
    </>
  )
}
