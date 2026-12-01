import { useEffect, useState } from 'react'
import { vinculoDiretoFetch } from '../api'
import {
  Alert,
  BolsaCard,
  Button,
  Carregando,
  DataTable,
  EmptyState,
  IconSend,
  PageHeader,
  StatusPill,
  useConfirm,
  useToast,
  Termo,
} from '../components'
import ConvidarBolsistaModal from './ConvidarBolsistaModal'
import RevisarConviteDrawer from './RevisarConviteDrawer'

// Antes do aceite (ou depois da recusa do aluno) o convite não tem documentos para revisar.
const SEM_DOCUMENTOS = ['PENDENTE', 'RECUSADO']

const ROTULO_DO_CONVITE = {
  PENDENTE: 'Aguardando resposta',
  EM_PREENCHIMENTO: 'Em preenchimento',
  ENVIADO: 'Documentação enviada',
}

/**
 * Convites do coordenador de projeto, como no protótipo: bolsas elegíveis em cards com
 * "Convidar aluno" e a tabela dos convites enviados, que abre a revisão da documentação.
 */
export default function MeusConvitesPage() {
  const confirmar = useConfirm()
  const toast = useToast()
  const [bolsas, setBolsas] = useState(null)
  const [convites, setConvites] = useState([])
  const [erro, setErro] = useState('')
  const [versao, setVersao] = useState(0)
  const [bolsaConvidar, setBolsaConvidar] = useState(null)
  const [conviteRevisar, setConviteRevisar] = useState(null)

  useEffect(() => {
    let ativo = true
    async function carregar() {
      try {
        const [resBolsas, resConvites] = await Promise.all([
          vinculoDiretoFetch('/bolsas-elegiveis/'),
          vinculoDiretoFetch('/convites/'),
        ])
        if (!resBolsas.ok || !resConvites.ok) {
          throw new Error('Não foi possível carregar os convites de vínculo direto.')
        }
        const [dadosBolsas, dadosConvites] = await Promise.all([
          resBolsas.json(),
          resConvites.json(),
        ])
        if (ativo) {
          setBolsas(Array.isArray(dadosBolsas) ? dadosBolsas : [])
          setConvites(Array.isArray(dadosConvites) ? dadosConvites : [])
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

  function aoCriarConvite() {
    setBolsaConvidar(null)
    toast({ message: 'Convite enviado ao aluno.', tone: 'success' })
    setVersao((n) => n + 1)
  }

  function substituirConvite(convite) {
    setConvites((atuais) => atuais.map((item) => (item.id === convite.id ? convite : item)))
  }

  function aoDecidirConvite(convite) {
    substituirConvite(convite)
    setConviteRevisar(null)
    toast({
      message: convite.status === 'APROVADO' ? 'Vínculo direto aprovado.' : 'Decisão registrada.',
      tone: 'success',
    })
    setVersao((n) => n + 1)
  }

  function cancelarConvite(convite) {
    confirmar({
      title: 'Cancelar convite',
      message: 'O convite será removido e a vaga volta a ficar disponível.',
      confirmLabel: 'Cancelar convite',
      tone: 'danger',
      onConfirm: async () => {
        const res = await vinculoDiretoFetch(`/convites/${convite.id}/cancelar/`, {
          method: 'POST',
        })
        if (!res.ok) {
          const corpo = await res.json().catch(() => null)
          throw new Error(corpo?.detail || 'Não foi possível cancelar o convite.')
        }
        toast({ message: 'Convite cancelado.', tone: 'success' })
        setVersao((n) => n + 1)
      },
    })
  }

  const linhas = convites.map((convite) => [
    <span key="aluno" className="font-medium text-gray-900">
      {convite.aluno_nome}
    </span>,
    <span key="bolsa">
      {convite.bolsa_resumo.modalidade} · {convite.bolsa_resumo.carga_horaria_semanal}h
      <span className="block text-xs text-gray-500">{convite.projeto_titulo}</span>
    </span>,
    new Date(convite.data_envio_convite).toLocaleDateString('pt-BR'),
    <span key="situacao" className="flex flex-wrap items-center gap-2">
      <StatusPill status={convite.status} label={ROTULO_DO_CONVITE[convite.status]} />
      {convite.status === 'ENVIADO' && <span className="text-xs text-gray-500">Revisar →</span>}
      {convite.status === 'PENDENTE' && (
        <Button
          size="sm"
          variant="ghost"
          onClick={(evento) => {
            evento.stopPropagation()
            cancelarConvite(convite)
          }}
        >
          Cancelar
        </Button>
      )}
    </span>,
  ])

  return (
    <>
      <PageHeader
        title="Convites"
        description={
          <>
            Convide um aluno diretamente para uma bolsa (
            <Termo id="vinculoDireto">vínculo direto</Termo>) e revise a documentação enviada.
          </>
        }
      />
      {erro && <Alert tone="error">{erro}</Alert>}

      <section className="mb-8">
        <h2 className="mb-1 text-[13px] font-semibold text-gray-900">Bolsas elegíveis</h2>
        <p className="mb-3 text-xs text-gray-500">
          Bolsas com o período de recursos da homologação encerrado e com vaga livre.
        </p>
        {!bolsas && !erro ? (
          <Carregando texto="Carregando bolsas..." />
        ) : bolsas?.length === 0 ? (
          <EmptyState
            compact
            title="Nenhuma bolsa elegível"
            description="Você pode convidar alunos para bolsas aprovadas que ainda têm vaga."
          />
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {(bolsas ?? []).map((bolsa) => (
              <BolsaCard
                key={bolsa.id}
                bolsa={bolsa}
                showProjeto
                footer={
                  <Button
                    size="sm"
                    variant="primary"
                    className="w-full justify-center"
                    onClick={() => setBolsaConvidar(bolsa)}
                  >
                    <IconSend size={14} /> Convidar aluno
                  </Button>
                }
              />
            ))}
          </div>
        )}
      </section>

      <section>
        <h2 className="mb-1 text-[13px] font-semibold text-gray-900">Convites enviados</h2>
        <p className="mb-3 text-xs text-gray-500">
          Clique em um convite com documentação enviada para revisar.
        </p>
        <DataTable
          columns={['Aluno', 'Bolsa', 'Enviado em', 'Situação']}
          rows={linhas}
          loading={!bolsas && !erro}
          emptyMessage="Nenhum convite enviado."
          onRowClick={(indice) => {
            const convite = convites[indice]
            if (!SEM_DOCUMENTOS.includes(convite.status)) setConviteRevisar(convite.id)
          }}
        />
      </section>

      {bolsaConvidar && (
        <ConvidarBolsistaModal
          bolsa={bolsaConvidar}
          onFechar={() => setBolsaConvidar(null)}
          onCriado={aoCriarConvite}
        />
      )}
      {conviteRevisar && (
        <RevisarConviteDrawer
          key={conviteRevisar}
          conviteId={conviteRevisar}
          onFechar={() => setConviteRevisar(null)}
          onAtualizado={substituirConvite}
          onDecisao={aoDecidirConvite}
        />
      )}
    </>
  )
}
