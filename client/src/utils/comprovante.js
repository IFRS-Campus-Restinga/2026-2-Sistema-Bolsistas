import { bolsistasFetch, inscricoesFetch } from '../api'

async function baixarPdf(caminho, nome) {
  const res = await inscricoesFetch(caminho)
  if (!res.ok) throw new Error('Não foi possível gerar o PDF do comprovante.')
  salvarBlob(await res.blob(), nome)
}

function salvarBlob(blob, nome) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = nome
  link.click()
  // Libera o blob só depois que o navegador começou o download (Firefox e Safari).
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** Baixa o PDF do comprovante de inscrição gerado pelo backend (US91). */
export function baixarComprovanteInscricao(inscricaoId, protocolo) {
  return baixarPdf(`/${inscricaoId}/comprovante.pdf`, `comprovante-${protocolo || inscricaoId}.pdf`)
}

/** Baixa o PDF do comprovante de recurso. */
export function baixarComprovanteRecurso(recursoId, protocolo) {
  return baixarPdf(
    `/recursos/${recursoId}/comprovante.pdf`,
    `comprovante-${protocolo || recursoId}.pdf`
  )
}

/** Baixa o PDF do comprovante de desligamento (bolsista, coordenador do projeto ou área). */
export async function baixarComprovanteDesligamento(pedidoId, protocolo) {
  const res = await bolsistasFetch(`/desligamentos/${pedidoId}/comprovante.pdf`)
  if (!res.ok) throw new Error('Não foi possível gerar o PDF do comprovante.')
  salvarBlob(await res.blob(), `comprovante-${protocolo || pedidoId}.pdf`)
}
