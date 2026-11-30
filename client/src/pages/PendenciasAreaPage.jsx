import { useEffect, useState } from 'react'
import { frequenciasFetch } from '../api'
import {
  Alert,
  Button,
  Carregando,
  DataTable,
  EmptyState,
  FormActions,
  FormField,
  IconCheckCircle,
  Modal,
  PageHeader,
  SectionTitle,
  StatusPill,
  Termo,
  TextArea,
  useConfirm,
  useToast,
} from '../components'
import { formatarData, formatarDataHora } from '../utils/dataHora'
import { formatarMes } from '../utils/mesReferencia'
import { mensagemDeErro } from '../utils/mensagemDeErro'

const POR_PAGINA = 5

function Nome({ children }) {
  return <span className="font-medium text-gray-900">{children}</span>
}

function Projeto({ item }) {
  return (
    <span className="block">
      <span className="block text-gray-700">{item.projeto_titulo}</span>
      <span className="text-xs text-gray-400">{item.coordenador_projeto_nome}</span>
    </span>
  )
}

function Suave({ children }) {
  return <span className="text-gray-500">{children}</span>
}

/** Seção de um tipo de pendência, como no protótipo: título, contagem e tabela de 5 em 5. */
function Secao({ titulo, descricao, colunas, linhas }) {
  return (
    <section>
      <SectionTitle
        title={titulo}
        description={descricao}
        action={
          <StatusPill label={String(linhas.length)} tone={linhas.length ? 'warning' : 'success'} />
        }
      />
      {linhas.length === 0 ? (
        <div className="flex items-center gap-2 rounded-lg border border-gray-200 bg-white px-4 py-3 text-[13px] text-gray-500">
          <IconCheckCircle size={16} className="text-brand" /> Nada pendente aqui.
        </div>
      ) : (
        <DataTable columns={colunas} rows={linhas} porPagina={POR_PAGINA} />
      )}
    </section>
  )
}

function Acoes({ children }) {
  return <div className="flex flex-wrap items-center justify-end gap-1.5">{children}</div>
}

/**
 * Liberação de uma pendência (#576): justificativa obrigatória (vai para a auditoria e para
 * o coordenador do projeto) e, na frequência, a decisão do pagamento.
 */
function LiberarPendenciaModal({ liberacao, onFechar, onLiberada }) {
  const confirmar = useConfirm()
  const toast = useToast()
  const [justificativa, setJustificativa] = useState('')
  const [pagar, setPagar] = useState(null)
  const frequencia = liberacao.alvo.tipo === 'FREQUENCIA'
  const bolsa = liberacao.alvo.tipo === 'BOLSA_VENCIDA'
  const pronto = justificativa.trim() && (!frequencia || pagar !== null)

  const opcao = (valor, rotulo, descricao) => (
    <button
      type="button"
      onClick={() => setPagar(valor)}
      className={`flex-1 cursor-pointer rounded-lg border bg-white p-3 text-left ${pagar === valor ? (valor ? 'border-emerald-500 ring-2 ring-emerald-500/15' : 'border-red-500 ring-2 ring-red-500/15') : 'border-gray-200 hover:bg-gray-50'}`}
    >
      <span className="block text-[13px] font-medium text-gray-900">{rotulo}</span>
      <span className="text-xs text-gray-500">{descricao}</span>
    </button>
  )

  function liberar() {
    confirmar({
      title: bolsa ? 'Encerrar a bolsa?' : 'Confirmar liberação?',
      message:
        'A pendência deixa de bloquear o coordenador. Esta ação fica registrada na auditoria e não pode ser desfeita.',
      confirmLabel: bolsa ? 'Encerrar bolsa' : 'Liberar',
      tone: 'primary',
      onConfirm: async () => {
        const response = await frequenciasFetch('/pendencias/liberar/', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            ...liberacao.alvo,
            justificativa,
            ...(frequencia ? { pagar } : {}),
          }),
        })
        const corpo = await response.json().catch(() => null)
        if (!response.ok) throw new Error(mensagemDeErro(corpo, 'Não foi possível liberar.'))
        toast({ message: bolsa ? 'Bolsa encerrada.' : 'Pendência liberada.', tone: 'success' })
        onLiberada()
      },
    })
  }

  return (
    <Modal
      title={bolsa ? 'Encerrar bolsa vencida' : 'Liberar pendência'}
      description={liberacao.titulo}
      onClose={onFechar}
    >
      <Alert tone="info">{liberacao.efeito}</Alert>
      {frequencia && (
        <div className="mb-4">
          <p className="mb-2 text-[13px] font-medium text-gray-700">Pagamento do mês</p>
          <div className="flex gap-2">
            {opcao(true, 'Autorizar pagamento', 'O mês fica como cumprido')}
            {opcao(false, 'Não autorizar', 'O mês fica como não cumprido')}
          </div>
        </div>
      )}
      <FormField
        label="Justificativa"
        hint="Obrigatória. Fica registrada na auditoria e é enviada ao coordenador do projeto."
      >
        <TextArea
          rows={4}
          value={justificativa}
          maxLength={5000}
          onChange={(e) => setJustificativa(e.target.value)}
          placeholder={
            frequencia
              ? 'Ex.: o coordenador confirmou por e-mail que as atividades foram cumpridas.'
              : 'Ex.: bolsista não responde desde março; tentativas de contato registradas.'
          }
        />
      </FormField>
      <FormActions>
        <Button onClick={onFechar}>Cancelar</Button>
        <Button variant="primary" disabled={!pronto} onClick={liberar}>
          {bolsa ? 'Encerrar bolsa' : 'Liberar pendência'}
        </Button>
      </FormActions>
    </Modal>
  )
}

function BotaoLiberar({ onClick, children = 'Liberar' }) {
  return (
    <Button size="sm" variant="primary" onClick={onClick}>
      {children}
    </Button>
  )
}

export default function PendenciasAreaPage() {
  const confirmar = useConfirm()
  const toast = useToast()
  const [dados, setDados] = useState(null)
  const [erro, setErro] = useState('')
  const [versao, setVersao] = useState(0)
  const [liberando, setLiberando] = useState(null)

  useEffect(() => {
    let ativo = true
    frequenciasFetch('/area/pendencias/')
      .then(async (response) => {
        const corpo = await response.json().catch(() => null)
        if (!response.ok || !corpo?.frequencias) {
          throw new Error(mensagemDeErro(corpo, 'Não foi possível carregar as pendências.'))
        }
        if (ativo) {
          setDados(corpo)
          setErro('')
        }
      })
      .catch((e) => {
        if (ativo) setErro(e.message)
      })
    return () => {
      ativo = false
    }
  }, [versao])

  function solicitar(item) {
    confirmar({
      title: 'Solicitar lançamento da frequência?',
      message: `${item.coordenador_projeto_nome} será notificado(a) para lançar a frequência de ${item.aluno_nome} referente a ${formatarMes(item.mes_referencia)}.`,
      confirmLabel: 'Solicitar',
      tone: 'primary',
      onConfirm: async () => {
        const response = await frequenciasFetch('/solicitacoes/', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ vinculo: item.vinculo_id, mes_referencia: item.mes_referencia }),
        })
        const corpo = await response.json().catch(() => null)
        if (!response.ok) {
          throw new Error(mensagemDeErro(corpo, 'Não foi possível enviar a solicitação.'))
        }
        toast({ message: 'Solicitação enviada ao coordenador do projeto.', tone: 'success' })
        setVersao((atual) => atual + 1)
      },
    })
  }

  const cabecalho = (
    <PageHeader
      title="Pendências"
      description={
        <>
          O que está atrasado nos projetos da área. Pendências impedem o coordenador de solicitar
          novas bolsas; você pode resolvê-las com uma <Termo id="liberacao">liberação</Termo>{' '}
          justificada.
        </>
      }
    />
  )
  if (erro) {
    return (
      <>
        {cabecalho}
        <Alert tone="error">{erro}</Alert>
      </>
    )
  }
  if (!dados) {
    return (
      <>
        {cabecalho}
        <Carregando />
      </>
    )
  }

  const { frequencias, termos, relatorios, desligamentos } = dados
  const termosDesligamento = dados.termos_desligamento ?? []
  const bolsasVencidas = dados.bolsas_vencidas ?? []
  const total =
    frequencias.length +
    termos.length +
    relatorios.length +
    termosDesligamento.length +
    bolsasVencidas.length +
    desligamentos.length

  return (
    <>
      {cabecalho}
      {total === 0 ? (
        <EmptyState
          icon={<IconCheckCircle className="text-brand" />}
          title="Nenhuma pendência na área"
          description="Frequências lançadas, termos e relatórios em dia, nenhuma bolsa vencida e nenhum pedido de desligamento parado."
        />
      ) : (
        <div className="space-y-7">
          <Secao
            titulo="Frequências sem lançamento após o prazo"
            descricao="O coordenador de projeto não lançou o mês. Se o mês foi esquecido, libere decidindo o pagamento."
            colunas={['Bolsista', 'Projeto', 'Mês', 'Prazo', '']}
            linhas={frequencias.map((item) => [
              <Nome key="nome">{item.aluno_nome}</Nome>,
              <Projeto key="projeto" item={item} />,
              formatarMes(item.mes_referencia),
              <Suave key="prazo">{formatarData(item.prazo)}</Suave>,
              <Acoes key="acao">
                {item.solicitada_em ? (
                  <span className="text-xs text-gray-400">
                    Solicitado {formatarDataHora(item.solicitada_em)}
                    {item.lida_em && ' · lido'}
                  </span>
                ) : (
                  <Button size="sm" onClick={() => solicitar(item)}>
                    Solicitar lançamento
                  </Button>
                )}
                <BotaoLiberar
                  onClick={() =>
                    setLiberando({
                      alvo: {
                        tipo: 'FREQUENCIA',
                        vinculo: item.vinculo_id,
                        mes_referencia: item.mes_referencia,
                      },
                      titulo: `Frequência de ${formatarMes(item.mes_referencia)} · ${item.aluno_nome}`,
                      efeito:
                        'Você registra o mês no lugar do coordenador e decide o pagamento. O bolsista e o coordenador são notificados.',
                    })
                  }
                />
              </Acoes>,
            ])}
          />
          <Secao
            titulo="Termos de compromisso não finalizados"
            descricao="Vínculos provisórios: o bolsista não enviou o termo ou o coordenador não revisou."
            colunas={['Bolsista', 'Projeto', 'Situação', 'Desde', '']}
            linhas={termos.map((item) => [
              <Nome key="nome">{item.aluno_nome}</Nome>,
              <Projeto key="projeto" item={item} />,
              <StatusPill
                key="situacao"
                size="sm"
                tone={item.situacao === 'A_REVISAR' ? 'info' : 'warning'}
                label={item.situacao_display}
              />,
              <Suave key="desde">{formatarData(item.desde)}</Suave>,
              <Acoes key="acao">
                <BotaoLiberar
                  onClick={() =>
                    setLiberando({
                      alvo: { tipo: 'TERMO_COMPROMISSO', vinculo: item.vinculo_id },
                      titulo: `Termo de compromisso · ${item.aluno_nome}`,
                      efeito:
                        'O vínculo é efetivado sem o termo e passa a ocupar a vaga como ativo.',
                    })
                  }
                />
              </Acoes>,
            ])}
          />
          <Secao
            titulo="Relatórios finais pendentes"
            descricao="Relatórios sem parecer do coordenador, não enviados por bolsistas desligados ou atrasados depois do prazo do edital."
            colunas={['Bolsista', 'Projeto', 'Situação', 'Prazo', '']}
            linhas={relatorios.map((item) => [
              <Nome key="nome">{item.aluno_nome}</Nome>,
              <Projeto key="projeto" item={item} />,
              <StatusPill key="situacao" size="sm" tone="danger" label={item.situacao_display} />,
              <Suave key="prazo">{item.prazo ? formatarData(item.prazo) : '—'}</Suave>,
              <Acoes key="acao">
                <BotaoLiberar
                  onClick={() =>
                    setLiberando({
                      alvo: { tipo: 'RELATORIO', vinculo: item.vinculo_id },
                      titulo: `Relatório final · ${item.aluno_nome}`,
                      efeito: 'O relatório deixa de ser exigido e para de bloquear o coordenador.',
                    })
                  }
                />
              </Acoes>,
            ])}
          />
          <Secao
            titulo="Termos de desligamento não finalizados"
            descricao="Desligamentos em que o termo ainda não foi assinado pelas duas partes."
            colunas={['Bolsista', 'Projeto', 'Protocolo', 'Situação', '']}
            linhas={termosDesligamento.map((item) => [
              <Nome key="nome">{item.aluno_nome}</Nome>,
              <Projeto key="projeto" item={item} />,
              <span key="protocolo" className="font-mono text-xs whitespace-nowrap">
                {item.protocolo}
              </span>,
              <Suave key="situacao">{item.situacao_display}</Suave>,
              <Acoes key="acao">
                <BotaoLiberar
                  onClick={() =>
                    setLiberando({
                      alvo: { tipo: 'TERMO_DESLIGAMENTO', solicitacao: item.solicitacao_id },
                      titulo: `Termo de desligamento · ${item.aluno_nome}`,
                      efeito: 'A etapa do termo é concluída sem a assinatura.',
                    })
                  }
                />
              </Acoes>,
            ])}
          />
          <Secao
            titulo="Bolsas vencidas não finalizadas"
            descricao="A vigência ou o prazo dos relatórios finais passou e o coordenador do projeto não finalizou a bolsa."
            colunas={['Bolsa', 'Projeto', 'Situação', '']}
            linhas={bolsasVencidas.map((item) => [
              <Nome key="nome">{item.bolsa_rotulo}</Nome>,
              <Projeto key="projeto" item={item} />,
              <Suave key="situacao">{item.situacao_display}</Suave>,
              <Acoes key="acao">
                <BotaoLiberar
                  onClick={() =>
                    setLiberando({
                      alvo: { tipo: 'BOLSA_VENCIDA', bolsa: item.bolsa_id },
                      titulo: `Encerrar bolsa ${item.bolsa_rotulo} · ${item.projeto_titulo}`,
                      efeito:
                        'A bolsa é encerrada pela coordenação de área, como na finalização feita pelo coordenador.',
                    })
                  }
                >
                  Encerrar bolsa
                </BotaoLiberar>
              </Acoes>,
            ])}
          />
          <Secao
            titulo="Pedidos de desligamento parados"
            descricao="O bolsista pediu desligamento há mais de 3 dias e o coordenador ainda não confirmou."
            colunas={['Bolsista', 'Projeto', 'Protocolo', 'Aguardando há']}
            linhas={desligamentos.map((item) => [
              <Nome key="nome">{item.aluno_nome}</Nome>,
              <Projeto key="projeto" item={item} />,
              <span key="protocolo" className="font-mono text-xs">
                {item.protocolo}
              </span>,
              <Suave key="dias">{item.dias} dias</Suave>,
            ])}
          />
        </div>
      )}
      {liberando && (
        <LiberarPendenciaModal
          liberacao={liberando}
          onFechar={() => setLiberando(null)}
          onLiberada={() => {
            setLiberando(null)
            setVersao((atual) => atual + 1)
          }}
        />
      )}
    </>
  )
}
