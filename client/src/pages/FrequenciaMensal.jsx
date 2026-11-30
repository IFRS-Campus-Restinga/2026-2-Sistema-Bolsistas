import { useEffect, useState } from 'react'
import { frequenciasFetch } from '../api'
import {
  Alert,
  Button,
  Carregando,
  Comprovante,
  FileField,
  IconCheckCircle,
  IconDownload,
  IconXCircle,
  Modal,
  Select,
  TextArea,
} from '../components'
import { formatarData } from '../utils/dataHora'
import { formatarMoeda } from '../utils/formatarMoeda'
import { formatarMesCurto } from '../utils/mesReferencia'
import { baixarArquivo } from '../utils/documentos'
import { mensagemDeErro } from '../utils/mensagemDeErro'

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
        onClick={() => onChange('SIM')}
        className={`${base} ${valor === 'SIM' ? 'bg-emerald-600 text-white' : 'bg-transparent text-gray-600 hover:bg-gray-50'}`}
      >
        Sim
      </button>
      <button
        type="button"
        onClick={() => onChange('NAO')}
        className={`${base} ${valor === 'NAO' ? 'bg-red-600 text-white' : 'bg-transparent text-gray-600 hover:bg-gray-50'}`}
      >
        Não
      </button>
    </span>
  )
}

/** Uma pergunta do formulário da área, no formato do seu tipo. */
function Pergunta({ pergunta, valor, onChange }) {
  const rotulo = (
    <span className="text-[13px] text-gray-800">
      {pergunta.texto}
      {!pergunta.obrigatoria && <span className="text-gray-400"> (opcional)</span>}
      {pergunta.decide_pagamento && (
        <span className="ml-1.5 inline-block rounded bg-amber-50 px-1.5 py-0.5 text-2xs font-medium whitespace-nowrap text-amber-700">
          decide o pagamento
        </span>
      )}
    </span>
  )
  if (pergunta.tipo === 'SIM_NAO') {
    return (
      <li className="flex items-center justify-between gap-3 px-3 py-2.5">
        {rotulo}
        <Escolha valor={valor} onChange={onChange} />
      </li>
    )
  }
  return (
    <li className="flex flex-col gap-1.5 px-3 py-2.5">
      {rotulo}
      {pergunta.tipo === 'ESCOLHA' ? (
        <Select value={valor ?? ''} onChange={(e) => onChange(e.target.value)}>
          <option value="">Escolha uma opção</option>
          {pergunta.opcoes.map((opcao) => (
            <option key={opcao} value={opcao}>
              {opcao}
            </option>
          ))}
        </Select>
      ) : (
        <TextArea
          rows={2}
          maxLength={2000}
          value={valor ?? ''}
          onChange={(e) => onChange(e.target.value)}
        />
      )}
    </li>
  )
}

/**
 * Lançamento da frequência pelo coordenador do projeto (#574): as perguntas vêm do formulário
 * da área da bolsa; as de sim ou não que decidem o pagamento definem o resultado (um "Não" =
 * não cumprida, sem pagamento, com justificativa obrigatória). A área pode pedir um documento
 * preenchido a partir do modelo. Declaração de responsabilidade no fim.
 * `linha` é a do mês, como vem da API (`frequencias/?mes=`).
 */
export function LancamentoFrequenciaModal({ linha, onFechar, onLancada }) {
  const formulario = linha.formulario
  const perguntas = formulario?.perguntas ?? []
  const [respostas, setRespostas] = useState({})
  const [anexo, setAnexo] = useState(null)
  const [observacoes, setObservacoes] = useState('')
  const [aceite, setAceite] = useState(false)
  const [enviando, setEnviando] = useState(false)
  const [erro, setErro] = useState('')
  const preenchida = (pergunta) => Boolean(String(respostas[pergunta.id] ?? '').trim())
  const respondidos = perguntas.every((pergunta) => !pergunta.obrigatoria || preenchida(pergunta))
  const registrada =
    respondidos &&
    perguntas.every(
      (pergunta) =>
        pergunta.tipo !== 'SIM_NAO' ||
        !pergunta.decide_pagamento ||
        respostas[pergunta.id] === 'SIM'
    )
  const anexoFaltando = Boolean(formulario?.modelo && formulario.documento_obrigatorio && !anexo)
  const solicitada = Boolean(linha.solicitada_em)
  const podeConfirmar =
    respondidos && !anexoFaltando && aceite && (registrada || observacoes.trim())

  function responder(id, valor) {
    setRespostas((atuais) => ({ ...atuais, [id]: valor }))
    setAceite(false)
  }

  async function confirmar() {
    setEnviando(true)
    setErro('')
    try {
      const corpo = new FormData()
      corpo.append('vinculo', linha.vinculo_id)
      corpo.append('mes_referencia', linha.mes_referencia)
      corpo.append(
        'respostas',
        JSON.stringify(
          perguntas
            .filter((pergunta) => preenchida(pergunta))
            .map((pergunta) => ({
              pergunta_id: pergunta.id,
              resposta: String(respostas[pergunta.id]).trim(),
            }))
        )
      )
      if (anexo) corpo.append('anexo', anexo)
      corpo.append('observacoes', observacoes)
      corpo.append('declaracao_aceita', aceite ? 'true' : 'false')
      const response = await frequenciasFetch('/lancamentos/', { method: 'POST', body: corpo })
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
      description="Avalie o mês do bolsista pelo formulário da área. O resultado define o pagamento."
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

      <p className="mb-2 text-xs font-medium text-gray-500">
        Avaliação do mês · formulário da área de {formulario?.area_display}
      </p>
      <ul className="m-0 mb-4 list-none divide-y divide-gray-100 rounded-lg border border-gray-200 p-0">
        {perguntas.map((pergunta) => (
          <Pergunta
            key={pergunta.id}
            pergunta={pergunta}
            valor={respostas[pergunta.id]}
            onChange={(valor) => responder(pergunta.id, valor)}
          />
        ))}
      </ul>

      {formulario?.modelo && (
        <div className="mb-4 rounded-lg border border-gray-200 p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[13px]">
            <span className="font-medium text-gray-800">
              Documento da área{' '}
              <span className="font-normal text-gray-500">
                ({formulario.documento_obrigatorio ? 'obrigatório' : 'opcional'})
              </span>
            </span>
            <Button
              size="sm"
              variant="ghost"
              onClick={() =>
                baixarArquivo(formulario.modelo.url, formulario.modelo.nome).catch((e) =>
                  setErro(e.message)
                )
              }
            >
              <IconDownload size={14} /> Baixar modelo
            </Button>
          </div>
          <FileField
            value={anexo?.name ?? ''}
            onChange={setAnexo}
            accept=".pdf,.doc,.docx,.odt,.jpg,.jpeg,.png"
          />
        </div>
      )}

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
              ? 'As perguntas que decidem o pagamento foram respondidas com Sim.'
              : 'Uma pergunta que decide o pagamento foi respondida com Não; o bolsista não recebe o pagamento deste mês.'}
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
            ? 'Explique o que não foi atendido e por quê. O bolsista verá este texto.'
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
