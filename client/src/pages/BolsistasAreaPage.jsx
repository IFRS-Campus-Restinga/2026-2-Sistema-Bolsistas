import { useEffect, useState } from 'react'
import { bolsistasFetch } from '../api'
import {
  Alert,
  Button,
  Carregando,
  DataTable,
  DocList,
  DocumentViewer,
  Drawer,
  FiltroSelect,
  IconFileText,
  KeyValue,
  PageHeader,
  SectionTitle,
  StatusPill,
  TextInput,
} from '../components'
import { formatarData } from '../utils/dataHora'
import { documentosParaViewer } from '../utils/documentos'
import { TODOS } from '../utils/filtros'
import { mensagemDeErro } from '../utils/mensagemDeErro'

const FILTROS_INICIAIS = { bolsista: '', projeto: TODOS, edital: TODOS, situacao: TODOS }

function opcoesDoFiltro(vinculos, campo, rotulo) {
  return [
    ...new Map(
      vinculos.map((vinculo) => [
        String(vinculo[campo]),
        { valor: String(vinculo[campo]), rotulo: vinculo[rotulo] },
      ])
    ).values(),
  ].sort((a, b) => a.rotulo.localeCompare(b.rotulo, 'pt-BR', { numeric: true }))
}

function normalizarBusca(texto) {
  return texto.normalize('NFD').replace(/\p{M}/gu, '').toLocaleLowerCase('pt-BR').trim()
}

function DocumentosBolsistaDrawer({ vinculo, onFechar }) {
  const [dados, setDados] = useState(null)
  const [erro, setErro] = useState('')
  const [aberto, setAberto] = useState(null)

  useEffect(() => {
    let ativo = true
    bolsistasFetch(`/area/vinculos/${vinculo.id}/documentos/`)
      .then(async (response) => {
        const corpo = await response.json().catch(() => null)
        if (!response.ok) {
          throw new Error(mensagemDeErro(corpo, 'Não foi possível carregar os documentos.'))
        }
        if (ativo) setDados(corpo)
      })
      .catch((e) => ativo && setErro(e.message))
    return () => {
      ativo = false
    }
  }, [vinculo.id])

  const docs = documentosParaViewer(dados?.documentos ?? [], vinculo.aluno_nome)
  const banco = dados?.dados_bancarios

  return (
    <Drawer title={vinculo.aluno_nome} subtitle={vinculo.projeto_titulo} onClose={onFechar}>
      <div className="space-y-6 p-5">
        {erro && <Alert tone="error">{erro}</Alert>}
        {!dados && !erro && <Carregando texto="Carregando documentos..." />}
        {dados && (
          <>
            <section>
              <SectionTitle title="Dados bancários" />
              {banco ? (
                <dl className="grid grid-cols-2 gap-4">
                  <KeyValue label="Banco">{banco.banco}</KeyValue>
                  <KeyValue label="Agência">{banco.agencia}</KeyValue>
                  <KeyValue label="Conta">{banco.conta}</KeyValue>
                </dl>
              ) : (
                <p className="text-sm text-gray-500">Dados bancários ainda não cadastrados.</p>
              )}
              <p className="mt-3 text-xs text-gray-500">
                {dados.autorizacao_dados_em
                  ? `Uso dos dados autorizado pelo aluno em ${formatarData(dados.autorizacao_dados_em)}, para o pagamento e os relatórios.`
                  : 'O aluno ainda não autorizou o uso dos dados; a autorização é pedida no próximo salvamento do cadastro.'}
              </p>
            </section>
            <section>
              <SectionTitle title="Documentos do vínculo" />
              <DocList docs={docs} onOpen={setAberto} />
              {!docs.some((doc) => doc.id === 'identidade') && (
                <p className="mt-2 text-sm text-gray-500">Documento de identidade não enviado.</p>
              )}
            </section>
          </>
        )}
      </div>
      {aberto && <DocumentViewer docs={docs} initialId={aberto} onClose={() => setAberto(null)} />}
    </Drawer>
  )
}

export default function BolsistasAreaPage() {
  const [vinculos, setVinculos] = useState(null)
  const [erro, setErro] = useState('')
  const [aberto, setAberto] = useState(null)
  const [filtros, setFiltros] = useState(FILTROS_INICIAIS)

  useEffect(() => {
    let ativo = true
    bolsistasFetch('/area/vinculos/')
      .then(async (response) => {
        const corpo = await response.json().catch(() => null)
        if (!response.ok) {
          throw new Error(mensagemDeErro(corpo, 'Não foi possível carregar os bolsistas.'))
        }
        if (ativo) setVinculos(corpo)
      })
      .catch((e) => ativo && setErro(e.message))
    return () => {
      ativo = false
    }
  }, [])

  const lista = vinculos ?? []
  const nomeBuscado = normalizarBusca(filtros.bolsista)
  const seletores = [
    ['projeto', 'Projeto', 'Todos os projetos', 'projeto_id', 'projeto_titulo'],
    ['edital', 'Edital', 'Todos os editais', 'edital_id', 'edital_codigo'],
    ['situacao', 'Situação', 'Todas as situações', 'status', 'status_display'],
  ]
  const filtrados = lista.filter(
    (vinculo) =>
      normalizarBusca(vinculo.aluno_nome).includes(nomeBuscado) &&
      seletores.every(
        ([chave, , , campo]) =>
          filtros[chave] === TODOS || filtros[chave] === String(vinculo[campo])
      )
  )

  function filtrar(chave, valor) {
    setFiltros((atual) => ({ ...atual, [chave]: valor }))
  }

  return (
    <>
      <PageHeader title="Bolsistas" description="Consulte os documentos dos vínculos da área." />
      {erro && <Alert tone="error">{erro}</Alert>}
      {vinculos && (
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <TextInput
            aria-label="Bolsista"
            placeholder="Buscar por bolsista"
            className="h-8! max-w-xs"
            value={filtros.bolsista}
            onChange={(e) => filtrar('bolsista', e.target.value)}
          />
          {seletores.map(([chave, label, rotuloTodos, campo, rotulo]) => (
            <FiltroSelect
              key={chave}
              label={label}
              value={filtros[chave]}
              onChange={(valor) => filtrar(chave, valor)}
              opcoes={opcoesDoFiltro(lista, campo, rotulo)}
              rotuloTodos={rotuloTodos}
            />
          ))}
        </div>
      )}
      <DataTable
        key={JSON.stringify(filtros)}
        columns={['Bolsista', 'Projeto', 'Edital', 'Situação', 'Ações']}
        loading={!vinculos && !erro}
        emptyMessage={
          lista.length ? 'Nenhum vínculo corresponde aos filtros.' : 'Nenhum vínculo encontrado.'
        }
        rows={filtrados.map((vinculo) => [
          vinculo.aluno_nome,
          vinculo.projeto_titulo,
          vinculo.edital_codigo,
          <StatusPill key="status" status={vinculo.status} label={vinculo.status_display} />,
          <Button key="documentos" size="sm" onClick={() => setAberto(vinculo)}>
            <IconFileText size={14} /> Ver documentos
          </Button>,
        ])}
      />
      {aberto && <DocumentosBolsistaDrawer vinculo={aberto} onFechar={() => setAberto(null)} />}
    </>
  )
}
