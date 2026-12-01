import { useState } from 'react'
import { bolsistasFetch } from '../api'
import {
  Alert,
  Button,
  Card,
  FormActions,
  FormField,
  IconFileText,
  Modal,
  StatusPill,
  TextArea,
} from '../components'
import { formatarDataHora } from '../utils/dataHora'
import { mensagemDeErro } from '../utils/mensagemDeErro'

/**
 * Pedido de desligamento do bolsista visto pelo coordenador do projeto. Não há recusa: se o
 * bolsista quer sair, o coordenador confirma (com uma observação opcional).
 */
export function CartaoPedidoDesligamento({ pedido, onConfirmar, onComprovante }) {
  return (
    <Card className="mb-3 border-amber-300!">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[15px] font-semibold text-gray-900">
              {pedido.aluno_nome} pediu desligamento
            </span>
            <StatusPill size="sm" status="PENDENTE" label="Aguardando sua confirmação" />
          </div>
          <div className="mt-0.5 text-xs text-gray-500">
            <span className="font-mono">{pedido.protocolo}</span> · {pedido.projeto_titulo} ·
            enviado {formatarDataHora(pedido.solicitada_em)}
          </div>
        </div>
        <div className="flex gap-2">
          <Button size="sm" onClick={onComprovante}>
            <IconFileText size={14} /> Comprovante
          </Button>
          <Button size="sm" variant="danger" onClick={onConfirmar}>
            Confirmar desligamento
          </Button>
        </div>
      </div>
      <div className="mt-3 rounded-lg bg-gray-50 px-3 py-2 text-[13px] text-gray-700">
        <span className="font-medium text-gray-900">{pedido.categoria_display}.</span>{' '}
        {pedido.motivo}
      </div>
    </Card>
  )
}

export function ConfirmarDesligamentoModal({ pedido, onClose, onConfirmado }) {
  const [observacao, setObservacao] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [erro, setErro] = useState('')

  async function confirmar() {
    setEnviando(true)
    setErro('')
    try {
      const response = await bolsistasFetch(`/desligamentos/${pedido.id}/confirmar/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ observacao }),
      })
      const dados = await response.json().catch(() => null)
      if (!response.ok) {
        throw new Error(mensagemDeErro(dados, 'Não foi possível confirmar o desligamento.'))
      }
      onConfirmado(dados)
    } catch (e) {
      setErro(e.message)
    } finally {
      setEnviando(false)
    }
  }

  return (
    <Modal
      title="Confirmar desligamento"
      description={`${pedido.aluno_nome} será desligado(a) agora: o vínculo e o pagamento se encerram hoje. Depois vêm o termo de desligamento, o relatório final e o destino da vaga. O bolsista e a coordenação de área são avisados.`}
      onClose={onClose}
      width={480}
    >
      {erro && <Alert tone="error">{erro}</Alert>}
      <FormField label="Observação (opcional, vai para o comprovante)">
        <TextArea
          rows={3}
          maxLength={5000}
          value={observacao}
          onChange={(e) => setObservacao(e.target.value)}
        />
      </FormField>
      <FormActions>
        <Button onClick={onClose} disabled={enviando}>
          Voltar
        </Button>
        <Button variant="danger" onClick={confirmar} loading={enviando}>
          Confirmar desligamento
        </Button>
      </FormActions>
    </Modal>
  )
}
