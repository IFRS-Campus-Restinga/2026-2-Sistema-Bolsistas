import { useEffect, useState } from 'react'
import { editaisFetch } from '../api'
import {
  Alert,
  Button,
  Card,
  Carregando,
  FormField,
  IconArrowLeft,
  IconExternal,
  PageHeader,
  SectionTitle,
  Select,
  StatusPill,
  TextInput,
  Timeline,
  useConfirm,
} from '../components'
import { useAuth } from '../contexts/useAuth'
import { MODALIDADE_LABEL } from '../utils/bolsa'
import { formatarData, formatarDataHora } from '../utils/dataHora'
import { formatarMoeda } from '../utils/formatarMoeda'
import { mensagemDeErro } from '../utils/mensagemDeErro'
import ModeloTermoDesligamentoCard from './ModeloTermoDesligamentoCard'

const MODALIDADES = ['BICT', 'BIDTI', 'BAT']
const CARGAS = [8, 12, 16]

const CRONOGRAMA = [
  ['data_abertura_inscricoes', 'Abertura das inscrições'],
  ['data_fechamento_inscricoes', 'Fechamento das inscrições'],
  ['data_homologacao', 'Homologação'],
  ['data_resultado', 'Resultado final'],
  ['data_recurso_homologacao_inicio', 'Recursos: início'],
  ['data_recurso_homologacao_fim', 'Recursos: fim'],
  ['data_inicio_vigencia', 'Início da vigência das bolsas'],
  ['data_fim_vigencia', 'Fim da vigência das bolsas'],
  ['data_entrega_relatorios', 'Entrega dos relatórios'],
]

const CAMPOS = [
  'nome',
  'ano_codigo',
  'link_documento_oficial',
  'dia_limite_frequencia',
  ...CRONOGRAMA.map(([campo]) => campo),
]

/** Edital novo: o ano do código vem da data do servidor (`hoje` do whoami). */
function formularioVazio(hoje) {
  const vazio = Object.fromEntries(CAMPOS.map((campo) => [campo, '']))
  const ano = hoje ? `${hoje.slice(0, 4)}-` : ''
  return { ...vazio, ano_codigo: ano, dia_limite_frequencia: 5 }
}

/** Ano-código: 4 dígitos, hífen e 3 dígitos (ex.: 2026-014). */
function mascaraAnoCodigo(valor) {
  const digitos = valor.replace(/\D/g, '').slice(0, 7)
  return digitos.length > 4 ? `${digitos.slice(0, 4)}-${digitos.slice(4)}` : digitos
}

// Valores digitados por id do catálogo; vazio quer dizer "não ofertada".
function valoresDoCatalogo(catalogo) {
  return Object.fromEntries(
    catalogo.map((item) => [
      item.tipo_bolsa_modalidade,
      item.disponivel ? String(Number(item.valor_mensal)) : '',
    ])
  )
}

function erroDoValor(item, valor) {
  if (valor === '') return ''
  const numero = Number(String(valor).replace(',', '.'))
  if (Number.isNaN(numero) || numero <= 0) return 'Valor inválido.'
  return ''
}

function ErroDoCampo({ erros }) {
  const mensagem = Array.isArray(erros) ? erros.join(' ') : erros
  return mensagem ? <p className="text-xs text-red-600">{mensagem}</p> : null
}

/**
 * Tela do edital da coordenação de área, como no protótipo: identificação, cronograma e
 * valores à esquerda; frequência, histórico de prazos e documento oficial à direita.
 */
export default function EditalEditor({ editalId, onVoltar }) {
  const confirmar = useConfirm()
  const [edital, setEdital] = useState(null)
  const { me } = useAuth()
  const [form, setForm] = useState(() => formularioVazio(me?.hoje))
  const [catalogo, setCatalogo] = useState([])
  const [valores, setValores] = useState({})
  const [valoresIniciais, setValoresIniciais] = useState({})
  const [historico, setHistorico] = useState([])
  const [carregando, setCarregando] = useState(Boolean(editalId))
  const [salvando, setSalvando] = useState(false)
  const [erro, setErro] = useState('')
  const [errosCampos, setErrosCampos] = useState({})
  const [salvo, setSalvo] = useState(false)
  const [id, setId] = useState(editalId)

  useEffect(() => {
    if (id) return undefined
    let ativo = true
    editaisFetch('/catalogo-bolsas/')
      .then((res) => (res.ok ? res.json() : []))
      .then((lista) => {
        if (!ativo || !Array.isArray(lista)) return
        setCatalogo(lista)
        setValores(valoresDoCatalogo(lista))
        setValoresIniciais(valoresDoCatalogo(lista))
      })
      .catch(() => {})
    return () => {
      ativo = false
    }
  }, [id])

  useEffect(() => {
    if (!id) return undefined
    let ativo = true

    async function carregar() {
      try {
        const [rEdital, rValores, rHistorico] = await Promise.all([
          editaisFetch(`/${id}/`),
          editaisFetch(`/${id}/valores-bolsa/`),
          editaisFetch(`/historico-cronograma/?edital=${id}`),
        ])
        const [dEdital, dValores, dHistorico] = await Promise.all(
          [rEdital, rValores, rHistorico].map((r) => r.json().catch(() => null))
        )
        if (!rEdital.ok || !dEdital) {
          throw new Error(mensagemDeErro(dEdital, 'Não foi possível carregar o edital.'))
        }
        if (!ativo) return
        setEdital(dEdital)
        setForm(Object.fromEntries(CAMPOS.map((campo) => [campo, dEdital[campo] ?? ''])))
        const lista = rValores.ok && Array.isArray(dValores) ? dValores : []
        setCatalogo(lista)
        setValores(valoresDoCatalogo(lista))
        setValoresIniciais(valoresDoCatalogo(lista))
        const alteracoes = dHistorico?.results ?? dHistorico
        setHistorico(rHistorico.ok && Array.isArray(alteracoes) ? alteracoes : [])
      } catch (error) {
        if (ativo) setErro(error.message || 'Falha ao conectar ao servidor.')
      } finally {
        if (ativo) setCarregando(false)
      }
    }

    carregar()
    return () => {
      ativo = false
    }
  }, [id])

  const status = edital?.status
  const bloqueado = status === 'ENCERRADO' || status === 'ARQUIVADO'
  const codigoValido = /^\d{4}-\d{3}$/.test(form.ano_codigo)
  const temErroDeValor = catalogo.some((item) =>
    erroDoValor(item, valores[item.tipo_bolsa_modalidade] ?? '')
  )
  const ofertadas = catalogo.filter((item) => valores[item.tipo_bolsa_modalidade] !== '').length

  function alterar(campo, valor) {
    setForm((atual) => ({ ...atual, [campo]: valor }))
    setErrosCampos((atuais) => ({ ...atuais, [campo]: undefined }))
    setSalvo(false)
  }

  function alterarValor(item, valor) {
    setValores((atuais) => ({ ...atuais, [item.tipo_bolsa_modalidade]: valor }))
    setSalvo(false)
  }

  async function salvarValores(editalSalvo) {
    const mudou = catalogo.some(
      (item) => valores[item.tipo_bolsa_modalidade] !== valoresIniciais[item.tipo_bolsa_modalidade]
    )
    if (!mudou) return
    const response = await editaisFetch(`/${editalSalvo.id}/valores-bolsa/`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        valores: catalogo
          .filter((item) => valores[item.tipo_bolsa_modalidade] !== '')
          .map((item) => ({
            tipo_bolsa_modalidade: item.tipo_bolsa_modalidade,
            valor_mensal: String(valores[item.tipo_bolsa_modalidade]).replace(',', '.'),
          })),
      }),
    })
    const dados = await response.json().catch(() => null)
    if (!response.ok) throw new Error(mensagemDeErro(dados, 'Não foi possível salvar os valores.'))
    setValoresIniciais(valoresDoCatalogo(dados))
  }

  /** Salva o edital e os valores; devolve o edital salvo ou null quando há erro. */
  async function salvar() {
    setSalvando(true)
    setErro('')
    setErrosCampos({})
    const corpo = { ...form }
    for (const [campo] of CRONOGRAMA) corpo[campo] = corpo[campo] || null
    corpo.dia_limite_frequencia =
      corpo.dia_limite_frequencia === '' ? null : Number(corpo.dia_limite_frequencia)
    try {
      const response = await editaisFetch(id ? `/${id}/` : '/', {
        method: id ? 'PATCH' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(corpo),
      })
      const dados = await response.json().catch(() => null)
      if (!response.ok) {
        if (response.status === 400 && dados) setErrosCampos(dados)
        throw new Error(mensagemDeErro(dados, 'Confira os campos informados.'))
      }
      await salvarValores(dados)
      setEdital(dados)
      if (!id) {
        // O edital novo continua aberto, agora com o id (valores e histórico).
        setId(dados.id)
      } else {
        const rHistorico = await editaisFetch(`/historico-cronograma/?edital=${id}`)
        const dHistorico = await rHistorico.json().catch(() => null)
        const alteracoes = dHistorico?.results ?? dHistorico
        if (rHistorico.ok && Array.isArray(alteracoes)) setHistorico(alteracoes)
      }
      setSalvo(true)
      return dados
    } catch (error) {
      setErro(error.message || 'Falha ao conectar ao servidor.')
      return null
    } finally {
      setSalvando(false)
    }
  }

  async function mudarStatus(acao) {
    const response = await editaisFetch(`/${id}/${acao}/`, { method: 'POST' })
    const dados = await response.json().catch(() => null)
    if (!response.ok) {
      throw new Error(
        mensagemDeErro(
          dados,
          acao === 'publicar'
            ? 'Para publicar, preencha todas as datas do cronograma e os valores das bolsas.'
            : 'Não foi possível encerrar o edital.'
        )
      )
    }
    onVoltar()
  }

  async function publicar() {
    const salvoAgora = await salvar()
    if (!salvoAgora) return
    try {
      await mudarStatus('publicar')
    } catch (error) {
      setSalvo(false)
      setErro(error.message)
    }
  }

  function encerrar() {
    confirmar({
      title: 'Encerrar edital',
      message: 'O edital deixará de aceitar inscrições.',
      confirmLabel: 'Encerrar',
      tone: 'danger',
      onConfirm: () => mudarStatus('encerrar'),
    })
  }

  if (carregando) return <Carregando texto="Carregando edital..." />

  return (
    <>
      <button
        type="button"
        onClick={onVoltar}
        className="mb-4 flex cursor-pointer items-center gap-1.5 border-0 bg-transparent p-0 text-sm text-gray-500 hover:text-gray-900"
      >
        <IconArrowLeft size={14} /> Editais
      </button>
      <PageHeader
        title={edital ? edital.nome : 'Novo edital'}
        badge={edital && <StatusPill status={edital.status} />}
        action={
          !bloqueado && (
            <>
              {status === 'EM_VIGOR' && (
                <Button variant="danger" disabled={salvando} onClick={encerrar}>
                  Encerrar
                </Button>
              )}
              <Button
                variant="outline"
                disabled={!codigoValido || !form.nome || temErroDeValor}
                loading={salvando}
                onClick={salvar}
              >
                {status === 'EM_VIGOR' ? 'Salvar alterações' : 'Salvar rascunho'}
              </Button>
              {status === 'RASCUNHO' && (
                <Button
                  variant="accent"
                  disabled={!codigoValido || salvando || temErroDeValor}
                  onClick={publicar}
                >
                  Publicar edital
                </Button>
              )}
            </>
          )
        }
      />
      {erro && <Alert tone="error">{erro}</Alert>}
      {salvo && !erro && (
        <Alert tone="success">
          Alterações salvas.
          {status === 'EM_VIGOR' && ' Mudanças de prazo ficam registradas no histórico.'}
        </Alert>
      )}
      {bloqueado && (
        <Alert tone="info">Este edital está encerrado e não pode mais ser editado.</Alert>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="flex flex-col gap-4 lg:col-span-2">
          <Card>
            <SectionTitle title="Identificação" />
            <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-3">
              <div className="sm:col-span-2">
                <FormField label="Nome do edital">
                  <TextInput
                    disabled={bloqueado}
                    value={form.nome}
                    onChange={(e) => alterar('nome', e.target.value)}
                    placeholder="Ex.: Edital de Iniciação Científica"
                  />
                  <ErroDoCampo erros={errosCampos.nome} />
                </FormField>
              </div>
              <FormField
                label="Ano-código"
                hint={
                  !codigoValido && form.ano_codigo.length > 5
                    ? 'Use o formato AAAA-NNN'
                    : 'Formato AAAA-NNN'
                }
              >
                <TextInput
                  disabled={bloqueado}
                  value={form.ano_codigo}
                  onChange={(e) => alterar('ano_codigo', mascaraAnoCodigo(e.target.value))}
                  placeholder="2026-014"
                  className="font-mono"
                  inputMode="numeric"
                />
                <ErroDoCampo erros={errosCampos.ano_codigo} />
              </FormField>
            </div>
            <FormField label="Link do documento oficial">
              <TextInput
                disabled={bloqueado}
                value={form.link_documento_oficial}
                onChange={(e) => alterar('link_documento_oficial', e.target.value)}
                placeholder="https://"
              />
              <ErroDoCampo erros={errosCampos.link_documento_oficial} />
            </FormField>
          </Card>

          <Card>
            <SectionTitle
              title="Cronograma"
              description={
                status === 'EM_VIGOR'
                  ? 'Alterações em edital publicado ficam registradas no histórico.'
                  : undefined
              }
            />
            <ErroDoCampo erros={errosCampos.non_field_errors} />
            <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-2">
              {CRONOGRAMA.map(([campo, rotulo]) => (
                <FormField key={campo} label={rotulo}>
                  <TextInput
                    type="date"
                    disabled={bloqueado}
                    value={form[campo] ?? ''}
                    onChange={(e) => alterar(campo, e.target.value)}
                  />
                  <ErroDoCampo erros={errosCampos[campo]} />
                </FormField>
              ))}
            </div>
          </Card>

          <Card>
            <SectionTitle
              title="Valores das bolsas"
              description="Defina o valor mensal de cada combinação de modalidade e carga horária. Deixe em branco o que não será ofertado."
            />
            {catalogo.length === 0 ? (
              <Carregando texto="Carregando combinações..." />
            ) : (
              <>
                <div className="overflow-hidden rounded-lg border border-gray-200">
                  <table className="w-full text-[13px]">
                    <thead>
                      <tr className="bg-gray-50 text-xs text-gray-500">
                        <th className="px-3 py-2 text-left font-medium">Modalidade</th>
                        {CARGAS.map((carga) => (
                          <th key={carga} className="px-3 py-2 text-left font-medium">
                            {carga}h semanais
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {MODALIDADES.map((modalidade) => (
                        <tr key={modalidade} className="border-t border-gray-100">
                          <td className="px-3 py-2">
                            <span className="font-medium text-gray-900">{modalidade}</span>
                            <span className="block text-xs text-gray-500">
                              {MODALIDADE_LABEL[modalidade]}
                            </span>
                          </td>
                          {CARGAS.map((carga) => {
                            const item = catalogo.find(
                              (opcao) =>
                                opcao.modalidade === modalidade &&
                                opcao.carga_horaria_semanal === carga
                            )
                            const valor = item ? (valores[item.tipo_bolsa_modalidade] ?? '') : ''
                            const erroValor = item ? erroDoValor(item, valor) : ''
                            return (
                              <td key={carga} className="px-2 py-2 align-top">
                                <div className="relative">
                                  <span className="absolute top-1/2 left-2.5 -translate-y-1/2 text-xs text-gray-400">
                                    R$
                                  </span>
                                  <TextInput
                                    disabled={bloqueado || !item}
                                    inputMode="decimal"
                                    placeholder={item ? 'Não ofertada' : 'Fora do catálogo'}
                                    title={
                                      item
                                        ? `Referência institucional: ${formatarMoeda(item.valor_maximo)}`
                                        : undefined
                                    }
                                    value={valor}
                                    onChange={(e) => alterarValor(item, e.target.value)}
                                    className="pl-8 tabular-nums"
                                  />
                                </div>
                                {erroValor && (
                                  <p className="mt-1 text-xs text-red-600">{erroValor}</p>
                                )}
                              </td>
                            )
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="mt-2 text-xs text-gray-500">
                  {ofertadas} de {catalogo.length} combinações ofertadas.
                </p>
              </>
            )}
          </Card>
        </div>

        <div className="flex flex-col gap-4">
          <Card>
            <SectionTitle title="Frequência" />
            <FormField
              label="Dia-limite para lançamento da frequência"
              hint="Dia do mês seguinte até o qual o coordenador de projeto deve lançar a frequência."
            >
              <Select
                disabled={bloqueado}
                value={form.dia_limite_frequencia ?? ''}
                onChange={(e) => alterar('dia_limite_frequencia', e.target.value)}
              >
                <option value="">Selecione</option>
                {Array.from({ length: 28 }, (_, i) => i + 1).map((dia) => (
                  <option key={dia} value={dia}>
                    Dia {dia}
                  </option>
                ))}
              </Select>
              <ErroDoCampo erros={errosCampos.dia_limite_frequencia} />
            </FormField>
          </Card>
          {edital && (
            <ModeloTermoDesligamentoCard
              edital={edital}
              bloqueado={bloqueado}
              onAtualizado={setEdital}
              onErro={setErro}
            />
          )}
          {edital && (
            <Card>
              <SectionTitle title="Histórico de prazos" />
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
            </Card>
          )}
          {edital?.link_documento_oficial && (
            <a
              href={edital.link_documento_oficial}
              target="_blank"
              rel="noreferrer"
              className="flex items-center gap-1.5 text-[13px] text-gray-600 no-underline hover:text-gray-900"
            >
              <IconExternal /> Abrir documento oficial
            </a>
          )}
        </div>
      </div>
    </>
  )
}
