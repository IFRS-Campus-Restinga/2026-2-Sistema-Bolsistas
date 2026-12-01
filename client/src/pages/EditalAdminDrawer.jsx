import { useEffect, useState } from 'react'
import { editaisFetch } from '../api'
import {
  Alert,
  Button,
  Carregando,
  Cronograma,
  Drawer,
  KeyValue,
  StatusPill,
  Timeline,
  useConfirm,
  useToast,
} from '../components'
import { formatarData, formatarDataHora } from '../utils/dataHora'
import { formatarMoeda } from '../utils/formatarMoeda'
import { mensagemDeErro } from '../utils/mensagemDeErro'

const MODALIDADES = ['BICT', 'BIDTI', 'BAT']
const CARGAS = [8, 12, 16]

function ValoresMatrix({ valores }) {
  const ofertados = valores.filter((item) => item.disponivel)
  if (ofertados.length === 0) {
    return <p className="text-[13px] text-gray-400">Nenhum valor configurado.</p>
  }
  return (
    <div className="overflow-hidden rounded-lg border border-gray-200">
      <table className="w-full text-[13px]">
        <thead>
          <tr className="bg-gray-50 text-xs text-gray-500">
            <th className="px-3 py-2 text-left font-medium">Modalidade</th>
            {CARGAS.map((carga) => (
              <th key={carga} className="px-3 py-2 text-right font-medium">
                {carga}h
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {MODALIDADES.map((modalidade) => (
            <tr key={modalidade} className="border-t border-gray-100">
              <td className="px-3 py-2 font-medium text-gray-800">{modalidade}</td>
              {CARGAS.map((carga) => {
                const item = ofertados.find(
                  (opcao) =>
                    opcao.modalidade === modalidade && opcao.carga_horaria_semanal === carga
                )
                return (
                  <td key={carga} className="px-3 py-2 text-right text-gray-700 tabular-nums">
                    {item ? (
                      formatarMoeda(item.valor_mensal)
                    ) : (
                      <span className="text-gray-300">—</span>
                    )}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/**
 * Painel do edital na visão do administrador: cronograma, datas, valores e o histórico de
 * alterações de prazo, com as ações corretivas da US97 (encerrar, arquivar e reabrir).
 */
export default function EditalAdminDrawer({ edital, onFechar, onAtualizado }) {
  const confirmar = useConfirm()
  const toast = useToast()

  async function acao(caminho, corpo, mensagem) {
    const response = await editaisFetch(`/${edital.id}/${caminho}/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(corpo ?? {}),
    })
    const dados = await response.json().catch(() => null)
    if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível concluir a ação.'))
    toast({ message: mensagem, tone: 'success' })
    onAtualizado?.(dados)
  }

  const encerrar = () =>
    confirmar({
      title: 'Encerrar edital',
      message:
        'Ação corretiva: o edital deixa de aceitar inscrições e alterações. Só é possível sem bolsas em andamento.',
      confirmLabel: 'Encerrar',
      tone: 'danger',
      requireReason: true,
      onConfirm: (justificativa) => acao('encerrar', { justificativa }, 'Edital encerrado.'),
    })
  const reabrir = () =>
    confirmar({
      title: 'Reabrir edital',
      message: 'Ação corretiva: o edital volta a ficar em vigor. Fica registrado na auditoria.',
      confirmLabel: 'Reabrir',
      requireReason: true,
      onConfirm: (justificativa) => acao('reabrir', { justificativa }, 'Edital reaberto.'),
    })
  const arquivar = () =>
    confirmar({
      title: 'Arquivar edital',
      message: 'O edital sai das listas e só aparece ao marcar "Mostrar arquivados".',
      confirmLabel: 'Arquivar',
      onConfirm: () => acao('arquivar', null, 'Edital arquivado.'),
    })

  const acoes =
    edital.status === 'EM_VIGOR' ? (
      <Button variant="danger" onClick={encerrar}>
        Encerrar edital
      </Button>
    ) : edital.status === 'ENCERRADO' ? (
      <>
        <Button onClick={arquivar}>Arquivar</Button>
        <Button variant="primary" onClick={reabrir}>
          Reabrir
        </Button>
      </>
    ) : edital.status === 'ARQUIVADO' ? (
      <Button variant="primary" onClick={reabrir}>
        Reabrir
      </Button>
    ) : null

  const [valores, setValores] = useState(null)
  const [historico, setHistorico] = useState([])
  const [erro, setErro] = useState('')

  useEffect(() => {
    let ativo = true
    async function carregar() {
      try {
        const [rValores, rHistorico] = await Promise.all([
          editaisFetch(`/${edital.id}/valores-bolsa/`),
          editaisFetch(`/historico-cronograma/?edital=${edital.id}`),
        ])
        const [dValores, dHistorico] = await Promise.all(
          [rValores, rHistorico].map((r) => r.json().catch(() => null))
        )
        if (!rValores.ok) throw new Error(mensagemDeErro(dValores, 'Falha ao carregar o edital.'))
        const alteracoes = dHistorico?.results ?? dHistorico
        if (ativo) {
          setValores(Array.isArray(dValores) ? dValores : [])
          setHistorico(rHistorico.ok && Array.isArray(alteracoes) ? alteracoes : [])
        }
      } catch (error) {
        if (ativo) setErro(error.message)
      }
    }
    carregar()
    return () => {
      ativo = false
    }
  }, [edital.id])

  return (
    <Drawer
      title={edital.nome}
      subtitle={<span className="font-mono">{edital.ano_codigo}</span>}
      onClose={onFechar}
      footer={acoes}
    >
      <div className="flex flex-col gap-6 p-5">
        <div>
          <StatusPill status={edital.status} />
        </div>
        {erro && <Alert tone="error">{erro}</Alert>}
        <section>
          <p className="mb-3 text-xs font-medium text-gray-500">Cronograma</p>
          <Cronograma fases={edital.cronograma.fases} atual={edital.cronograma.atual} />
        </section>
        <dl className="grid grid-cols-2 gap-4">
          <KeyValue label="Resultado">{formatarData(edital.data_resultado)}</KeyValue>
          <KeyValue label="Vigência das bolsas">
            {edital.data_inicio_vigencia
              ? `${formatarData(edital.data_inicio_vigencia)} a ${formatarData(edital.data_fim_vigencia)}`
              : 'Não definida'}
          </KeyValue>
          <KeyValue label="Dia-limite da frequência">
            {edital.dia_limite_frequencia ? `Dia ${edital.dia_limite_frequencia}` : 'Não definido'}
          </KeyValue>
          <KeyValue label="Entrega de relatórios">
            {formatarData(edital.data_entrega_relatorios)}
          </KeyValue>
        </dl>
        <section>
          <p className="mb-2 text-xs font-medium text-gray-500">Valores por modalidade</p>
          {valores ? <ValoresMatrix valores={valores} /> : <Carregando texto="Carregando..." />}
        </section>
        <section>
          <p className="mb-2 text-xs font-medium text-gray-500">Histórico de alterações de prazo</p>
          <Timeline
            vazio="Nenhuma alteração de prazo."
            items={historico.map((alteracao) => ({
              id: String(alteracao.id),
              title: (
                <>
                  {alteracao.etapa}:{' '}
                  <s className="text-gray-400">{formatarData(alteracao.data_anterior)}</s> →{' '}
                  <strong>{formatarData(alteracao.data_nova)}</strong>
                </>
              ),
              meta: `${alteracao.responsavel_nome} · ${formatarDataHora(alteracao.alterado_em)}`,
            }))}
          />
        </section>
      </div>
    </Drawer>
  )
}
