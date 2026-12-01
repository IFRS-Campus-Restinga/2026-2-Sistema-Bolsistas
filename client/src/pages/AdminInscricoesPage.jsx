import { useEffect, useState } from 'react'
import { inscricoesFetch } from '../api'
import {
  Alert,
  Button,
  DataTable,
  DocumentViewer,
  Drawer,
  ExportarClassificacaoButton,
  IconFileText,
  KeyValue,
  PageHeader,
  StatusPill,
  TextInput,
  useConfirm,
  useToast,
} from '../components'
import { cursoComPeriodo } from '../utils/cursoPeriodo'
import { formatarData } from '../utils/dataHora'
import { documentosParaViewer } from '../utils/documentos'
import { mensagemDeErro } from '../utils/mensagemDeErro'

function InscricaoAdminDrawer({ inscricao, onFechar, onAtualizada }) {
  const confirmar = useConfirm()
  const toast = useToast()
  const [documentoAberto, setDocumentoAberto] = useState(null)
  const documentos = documentosParaViewer(inscricao.documentos, inscricao.aluno_nome)
  const decidida = ['HOMOLOGADA', 'INDEFERIDA'].includes(inscricao.status)

  function reverter() {
    confirmar({
      title: 'Reverter decisão',
      message:
        'Ação corretiva: a inscrição volta para "Pendente" e o coordenador do projeto analisa de novo. O aluno e o coordenador são avisados.',
      confirmLabel: 'Reverter',
      requireReason: true,
      onConfirm: async (justificativa) => {
        const response = await inscricoesFetch(`/${inscricao.id}/reverter-decisao/`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ justificativa }),
        })
        const dados = await response.json().catch(() => null)
        if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível reverter.'))
        toast({ message: 'Decisão revertida.', tone: 'success' })
        onAtualizada()
      },
    })
  }

  return (
    <Drawer
      title={inscricao.aluno_nome}
      subtitle={`${inscricao.projeto_titulo} · ${inscricao.bolsa_modalidade} ${inscricao.bolsa_carga_horaria_semanal}h`}
      onClose={onFechar}
      footer={
        decidida && (
          <Button
            onClick={reverter}
            disabled={Boolean(inscricao.motivo_bloqueio_reversao)}
            title={inscricao.motivo_bloqueio_reversao || undefined}
          >
            Reverter decisão
          </Button>
        )
      }
    >
      <div className="space-y-6 p-5">
        <StatusPill status={inscricao.status} />
        {decidida && inscricao.motivo_bloqueio_reversao && (
          <p className="text-xs text-gray-500">
            Reversão indisponível: {inscricao.motivo_bloqueio_reversao}
          </p>
        )}
        {inscricao.justificativa_indeferimento && (
          <Alert tone="error" title="Motivo do indeferimento">
            {inscricao.justificativa_indeferimento}
          </Alert>
        )}
        <dl className="grid grid-cols-2 gap-4">
          <KeyValue label="Curso">
            {cursoComPeriodo(inscricao.aluno_curso, inscricao.aluno_periodo) || '—'}
          </KeyValue>
          <KeyValue label="Matrícula">{inscricao.aluno_matricula || '—'}</KeyValue>
          <KeyValue label="Enviada em">{formatarData(inscricao.data_envio)}</KeyValue>
          <KeyValue label="Edital">
            <span className="font-mono">{inscricao.edital_ano_codigo}</span>
          </KeyValue>
          <KeyValue label="Coordenador">{inscricao.coordenador_nome}</KeyValue>
        </dl>
        <section>
          <p className="mb-2 text-xs font-medium text-gray-500">Documentos</p>
          {documentos.length === 0 ? (
            <p className="text-[13px] text-gray-400">Nenhum documento enviado.</p>
          ) : (
            <ul className="m-0 list-none divide-y divide-gray-100 overflow-hidden rounded-lg border border-gray-200 p-0">
              {documentos.map((documento) => (
                <li key={documento.id}>
                  <button
                    type="button"
                    onClick={() => setDocumentoAberto(documento.id)}
                    className="flex w-full cursor-pointer items-center gap-3 border-0 bg-white px-3 py-2.5 text-left hover:bg-gray-50"
                  >
                    <IconFileText size={16} className="text-gray-400" />
                    <span className="min-w-0 flex-1 text-[13px] text-gray-800">
                      {documento.label}
                      <span className="block truncate text-xs text-gray-400">
                        {documento.fileName}
                      </span>
                    </span>
                    {documento.decision && <StatusPill status={documento.decision} size="sm" />}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
      {documentoAberto && (
        <DocumentViewer
          docs={documentos}
          initialId={documentoAberto}
          onClose={() => setDocumentoAberto(null)}
        />
      )}
    </Drawer>
  )
}

/** Todas as inscrições enviadas, com o painel e a reversão da decisão (US97). */
export default function AdminInscricoesPage() {
  const [inscricoes, setInscricoes] = useState(null)
  const [erro, setErro] = useState('')
  const [busca, setBusca] = useState('')
  const [aberta, setAberta] = useState(null)
  const [versao, setVersao] = useState(0)

  useEffect(() => {
    let ativo = true
    inscricoesFetch('/admin/')
      .then(async (response) => {
        const dados = await response.json().catch(() => null)
        if (!response.ok || !Array.isArray(dados)) {
          throw new Error(mensagemDeErro(dados, 'Não foi possível carregar as inscrições.'))
        }
        if (ativo) setInscricoes(dados)
      })
      .catch((e) => ativo && setErro(e.message))
    return () => {
      ativo = false
    }
  }, [versao])

  const termo = busca.trim().toLocaleLowerCase('pt-BR')
  const lista = (inscricoes ?? []).filter(
    (item) =>
      !termo ||
      `${item.aluno_nome} ${item.projeto_titulo}`.toLocaleLowerCase('pt-BR').includes(termo)
  )
  const inscricao = (inscricoes ?? []).find((item) => item.id === aberta)

  return (
    <>
      <PageHeader
        title="Inscrições"
        description="Todas as inscrições enviadas, de todas as bolsas."
        action={<ExportarClassificacaoButton />}
      />
      {erro && <Alert tone="error">{erro}</Alert>}
      <div className="mb-4">
        <TextInput
          className="max-w-sm"
          placeholder="Buscar por candidato ou projeto"
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
        />
      </div>
      <DataTable
        columns={['Candidato', 'Bolsa', 'Projeto', 'Enviada em', 'Situação']}
        loading={!inscricoes && !erro}
        onRowClick={(indice) => setAberta(lista[indice].id)}
        emptyMessage="Nenhuma inscrição encontrada."
        rows={lista.map((item) => [
          <span key="nome" className="font-medium text-gray-900">
            {item.aluno_nome}
          </span>,
          `${item.bolsa_modalidade} · ${item.bolsa_carga_horaria_semanal}h`,
          item.projeto_titulo,
          formatarData(item.data_envio),
          <StatusPill key="status" status={item.status} />,
        ])}
      />
      {inscricao && (
        <InscricaoAdminDrawer
          inscricao={inscricao}
          onFechar={() => setAberta(null)}
          onAtualizada={() => setVersao((n) => n + 1)}
        />
      )}
    </>
  )
}
