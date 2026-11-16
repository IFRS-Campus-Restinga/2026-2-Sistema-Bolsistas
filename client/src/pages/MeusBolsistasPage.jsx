import { useEffect, useState } from 'react'
import { bolsasFetch, bolsistasFetch } from '../api'
import {
  Alert,
  Avatar,
  BolsaPicker,
  Button,
  Card,
  Carregando,
  EmptyState,
  IconUsers,
  PageHeader,
  SectionTitle,
  StatusPill,
  Tag,
  useConfirm,
  useToast,
  useVisualizador,
} from '../components'
import { formatarData } from '../utils/dataHora'
import { formatarMesCurto } from '../utils/mesReferencia'
import { mensagemDeErro } from '../utils/mensagemDeErro'
import MotivoModal from './MotivoModal'
import RevisarTermoDrawer from './RevisarTermoDrawer'

const OCUPAM_VAGA = ['ATIVO', 'AGUARDANDO_TERMO']

function iniciais(nome) {
  const partes = (nome || '?').trim().split(/\s+/)
  return (partes[0][0] + (partes.length > 1 ? partes.at(-1)[0] : '')).toUpperCase()
}

function SituacaoDoTermo({ vinculo }) {
  const termo = vinculo.termo
  if (termo?.assinado) return <span className="font-medium text-brand">Assinado</span>
  if (termo?.aluno_assinou) return <span className="font-medium text-blue-600">A revisar</span>
  if (vinculo.status === 'AGUARDANDO_TERMO') {
    return <span className="font-medium text-amber-600">Pendente</span>
  }
  return <span className="text-gray-400">—</span>
}

function FrequenciaRecente({ meses }) {
  if (meses.length === 0) return <span className="text-gray-400">—</span>
  return (
    <div className="flex gap-1">
      {meses.map((mes) => (
        <span
          key={mes.mes}
          title={`${formatarMesCurto(mes.mes)}: ${mes.registrada ? 'cumprida' : 'não cumprida'}`}
          className={`size-4 rounded ${mes.registrada ? 'bg-emerald-500' : 'bg-red-500'}`}
        />
      ))}
    </div>
  )
}

/**
 * Meus bolsistas do coordenador de projeto, como no protótipo: escolhe a bolsa em cards e
 * vê os bolsistas dela com o termo, a frequência recente e as ações.
 */
export default function MeusBolsistasPage() {
  const confirmar = useConfirm()
  const toast = useToast()
  const [bolsas, setBolsas] = useState(null)
  const [vinculos, setVinculos] = useState([])
  const [pedidos, setPedidos] = useState([])
  const [erro, setErro] = useState('')
  const [versao, setVersao] = useState(0)
  const [bolsaId, setBolsaId] = useState(null)
  const [desligando, setDesligando] = useState(null)
  const [cancelando, setCancelando] = useState(null)
  const [rejeitando, setRejeitando] = useState(null)
  const [revisandoTermo, setRevisandoTermo] = useState(null)
  const [visualizar, visualizador] = useVisualizador()

  useEffect(() => {
    let ativo = true
    async function carregar() {
      try {
        const respostas = await Promise.all([
          bolsasFetch('/'),
          bolsistasFetch('/vinculos/'),
          bolsistasFetch('/desligamentos/pendentes/'),
        ])
        const [dBolsas, dVinculos, dPedidos] = await Promise.all(
          respostas.map((r) => r.json().catch(() => null))
        )
        if (!respostas[1].ok || !Array.isArray(dVinculos)) {
          throw new Error(mensagemDeErro(dVinculos, 'Não foi possível carregar os bolsistas.'))
        }
        if (!ativo) return
        setVinculos(dVinculos)
        setPedidos(Array.isArray(dPedidos) ? dPedidos : [])
        setBolsas(Array.isArray(dBolsas) ? dBolsas : [])
        setErro('')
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
  const comBolsistas = (bolsas ?? []).filter((bolsa) =>
    vinculos.some((vinculo) => vinculo.bolsa_id === bolsa.id)
  )
  const escolhida = comBolsistas.some((bolsa) => bolsa.id === bolsaId)
    ? bolsaId
    : (comBolsistas[0]?.id ?? null)
  const lista = vinculos.filter((vinculo) => vinculo.bolsa_id === escolhida)

  async function enviarMotivo(caminho, motivo, mensagem) {
    const response = await bolsistasFetch(caminho, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ motivo }),
    })
    const dados = await response.json().catch(() => null)
    if (!response.ok) throw new Error(mensagemDeErro(dados, mensagem))
    recarregar()
  }

  async function decidirPedido(pedido, aprovar, justificativa = '') {
    const response = await bolsistasFetch(`/desligamentos/${pedido.id}/decisao/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ aprovar, justificativa }),
    })
    const dados = await response.json().catch(() => null)
    if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível decidir o pedido.'))
    toast({
      message: aprovar
        ? 'Pedido aprovado e vínculo desligado.'
        : 'Pedido de desligamento recusado.',
      tone: 'success',
    })
    recarregar()
  }

  function aprovarPedido(pedido) {
    confirmar({
      title: 'Aprovar desligamento',
      message: `${pedido.aluno_nome} será desligado(a) e a vaga volta a ficar aberta.`,
      confirmLabel: 'Aprovar desligamento',
      tone: 'danger',
      onConfirm: () => decidirPedido(pedido, true),
    })
  }

  async function lembrarAluno(vinculo) {
    const response = await bolsistasFetch(`/vinculos/${vinculo.id}/termo/lembrete/`, {
      method: 'POST',
    })
    if (!response.ok) {
      const dados = await response.json().catch(() => null)
      toast({
        message: mensagemDeErro(dados, 'Não foi possível enviar o lembrete.'),
        tone: 'error',
      })
      return
    }
    toast({ message: `${vinculo.aluno_nome} foi lembrado(a) do termo.`, tone: 'success' })
    recarregar()
  }

  return (
    <>
      <PageHeader
        title="Meus bolsistas"
        description="Escolha uma bolsa para ver e gerenciar os bolsistas vinculados a ela."
      />
      {erro && <Alert tone="error">{erro}</Alert>}

      {pedidos.map((pedido) => (
        <Alert key={pedido.id} tone="warning" title={`${pedido.aluno_nome} pediu desligamento`}>
          <span className="block">“{pedido.motivo}”</span>
          <span className="mt-2 flex gap-2">
            <Button size="sm" onClick={() => setRejeitando(pedido)}>
              Recusar
            </Button>
            <Button size="sm" variant="primary" onClick={() => aprovarPedido(pedido)}>
              Aprovar desligamento
            </Button>
          </span>
        </Alert>
      ))}

      {!bolsas && !erro ? (
        <Carregando texto="Carregando bolsistas..." />
      ) : comBolsistas.length === 0 ? (
        <EmptyState
          icon={<IconUsers />}
          title="Nenhum bolsista ainda"
          description="Os bolsistas aparecem aqui depois de indicados na seleção ou aprovados por convite."
        />
      ) : (
        <>
          <BolsaPicker
            bolsas={comBolsistas}
            value={escolhida}
            onChange={setBolsaId}
            meta={(bolsa) => (
              <span className="text-xs text-gray-500">
                {
                  vinculos.filter(
                    (vinculo) =>
                      vinculo.bolsa_id === bolsa.id && OCUPAM_VAGA.includes(vinculo.status)
                  ).length
                }{' '}
                de {bolsa.quantidade_vagas} vagas ocupadas
              </span>
            )}
          />
          <div className="mt-6">
            <SectionTitle
              title="Bolsistas desta bolsa"
              description="O relatório final de cada bolsista é solicitado e avaliado em Finalização."
            />
            <div className="flex flex-col gap-2">
              {lista.map((vinculo) => (
                <CartaoBolsista
                  key={vinculo.id}
                  vinculo={vinculo}
                  onRevisarTermo={() => setRevisandoTermo(vinculo)}
                  onLembrar={() => lembrarAluno(vinculo)}
                  onDesligar={() => setDesligando(vinculo)}
                  onCancelarVaga={() => setCancelando(vinculo)}
                  onVerTermo={visualizar}
                />
              ))}
            </div>
          </div>
        </>
      )}

      {visualizador}
      {revisandoTermo && (
        <RevisarTermoDrawer
          vinculo={revisandoTermo}
          onFechar={() => setRevisandoTermo(null)}
          onConcluido={() => {
            setRevisandoTermo(null)
            recarregar()
          }}
        />
      )}
      {desligando && (
        <MotivoModal
          title="Desligar bolsista"
          description="A vaga volta a ficar aberta e a coordenação de área é notificada."
          label="Justificativa"
          confirmLabel="Desligar"
          onClose={() => setDesligando(null)}
          onConfirm={async (motivo) => {
            await enviarMotivo(
              `/vinculos/${desligando.id}/desligamento/`,
              motivo,
              'Não foi possível desligar o bolsista.'
            )
            setDesligando(null)
            toast({ message: 'Bolsista desligado.', tone: 'success' })
          }}
        />
      )}
      {cancelando && (
        <MotivoModal
          title="Cancelar vaga"
          description="A vaga deixa de existir. A coordenação de área é notificada."
          label="Justificativa"
          confirmLabel="Cancelar vaga"
          onClose={() => setCancelando(null)}
          onConfirm={async (motivo) => {
            await enviarMotivo(
              `/vinculos/${cancelando.id}/cancelar-vaga/`,
              motivo,
              'Não foi possível cancelar a vaga.'
            )
            setCancelando(null)
            toast({ message: 'Vaga cancelada.', tone: 'success' })
          }}
        />
      )}
      {rejeitando && (
        <MotivoModal
          title="Recusar pedido de desligamento"
          description={`Informe para ${rejeitando.aluno_nome} por que o pedido não será aprovado.`}
          label="Justificativa"
          confirmLabel="Recusar pedido"
          onClose={() => setRejeitando(null)}
          onConfirm={async (justificativa) => {
            await decidirPedido(rejeitando, false, justificativa)
            setRejeitando(null)
          }}
        />
      )}
    </>
  )
}

function CartaoBolsista({
  vinculo,
  onRevisarTermo,
  onLembrar,
  onDesligar,
  onCancelarVaga,
  onVerTermo,
}) {
  const desde = vinculo.data_inicio || vinculo.criado_em?.slice(0, 10)
  const termo = vinculo.termo
  return (
    <Card className="p-4!">
      <div className="flex flex-wrap items-center gap-4">
        <Avatar initials={iniciais(vinculo.aluno_nome)} size={36} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[13px] font-semibold text-gray-900">{vinculo.aluno_nome}</span>
            <StatusPill status={vinculo.status} size="sm" />
            {vinculo.origem === 'VINCULO_DIRETO' && <Tag>Vínculo direto</Tag>}
            {vinculo.vaga_cancelada && (
              <StatusPill status="CANCELADA" label="Vaga cancelada" size="sm" />
            )}
          </div>
          <div className="text-xs text-gray-500">
            {[vinculo.aluno_curso, desde && `desde ${formatarData(desde)}`]
              .filter(Boolean)
              .join(' · ')}
          </div>
        </div>
        <div className="text-xs">
          <div className="mb-1 text-gray-500">Termo</div>
          <SituacaoDoTermo vinculo={vinculo} />
        </div>
        <div className="text-xs">
          <div className="mb-1 text-gray-500">Frequência recente</div>
          <FrequenciaRecente meses={vinculo.frequencias_recentes} />
        </div>
        <div className="flex flex-wrap gap-1.5">
          {termo?.aluno_assinou && !termo.assinado && (
            <Button size="sm" variant="primary" onClick={onRevisarTermo}>
              Revisar termo
            </Button>
          )}
          {vinculo.pode_lembrar_termo && (
            <Button size="sm" variant="ghost" onClick={onLembrar}>
              Lembrar aluno
            </Button>
          )}
          {termo?.assinado && (
            <Button
              size="sm"
              variant="ghost"
              onClick={() =>
                onVerTermo({
                  label: 'Termo de compromisso',
                  fileName: termo.nome_original_assinado || 'termo_compromisso.pdf',
                  url: termo.arquivo_assinado_url,
                  owner: vinculo.aluno_nome,
                })
              }
            >
              Ver termo
            </Button>
          )}
          {vinculo.status === 'DESLIGADO' && !vinculo.vaga_cancelada && (
            <Button size="sm" variant="ghost" onClick={onCancelarVaga}>
              Cancelar vaga
            </Button>
          )}
          {vinculo.status !== 'DESLIGADO' && (
            <Button size="sm" variant="danger" onClick={onDesligar}>
              Desligar
            </Button>
          )}
        </div>
      </div>
    </Card>
  )
}
