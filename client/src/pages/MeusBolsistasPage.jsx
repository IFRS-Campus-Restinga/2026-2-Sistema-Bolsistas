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
  FiltroSelect,
  IconChevronLeft,
  IconChevronRight,
  IconUsers,
  PageHeader,
  SectionTitle,
  StatusPill,
  Tag,
  useComprovanteDesligamento,
  useToast,
  useVisualizador,
} from '../components'
import { cursoComPeriodo } from '../utils/cursoPeriodo'
import { formatarData } from '../utils/dataHora'
import { TODOS } from '../utils/filtros'
import { formatarMesCurto } from '../utils/mesReferencia'
import { mensagemDeErro } from '../utils/mensagemDeErro'
import MotivoModal from './MotivoModal'
import {
  CartaoPedidoDesligamento,
  ConfirmarDesligamentoModal,
} from './PedidoDesligamentoCoordenador'
import { EncerramentoCoordenadorModal } from './EtapasDesligamento'
import RevisarTermoDrawer from './RevisarTermoDrawer'

const OCUPAM_VAGA = ['ATIVO', 'AGUARDANDO_TERMO']
const BOLSAS_POR_VEZ = 3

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
  const toast = useToast()
  const [bolsas, setBolsas] = useState(null)
  const [vinculos, setVinculos] = useState([])
  const [pedidos, setPedidos] = useState([])
  const [erro, setErro] = useState('')
  const [versao, setVersao] = useState(0)
  const [bolsaId, setBolsaId] = useState(null)
  const [desligando, setDesligando] = useState(null)
  const [encerrandoId, setEncerrandoId] = useState(null)
  const [confirmando, setConfirmando] = useState(null)
  const [verComprovante, comprovante] = useComprovanteDesligamento()
  const [revisandoTermo, setRevisandoTermo] = useState(null)
  const [filtros, setFiltros] = useState({ modalidade: TODOS, carga: TODOS, bolsista: TODOS })
  const [pagina, setPagina] = useState(0)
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
  const encerrando =
    vinculos.find((vinculo) => vinculo.id === encerrandoId && vinculo.desligamento) ?? null
  const comBolsistas = (bolsas ?? []).filter((bolsa) =>
    vinculos.some((vinculo) => vinculo.bolsa_id === bolsa.id)
  )

  // Filtros (CP1): modalidade, carga horária e bolsista (todos os bolsistas do coordenador).
  const modalidades = [...new Set(comBolsistas.map((bolsa) => bolsa.modalidade))].sort()
  const cargas = [...new Set(comBolsistas.map((bolsa) => bolsa.carga_horaria_semanal))].sort(
    (a, b) => a - b
  )
  const bolsistas = [...vinculos].sort((a, b) => a.aluno_nome.localeCompare(b.aluno_nome))
  const doBolsista = vinculos.find((vinculo) => String(vinculo.id) === filtros.bolsista)
  const filtradas = comBolsistas.filter(
    (bolsa) =>
      (filtros.modalidade === TODOS || bolsa.modalidade === filtros.modalidade) &&
      (filtros.carga === TODOS || String(bolsa.carga_horaria_semanal) === filtros.carga) &&
      (!doBolsista || bolsa.id === doBolsista.bolsa_id)
  )
  function filtrar(campo, valor) {
    setFiltros((atual) => ({ ...atual, [campo]: valor }))
    setPagina(0)
  }

  // Carrossel: três bolsas por vez.
  const paginas = Math.max(1, Math.ceil(filtradas.length / BOLSAS_POR_VEZ))
  const paginaAtual = Math.min(pagina, paginas - 1)
  const visiveis = filtradas.slice(paginaAtual * BOLSAS_POR_VEZ, (paginaAtual + 1) * BOLSAS_POR_VEZ)

  const escolhida = filtradas.some((bolsa) => bolsa.id === bolsaId)
    ? bolsaId
    : (visiveis[0]?.id ?? null)
  const lista = vinculos.filter(
    (vinculo) => vinculo.bolsa_id === escolhida && (!doBolsista || vinculo.id === doBolsista.id)
  )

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
        <CartaoPedidoDesligamento
          key={pedido.id}
          pedido={pedido}
          onConfirmar={() => setConfirmando(pedido)}
          onComprovante={() => verComprovante(pedido)}
        />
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
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <FiltroSelect
                label="Modalidade"
                value={filtros.modalidade}
                onChange={(valor) => filtrar('modalidade', valor)}
                opcoes={modalidades.map((valor) => ({ valor, rotulo: valor }))}
                rotuloTodos="Todas"
              />
              <FiltroSelect
                label="Carga"
                value={filtros.carga}
                onChange={(valor) => filtrar('carga', valor)}
                opcoes={cargas.map((valor) => ({ valor: String(valor), rotulo: `${valor}h` }))}
                rotuloTodos="Todas"
              />
              <FiltroSelect
                label="Bolsista"
                value={filtros.bolsista}
                onChange={(valor) => filtrar('bolsista', valor)}
                opcoes={bolsistas.map((vinculo) => ({
                  valor: String(vinculo.id),
                  rotulo: `${vinculo.aluno_nome} · ${vinculo.projeto_titulo}`,
                }))}
                rotuloTodos="Todos"
              />
            </div>
            {paginas > 1 && (
              <span className="flex items-center gap-1 text-xs text-gray-500 tabular-nums">
                <Button
                  size="sm"
                  variant="ghost"
                  title="Bolsas anteriores"
                  disabled={paginaAtual === 0}
                  onClick={() => setPagina(paginaAtual - 1)}
                >
                  <IconChevronLeft size={14} />
                </Button>
                {paginaAtual * BOLSAS_POR_VEZ + 1}–{paginaAtual * BOLSAS_POR_VEZ + visiveis.length}{' '}
                de {filtradas.length}
                <Button
                  size="sm"
                  variant="ghost"
                  title="Próximas bolsas"
                  disabled={paginaAtual === paginas - 1}
                  onClick={() => setPagina(paginaAtual + 1)}
                >
                  <IconChevronRight size={14} />
                </Button>
              </span>
            )}
          </div>
          {filtradas.length === 0 && (
            <EmptyState
              compact
              icon={<IconUsers />}
              title="Nenhuma bolsa com esses filtros"
              description="Ajuste a modalidade, a carga horária ou o bolsista."
            />
          )}
          <BolsaPicker
            bolsas={visiveis}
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
                  onEncerramento={() => setEncerrandoId(vinculo.id)}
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
          description="O vínculo e o pagamento terminam hoje. Depois vêm as etapas de encerramento: o termo de desligamento, o relatório final e o destino da vaga. A coordenação de área é notificada."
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
      {encerrando && (
        <EncerramentoCoordenadorModal
          vinculo={encerrando}
          onFechar={() => setEncerrandoId(null)}
          onAtualizado={recarregar}
        />
      )}
      {confirmando && (
        <ConfirmarDesligamentoModal
          pedido={confirmando}
          onClose={() => setConfirmando(null)}
          onConfirmado={() => {
            setConfirmando(null)
            toast({ message: 'Desligamento confirmado.', tone: 'success' })
            recarregar()
          }}
        />
      )}
      {comprovante}
    </>
  )
}

function CartaoBolsista({
  vinculo,
  onRevisarTermo,
  onLembrar,
  onDesligar,
  onEncerramento,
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
            {vinculo.desligamento && !vinculo.desligamento.etapas.concluido && (
              <StatusPill label="Em encerramento" tone="info" size="sm" />
            )}
          </div>
          <div className="text-xs text-gray-500">
            {[
              cursoComPeriodo(vinculo.aluno_curso, vinculo.aluno_periodo),
              desde && `desde ${formatarData(desde)}`,
            ]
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
          {vinculo.desligamento && (
            <Button
              size="sm"
              variant={vinculo.desligamento.etapas.concluido ? 'ghost' : 'primary'}
              onClick={onEncerramento}
            >
              {vinculo.desligamento.etapas.concluido
                ? 'Ver encerramento'
                : 'Etapas do encerramento'}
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
