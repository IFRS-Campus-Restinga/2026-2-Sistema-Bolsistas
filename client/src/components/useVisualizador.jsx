import { useState } from 'react'
import { DocumentViewer } from './DocumentViewer'

/**
 * Abre um arquivo (termo, relatório, modelo) no visualizador em vez de baixar.
 *
 * Uso:
 *   const [visualizar, visualizador] = useVisualizador()
 *   <Button onClick={() => visualizar({ label: 'Termo', fileName, url, owner })} />
 *   {visualizador}
 */
export function useVisualizador() {
  const [arquivo, setArquivo] = useState(null)
  const visualizador = arquivo ? (
    <DocumentViewer docs={[{ id: 'arquivo', ...arquivo }]} onClose={() => setArquivo(null)} />
  ) : null
  return [setArquivo, visualizador]
}
