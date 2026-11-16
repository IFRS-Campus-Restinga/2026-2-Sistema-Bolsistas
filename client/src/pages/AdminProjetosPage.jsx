import { useEffect, useState } from 'react'
import { projetosFetch } from '../api'
import {
  Alert,
  Avatar,
  Card,
  Carregando,
  EmptyState,
  FiltroSelect,
  IconFolder,
  PageHeader,
  Paginacao,
  StatusPill,
  TextInput,
} from '../components'
import { iniciais } from '../utils/iniciais'
import { mensagemDeErro } from '../utils/mensagemDeErro'
import { TODOS } from '../utils/filtros'

const POR_PAGINA = 9

const STATUS = [
  { valor: 'ATIVO', rotulo: 'Ativos' },
  { valor: 'DESLIGADO', rotulo: 'Desligados' },
]

function CartaoProjeto({ projeto }) {
  const bolsas = projeto.bolsas_resumo.length
  return (
    <Card className="flex flex-col">
      <div className="mb-2 flex items-start justify-between gap-2">
        <span className="text-xs text-gray-500">
          {projeto.tipos_bolsa.join(' · ') || 'Sem bolsas'}
        </span>
        <StatusPill status={projeto.status} size="sm" />
      </div>
      <h3 className="text-[15px] font-semibold text-gray-900">{projeto.titulo}</h3>
      <p className="mt-1 line-clamp-2 text-[13px] text-gray-500">
        {projeto.descricao || 'Sem descrição.'}
      </p>
      <div className="mt-4 flex items-center justify-between gap-2 border-t border-gray-100 pt-3 text-xs text-gray-500">
        <span className="flex min-w-0 items-center gap-2">
          <Avatar initials={iniciais(projeto.coordenador_nome)} size={20} />
          <span className="truncate">{projeto.coordenador_nome}</span>
        </span>
        <span className="shrink-0">
          {bolsas} {bolsas === 1 ? 'bolsa' : 'bolsas'} · {projeto.bolsistas_ativos}{' '}
          {projeto.bolsistas_ativos === 1 ? 'bolsista' : 'bolsistas'}
        </span>
      </div>
    </Card>
  )
}

/** Projetos do campus para o administrador, em cards como no protótipo (só consulta). */
export default function AdminProjetosPage() {
  const [projetos, setProjetos] = useState(null)
  const [erro, setErro] = useState('')
  const [busca, setBusca] = useState('')
  const [status, setStatus] = useState(TODOS)
  const [pagina, setPagina] = useState(1)

  useEffect(() => {
    let ativo = true
    projetosFetch('/')
      .then(async (response) => {
        const dados = await response.json().catch(() => null)
        if (!response.ok || !Array.isArray(dados)) {
          throw new Error(mensagemDeErro(dados, 'Não foi possível carregar os projetos.'))
        }
        if (ativo) setProjetos(dados)
      })
      .catch((e) => {
        if (ativo) setErro(e.message)
      })
    return () => {
      ativo = false
    }
  }, [])

  const termo = busca.trim().toLocaleLowerCase('pt-BR')
  const filtrados = (projetos ?? [])
    .filter((projeto) => status === TODOS || projeto.status === status)
    .filter(
      (projeto) =>
        !termo ||
        `${projeto.titulo} ${projeto.coordenador_nome}`.toLocaleLowerCase('pt-BR').includes(termo)
    )
    .sort((a, b) => a.titulo.localeCompare(b.titulo))
  const visiveis = filtrados.slice((pagina - 1) * POR_PAGINA, pagina * POR_PAGINA)

  return (
    <>
      <PageHeader
        title="Projetos"
        description={
          projetos
            ? `${projetos.length} ${projetos.length === 1 ? 'projeto cadastrado' : 'projetos cadastrados'}.`
            : 'Projetos cadastrados pelos coordenadores.'
        }
      />
      {erro && <Alert tone="error">{erro}</Alert>}
      {!projetos && !erro ? (
        <Carregando texto="Carregando projetos..." />
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <TextInput
              className="max-w-sm"
              placeholder="Buscar por projeto ou coordenador"
              value={busca}
              onChange={(e) => {
                setBusca(e.target.value)
                setPagina(1)
              }}
            />
            <FiltroSelect
              label="Situação"
              value={status}
              onChange={(valor) => {
                setStatus(valor)
                setPagina(1)
              }}
              opcoes={STATUS}
              rotuloTodos="Todos"
            />
          </div>
          {filtrados.length === 0 ? (
            <EmptyState
              icon={<IconFolder />}
              title="Nenhum projeto encontrado"
              description="Ajuste a busca ou o filtro de situação."
            />
          ) : (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
              {visiveis.map((projeto) => (
                <CartaoProjeto key={projeto.id} projeto={projeto} />
              ))}
            </div>
          )}
          <Paginacao
            pagina={pagina}
            porPagina={POR_PAGINA}
            totalItens={filtrados.length}
            onMudar={setPagina}
          />
        </>
      )}
    </>
  )
}
