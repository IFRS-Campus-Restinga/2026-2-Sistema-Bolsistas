import { useState } from 'react'
import { selecaoFetch } from '../api'
import { baixarResposta } from '../utils/documentos'
import { Button } from './Button'
import { IconDownload } from './Icons'
import { useToast } from './useToast'

export function ExportarClassificacaoButton() {
  const toast = useToast()
  const [exportando, setExportando] = useState(false)

  async function exportarClassificacao() {
    setExportando(true)
    try {
      const response = await selecaoFetch('/bolsas/classificacao/exportar/')
      if (!response.ok) throw new Error('Não foi possível exportar a classificação.')
      await baixarResposta(response, 'classificacao-geral-bolsas.xlsx')
    } catch (e) {
      toast({ message: e.message, tone: 'error' })
    } finally {
      setExportando(false)
    }
  }

  return (
    <Button onClick={exportarClassificacao} loading={exportando}>
      <IconDownload size={16} /> Exportar classificação
    </Button>
  )
}
