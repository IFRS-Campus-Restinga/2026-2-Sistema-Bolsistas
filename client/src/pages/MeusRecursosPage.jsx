import { useEffect, useState } from 'react'
import { inscricoesFetch } from '../api'
import {
  Alert,
  Button,
  Card,
  Carregando,
  Comprovante,
  EmptyState,
  FiltroSelect,
  IconChevronDown,
  FileField,
  FormActions,
  FormField,
  IconDownload,
  IconFileText,
  IconGavel,
  Modal,
  PageHeader,
  Prazo,
  SectionTitle,
  StatusPill,
  TextArea,
  Timeline,
  useToast,
  Termo,
} from '../components'
import { baixarComprovanteRecurso } from '../utils/comprovante'
import { formatarDataHora } from '../utils/dataHora'
import { mensagemDeErro } from '../utils/mensagemDeErro'

const MAX_ANEXOS = 5
const MIN_ARGUMENTOS = 20

// Pendente e expirado (aguardando julgamento depois do prazo) aparecem como "Em análise".
const situacao = (status) =>
  status === 'DEFERIDO' || status === 'INDEFERIDO' ? status : 'EM_ANALISE'

/** Recurso enviado em accordion: o cabeçalho resume, o corpo tem a linha do tempo. */
function RecursoEnviado({ recurso, aberto, onAlternar, onComprovante, onEditar }) {
  return (
    <Card padded={false}>
      <button
        type="button"
        aria-expanded={aberto}
        onClick={() => onAlternar(!aberto)}
        className="flex w-full cursor-pointer items-center justify-between gap-3 border-0 bg-transparent px-5 py-3.5 text-left"
      >
        <span className="min-w-0">
          <span className="block text-[13px] font-medium text-gray-900">
            {recurso.projeto_titulo}
          </span>
          <span className="block text-xs text-gray-500">
            {recurso.bolsa_modalidade} · {recurso.bolsa_carga_horaria_semanal}h ·{' '}
            <span className="font-mono">{recurso.protocolo}</span> · enviado{' '}
            {formatarDataHora(recurso.criado_em)}
            {recurso.editado_em && ` · editado ${formatarDataHora(recurso.editado_em)}`}
          </span>
        </span>
        <span className="flex shrink-0 items-center gap-2">
          <StatusPill status={situacao(recurso.status)} size="sm" />
          <IconChevronDown
            size={16}
            className={`text-gray-400 transition-transform ${aberto ? 'rotate-180' : ''}`}
          />
        </span>
      </button>
      {aberto && (
        <div className="border-t border-gray-100 px-5 py-4">
          <Timeline
            items={[
              {
                id: 'enviado',
                title: 'Recurso enviado',
                meta: formatarDataHora(recurso.criado_em),
                body: recurso.justificativa,
              },
              ...(recurso.editado_em
                ? [
                    {
                      id: 'editado',
                      title: 'Recurso editado por você',
                      meta: formatarDataHora(recurso.editado_em),
                    },
                  ]
                : []),
              ...(recurso.julgado_em
                ? [
                    {
                      id: 'julgado',
                      title: `Recurso ${recurso.status === 'DEFERIDO' ? 'deferido' : 'indeferido'}`,
                      meta: `Coordenador do projeto · ${formatarDataHora(recurso.julgado_em)}`,
                      tone: recurso.status === 'DEFERIDO' ? 'success' : 'danger',
                      body: recurso.justificativa_julgamento,
                    },
                  ]
                : [
                    {
                      id: 'aguardando',
                      title: 'Aguardando o julgamento do coordenador do projeto',
                      tone: 'warning',
                    },
                  ]),
            ]}
          />
          <div className="mt-3 flex flex-wrap justify-end gap-2">
            {recurso.pode_editar && (
              <Button size="sm" onClick={onEditar}>
                Editar recurso
              </Button>
            )}
            <Button size="sm" onClick={onComprovante}>
              <IconFileText size={14} /> Comprovante
            </Button>
          </div>
        </div>
      )}
    </Card>
  )
}

/**
 * Meus recursos do aluno, como no protótipo: inscrições que ainda podem receber recurso,
 * os recursos enviados com a linha do tempo do julgamento e o comprovante de cada um.
 */
export default function MeusRecursosPage({ inscricaoInicial = null, onConsumido }) {
  const [inscricoes, setInscricoes] = useState(null)
  const [recursos, setRecursos] = useState(null)
  const [erro, setErro] = useState('')
  const [versao, setVersao] = useState(0)
  const [abrindo, setAbrindo] = useState(inscricaoInicial)
  const [editando, setEditando] = useState(null)
  const [comprovante, setComprovante] = useState(null)
  const [bolsa, setBolsa] = useState('todos')
  const [abertos, setAbertos] = useState({})

  useEffect(() => {
    let ativo = true
    async function carregar() {
      try {
        const [rInscricoes, rRecursos] = await Promise.all([
          inscricoesFetch('/'),
          inscricoesFetch('/recursos/'),
        ])
        const [dInscricoes, dRecursos] = await Promise.all(
          [rInscricoes, rRecursos].map((r) => r.json().catch(() => null))
        )
        if (!rRecursos.ok || !Array.isArray(dRecursos)) {
          throw new Error('Não foi possível carregar seus recursos.')
        }
        if (ativo) {
          setInscricoes(Array.isArray(dInscricoes) ? dInscricoes : [])
          setRecursos(dRecursos)
          setErro('')
        }
      } catch (e) {
        if (ativo) setErro(e.message)
      }
    }
    carregar()
    return () => {
      ativo = false
    }
  }, [versao])

  const elegiveis = (inscricoes ?? []).filter(
    (inscricao) =>
      inscricao.status === 'INDEFERIDA' && !inscricao.recurso && inscricao.prazo_recurso?.aberto
  )
  const inscricaoAberta = (inscricoes ?? []).find((inscricao) => inscricao.id === abrindo)

  // Filtro pela bolsa da inscrição: uma opção por bolsa que tem recurso.
  const bolsas = [
    ...new Map(
      (recursos ?? []).map((recurso) => [
        String(recurso.bolsa_id),
        {
          valor: String(recurso.bolsa_id),
          rotulo: `${recurso.projeto_titulo} · ${recurso.bolsa_modalidade} ${recurso.bolsa_carga_horaria_semanal}h`,
        },
      ])
    ).values(),
  ]
  const filtrados = (recursos ?? []).filter(
    (recurso) => bolsa === 'todos' || String(recurso.bolsa_id) === bolsa
  )

  function fecharFormulario() {
    setAbrindo(null)
    setEditando(null)
    onConsumido?.()
  }

  return (
    <>
      <PageHeader
        title="Meus recursos"
        description={
          <>
            Conteste o <Termo id="indeferimento">indeferimento</Termo> de uma inscrição dentro do
            prazo do edital por meio de um <Termo id="recurso">recurso</Termo>.
          </>
        }
      />
      {erro && <Alert tone="error">{erro}</Alert>}
      {!recursos && !erro ? (
        <Carregando texto="Carregando seus recursos..." />
      ) : (
        <>
          {elegiveis.length > 0 && (
            <section className="mb-6">
              <SectionTitle title="Você pode interpor recurso" />
              <div className="flex flex-col gap-2">
                {elegiveis.map((inscricao) => (
                  <Card key={inscricao.id} className="p-4!">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <div className="text-[13px] font-medium text-gray-900">
                          {inscricao.projeto_titulo}
                        </div>
                        <div className="text-xs text-gray-500">
                          {inscricao.bolsa_modalidade} · {inscricao.bolsa_carga_horaria_semanal}h
                        </div>
                        <Prazo
                          dias={inscricao.prazo_recurso.dias}
                          prefixo="Prazo de recurso encerra"
                        />
                      </div>
                      <Button size="sm" variant="primary" onClick={() => setAbrindo(inscricao.id)}>
                        Interpor recurso
                      </Button>
                    </div>
                  </Card>
                ))}
              </div>
            </section>
          )}

          <SectionTitle
            title="Recursos enviados"
            action={
              bolsas.length > 1 && (
                <FiltroSelect
                  label="Bolsa"
                  value={bolsa}
                  onChange={setBolsa}
                  opcoes={bolsas}
                  rotuloTodos="Todas as bolsas"
                />
              )
            }
          />
          {recursos?.length === 0 ? (
            <EmptyState
              compact
              icon={<IconGavel />}
              title="Nenhum recurso enviado"
              description="Se uma inscrição sua for indeferida, você poderá contestá-la aqui."
            />
          ) : (
            <div className="flex flex-col gap-2">
              {filtrados.map((recurso) => (
                <RecursoEnviado
                  key={recurso.id}
                  recurso={recurso}
                  aberto={abertos[recurso.id] ?? situacao(recurso.status) === 'EM_ANALISE'}
                  onAlternar={(aberto) =>
                    setAbertos((atual) => ({ ...atual, [recurso.id]: aberto }))
                  }
                  onComprovante={() => setComprovante(recurso)}
                  onEditar={() => setEditando(recurso)}
                />
              ))}
            </div>
          )}
        </>
      )}

      {(inscricaoAberta || editando) && (
        <FormularioRecursoModal
          inscricao={inscricaoAberta}
          recurso={editando}
          onFechar={fecharFormulario}
          onEnviado={() => {
            fecharFormulario()
            setVersao((n) => n + 1)
          }}
        />
      )}
      {comprovante && (
        <ComprovanteRecursoModal recurso={comprovante} onFechar={() => setComprovante(null)} />
      )}
    </>
  )
}

function FormularioRecursoModal({ inscricao, recurso, onFechar, onEnviado }) {
  const toast = useToast()
  const [texto, setTexto] = useState(recurso?.justificativa ?? '')
  const [removidos, setRemovidos] = useState([])
  const [anexos, setAnexos] = useState([])
  const [enviando, setEnviando] = useState(false)
  const [erro, setErro] = useState('')
  const existentes = (recurso?.anexos ?? []).filter((anexo) => !removidos.includes(anexo.id))
  const acao = recurso ? 'Salvar alterações' : 'Enviar recurso'

  function trocarAnexo(indice, arquivo) {
    setAnexos((atuais) =>
      arquivo
        ? atuais.map((atual, i) => (i === indice ? arquivo : atual))
        : atuais.filter((_, i) => i !== indice)
    )
  }

  async function enviar() {
    setEnviando(true)
    setErro('')
    try {
      const body = new FormData()
      body.append('justificativa', texto)
      anexos.forEach((arquivo) => body.append('anexos', arquivo))
      removidos.forEach((id) => body.append('remover_anexos', id))
      const res = recurso
        ? await inscricoesFetch(`/recursos/${recurso.id}/`, { method: 'PATCH', body })
        : await inscricoesFetch(`/${inscricao.id}/recursos/`, { method: 'POST', body })
      const dados = await res.json().catch(() => null)
      if (!res.ok) {
        const mensagem = recurso
          ? 'Não foi possível editar o recurso.'
          : 'Não foi possível enviar o recurso.'
        throw new Error(mensagemDeErro(dados, mensagem))
      }
      toast({
        message: recurso ? 'Recurso atualizado.' : 'Recurso enviado para análise.',
        tone: 'success',
      })
      onEnviado()
    } catch (e) {
      setErro(e.message)
    } finally {
      setEnviando(false)
    }
  }

  return (
    <Modal
      title={recurso ? 'Editar recurso' : 'Interpor recurso'}
      description="Explique por que a decisão deve ser revista. Anexe documentos que comprovem."
      width={520}
      onClose={onFechar}
    >
      {erro && <Alert tone="error">{erro}</Alert>}
      <Alert tone="error" title="Motivo do indeferimento">
        {recurso ? recurso.motivo_contestado : inscricao.justificativa_indeferimento}
      </Alert>
      <FormField
        label="Seus argumentos"
        hint={`Mínimo de ${MIN_ARGUMENTOS} caracteres. Os documentos originais ficam preservados.`}
      >
        <TextArea
          rows={5}
          maxLength={5000}
          value={texto}
          disabled={enviando}
          onChange={(e) => setTexto(e.target.value)}
        />
      </FormField>
      <FormField label={`Anexos (opcional, até ${MAX_ANEXOS})`}>
        <div className="flex flex-col gap-2">
          {existentes.map((anexo) => (
            <FileField
              key={anexo.id}
              value={anexo.nome_original}
              disabled={enviando}
              onChange={() => setRemovidos((atuais) => [...atuais, anexo.id])}
            />
          ))}
          {anexos.map((arquivo, indice) => (
            <FileField
              key={`${arquivo.name}-${indice}`}
              value={arquivo.name}
              disabled={enviando}
              onChange={(novo) => trocarAnexo(indice, novo)}
            />
          ))}
          {existentes.length + anexos.length < MAX_ANEXOS && (
            <FileField
              key={`novo-${anexos.length}`}
              value=""
              disabled={enviando}
              onChange={(novo) => novo && setAnexos((atuais) => [...atuais, novo])}
            />
          )}
        </div>
      </FormField>
      <FormActions>
        <Button disabled={enviando} onClick={onFechar}>
          Cancelar
        </Button>
        <Button
          variant="primary"
          disabled={texto.trim().length < MIN_ARGUMENTOS}
          loading={enviando}
          onClick={enviar}
        >
          {acao}
        </Button>
      </FormActions>
    </Modal>
  )
}

function ComprovanteRecursoModal({ recurso, onFechar }) {
  const [baixando, setBaixando] = useState(false)
  const [erro, setErro] = useState('')

  async function baixar() {
    setBaixando(true)
    setErro('')
    try {
      await baixarComprovanteRecurso(recurso.id, recurso.protocolo)
    } catch (e) {
      setErro(e.message)
    } finally {
      setBaixando(false)
    }
  }

  return (
    <Modal title="Comprovante de recurso" onClose={onFechar} width={560}>
      {erro && <Alert tone="error">{erro}</Alert>}
      <Comprovante dados={recurso.comprovante} />
      <FormActions>
        <Button variant="primary" onClick={baixar} loading={baixando}>
          <IconDownload size={14} /> Baixar PDF
        </Button>
      </FormActions>
    </Modal>
  )
}
