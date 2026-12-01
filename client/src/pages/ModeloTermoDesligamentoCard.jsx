import { useRef, useState } from 'react'
import { editaisFetch } from '../api'
import {
  Button,
  Card,
  IconDownload,
  IconPaperclip,
  IconTrash,
  IconUpload,
  SectionTitle,
  Termo,
  useConfirm,
  useToast,
} from '../components'
import { baixarArquivo } from '../utils/documentos'
import { mensagemDeErro } from '../utils/mensagemDeErro'

/**
 * Modelo do termo de desligamento do edital (#575): o bolsista desligado baixa, assina e
 * envia. Fica na tela do edital; `onAtualizado` recebe o edital como a API devolve.
 */
export default function ModeloTermoDesligamentoCard({ edital, bloqueado, onAtualizado, onErro }) {
  const confirmar = useConfirm()
  const toast = useToast()
  const entrada = useRef(null)
  const [enviando, setEnviando] = useState(false)
  const modelo = edital.modelo_termo_desligamento
  const rota = `/${edital.id}/modelo-termo-desligamento/`

  async function enviar(arquivo) {
    if (!arquivo) return
    setEnviando(true)
    onErro('')
    try {
      const corpo = new FormData()
      corpo.append('arquivo', arquivo)
      const response = await editaisFetch(rota, { method: 'POST', body: corpo })
      const dados = await response.json().catch(() => null)
      if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível enviar.'))
      onAtualizado(dados)
      toast({ message: 'Modelo do termo de desligamento enviado.', tone: 'success' })
    } catch (e) {
      onErro(e.message)
    } finally {
      setEnviando(false)
      if (entrada.current) entrada.current.value = ''
    }
  }

  function remover() {
    confirmar({
      title: 'Remover o modelo do termo?',
      message: 'Os bolsistas desligados das bolsas deste edital não terão um modelo para baixar.',
      confirmLabel: 'Remover',
      tone: 'danger',
      onConfirm: async () => {
        const response = await editaisFetch(rota, { method: 'DELETE' })
        const dados = await response.json().catch(() => null)
        if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível remover.'))
        onAtualizado(dados)
        toast({ message: 'Modelo do termo removido.', tone: 'success' })
      },
    })
  }

  return (
    <Card>
      <SectionTitle
        title={<Termo id="termoDesligamento">Termo de desligamento</Termo>}
        description="Modelo que o bolsista desligado baixa, assina e envia."
      />
      <input
        ref={entrada}
        type="file"
        accept=".pdf,.doc,.docx,.odt"
        className="hidden"
        onChange={(e) => enviar(e.target.files?.[0] ?? null)}
      />
      {modelo ? (
        <div className="mb-3 flex items-center justify-between gap-2 rounded-controle border border-gray-200 bg-gray-50 py-1.5 pr-1.5 pl-3">
          <span className="flex min-w-0 items-center gap-2 text-sm text-gray-700">
            <IconPaperclip size={15} className="shrink-0 text-gray-400" />
            <span className="truncate">{modelo.nome}</span>
          </span>
          <span className="flex shrink-0 items-center">
            <Button
              size="sm"
              variant="ghost"
              title="Baixar modelo"
              onClick={() => baixarArquivo(modelo.url, modelo.nome).catch((e) => onErro(e.message))}
            >
              <IconDownload size={14} />
            </Button>
            {!bloqueado && (
              <Button size="sm" variant="ghost" title="Remover modelo" onClick={remover}>
                <IconTrash size={14} />
              </Button>
            )}
          </span>
        </div>
      ) : (
        <p className="mb-3 text-xs text-amber-700">
          Sem modelo: o bolsista precisa pedir o termo ao coordenador do projeto.
        </p>
      )}
      {!bloqueado && (
        <Button size="sm" loading={enviando} onClick={() => entrada.current?.click()}>
          <IconUpload size={14} /> {modelo ? 'Substituir modelo' : 'Enviar modelo'}
        </Button>
      )}
    </Card>
  )
}
