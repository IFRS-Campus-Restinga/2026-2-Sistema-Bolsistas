import { useState } from 'react'
import { bolsistasFetch } from '../api'
import {
  Alert,
  Button,
  DocumentViewer,
  Drawer,
  FormField,
  IconDownload,
  IconEye,
  TextArea,
  useToast,
} from '../components'
import { formatarDataHora } from '../utils/dataHora'
import { mensagemDeErro } from '../utils/mensagemDeErro'

/**
 * Parecer do relatório final, como no protótipo: o relatório abre no visualizador e o
 * parecer (obrigatório para reprovar) chega ao bolsista.
 */
export default function AvaliarRelatorioDrawer({ vinculo, onFechar, onAvaliado }) {
  const toast = useToast()
  const { relatorio } = vinculo
  const [parecer, setParecer] = useState('')
  const [salvando, setSalvando] = useState('')
  const [erro, setErro] = useState('')
  const [vendo, setVendo] = useState(false)

  async function registrar(situacao) {
    setSalvando(situacao)
    setErro('')
    try {
      const response = await bolsistasFetch(`/vinculos/${vinculo.id}/parecer/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ situacao, justificativa: parecer }),
      })
      const dados = await response.json().catch(() => null)
      if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível registrar.'))
      toast({
        message:
          situacao === 'APROVADO'
            ? 'Relatório aprovado.'
            : 'Relatório reprovado. O bolsista pode reenviar no prazo.',
        tone: 'success',
      })
      onAvaliado()
    } catch (e) {
      setErro(e.message)
    } finally {
      setSalvando('')
    }
  }

  return (
    <>
      <Drawer
        title="Parecer do relatório final"
        subtitle={vinculo.aluno_nome}
        onClose={() => !salvando && onFechar()}
        footer={
          <>
            <Button
              variant="danger"
              disabled={!parecer.trim() || Boolean(salvando)}
              loading={salvando === 'REPROVADO'}
              onClick={() => registrar('REPROVADO')}
            >
              Reprovar
            </Button>
            <Button
              variant="accent"
              disabled={Boolean(salvando)}
              loading={salvando === 'APROVADO'}
              onClick={() => registrar('APROVADO')}
            >
              Aprovar
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-5 p-5">
          {erro && <Alert tone="error">{erro}</Alert>}
          <button
            type="button"
            onClick={() => setVendo(true)}
            className="flex w-full cursor-pointer items-center gap-3 rounded-lg border border-gray-200 bg-white p-3 text-left hover:bg-gray-50"
          >
            <span className="flex h-10 w-8 items-center justify-center rounded bg-red-50 text-[10px] font-bold text-red-600">
              PDF
            </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[13px] font-medium text-gray-900">
                {relatorio.nome_original || 'Relatório final'}
              </span>
              <span className="text-xs text-gray-500">
                Enviado {formatarDataHora(relatorio.enviado_em)} · clique para visualizar
              </span>
            </span>
            <IconEye className="text-gray-400" />
          </button>
          {relatorio.modelo && (
            <a
              href={relatorio.modelo}
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-center gap-1.5 text-xs text-gray-500 no-underline hover:text-gray-900"
            >
              <IconDownload size={13} /> Modelo enviado ao bolsista:{' '}
              {relatorio.nome_original_modelo || 'modelo de relatório'}
            </a>
          )}
          <FormField label="Parecer" hint="Obrigatório para reprovar. O bolsista verá este texto.">
            <TextArea
              rows={6}
              maxLength={5000}
              value={parecer}
              disabled={Boolean(salvando)}
              onChange={(e) => setParecer(e.target.value)}
            />
          </FormField>
        </div>
      </Drawer>
      {vendo && (
        <DocumentViewer
          docs={[
            {
              id: 'relatorio',
              label: 'Relatório final de atividades',
              fileName: relatorio.nome_original || 'relatorio_final.pdf',
              url: relatorio.arquivo,
              owner: vinculo.aluno_nome,
            },
          ]}
          onClose={() => setVendo(false)}
        />
      )}
    </>
  )
}
