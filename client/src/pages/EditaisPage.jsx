import { useEffect, useState } from 'react'
import { editaisFetch } from '../api'
import {
  Alert,
  Button,
  Card,
  Carregando,
  Cronograma,
  EmptyState,
  FiltroSelect,
  IconFileText,
  IconPlus,
  PageHeader,
  StatusPill,
} from '../components'
import { formatarData } from '../utils/dataHora'
import { anoDoCodigo, anoPadrao, distintosDecrescentes, TODOS } from '../utils/filtros'
import { useAuth } from '../contexts/useAuth'
import { mensagemDeErro } from '../utils/mensagemDeErro'
import EditalEditor from './EditalEditor'

/**
 * Editais da coordenação de área em cards com o cronograma, como no protótipo. O card abre
 * a tela do edital; arquivado é do administrador e não aparece aqui.
 */
export default function EditaisPage() {
  const [editais, setEditais] = useState(null)
  const [erro, setErro] = useState('')
  const [editando, setEditando] = useState(null)
  const [versao, setVersao] = useState(0)
  const [anoEscolhido, setAnoEscolhido] = useState(null)
  const { me } = useAuth()

  useEffect(() => {
    if (editando !== null) return undefined
    let ativo = true

    async function carregar() {
      try {
        const response = await editaisFetch()
        const dados = await response.json().catch(() => null)
        if (!response.ok || !Array.isArray(dados)) {
          throw new Error(mensagemDeErro(dados, 'Não foi possível carregar os editais.'))
        }
        if (ativo) setEditais(dados)
      } catch (error) {
        if (ativo) setErro(error.message || 'Falha ao conectar ao servidor.')
      }
    }

    carregar()
    return () => {
      ativo = false
    }
  }, [editando, versao])

  if (editando !== null) {
    return (
      <EditalEditor
        editalId={editando === 'novo' ? null : editando}
        onVoltar={() => {
          setEditando(null)
          setVersao((atual) => atual + 1)
        }}
      />
    )
  }

  const naoArquivados = (editais ?? []).filter((edital) => edital.status !== 'ARQUIVADO')
  const anos = distintosDecrescentes(naoArquivados.map((edital) => anoDoCodigo(edital.ano_codigo)))
  const ano = anoEscolhido ?? anoPadrao(anos, me?.hoje)
  const visiveis = naoArquivados.filter(
    (edital) => ano === TODOS || anoDoCodigo(edital.ano_codigo) === ano
  )

  return (
    <>
      <PageHeader
        title="Editais"
        description="Crie, publique e acompanhe o cronograma dos editais."
        action={
          <Button variant="primary" onClick={() => setEditando('novo')}>
            <IconPlus /> Novo edital
          </Button>
        }
      />
      {erro && <Alert tone="error">{erro}</Alert>}
      {anos.length > 1 && (
        <div className="mb-4 flex justify-end">
          <FiltroSelect
            label="Ano"
            value={ano}
            onChange={setAnoEscolhido}
            opcoes={anos.map((valor) => ({ valor, rotulo: valor }))}
            rotuloTodos="Todos os anos"
          />
        </div>
      )}
      {!editais && !erro ? (
        <Carregando texto="Carregando editais..." />
      ) : visiveis.length === 0 ? (
        <EmptyState
          icon={<IconFileText />}
          title="Nenhum edital cadastrado"
          description="Crie o primeiro edital para os coordenadores de projeto solicitarem bolsas."
        />
      ) : (
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {visiveis.map((edital) => (
            <Card key={edital.id} onClick={() => setEditando(edital.id)}>
              <div className="mb-1 flex items-start justify-between gap-3">
                <span className="font-mono text-xs text-gray-500">{edital.ano_codigo}</span>
                <StatusPill status={edital.status} size="sm" />
              </div>
              <h3 className="text-[15px] font-semibold text-gray-900">{edital.nome}</h3>
              <div className="mt-1 text-xs text-gray-500">
                {edital.total_bolsas} {edital.total_bolsas === 1 ? 'bolsa' : 'bolsas'} · inscrições
                de {formatarData(edital.data_abertura_inscricoes)} a{' '}
                {formatarData(edital.data_fechamento_inscricoes)}
              </div>
              <div className="mt-4">
                <Cronograma
                  fases={edital.cronograma.fases}
                  atual={edital.cronograma.atual}
                  compact
                />
              </div>
            </Card>
          ))}
        </div>
      )}
    </>
  )
}
