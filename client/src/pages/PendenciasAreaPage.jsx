import { useEffect, useState } from 'react'
import { frequenciasFetch } from '../api'
import {
  Alert,
  Button,
  Carregando,
  DataTable,
  EmptyState,
  IconCheckCircle,
  PageHeader,
  SectionTitle,
  StatusPill,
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

function AcaoFrequencia({ item, onSolicitar }) {
  if (item.solicitada_em) {
    return (
      <span className="text-xs text-gray-400">
        Lançamento solicitado {formatarDataHora(item.solicitada_em)}
        {item.lida_em && ' · lido pelo coordenador'}
      </span>
    )
  }
  return (
    <Button size="sm" onClick={() => onSolicitar(item)}>
      Solicitar lançamento
    </Button>
  )
}

export default function PendenciasAreaPage() {
  const confirmar = useConfirm()
  const toast = useToast()
  const [dados, setDados] = useState(null)
  const [erro, setErro] = useState('')
  const [versao, setVersao] = useState(0)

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
    <PageHeader title="Pendências" description="O que está atrasado na área, agrupado por tipo." />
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
  const total = frequencias.length + termos.length + relatorios.length + desligamentos.length

  return (
    <>
      {cabecalho}
      {total === 0 ? (
        <EmptyState
          icon={<IconCheckCircle className="text-brand" />}
          title="Nenhuma pendência na área"
          description="Todas as frequências foram lançadas, os termos de compromisso foram enviados e não há relatórios nem pedidos de desligamento parados."
        />
      ) : (
        <div className="space-y-7">
          <Secao
            titulo="Frequências não lançadas"
            descricao="O coordenador de projeto ainda não lançou a frequência do mês."
            colunas={['Bolsista', 'Projeto', 'Mês', 'Prazo', '']}
            linhas={frequencias.map((item) => [
              <Nome key="nome">{item.aluno_nome}</Nome>,
              <Projeto key="projeto" item={item} />,
              formatarMes(item.mes_referencia),
              <Suave key="prazo">{formatarData(item.prazo)}</Suave>,
              <div key="acao" className="text-right">
                <AcaoFrequencia item={item} onSolicitar={solicitar} />
              </div>,
            ])}
          />
          <Secao
            titulo="Termos de compromisso pendentes"
            descricao="Bolsistas indicados cujo termo assinado ainda não foi concluído."
            colunas={['Bolsista', 'Projeto', 'Situação', 'Desde']}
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
            ])}
          />
          <Secao
            titulo="Relatórios finais atrasados"
            descricao="O prazo de entrega do edital passou e o relatório final não foi enviado."
            colunas={['Bolsista', 'Projeto', 'Situação', 'Prazo']}
            linhas={relatorios.map((item) => [
              <Nome key="nome">{item.aluno_nome}</Nome>,
              <Projeto key="projeto" item={item} />,
              <StatusPill key="situacao" size="sm" tone="danger" label={item.situacao_display} />,
              <Suave key="prazo">{formatarData(item.prazo)}</Suave>,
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
    </>
  )
}
