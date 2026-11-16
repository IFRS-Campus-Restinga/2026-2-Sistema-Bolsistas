import { useState } from 'react'
import { bolsistasFetch } from '../api'
import {
  Alert,
  Button,
  FormActions,
  FormField,
  IconFileText,
  Modal,
  Select,
  StatusPill,
  TextArea,
  Timeline,
  useComprovanteDesligamento,
  useConfirm,
  useToast,
} from '../components'
import { formatarDataHora } from '../utils/dataHora'
import { MOTIVOS_DESLIGAMENTO } from '../utils/desligamento'
import { mensagemDeErro } from '../utils/mensagemDeErro'

/** Situação do pedido como o bolsista vê. */
const SITUACAO = {
  PENDENTE: { status: 'PENDENTE', label: 'Aguardando o coordenador' },
  APROVADA: { status: 'APROVADO', label: 'Desligamento confirmado' },
  CANCELADA: { status: 'CANCELADO', label: 'Pedido cancelado' },
  REJEITADA: { status: 'REJEITADO', label: 'Pedido recusado' },
}

function eventosDoPedido(pedido) {
  const eventos = [
    {
      id: 'enviado',
      tone: 'neutral',
      title: <strong>Pedido enviado</strong>,
      meta: `${formatarDataHora(pedido.solicitada_em)} · ${pedido.categoria_display || 'Motivo não informado'}`,
      body: pedido.motivo,
    },
  ]
  if (pedido.status === 'APROVADA') {
    eventos.push({
      id: 'confirmado',
      tone: 'success',
      title: <strong>Desligamento confirmado</strong>,
      meta: `${pedido.decidido_por_nome} · ${formatarDataHora(pedido.decidida_em)}`,
      body: pedido.justificativa_decisao || undefined,
    })
  } else if (pedido.status === 'CANCELADA') {
    eventos.push({
      id: 'cancelado',
      tone: 'neutral',
      title: <strong>Você cancelou o pedido</strong>,
      meta: formatarDataHora(pedido.cancelada_em),
    })
  } else if (pedido.status === 'REJEITADA') {
    eventos.push({
      id: 'recusado',
      tone: 'danger',
      title: <strong>Pedido recusado</strong>,
      meta: formatarDataHora(pedido.decidida_em),
      body: pedido.justificativa_decisao || undefined,
    })
  } else {
    eventos.push({
      id: 'aguardando',
      tone: 'warning',
      title: <strong>Aguardando a confirmação do coordenador do projeto</strong>,
      meta: 'O vínculo e o pagamento se encerram na data da confirmação.',
    })
  }
  return eventos
}

export function PedidoDesligamentoModal({ vinculo, onClose, onEnviado }) {
  const [categoria, setCategoria] = useState('')
  const [motivo, setMotivo] = useState('')
  const [aceita, setAceita] = useState(false)
  const [enviando, setEnviando] = useState(false)
  const [erro, setErro] = useState('')

  async function enviar() {
    setEnviando(true)
    setErro('')
    try {
      const response = await bolsistasFetch(`/meus-vinculos/${vinculo.id}/desligamento/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ categoria, motivo, declaracao_aceita: aceita }),
      })
      const dados = await response.json().catch(() => null)
      if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível enviar o pedido.'))
      onEnviado(dados)
    } catch (e) {
      setErro(e.message)
    } finally {
      setEnviando(false)
    }
  }

  return (
    <Modal
      title="Pedir desligamento"
      description={`Bolsa ${vinculo.bolsa_modalidade} · ${vinculo.carga_horaria_semanal}h do projeto “${vinculo.projeto_titulo}”. O coordenador do projeto confirma o desligamento.`}
      onClose={onClose}
      width={520}
    >
      {erro && <Alert tone="error">{erro}</Alert>}
      <FormField label="Motivo">
        <Select value={categoria} onChange={(e) => setCategoria(e.target.value)}>
          <option value="">Escolha o motivo</option>
          {MOTIVOS_DESLIGAMENTO.map((item) => (
            <option key={item.valor} value={item.valor}>
              {item.rotulo}
            </option>
          ))}
        </Select>
      </FormField>
      <FormField label="Conte o que aconteceu">
        <TextArea
          rows={4}
          maxLength={5000}
          value={motivo}
          onChange={(e) => setMotivo(e.target.value)}
        />
      </FormField>
      <label className="mb-4 flex cursor-pointer items-start gap-2.5 rounded-controle border border-gray-200 bg-gray-50 p-3 text-[13px] text-gray-700">
        <input
          type="checkbox"
          className="mt-0.5"
          checked={aceita}
          onChange={(e) => setAceita(e.target.checked)}
        />
        <span>{vinculo.declaracao_desligamento}</span>
      </label>
      <FormActions>
        <Button onClick={onClose} disabled={enviando}>
          Cancelar
        </Button>
        <Button
          variant="danger"
          onClick={enviar}
          loading={enviando}
          disabled={!categoria || !motivo.trim() || !aceita}
        >
          Enviar pedido
        </Button>
      </FormActions>
    </Modal>
  )
}

/** Card de desligamento em Minha bolsa: pedir, acompanhar, cancelar e ver o comprovante. */
export function CartaoDesligamento({ pedidos, onPedir, onAtualizado }) {
  const confirmar = useConfirm()
  const toast = useToast()
  const [verComprovante, comprovante] = useComprovanteDesligamento()
  const emAnalise = pedidos.find((pedido) => pedido.status === 'PENDENTE')
  const anteriores = pedidos.filter((pedido) => pedido !== emAnalise)

  function cancelar(pedido) {
    confirmar({
      title: 'Cancelar pedido de desligamento',
      message: `O pedido ${pedido.protocolo} será cancelado e você continua na bolsa. O cancelamento fica registrado.`,
      confirmLabel: 'Cancelar pedido',
      tone: 'danger',
      onConfirm: async () => {
        const response = await bolsistasFetch(`/desligamentos/${pedido.id}/cancelar/`, {
          method: 'POST',
        })
        const dados = await response.json().catch(() => null)
        if (!response.ok) {
          throw new Error(mensagemDeErro(dados, 'Não foi possível cancelar o pedido.'))
        }
        toast({ message: 'Pedido de desligamento cancelado.', tone: 'success' })
        onAtualizado()
      },
    })
  }

  return (
    <div className="mt-8 rounded-card border border-red-200 bg-white p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="text-sm font-semibold text-gray-900">Desligamento</div>
          <p className="text-sm text-gray-500">
            {emAnalise
              ? 'Seu pedido foi registrado. O coordenador do projeto confirma o desligamento; até lá, você continua na bolsa.'
              : 'Se não puder continuar na bolsa, faça o pedido aqui. Ele gera um protocolo e um comprovante.'}
          </p>
        </div>
        {!emAnalise && (
          <Button variant="danger" onClick={onPedir}>
            Pedir desligamento
          </Button>
        )}
      </div>

      {emAnalise && (
        <div className="mt-4 rounded-card border border-gray-200 p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="font-mono text-[13px] text-gray-900">{emAnalise.protocolo}</span>
              <StatusPill size="sm" {...SITUACAO.PENDENTE} />
            </div>
            <div className="flex gap-2">
              <Button size="sm" onClick={() => verComprovante(emAnalise)}>
                <IconFileText size={14} /> Comprovante
              </Button>
              <Button size="sm" variant="ghost" onClick={() => cancelar(emAnalise)}>
                Cancelar pedido
              </Button>
            </div>
          </div>
          <Timeline items={eventosDoPedido(emAnalise)} />
        </div>
      )}

      {anteriores.length > 0 && (
        <div className="mt-4">
          <div className="mb-2 text-xs font-medium text-gray-500">Pedidos anteriores</div>
          <ul className="m-0 list-none divide-y divide-gray-100 p-0">
            {anteriores.map((pedido) => (
              <li
                key={pedido.id}
                className="flex flex-wrap items-center justify-between gap-2 py-2"
              >
                <span className="flex items-center gap-2 text-[13px] text-gray-700">
                  <span className="font-mono">{pedido.protocolo}</span>
                  <StatusPill size="sm" {...SITUACAO[pedido.status]} />
                  <span className="text-xs text-gray-400">
                    {formatarDataHora(pedido.solicitada_em)}
                  </span>
                </span>
                <Button size="sm" variant="ghost" onClick={() => verComprovante(pedido)}>
                  Comprovante
                </Button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {comprovante}
    </div>
  )
}
