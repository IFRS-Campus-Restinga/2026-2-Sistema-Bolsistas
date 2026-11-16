import { useState } from 'react'
import { Alert } from './Alert'
import { Button } from './Button'
import { Comprovante } from './Comprovante'
import { FormActions } from './FormField'
import { IconDownload } from './Icons'
import { Modal } from './Modal'

/**
 * Comprovante na tela com o botão de baixar o PDF.
 *
 * Props:
 *   dados    — dados do comprovante, como vêm da API
 *   onBaixar — função assíncrona que baixa o PDF
 *   onFechar
 */
export function ComprovanteModal({ dados, onBaixar, onFechar }) {
  const [baixando, setBaixando] = useState(false)
  const [erro, setErro] = useState('')

  async function baixar() {
    setBaixando(true)
    setErro('')
    try {
      await onBaixar()
    } catch (e) {
      setErro(e.message)
    } finally {
      setBaixando(false)
    }
  }

  return (
    <Modal title={dados.titulo} onClose={onFechar} width={560}>
      {erro && <Alert tone="error">{erro}</Alert>}
      <Comprovante dados={dados} />
      <FormActions>
        <Button variant="primary" onClick={baixar} loading={baixando}>
          <IconDownload size={14} /> Baixar PDF
        </Button>
      </FormActions>
    </Modal>
  )
}
