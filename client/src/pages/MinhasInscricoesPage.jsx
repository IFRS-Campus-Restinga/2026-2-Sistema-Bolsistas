import { useEffect, useState } from 'react'
import { inscricoesFetch } from '../api'
import {
  Alert,
  Button,
  Card,
  Carregando,
  Comprovante,
  DocChips,
  EmptyState,
  FormActions,
  IconClipboardCheck,
  IconDownload,
  IconFileText,
  IconGavel,
  Modal,
  PageHeader,
  StatusPill,
  Stepper,
  FiltroSelect,
  Tabs,
  useConfirm,
  useToast,
} from '../components'
import { anoDoCodigo, anoPadrao, distintosDecrescentes, TODOS } from '../utils/filtros'
import { useAuth } from '../contexts/useAuth'
import { baixarComprovanteInscricao } from '../utils/comprovante'
import { formatarDataHora } from '../utils/dataHora'
import { documentosParaViewer } from '../utils/documentos'
import { formatarMoeda } from '../utils/formatarMoeda'
import InscricaoWizard from './InscricaoWizard'
import ResultadoSelecaoModal from './ResultadoSelecaoModal'

const ETAPAS = ['Enviada', 'Homologação', 'Avaliação', 'Resultado']

// Etapa atual no Stepper: enviada e indeferida param na homologação; com resultado, no fim.
function etapaDaInscricao(inscricao) {
  if (inscricao.status === 'RASCUNHO' || inscricao.status === 'CANCELADA') return -1
  if (inscricao.status === 'PENDENTE' || inscricao.status === 'INDEFERIDA') return 1
  if (inscricao.resultado_selecao) return 3
  return 2
}

// Situação no card: o resultado da seleção, quando publicado, vale mais que o status.
function situacao(inscricao) {
  const resultado = inscricao.resultado_selecao
  if (!resultado) return inscricao.status
  if (resultado.indicado) return 'INDICADO'
  if (resultado.nao_assumiu) return 'NAO_ASSUMIU'
  return resultado.situacao || inscricao.status
}

// Encerradas: canceladas e indeferidas cujo recurso também foi indeferido.
function encerrada(inscricao) {
  return (
    inscricao.status === 'CANCELADA' ||
    (inscricao.status === 'INDEFERIDA' && inscricao.recurso?.status === 'INDEFERIDO')
  )
}

/**
 * Minhas inscrições do aluno em cards, como no protótipo: etapas da inscrição, situação,
 * documentos com a decisão de cada um, recurso e comprovante.
 */
export default function MinhasInscricoesPage({ onNav, onRecurso }) {
  const confirmar = useConfirm()
  const toast = useToast()
  const [inscricoes, setInscricoes] = useState(null)
  const [erro, setErro] = useState('')
  const [versao, setVersao] = useState(0)
  const [aba, setAba] = useState('ativas')
  const [anoEscolhido, setAnoEscolhido] = useState(null)
  const { me } = useAuth()
  const [editando, setEditando] = useState(null)
  const [comprovante, setComprovante] = useState(null)
  const [resultadoBolsaId, setResultadoBolsaId] = useState(null)

  useEffect(() => {
    let ativo = true
    async function carregar() {
      try {
        const res = await inscricoesFetch('/')
        const dados = await res.json().catch(() => null)
        if (!res.ok || !Array.isArray(dados)) {
          throw new Error('Não foi possível carregar suas inscrições.')
        }
        if (ativo) {
          setInscricoes(dados)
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

  const recarregar = () => setVersao((n) => n + 1)

  function cancelar(inscricao) {
    const rascunho = inscricao.status === 'RASCUNHO'
    confirmar({
      title: rascunho ? 'Descartar rascunho' : 'Cancelar inscrição',
      message: rascunho
        ? 'O rascunho e os documentos já anexados serão descartados definitivamente.'
        : 'Você poderá se inscrever novamente enquanto as inscrições estiverem abertas.',
      confirmLabel: rascunho ? 'Descartar rascunho' : 'Cancelar inscrição',
      tone: 'danger',
      onConfirm: async () => {
        const res = rascunho
          ? await inscricoesFetch(`/${inscricao.id}/`, { method: 'DELETE' })
          : await inscricoesFetch(`/${inscricao.id}/cancelar/`, { method: 'POST' })
        if (!res.ok) {
          const corpo = await res.json().catch(() => null)
          throw new Error(corpo?.detail || 'Não foi possível cancelar a inscrição.')
        }
        toast({
          message: rascunho ? 'Rascunho descartado.' : 'Inscrição cancelada.',
          tone: 'success',
        })
        recarregar()
      },
    })
  }

  const anos = distintosDecrescentes(
    (inscricoes ?? []).map((inscricao) => anoDoCodigo(inscricao.edital_ano_codigo))
  )
  const ano = anoEscolhido ?? anoPadrao(anos, me?.hoje)
  const doAno = (inscricoes ?? []).filter(
    (inscricao) => ano === TODOS || anoDoCodigo(inscricao.edital_ano_codigo) === ano
  )
  const ativas = doAno.filter((inscricao) => !encerrada(inscricao))
  const encerradas = doAno.filter(encerrada)
  const lista = aba === 'ativas' ? ativas : encerradas

  return (
    <>
      <PageHeader
        title="Minhas inscrições"
        description="Acompanhe cada etapa das suas candidaturas."
      />
      {erro && <Alert tone="error">{erro}</Alert>}
      {anos.length > 1 && (
        <div className="mb-2 flex justify-end">
          <FiltroSelect
            label="Ano"
            value={ano}
            onChange={setAnoEscolhido}
            opcoes={anos.map((valor) => ({ valor, rotulo: valor }))}
            rotuloTodos="Todos os anos"
          />
        </div>
      )}
      <Tabs
        value={aba}
        onChange={setAba}
        tabs={[
          { id: 'ativas', label: 'Em andamento', count: ativas.length },
          { id: 'encerradas', label: 'Encerradas', count: encerradas.length },
        ]}
      />
      {!inscricoes && !erro ? (
        <Carregando texto="Carregando suas inscrições..." />
      ) : lista.length === 0 ? (
        <EmptyState
          icon={<IconClipboardCheck />}
          title={
            aba === 'ativas' ? 'Nenhuma inscrição em andamento' : 'Nenhuma inscrição encerrada'
          }
          description={
            aba === 'ativas'
              ? 'Escolha uma bolsa com inscrições abertas para se candidatar.'
              : 'Inscrições canceladas ou indeferidas sem recurso aparecem aqui.'
          }
          action={
            aba === 'ativas' && (
              <Button variant="primary" onClick={() => onNav('bolsas')}>
                Ver bolsas disponíveis
              </Button>
            )
          }
        />
      ) : (
        <div className="flex flex-col gap-3">
          {lista.map((inscricao) => (
            <CartaoInscricao
              key={inscricao.id}
              inscricao={inscricao}
              onEditar={() => setEditando(inscricao)}
              onCancelar={() => cancelar(inscricao)}
              onComprovante={() => setComprovante(inscricao)}
              onResultado={() => setResultadoBolsaId(inscricao.bolsa)}
              onRecurso={() => onRecurso(inscricao.id)}
            />
          ))}
        </div>
      )}

      {editando && (
        <InscricaoWizard
          inscricaoExistente={editando}
          onFechar={() => {
            setEditando(null)
            recarregar()
          }}
          onConcluida={() => {
            setEditando(null)
            recarregar()
          }}
        />
      )}
      {resultadoBolsaId && (
        <ResultadoSelecaoModal
          key={resultadoBolsaId}
          bolsaId={resultadoBolsaId}
          onFechar={() => setResultadoBolsaId(null)}
        />
      )}
      {comprovante && (
        <ComprovanteModal inscricao={comprovante} onFechar={() => setComprovante(null)} />
      )}
    </>
  )
}

function CartaoInscricao({
  inscricao,
  onEditar,
  onCancelar,
  onComprovante,
  onResultado,
  onRecurso,
}) {
  const etapa = etapaDaInscricao(inscricao)
  const docs = documentosParaViewer(inscricao.documentos)
  const recurso = inscricao.recurso
  const prazoAberto = !inscricao.prazo_inscricao_encerrado

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="text-[15px] font-semibold text-gray-900">{inscricao.projeto_titulo}</div>
          <div className="text-xs text-gray-500">
            {inscricao.bolsa_modalidade} · {inscricao.bolsa_carga_horaria_semanal}h ·{' '}
            {formatarMoeda(inscricao.bolsa_valor_mensal)}
          </div>
          <div className="text-xs text-gray-400">
            {inscricao.data_envio
              ? `Enviada ${formatarDataHora(inscricao.data_envio)}`
              : 'Rascunho não enviado'}
          </div>
        </div>
        <StatusPill status={situacao(inscricao)} />
      </div>

      {etapa >= 0 && (
        <div className="mt-4 max-w-xl">
          <Stepper steps={ETAPAS} current={etapa} />
        </div>
      )}

      {inscricao.status === 'INDEFERIDA' && (
        <div className="mt-4">
          <Alert tone="error" title="Inscrição indeferida">
            {inscricao.justificativa_indeferimento}
          </Alert>
          {!recurso ? (
            <Button size="sm" variant="primary" onClick={onRecurso}>
              <IconGavel size={14} /> Interpor recurso
            </Button>
          ) : (
            <span className="text-[13px] text-gray-600">
              Recurso{' '}
              <StatusPill
                status={recurso.status === 'PENDENTE' ? 'EM_ANALISE' : recurso.status}
                size="sm"
              />
            </span>
          )}
        </div>
      )}

      {docs.length > 0 && (
        <div className="mt-4">
          <DocChips docs={docs} />
        </div>
      )}

      <div className="mt-4 flex flex-wrap justify-end gap-2 border-t border-gray-100 pt-3">
        {inscricao.resultado_selecao && (
          <Button size="sm" variant="ghost" onClick={onResultado}>
            Resultado da seleção
          </Button>
        )}
        {inscricao.status === 'RASCUNHO' && (
          <>
            <Button size="sm" variant="ghost" onClick={onCancelar}>
              Descartar rascunho
            </Button>
            {prazoAberto && (
              <Button size="sm" variant="primary" onClick={onEditar}>
                Continuar inscrição
              </Button>
            )}
          </>
        )}
        {inscricao.status === 'PENDENTE' && prazoAberto && (
          <>
            <Button size="sm" variant="ghost" onClick={onCancelar}>
              Cancelar inscrição
            </Button>
            <Button size="sm" variant="ghost" onClick={onEditar}>
              Editar
            </Button>
          </>
        )}
        {inscricao.status !== 'RASCUNHO' && inscricao.comprovante && (
          <Button size="sm" onClick={onComprovante}>
            <IconFileText size={14} /> Comprovante
          </Button>
        )}
      </div>
    </Card>
  )
}

function ComprovanteModal({ inscricao, onFechar }) {
  const [baixando, setBaixando] = useState(false)
  const [erro, setErro] = useState('')

  async function baixar() {
    setBaixando(true)
    setErro('')
    try {
      await baixarComprovanteInscricao(inscricao.id, inscricao.protocolo)
    } catch (e) {
      setErro(e.message)
    } finally {
      setBaixando(false)
    }
  }

  return (
    <Modal title="Comprovante de inscrição" onClose={onFechar} width={560}>
      {erro && <Alert tone="error">{erro}</Alert>}
      <Comprovante dados={inscricao.comprovante} />
      <FormActions>
        <Button variant="primary" onClick={baixar} loading={baixando}>
          <IconDownload size={14} /> Baixar PDF
        </Button>
      </FormActions>
    </Modal>
  )
}
