import { arquivoFetch } from '../api'

// Itens de conferência de cada tipo de documento, como no protótipo.
const CHECKLIST_POR_TIPO = {
  HISTORICO_ESCOLAR: [
    'Documento legível',
    'Nome e matrícula conferem',
    'Período atende ao pré-requisito',
  ],
  COMPROVANTE_MATRICULA: [
    'Documento legível',
    'Matrícula ativa no semestre',
    'Emitido há menos de 30 dias',
  ],
  ADICIONAL: ['Documento legível', 'Relevante para a bolsa'],
}

/**
 * Converte os documentos da API (inscrição ou convite) para o DocumentViewer e o DocList.
 * `dono` é o nome do aluno, mostrado no painel de revisão.
 */
export function documentosParaViewer(documentos, dono) {
  return documentos.map((documento) => ({
    id: documento.id,
    label: documento.tipo_display,
    fileName: documento.nome_original || documento.tipo_display,
    url: documento.arquivo,
    owner: dono,
    decision: documento.decisao,
    decisionLabel: documento.decisao_display,
    motivoRecusa: documento.motivo_recusa,
    checklist: CHECKLIST_POR_TIPO[documento.tipo],
  }))
}

/** Baixa um arquivo protegido da API (modelo da área, anexo) com a sessão do usuário. */
export async function baixarArquivo(url, nome) {
  const response = await arquivoFetch(url)
  if (!response.ok) throw new Error('Não foi possível baixar o arquivo.')
  await baixarResposta(response, nome)
}

export async function baixarResposta(response, nome) {
  const endereco = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = endereco
  link.download = nome
  link.click()
  setTimeout(() => URL.revokeObjectURL(endereco), 1000)
}
