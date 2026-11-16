import { useEffect, useState } from 'react'
import { frequenciasFetch } from '../api'
import {
  Alert,
  Button,
  Carregando,
  Comprovante,
  IconCheckCircle,
  IconXCircle,
  Modal,
} from '../components'
import { formatarData } from '../utils/dataHora'
import { formatarMoeda } from '../utils/formatarMoeda'
import { formatarMesCurto } from '../utils/mesReferencia'
import { mensagemDeErro } from '../utils/mensagemDeErro'

const CRITERIOS = [
  ['criterio_atividades', 'As atividades previstas para o mês foram cumpridas'],
  ['criterio_horas', 'O bolsista cumpriu a carga horária semanal da bolsa'],
  ['criterio_desempenho', 'O desempenho do bolsista no mês foi adequado'],
]

/** Comprovante vigente do mês e os anulados (meses reabertos pela coordenação de área). */
export function ComprovantesDoMesModal({ vinculoId, mes, onFechar }) {
  const [dados, setDados] = useState(null)
  const [erro, setErro] = useState('')
  const [verAnulados, setVerAnulados] = useState(false)

  useEffect(() => {
    let ativo = true
    frequenciasFetch(`/comprovantes/?vinculo=${vinculoId}&mes=${mes}`)
      .then(async (res) => {
        const corpo = await res.json().catch(() => null)
        if (!res.ok) throw new Error(mensagemDeErro(corpo, 'Não foi possível abrir o comprovante.'))
        if (ativo) setDados(corpo)
      })
      .catch((e) => ativo && setErro(e.message))
    return () => {
      ativo = false
    }
  }, [vinculoId, mes])

  return (
    <Modal title="Comprovante do mês" width={620} onClose={onFechar}>
      {erro && <Alert tone="error">{erro}</Alert>}
      {!dados && !erro && <Carregando texto="Carregando comprovante..." />}
      {dados && (
        <div className="flex flex-col gap-5">
          {dados.vigente ? (
            <Comprovante dados={dados.vigente} />
          ) : (
            <p className="text-[13px] text-gray-500">
              O mês foi reaberto e aguarda um novo lançamento.
            </p>
          )}
          {dados.anulados.length > 0 && (
            <div className="rounded-lg border border-gray-200 px-4 py-3">
              <button
                type="button"
                onClick={() => setVerAnulados((atual) => !atual)}
                className="cursor-pointer border-0 bg-transparent p-0 text-[13px] font-medium text-gray-700"
              >
                Comprovantes anulados ({dados.anulados.length}) · {verAnulados ? 'ocultar' : 'ver'}
              </button>
              {verAnulados && (
                <div className="mt-3 flex flex-col gap-4">
                  {dados.anulados.map((anulado) => (
                    <Comprovante key={anulado.protocolo} dados={anulado} />
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </Modal>
  )
}

function Escolha({ valor, onChange }) {
  const base = 'cursor-pointer rounded-md border-0 px-3 py-1 text-xs font-medium leading-[normal]'
  return (
    <span className="inline-flex shrink-0 rounded-lg border border-gray-200 p-0.5">
      <button
        type="button"
        onClick={() => onChange(true)}
        className={`${base} ${valor === true ? 'bg-emerald-600 text-white' : 'bg-transparent text-gray-600 hover:bg-gray-50'}`}
      >
        Sim
      </button>
      <button
        type="button"
        onClick={() => onChange(false)}
        className={`${base} ${valor === false ? 'bg-red-600 text-white' : 'bg-transparent text-gray-600 hover:bg-gray-50'}`}
      >
        Não
      </button>
    </span>
  )
}

/**
 * Lançamento da frequência pelo coordenador do projeto, como no protótipo: três critérios
 * (Sim ou Não), resultado calculado (todos "Sim" = cumprida e pagamento autorizado),
 * justificativa obrigatória quando algum critério falha e declaração de responsabilidade.
 * `linha` é a do mês, como vem da API (`frequencias/?mes=`).
 */
export function LancamentoFrequenciaModal({ linha, onFechar, onLancada }) {
  const [respostas, setRespostas] = useState({})
  const [observacoes, setObservacoes] = useState('')
  const [aceite, setAceite] = useState(false)
  const [enviando, setEnviando] = useState(false)
  const [erro, setErro] = useState('')
  const respondidos = CRITERIOS.every(([campo]) => respostas[campo] !== undefined)
  const registrada = respondidos && CRITERIOS.every(([campo]) => respostas[campo])
  const solicitada = Boolean(linha.solicitada_em)
  const podeConfirmar = respondidos && aceite && (registrada || observacoes.trim())

  function responder(campo, valor) {
    setRespostas((atuais) => ({ ...atuais, [campo]: valor }))
    setAceite(false)
  }

  async function confirmar() {
    setEnviando(true)
    setErro('')
    try {
      const response = await frequenciasFetch('/lancamentos/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          vinculo: linha.vinculo_id,
          mes_referencia: linha.mes_referencia,
          ...respostas,
          observacoes,
          declaracao_aceita: aceite,
        }),
      })
      const dados = await response.json().catch(() => null)
      if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível lançar.'))
      onLancada(dados)
    } catch (e) {
      setErro(e.message)
    } finally {
      setEnviando(false)
    }
  }

  return (
    <Modal
      title="Lançar frequência"
      description="Avalie o mês do bolsista. O resultado define o pagamento."
      width={600}
      onClose={onFechar}
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-gray-50 px-3 py-2.5 text-[13px]">
        <span>
          <span className="font-medium text-gray-900">{linha.aluno_nome}</span>
          <span className="text-gray-500">
            {' '}
            · {linha.bolsa.modalidade} {linha.bolsa.carga_horaria_semanal}h ·{' '}
            {formatarMesCurto(linha.mes_referencia)}
          </span>
        </span>
        {linha.prazo && (
          <span className={linha.fora_do_prazo ? 'text-red-600' : 'text-gray-500'}>
            Prazo: {formatarData(linha.prazo)}
          </span>
        )}
      </div>
      {linha.fora_do_prazo && !solicitada && (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-[13px] text-amber-800">
          <strong className="block">Lançamento fora do prazo</strong>O comprovante será emitido, mas
          o pagamento só é decidido depois que a coordenação de área autorizar este lançamento.
        </div>
      )}
      {linha.fora_do_prazo && solicitada && (
        <div className="mb-4 rounded-lg border border-blue-200 bg-blue-50 px-3.5 py-2.5 text-[13px] text-blue-800">
          A coordenação de área solicitou este lançamento; ele vale sem nova autorização.
        </div>
      )}
      {erro && <Alert tone="error">{erro}</Alert>}

      <p className="mb-2 text-xs font-medium text-gray-500">Avaliação do mês</p>
      <ul className="m-0 mb-4 list-none divide-y divide-gray-100 rounded-lg border border-gray-200 p-0">
        {CRITERIOS.map(([campo, rotulo]) => (
          <li key={campo} className="flex items-center justify-between gap-3 px-3 py-2.5">
            <span className="text-[13px] text-gray-800">{rotulo}</span>
            <Escolha valor={respostas[campo]} onChange={(valor) => responder(campo, valor)} />
          </li>
        ))}
      </ul>

      {respondidos && (
        <div
          className={`mb-4 rounded-lg border px-3.5 py-3 ${registrada ? 'border-emerald-200 bg-emerald-50 text-emerald-900' : 'border-red-200 bg-red-50 text-red-900'}`}
        >
          <div className="flex items-center gap-2 text-[13px] font-semibold">
            {registrada ? <IconCheckCircle size={16} /> : <IconXCircle size={16} />}
            {registrada
              ? `Frequência cumprida · Pagamento autorizado (${formatarMoeda(linha.bolsa.valor_mensal)})`
              : 'Frequência não cumprida · Pagamento não autorizado'}
          </div>
          <p className="mt-0.5 text-xs opacity-80">
            {registrada
              ? 'Todos os critérios foram atendidos.'
              : 'Ao menos um critério não foi atendido; o bolsista não recebe o pagamento deste mês.'}
          </p>
        </div>
      )}

      <label className="mb-1.5 block text-[13px] font-medium text-gray-700">
        {respondidos && !registrada ? 'Justificativa (obrigatória)' : 'Observações (opcional)'}
      </label>
      <textarea
        rows={3}
        maxLength={5000}
        value={observacoes}
        onChange={(e) => setObservacoes(e.target.value)}
        placeholder={
          respondidos && !registrada
            ? 'Explique quais critérios não foram atendidos e por quê. O bolsista verá este texto.'
            : 'Destaques do mês, entregas, observações...'
        }
        className="mb-4 w-full rounded-lg border border-gray-200 bg-white px-3 py-2 text-[13px] text-gray-900 placeholder:text-gray-400 focus:border-gray-400 focus:ring-4 focus:ring-gray-100 focus:outline-none"
      />

      {respondidos && (
        <label className="mb-4 flex cursor-pointer items-start gap-2.5 rounded-lg border border-gray-200 p-3 text-[13px] leading-relaxed text-gray-700">
          <input
            type="checkbox"
            checked={aceite}
            onChange={(e) => setAceite(e.target.checked)}
            className="mt-1 accent-[var(--color-if-green)]"
          />
          <span>{registrada ? linha.declaracoes.cumprida : linha.declaracoes.nao_cumprida}</span>
        </label>
      )}

      <div className="flex justify-end gap-2">
        <Button disabled={enviando} onClick={onFechar}>
          Cancelar
        </Button>
        <Button
          variant={registrada ? 'accent' : 'primary'}
          disabled={!podeConfirmar}
          loading={enviando}
          onClick={confirmar}
        >
          Confirmar e emitir comprovante
        </Button>
      </div>
    </Modal>
  )
}
