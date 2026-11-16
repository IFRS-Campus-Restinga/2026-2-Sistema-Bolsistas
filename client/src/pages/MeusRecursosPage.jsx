import { useEffect, useState } from 'react'
import { inscricoesFetch } from '../api'
import {
  Alert,
  Button,
  Card,
  Carregando,
  Comprovante,
  EmptyState,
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
} from '../components'
import { baixarComprovanteRecurso } from '../utils/comprovante'
import { formatarDataHora } from '../utils/dataHora'
import { mensagemDeErro } from '../utils/mensagemDeErro'

const MAX_ANEXOS = 5
const MIN_ARGUMENTOS = 20

// Pendente e expirado (aguardando julgamento depois do prazo) aparecem como "Em análise".
const situacao = (status) =>
  status === 'DEFERIDO' || status === 'INDEFERIDO' ? status : 'EM_ANALISE'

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
  const [comprovante, setComprovante] = useState(null)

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

  function fecharFormulario() {
    setAbrindo(null)
    onConsumido?.()
  }

  return (
    <>
      <PageHeader
        title="Meus recursos"
        description="Conteste o indeferimento de uma inscrição dentro do prazo do edital por meio de um recurso."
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

          <SectionTitle title="Recursos enviados" />
          {recursos?.length === 0 ? (
            <EmptyState
              compact
              icon={<IconGavel />}
              title="Nenhum recurso enviado"
              description="Se uma inscrição sua for indeferida, você poderá contestá-la aqui."
            />
          ) : (
            <div className="flex flex-col gap-3">
              {(recursos ?? []).map((recurso) => (
                <Card key={recurso.id}>
                  <div className="mb-3 flex items-start justify-between gap-3">
                    <div>
                      <div className="text-[13px] font-medium text-gray-900">
                        {recurso.projeto_titulo}
                      </div>
                      <div className="text-xs text-gray-500">
                        {recurso.bolsa_modalidade} · {recurso.bolsa_carga_horaria_semanal}h
                      </div>
                    </div>
                    <StatusPill status={situacao(recurso.status)} />
                  </div>
                  <Timeline
                    items={[
                      {
                        id: 'enviado',
                        title: 'Recurso enviado',
                        meta: formatarDataHora(recurso.criado_em),
                        body: recurso.justificativa,
                      },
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
                        : []),
                    ]}
                  />
                  <div className="mt-3 flex justify-end">
                    <Button size="sm" onClick={() => setComprovante(recurso)}>
                      <IconFileText size={14} /> Comprovante
                    </Button>
                  </div>
                </Card>
              ))}
            </div>
          )}
        </>
      )}

      {inscricaoAberta && (
        <InterporRecursoModal
          inscricao={inscricaoAberta}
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

function InterporRecursoModal({ inscricao, onFechar, onEnviado }) {
  const toast = useToast()
  const [texto, setTexto] = useState('')
  const [anexos, setAnexos] = useState([])
  const [enviando, setEnviando] = useState(false)
  const [erro, setErro] = useState('')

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
      const res = await inscricoesFetch(`/${inscricao.id}/recursos/`, { method: 'POST', body })
      const dados = await res.json().catch(() => null)
      if (!res.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível enviar o recurso.'))
      toast({ message: 'Recurso enviado para análise.', tone: 'success' })
      onEnviado()
    } catch (e) {
      setErro(e.message)
    } finally {
      setEnviando(false)
    }
  }

  return (
    <Modal
      title="Interpor recurso"
      description="Explique por que a decisão deve ser revista. Anexe documentos que comprovem."
      width={520}
      onClose={onFechar}
    >
      {erro && <Alert tone="error">{erro}</Alert>}
      <Alert tone="error" title="Motivo do indeferimento">
        {inscricao.justificativa_indeferimento}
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
          {anexos.map((arquivo, indice) => (
            <FileField
              key={`${arquivo.name}-${indice}`}
              value={arquivo.name}
              disabled={enviando}
              onChange={(novo) => trocarAnexo(indice, novo)}
            />
          ))}
          {anexos.length < MAX_ANEXOS && (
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
          Enviar recurso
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
