import { useEffect, useState } from 'react'
import { vinculoDiretoFetch } from '../api'
import {
  Alert,
  BolsaCard,
  Button,
  Carregando,
  DocChips,
  EmptyState,
  IconMail,
  PageHeader,
  StatusPill,
  useConfirm,
  useToast,
  Termo,
} from '../components'
import { documentosParaViewer } from '../utils/documentos'
import { mensagemDeErro } from '../utils/mensagemDeErro'
import PreencherConviteModal from './PreencherConviteModal'

/**
 * Convites de vínculo direto do aluno em cards de bolsa, como no protótipo: aceitar e
 * enviar a documentação, recusar, e acompanhar a análise do coordenador.
 */
export default function ConvitesPage() {
  const confirmar = useConfirm()
  const toast = useToast()
  const [convites, setConvites] = useState(null)
  const [erro, setErro] = useState('')
  const [versao, setVersao] = useState(0)
  const [preenchendo, setPreenchendo] = useState(null)
  const [aceitando, setAceitando] = useState(null)

  useEffect(() => {
    let ativo = true
    async function carregar() {
      try {
        const res = await vinculoDiretoFetch('/meus-convites/')
        const dados = await res.json().catch(() => null)
        if (!res.ok || !Array.isArray(dados)) {
          throw new Error('Não foi possível carregar seus convites.')
        }
        if (ativo) {
          setConvites(dados)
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

  function atualizar(convite) {
    setConvites((atuais) => atuais.map((item) => (item.id === convite.id ? convite : item)))
  }

  // Aceitar já abre o envio dos documentos, como no protótipo.
  async function aceitar(convite) {
    setAceitando(convite.id)
    try {
      const res = await vinculoDiretoFetch(`/convites/${convite.id}/aceitar/`, { method: 'POST' })
      const dados = await res.json().catch(() => null)
      if (!res.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível aceitar o convite.'))
      atualizar(dados)
      setPreenchendo(dados)
    } catch (e) {
      toast({ message: e.message, tone: 'error' })
    } finally {
      setAceitando(null)
    }
  }

  function recusar(convite) {
    confirmar({
      title: 'Recusar convite',
      message: 'O coordenador será avisado. Esta ação não pode ser desfeita.',
      confirmLabel: 'Recusar',
      tone: 'danger',
      onConfirm: async () => {
        const res = await vinculoDiretoFetch(`/convites/${convite.id}/recusar/`, { method: 'POST' })
        const dados = await res.json().catch(() => null)
        if (!res.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível recusar o convite.'))
        atualizar(dados)
        toast({ message: 'Convite recusado.', tone: 'success' })
      },
    })
  }

  function rodape(convite) {
    if (convite.status === 'PENDENTE') {
      return (
        <div className="flex justify-end gap-2">
          <Button size="sm" disabled={aceitando !== null} onClick={() => recusar(convite)}>
            Recusar
          </Button>
          <Button
            size="sm"
            variant="primary"
            loading={aceitando === convite.id}
            onClick={() => aceitar(convite)}
          >
            Aceitar e enviar documentos
          </Button>
        </div>
      )
    }
    if (convite.status === 'EM_PREENCHIMENTO') {
      const reenvio = Boolean(convite.justificativa_rejeicao)
      return (
        <div className="flex items-center justify-between gap-2">
          {reenvio ? <StatusPill label="Reenvio solicitado" tone="warning" size="sm" /> : <span />}
          <Button size="sm" variant="primary" onClick={() => setPreenchendo(convite)}>
            {reenvio ? 'Reenviar documentos' : 'Enviar documentos'}
          </Button>
        </div>
      )
    }
    return (
      <div className="flex items-center justify-between gap-2 text-xs text-gray-500">
        <span>
          Respondido{' '}
          {convite.data_resposta_aluno
            ? new Date(convite.data_resposta_aluno).toLocaleDateString('pt-BR')
            : '—'}
        </span>
        <span className="flex items-center gap-2">
          {convite.status === 'ENVIADO' && (
            <Button size="sm" variant="ghost" onClick={() => setPreenchendo(convite)}>
              Editar documentos
            </Button>
          )}
          <StatusPill
            status={convite.status}
            label={convite.status === 'ENVIADO' ? 'Em análise' : undefined}
            size="sm"
          />
        </span>
      </div>
    )
  }

  return (
    <>
      <PageHeader
        title="Convites"
        description={
          <>
            Coordenadores podem convidar você diretamente para uma bolsa, sem processo seletivo (
            <Termo id="vinculoDireto">vínculo direto</Termo>).
          </>
        }
      />
      {erro && <Alert tone="error">{erro}</Alert>}
      {!convites && !erro ? (
        <Carregando texto="Carregando seus convites..." />
      ) : convites?.length === 0 ? (
        <EmptyState
          icon={<IconMail />}
          title="Nenhum convite por enquanto"
          description="Quando um coordenador convidar você, o convite aparece aqui e no sino de notificações."
        />
      ) : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {(convites ?? []).map((convite) => (
            <BolsaCard
              key={convite.id}
              bolsa={convite.bolsa_resumo}
              showProjeto
              meta={
                <span className="text-xs text-gray-500">
                  de {convite.bolsa_resumo.coordenador_nome}
                </span>
              }
              footer={rodape(convite)}
            >
              <DetalhesDoConvite convite={convite} />
            </BolsaCard>
          ))}
        </div>
      )}

      {preenchendo && (
        <PreencherConviteModal
          convite={preenchendo}
          onFechar={() => {
            setPreenchendo(null)
            setVersao((n) => n + 1)
          }}
          onAtualizado={(convite) => {
            atualizar(convite)
            setPreenchendo(convite)
          }}
          onEnviado={(convite) => {
            atualizar(convite)
            setPreenchendo(null)
          }}
        />
      )}
    </>
  )
}

/** Dentro do card: o destaque do rejeitado ou do reenvio pedido e os documentos com a
 * decisão (e o motivo do recusado). */
function DetalhesDoConvite({ convite }) {
  const docs = documentosParaViewer(convite.documentos)
  const decididos = docs.some((doc) => doc.decision && doc.decision !== 'PENDENTE')
  const rejeitado = convite.status === 'REJEITADO'
  const reenvio = convite.status === 'EM_PREENCHIMENTO' && Boolean(convite.justificativa_rejeicao)
  if (!decididos && !rejeitado && !reenvio) return null
  return (
    <div className="flex flex-col gap-2 border-t border-gray-100 pt-3">
      {rejeitado && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2">
          <div className="text-[13px] font-semibold text-red-700">
            Convite rejeitado pelo coordenador
          </div>
          {convite.justificativa_rejeicao && (
            <p className="mt-0.5 text-[13px] text-red-700">{convite.justificativa_rejeicao}</p>
          )}
        </div>
      )}
      {reenvio && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2">
          <div className="text-[13px] font-semibold text-amber-800">
            Você precisa reenviar documentos
          </div>
          <p className="mt-0.5 text-[13px] text-amber-800">{convite.justificativa_rejeicao}</p>
        </div>
      )}
      {decididos && <DocChips docs={docs} />}
    </div>
  )
}
